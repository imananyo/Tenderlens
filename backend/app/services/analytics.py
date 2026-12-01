"""Analytics computed from stored rows only. Every figure carries its sample size where it matters."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import String, and_, case, cast, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.db import ist_now, utcnow
from app.core.utils import format_inr
from app.models import (
    BidBoqPrice,
    Bidder,
    BidSubmission,
    BoqItem,
    Buyer,
    Category,
    Portal,
    Tender,
    TenderResult,
)
from app.services.query_parser import TenderQuery
from app.services.search import build_filters, phrase_words
from app.services.serializers import bidder_brief, buyer_brief, iso, tender_brief

WIN_RATE_MIN_DECIDED = 5
WIN_RATE_MIN_COVERAGE = 0.6
VALUE_BUCKETS = [(0, 1e6, "< ₹10 L"), (1e6, 1e7, "₹10 L – 1 Cr"), (1e7, 1e8, "₹1 – 10 Cr"), (1e8, 1e9, "₹10 – 100 Cr"), (1e9, float("inf"), "> ₹100 Cr")]
WINDOWS = {"30d": 30, "3m": 91, "6m": 182, "12m": 365, "24m": 730, "all": None}


def window_range(window: str | None, date_from: date | None = None, date_to: date | None = None) -> tuple[datetime | None, datetime | None]:
    if date_from or date_to:
        return (datetime.combine(date_from, datetime.min.time()) if date_from else None,
                datetime.combine(date_to, datetime.max.time()) if date_to else None)
    days = WINDOWS.get(window or "6m", 182)
    if days is None:
        return None, None
    return utcnow() - timedelta(days=days), None


def _window_filter(lo, hi) -> list:
    f = []
    if lo:
        f.append(Tender.published_date >= lo)
    if hi:
        f.append(Tender.published_date <= hi)
    return f


def effective_value():
    return func.coalesce(TenderResult.awarded_value, Tender.estimated_value, 0)


def win_rate(won: int, lost: int, participated: int) -> dict:
    decided = won + lost
    coverage = decided / participated if participated else 0
    ok = decided >= WIN_RATE_MIN_DECIDED and coverage >= WIN_RATE_MIN_COVERAGE
    return {
        "value": round(won / decided * 100, 1) if ok and decided else None,
        "decided": decided,
        "participated": participated,
        "coverage": round(coverage * 100, 1),
        "reliable": ok,
        "note": None if ok else (f"Insufficient outcome data: {decided} decided bids" + (f" ({coverage:.0%} of {participated})" if participated else "")),
    }


def _month_key(d: datetime | None) -> str | None:
    return d.strftime("%Y-%m") if d else None


def _months_between(lo: datetime | None, hi: datetime | None, data_months: list[str]) -> list[str]:
    if not data_months and not lo:
        return []
    start = lo or datetime.strptime(min(data_months), "%Y-%m")
    end = hi or utcnow()
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(f"{y:04d}-{m:02d}")
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


# ----------------------------------------------------------------------------------------------
# Tender analytics (module 5)
# ----------------------------------------------------------------------------------------------
def tender_analytics(db: Session, q: TenderQuery, window: str = "6m", date_from: date | None = None, date_to: date | None = None,
                     feed_status: str | None = None, feed_limit: int = 50) -> dict:
    lo, hi = window_range(window, date_from, date_to)
    filters = build_filters(db, q) + _window_filter(lo, hi)
    ev = effective_value()

    base = select(Tender.id).where(*filters).subquery()
    rows = db.execute(
        select(Tender.status, func.count(Tender.id), func.coalesce(func.sum(ev), 0))
        .outerjoin(TenderResult, TenderResult.tender_id == Tender.id)
        .where(Tender.id.in_(select(base.c.id)))
        .group_by(Tender.status)
    ).all()
    by_status = {r[0]: {"count": r[1], "value": float(r[2] or 0)} for r in rows}
    total_count = sum(v["count"] for v in by_status.values())
    total_value = sum(v["value"] for v in by_status.values())
    undisclosed = db.scalar(select(func.count(Tender.id)).outerjoin(TenderResult, TenderResult.tender_id == Tender.id)
                            .where(Tender.id.in_(select(base.c.id)), Tender.estimated_value.is_(None), TenderResult.awarded_value.is_(None))) or 0

    market = {
        "tenders": total_count,
        "total_value": total_value,
        "active": by_status.get("active", {"count": 0, "value": 0}),
        "under_evaluation": by_status.get("under_evaluation", {"count": 0, "value": 0}),
        "awarded": by_status.get("awarded", {"count": 0, "value": 0}),
        "closed": by_status.get("closed", {"count": 0, "value": 0}),
        "cancelled": by_status.get("cancelled", {"count": 0, "value": 0}),
        "value_undisclosed_count": undisclosed,
        "window": {"from": iso(lo), "to": iso(hi), "key": window},
    }

    # --- buyers / states / portals / monthly
    top_orgs = db.execute(
        select(Buyer.id, Buyer.name, Buyer.slug, func.count(Tender.id), func.coalesce(func.sum(ev), 0),
               func.sum(case((Tender.status == "active", func.coalesce(Tender.estimated_value, 0)), else_=0)))
        .join(Tender, Tender.buyer_id == Buyer.id).outerjoin(TenderResult, TenderResult.tender_id == Tender.id)
        .where(Tender.id.in_(select(base.c.id))).group_by(Buyer.id, Buyer.name, Buyer.slug)
        .order_by(func.count(Tender.id).desc(), func.coalesce(func.sum(ev), 0).desc()).limit(100)
    ).all()
    states = db.execute(
        select(Tender.state, func.count(Tender.id), func.coalesce(func.sum(ev), 0))
        .outerjoin(TenderResult, TenderResult.tender_id == Tender.id)
        .where(Tender.id.in_(select(base.c.id)), Tender.state.is_not(None)).group_by(Tender.state)
        .order_by(func.count(Tender.id).desc())
    ).all()
    portals = db.execute(
        select(Portal.code, Portal.name, func.count(Tender.id), func.coalesce(func.sum(ev), 0), Portal.last_success_at,
               func.sum(case((Tender.status == "active", 1), else_=0)))
        .join(Tender, Tender.portal_id == Portal.id).outerjoin(TenderResult, TenderResult.tender_id == Tender.id)
        .where(Tender.id.in_(select(base.c.id))).group_by(Portal.code, Portal.name, Portal.last_success_at).order_by(func.count(Tender.id).desc())
    ).all()
    monthly_rows = db.execute(
        select(Tender.published_date, func.coalesce(Tender.estimated_value, 0), Tender.status).where(Tender.id.in_(select(base.c.id)))
    ).all()
    mm: dict[str, dict] = defaultdict(lambda: {"count": 0, "value": 0.0})
    for pd_, val, _st in monthly_rows:
        k = _month_key(pd_)
        if k:
            mm[k]["count"] += 1
            mm[k]["value"] += float(val or 0)
    months = _months_between(lo, hi, list(mm))
    monthly = [{"month": m, **mm.get(m, {"count": 0, "value": 0.0})} for m in months]
    categories = db.execute(
        select(Category.name, func.count(Tender.id), func.coalesce(func.sum(ev), 0))
        .join(Tender, Tender.category_id == Category.id).outerjoin(TenderResult, TenderResult.tender_id == Tender.id)
        .where(Tender.id.in_(select(base.c.id))).group_by(Category.name).order_by(func.count(Tender.id).desc()).limit(100)
    ).all()

    buyers = {
        "organisations": [{"id": r[0], "name": r[1], "slug": r[2], "count": r[3], "value": float(r[4]), "active_value": float(r[5] or 0)} for r in top_orgs],
        "organisation_count": db.scalar(select(func.count(func.distinct(Tender.buyer_id))).where(Tender.id.in_(select(base.c.id)))) or 0,
        "states": [{"state": r[0], "count": r[1], "value": float(r[2])} for r in states],
        "portals": [{"code": r[0], "name": r[1], "count": r[2], "value": float(r[3]), "last_success_at": iso(r[4]), "active": int(r[5] or 0)} for r in portals],
        "monthly": monthly,
        "categories": [{"name": r[0], "count": r[1], "value": float(r[2])} for r in categories],
        **_activity(db, base, lo),
    }

    # --- bidders
    sub_rows = db.execute(
        select(Bidder.id, Bidder.name, Bidder.slug,
               func.count(BidSubmission.id),
               func.sum(case((BidSubmission.outcome == "won", 1), else_=0)),
               func.sum(case((BidSubmission.outcome == "lost", 1), else_=0)),
               func.sum(case((BidSubmission.outcome == "pending", 1), else_=0)),
               func.sum(case((BidSubmission.outcome == "tech_rejected", 1), else_=0)),
               func.sum(case((BidSubmission.outcome == "won", func.coalesce(BidSubmission.quoted_price, 0)), else_=0)))
        .join(BidSubmission, BidSubmission.bidder_id == Bidder.id)
        .where(BidSubmission.tender_id.in_(select(base.c.id)))
        .group_by(Bidder.id, Bidder.name, Bidder.slug)
    ).all()
    bidder_list = []
    for bid_id, name, slug, part, won, lost, pend, rej, won_val in sub_rows:
        won, lost = int(won or 0), int(lost or 0)
        bidder_list.append({
            "id": bid_id, "name": name, "slug": slug, "participated": part, "won": won, "lost": lost, "pending": int(pend or 0),
            "tech_rejected": int(rej or 0), "value_won": float(won_val or 0),
            "avg_winning_price": float(won_val or 0) / won if won else None, "win_rate": win_rate(won, lost, part),
        })
    top_by_value = sorted(bidder_list, key=lambda b: (-b["value_won"], -b["won"], -b["participated"]))[:100]
    top_by_participation = sorted(bidder_list, key=lambda b: -b["participated"])[:100]
    tenders_with_bids = db.scalar(select(func.count(func.distinct(BidSubmission.tender_id))).where(BidSubmission.tender_id.in_(select(base.c.id)))) or 0
    bidders = {
        "top_winners": top_by_value,
        "top_participants": top_by_participation,
        "bidder_count": len(bidder_list),
        "tenders_with_bid_data": tenders_with_bids,
        "avg_bidders_per_tender": round(sum(b["participated"] for b in bidder_list) / tenders_with_bids, 1) if tenders_with_bids else None,
    }

    valued = total_count - undisclosed
    market["has_values"] = valued > 0
    market["valued_count"] = valued
    market["closing_soon"] = buyers["closing"]["next_7d"]
    market["bid_window_days"] = buyers["bid_window_days"]
    feed = tender_feed(db, base, feed_status, feed_limit)
    insights = _insights(market, buyers, bidders)
    return {"query": q.describe(), "market": market, "buyers": buyers, "bidders": bidders, "feed": feed, "insights": insights,
            "data_origin": _origin_mix(db, base)}


CLOSING_BUCKETS = [("today", "Today", 0, 1), ("1_3d", "1–3 days", 1, 4), ("4_7d", "4–7 days", 4, 8), ("8_14d", "8–14 days", 8, 15),
                   ("15_30d", "15–30 days", 15, 31), ("30d_plus", "Over 30 days", 31, None)]


def _activity(db: Session, base, lo: datetime | None) -> dict:
    """Facts every source publishes: deadlines, publication days, buyer hierarchy, procurement and tender types."""
    ids = select(base.c.id)
    now_in, now_utc = ist_now(), utcnow()
    open_rows = db.execute(select(Tender.closing_date, Tender.scope).where(Tender.id.in_(ids), Tender.status == "active")).all()
    buckets = {k: 0 for k, *_ in CLOSING_BUCKETS}
    no_date = 0
    for cd, scope in open_rows:
        if cd is None:
            no_date += 1
            continue
        days = (cd - (now_in if scope == "india" else now_utc)).total_seconds() / 86400
        for k, _l, a, b in CLOSING_BUCKETS:
            if days < (b if b is not None else float("inf")) and (days >= a or k == "today"):
                buckets[k] += 1
                break
    closing = {"buckets": [{"key": k, "label": l, "count": buckets[k]} for k, l, *_ in CLOSING_BUCKETS],
               "no_date": no_date, "next_7d": buckets["today"] + buckets["1_3d"] + buckets["4_7d"]}

    # publications per day over the last 30 days of the window (or of the data, for "all time")
    end_day = now_in.date()
    start_day = max(end_day - timedelta(days=29), lo.date()) if lo else end_day - timedelta(days=29)
    day_rows = db.execute(select(func.date(Tender.published_date), func.count(Tender.id))
                          .where(Tender.id.in_(ids), Tender.published_date >= datetime.combine(start_day, datetime.min.time()))
                          .group_by(func.date(Tender.published_date))).all()
    per_day = {str(d): c for d, c in day_rows if d}
    daily = []
    d = start_day
    while d <= end_day:
        daily.append({"day": d.isoformat(), "label": d.strftime("%d %b"), "count": per_day.get(d.isoformat(), 0)})
        d += timedelta(days=1)

    Parent = aliased(Buyer)
    ministries = db.execute(
        select(Parent.name, func.count(Tender.id), func.count(func.distinct(Tender.buyer_id)))
        .join(Buyer, Buyer.id == Tender.buyer_id).join(Parent, Parent.id == Buyer.parent_id)
        .where(Tender.id.in_(ids)).group_by(Parent.name).order_by(func.count(Tender.id).desc()).limit(100)).all()

    def mix(col):
        return [{"key": r[0] or "unknown", "count": r[1]} for r in db.execute(
            select(col, func.count(Tender.id)).where(Tender.id.in_(ids)).group_by(col).order_by(func.count(Tender.id).desc())).all()]

    windows = [((c - p).total_seconds() / 86400) for p, c in db.execute(
        select(Tender.published_date, Tender.closing_date).where(Tender.id.in_(ids), Tender.published_date.is_not(None),
                                                                 Tender.closing_date.is_not(None))).all() if c >= p]
    windows.sort()
    bid_window = ({"median": round(windows[len(windows) // 2], 1), "average": round(sum(windows) / len(windows), 1), "sample": len(windows)}
                  if windows else None)
    total = db.scalar(select(func.count()).select_from(base)) or 0
    with_state = db.scalar(select(func.count(Tender.id)).where(Tender.id.in_(ids), Tender.state.is_not(None))) or 0
    return {"closing": closing, "daily": daily,
            "ministries": [{"name": r[0], "count": r[1], "buyers": r[2]} for r in ministries],
            "procurement_types": mix(Tender.procurement_type), "tender_types": mix(Tender.tender_type),
            "bid_window_days": bid_window, "state_coverage": round(with_state / total * 100, 1) if total else 0}


def _origin_mix(db: Session, base) -> dict:
    rows = db.execute(select(Tender.data_origin, func.count(Tender.id)).where(Tender.id.in_(select(base.c.id))).group_by(Tender.data_origin)).all()
    return {r[0]: r[1] for r in rows}


def tender_feed(db: Session, base, status: str | None = None, limit: int = 50) -> list[dict]:
    q = select(Tender).where(Tender.id.in_(select(base.c.id)))
    if status:
        q = q.where(Tender.status == status)
    order = (Tender.closing_date.is_(None), Tender.closing_date.asc()) if status == "active" else (Tender.published_date.desc(),)
    tenders = db.scalars(q.order_by(*order).limit(limit)).all()
    ids = [t.id for t in tenders]
    l1 = l1_map(db, ids)
    out = []
    for t in tenders:
        d = tender_brief(t)
        d["l1"] = l1.get(t.id)
        out.append(d)
    return out


def l1_map(db: Session, tender_ids: list[int]) -> dict[int, dict]:
    if not tender_ids:
        return {}
    rows = db.execute(
        select(BidSubmission.tender_id, BidSubmission.quoted_price, Bidder.id, Bidder.name, Bidder.slug, BidSubmission.outcome)
        .join(Bidder, Bidder.id == BidSubmission.bidder_id)
        .where(BidSubmission.tender_id.in_(tender_ids), BidSubmission.rank == 1)
    ).all()
    return {r[0]: {"price": r[1], "bidder": {"id": r[2], "name": r[3], "slug": r[4]}, "won": r[5] == "won"} for r in rows}


def _insights(market: dict, buyers: dict, bidders: dict) -> dict:
    out = {}
    if market["tenders"]:
        n_open = market["active"]["count"]
        worth = f", worth {format_inr(market['active']['value'])}" if market["has_values"] and market["active"]["value"] else ""
        soon = f" {market['closing_soon']:,} close within 7 days." if market["closing_soon"] else ""
        out["market"] = (f"{n_open:,} of {market['tenders']:,} tenders are open for bids{worth}.{soon}"
                         if n_open else f"No open tenders in this window; {market['awarded']['count']:,} were awarded.")
        if not market["has_values"]:
            out["values"] = "The sources in this selection (GeM listings, World Bank notices) do not publish estimated values, so rupee totals are not shown."
        elif market["valued_count"] < market["tenders"]:
            out["values"] = (f"Rupee figures cover only the {market['valued_count']:,} tenders with a known value (awarded L1 price or published estimate); "
                             f"{market['value_undisclosed_count']:,} have none, so totals understate the market.")
    if buyers["organisations"]:
        top = buyers["organisations"][0]
        share = top["count"] / market["tenders"] if market["tenders"] else 0
        out["buyers"] = f"{top['name']} published the most tenders ({top['count']:,}, {share:.0%}) among {buyers['organisation_count']:,} buying organisations."
    if buyers.get("ministries"):
        mi = buyers["ministries"][0]
        out["ministries"] = f"{mi['name']} leads with {mi['count']:,} tenders from {mi['buyers']:,} offices."
    winners = [b for b in bidders["top_winners"] if b["value_won"] > 0]
    if winners:
        w = winners[0]
        wr = w["win_rate"]
        rate = f"a {wr['value']}% win rate" if wr["value"] is not None else "an unreliable win rate (too few decided bids)"
        out["bidders"] = f"{w['name']} won the most value ({format_inr(w['value_won'])}) with {rate}; on average {bidders['avg_bidders_per_tender'] or '—'} bidders compete per tender."
    elif bidders["bidder_count"] == 0:
        out["bidders"] = "No bid outcome data is available for these tenders yet."
    return out


# ----------------------------------------------------------------------------------------------
# Competitor intelligence (module 4)
# ----------------------------------------------------------------------------------------------
def company_search(db: Session, text: str, limit: int = 20) -> list[dict]:
    t = (text or "").strip().lower()
    q = select(Bidder)
    if t:
        q = q.where(or_(func.lower(Bidder.name).like(f"%{t}%"), func.lower(func.coalesce(Bidder.gstin, "")) == t))
    bidders = db.scalars(q.limit(200)).all()
    counts = dict(db.execute(select(BidSubmission.bidder_id, func.count()).where(BidSubmission.bidder_id.in_([b.id for b in bidders])).group_by(BidSubmission.bidder_id)).all())
    wins = dict(db.execute(select(BidSubmission.bidder_id, func.count()).where(BidSubmission.bidder_id.in_([b.id for b in bidders]), BidSubmission.outcome == "won").group_by(BidSubmission.bidder_id)).all())
    out = [{**bidder_brief(b), "bids": counts.get(b.id, 0), "wins": wins.get(b.id, 0)} for b in bidders]
    return sorted(out, key=lambda x: -x["bids"])[:limit]


def company_profile(db: Session, bidder: Bidder, window: str = "all") -> dict:
    lo, hi = window_range(window)
    wf = _window_filter(lo, hi)
    subs = db.execute(
        select(BidSubmission, Tender, TenderResult)
        .join(Tender, Tender.id == BidSubmission.tender_id)
        .outerjoin(TenderResult, TenderResult.tender_id == Tender.id)
        .where(BidSubmission.bidder_id == bidder.id, *wf)
        .order_by(Tender.published_date.desc())
    ).all()
    participated = len(subs)
    c = Counter(s.outcome for s, _t, _r in subs)
    won_rows = [(s, t, r) for s, t, r in subs if s.outcome == "won"]
    awarded_value = sum((r.awarded_value if r and r.awarded_value else (s.quoted_price or 0)) for s, t, r in won_rows)
    bid_value = sum(s.quoted_price or 0 for s, _t, _r in subs)
    outcome_value = defaultdict(float)
    for s, t, r in subs:
        outcome_value[s.outcome] += s.quoted_price or (t.estimated_value or 0)

    # buyers & states
    buyer_stats: dict[int, dict] = {}
    state_stats: dict[str, dict] = defaultdict(lambda: {"participated": 0, "won": 0, "value_won": 0.0})
    cat_stats: Counter = Counter()
    yearly: dict[str, dict] = defaultdict(lambda: {"participated": 0, "won": 0, "lost": 0, "value_won": 0.0})
    buckets = {label: {"participated": 0, "won": 0} for *_x, label in VALUE_BUCKETS}
    buyer_ids = {t.buyer_id for _s, t, _r in subs if t.buyer_id}
    buyers = {b.id: b for b in db.scalars(select(Buyer).where(Buyer.id.in_(buyer_ids))).all()} if buyer_ids else {}
    cats = {cc.id: cc.name for cc in db.scalars(select(Category)).all()}
    for s, t, r in subs:
        val = r.awarded_value if (s.outcome == "won" and r and r.awarded_value) else (s.quoted_price or 0)
        if t.buyer_id:
            bs = buyer_stats.setdefault(t.buyer_id, {"participated": 0, "won": 0, "value_won": 0.0})
            bs["participated"] += 1
            if s.outcome == "won":
                bs["won"] += 1
                bs["value_won"] += val
        if t.state:
            st = state_stats[t.state]
            st["participated"] += 1
            if s.outcome == "won":
                st["won"] += 1
                st["value_won"] += val
        if t.category_id:
            cat_stats[cats.get(t.category_id, "Other")] += 1
        y = str((t.published_date or t.created_at).year)
        yearly[y]["participated"] += 1
        if s.outcome == "won":
            yearly[y]["won"] += 1
            yearly[y]["value_won"] += val
        elif s.outcome == "lost":
            yearly[y]["lost"] += 1
        tv = t.estimated_value or s.quoted_price
        if tv:
            for lo_, hi_, label in VALUE_BUCKETS:
                if lo_ <= tv < hi_:
                    buckets[label]["participated"] += 1
                    if s.outcome == "won":
                        buckets[label]["won"] += 1

    top_buyers = sorted(
        [{"buyer": buyer_brief(buyers[bid]), **v} for bid, v in buyer_stats.items() if bid in buyers],
        key=lambda x: (-x["value_won"], -x["participated"]))[:12]

    # competitors (co-bidders) and head-to-head
    tender_ids = [t.id for _s, t, _r in subs]
    my_rank = {t.id: s.rank for s, t, _r in subs}
    other = aliased(BidSubmission)
    co = db.execute(
        select(other.bidder_id, other.tender_id, other.rank, other.outcome)
        .where(other.tender_id.in_(tender_ids), other.bidder_id != bidder.id)
    ).all() if tender_ids else []
    comp: dict[int, dict] = {}
    for bid_id, tid, rank, outcome in co:
        cs = comp.setdefault(bid_id, {"encounters": 0, "they_won": 0, "you_won": 0, "you_ranked_higher": 0, "they_ranked_higher": 0})
        cs["encounters"] += 1
        if outcome == "won":
            cs["they_won"] += 1
        mine = next((s for s, t, _r in subs if t.id == tid), None)
        if mine is not None and mine.outcome == "won":
            cs["you_won"] += 1
        mr = my_rank.get(tid)
        if mr and rank:
            if mr < rank:
                cs["you_ranked_higher"] += 1
            elif rank < mr:
                cs["they_ranked_higher"] += 1
    comp_bidders = {b.id: b for b in db.scalars(select(Bidder).where(Bidder.id.in_(list(comp)))).all()} if comp else {}
    competitors = sorted([{"bidder": bidder_brief(comp_bidders[k]), **v} for k, v in comp.items() if k in comp_bidders],
                         key=lambda x: -x["encounters"])[:15]

    l1_history = []
    for s, t, r in won_rows[:60]:
        if s.quoted_price:
            l1_history.append({"tender": tender_brief(t), "date": iso((r.awarded_at if r else None) or t.closing_date), "price": s.quoted_price,
                               "estimate": t.estimated_value,
                               "pct_vs_estimate": round((s.quoted_price - t.estimated_value) / t.estimated_value * 100, 1) if t.estimated_value else None})
    history = [{"tender": tender_brief(t), "rank": s.rank, "quoted_price": s.quoted_price, "outcome": s.outcome,
                "technical_status": s.technical_status, "rejection_reason": s.rejection_reason} for s, t, _r in subs[:200]]

    # Missed opportunities: open tenders in their categories & states that they have not bid on.
    my_cats = [cid for cid, _ in Counter(t.category_id for _s, t, _r in subs if t.category_id).most_common(4)]
    my_states = [st for st, _ in Counter(t.state for _s, t, _r in subs if t.state).most_common(5)]
    missed = []
    if my_cats:
        mq = select(Tender).where(Tender.status == "active", Tender.category_id.in_(my_cats))
        if my_states:
            mq = mq.where(Tender.state.in_(my_states))
        missed = [tender_brief(t) for t in db.scalars(mq.order_by(Tender.closing_date.asc()).limit(20)).all()]

    return {
        "company": bidder_brief(bidder),
        "aliases": [a.alias for a in bidder.aliases],
        "window": window,
        "kpis": {
            "participated": participated, "won": c.get("won", 0), "lost": c.get("lost", 0), "pending": c.get("pending", 0),
            "tech_rejected": c.get("tech_rejected", 0), "awarded_value": awarded_value, "bid_value": bid_value,
            "avg_contract_value": awarded_value / c["won"] if c.get("won") else None,
            "conversion_by_value": round(awarded_value / bid_value * 100, 1) if bid_value else None,
            "win_rate": win_rate(c.get("won", 0), c.get("lost", 0), participated),
        },
        "outcomes_by_value": {k: round(v, 2) for k, v in outcome_value.items()},
        "top_buyers": top_buyers,
        "states": sorted([{"state": k, **v} for k, v in state_stats.items()], key=lambda x: (-x["value_won"], -x["participated"])),
        "categories": [{"name": k, "count": v} for k, v in cat_stats.most_common(10)],
        "yearly": [{"year": y, **v} for y, v in sorted(yearly.items())],
        "value_distribution": [{"bucket": k, **v} for k, v in buckets.items()],
        "competitors": competitors,
        "l1_history": l1_history,
        "history": history,
        "missed_opportunities": missed,
        "data_origin": Counter(t.data_origin for _s, t, _r in subs),
    }


def head_to_head(db: Session, a: Bidder, b: Bidder) -> dict:
    sa = aliased(BidSubmission)
    sb = aliased(BidSubmission)
    rows = db.execute(
        select(Tender, sa, sb).join(sa, sa.tender_id == Tender.id).join(sb, sb.tender_id == Tender.id)
        .where(sa.bidder_id == a.id, sb.bidder_id == b.id).order_by(Tender.published_date.desc())
    ).all()
    a_wins = sum(1 for _t, x, _y in rows if x.outcome == "won")
    b_wins = sum(1 for _t, _x, y in rows if y.outcome == "won")
    a_lower = sum(1 for _t, x, y in rows if x.quoted_price and y.quoted_price and x.quoted_price < y.quoted_price)
    return {
        "a": bidder_brief(a), "b": bidder_brief(b), "encounters": len(rows), "a_wins": a_wins, "b_wins": b_wins,
        "a_priced_lower": a_lower,
        "tenders": [{"tender": tender_brief(t), "a": {"rank": x.rank, "price": x.quoted_price, "outcome": x.outcome},
                     "b": {"rank": y.rank, "price": y.quoted_price, "outcome": y.outcome}} for t, x, y in rows[:100]],
    }


# ----------------------------------------------------------------------------------------------
# Buyer / organisation intelligence (module 6)
# ----------------------------------------------------------------------------------------------
def buyer_search(db: Session, text: str, state: str | None = None, limit: int = 30) -> list[dict]:
    q = select(Buyer, func.count(Tender.id), func.coalesce(func.sum(Tender.estimated_value), 0)).outerjoin(Tender, Tender.buyer_id == Buyer.id)
    if text:
        q = q.where(or_(func.lower(Buyer.name).like(f"%{text.lower()}%"), func.lower(func.coalesce(Buyer.short_name, "")) == text.lower()))
    if state:
        q = q.where(Buyer.state == state)
    rows = db.execute(q.group_by(Buyer.id).order_by(func.count(Tender.id).desc()).limit(limit)).all()
    return [{**buyer_brief(b), "tenders": n, "value": float(v)} for b, n, v in rows]


def buyer_profile(db: Session, buyer: Buyer, window: str = "12m") -> dict:
    lo, hi = window_range(window)
    q = TenderQuery(buyer_ids=[buyer.id], scope="all")
    data = tender_analytics(db, q, window=window, feed_limit=40)
    filters = [Tender.buyer_id == buyer.id, *_window_filter(lo, hi)]
    awarded = db.execute(
        select(func.count(TenderResult.id), func.coalesce(func.sum(TenderResult.awarded_value), 0))
        .join(Tender, Tender.id == TenderResult.tender_id).where(*filters, TenderResult.awarded_value.is_not(None))
    ).one()
    suppliers = db.execute(
        select(Bidder.id, Bidder.name, Bidder.slug, func.count(TenderResult.id), func.coalesce(func.sum(TenderResult.awarded_value), 0))
        .join(TenderResult, TenderResult.winner_bidder_id == Bidder.id).join(Tender, Tender.id == TenderResult.tender_id)
        .where(*filters).group_by(Bidder.id, Bidder.name, Bidder.slug).order_by(func.coalesce(func.sum(TenderResult.awarded_value), 0).desc()).limit(12)
    ).all()
    active = db.scalars(select(Tender).where(Tender.buyer_id == buyer.id, Tender.status == "active").order_by(Tender.closing_date.asc()).limit(25)).all()
    children = db.scalars(select(Buyer).where(Buyer.parent_id == buyer.id).limit(20)).all()
    return {
        "buyer": buyer_brief(buyer),
        "parent": buyer_brief(buyer.parent) if buyer.parent else None,
        "children": [buyer_brief(x) for x in children],
        "window": window,
        "market": data["market"],
        "states": data["buyers"]["states"],
        "categories": data["buyers"]["categories"],
        "monthly": data["buyers"]["monthly"],
        "portals": data["buyers"]["portals"],
        "top_bidders": data["bidders"]["top_participants"],
        "major_suppliers": [{"id": r[0], "name": r[1], "slug": r[2], "contracts": r[3], "value": float(r[4])} for r in suppliers],
        "avg_contract_size": float(awarded[1]) / awarded[0] if awarded[0] else None,
        "awarded_contracts": awarded[0],
        "active_tenders": [tender_brief(t) for t in active],
        "feed": data["feed"],
        "insights": data["insights"],
    }


# ----------------------------------------------------------------------------------------------
# Product / manufacturer intelligence (module 10)
# ----------------------------------------------------------------------------------------------
def _boq_match(text: str):
    words = phrase_words(text)
    if not words:
        return None
    return and_(*[or_(func.lower(BoqItem.description).like(f"%{w}%"), func.lower(func.coalesce(BoqItem.product_key, "")).like(f"%{w}%")) for w in words])


def product_intelligence(db: Session, product: str, window: str = "24m") -> dict:
    lo, hi = window_range(window)
    match = _boq_match(product)
    if match is None:
        return {"product": product, "empty": True}
    wf = _window_filter(lo, hi)
    items = db.execute(
        select(BoqItem, Tender).join(Tender, Tender.id == BoqItem.tender_id).where(match, *wf)
    ).all()
    # Also tenders whose title matches even without a BOQ line.
    title_words = phrase_words(product)
    title_tenders = db.scalars(select(Tender).where(and_(*[Tender.search_text.like(f"%{w}%") for w in title_words]), *wf).limit(5000)).all()
    tender_map = {t.id: t for _b, t in items}
    for t in title_tenders:
        tender_map.setdefault(t.id, t)
    tenders = list(tender_map.values())

    monthly: dict[str, dict] = defaultdict(lambda: {"count": 0, "value": 0.0})
    for t in tenders:
        k = _month_key(t.published_date)
        if k:
            monthly[k]["count"] += 1
            monthly[k]["value"] += t.estimated_value or 0
    months = _months_between(lo, hi, list(monthly))

    by_buyer: Counter = Counter()
    by_state: Counter = Counter()
    by_cat: Counter = Counter()
    for t in tenders:
        if t.buyer_id:
            by_buyer[t.buyer_id] += 1
        if t.state:
            by_state[t.state] += 1
        if t.category_id:
            by_cat[t.category_id] += 1
    buyers = {b.id: b for b in db.scalars(select(Buyer).where(Buyer.id.in_(list(by_buyer)))).all()} if by_buyer else {}
    cats = {c.id: c.name for c in db.scalars(select(Category)).all()}

    # Price history: estimated rates + winning bid unit prices, grouped by unit.
    item_ids = [b.id for b, _t in items]
    by_item_win = defaultdict(list)
    suppliers: Counter = Counter()
    win_prices = db.execute(
        select(BidBoqPrice.boq_item_id, BidBoqPrice.unit_price, Bidder.name, BidSubmission.outcome, BidSubmission.rank)
        .join(BidSubmission, BidSubmission.id == BidBoqPrice.submission_id).join(Bidder, Bidder.id == BidSubmission.bidder_id)
        .where(BidBoqPrice.boq_item_id.in_(item_ids))
    ).all() if item_ids else []
    by_item_l1 = defaultdict(list)
    for item_id, price, name, outcome, rank in win_prices:
        if outcome == "won":
            by_item_win[item_id].append(price)
            suppliers[name] += 1
        elif rank == 1 and outcome == "pending":
            by_item_l1[item_id].append(price)  # lowest offer, evaluation not finished
    units: dict[str, dict] = {}
    points = []
    for b, t in items:
        u = (b.unit or "unit").lower()
        d = units.setdefault(u, {"unit": u, "estimates": [], "winning": [], "l1": []})
        if b.estimated_rate:
            d["estimates"].append(b.estimated_rate)
        d["l1"].extend(by_item_l1.get(b.id, []))
        for p in by_item_win.get(b.id, []):
            d["winning"].append(p)
            points.append({"date": iso(t.published_date), "unit": u, "price": p, "tender_id": t.id, "description": b.description[:80]})

    def stats(xs):
        if not xs:
            return None
        xs = sorted(xs)
        n = len(xs)
        return {"n": n, "min": xs[0], "median": xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2, "max": xs[-1], "mean": sum(xs) / n}

    price_table = [{"unit": u, "estimated": stats(d["estimates"]), "winning": stats(d["winning"]), "l1_offered": stats(d["l1"])}
                   for u, d in units.items() if d["estimates"] or d["winning"] or d["l1"]]
    price_table.sort(key=lambda x: -sum((x[k] or {}).get("n", 0) for k in ("estimated", "winning", "l1_offered")))

    makes: Counter = Counter()
    for b, _t in items:
        for m in b.approved_makes or []:
            makes[m] += 1

    # Opportunity score: open value × growth ÷ competition.
    now = utcnow()
    recent = sum(1 for t in tenders if t.published_date and t.published_date >= now - timedelta(days=90))
    prior = sum(1 for t in tenders if t.published_date and now - timedelta(days=180) <= t.published_date < now - timedelta(days=90))
    growth = (recent - prior) / prior if prior else (1.0 if recent else 0.0)
    open_tenders = [t for t in tenders if t.status == "active"]
    open_value = sum(t.estimated_value or 0 for t in open_tenders)
    bids_per = db.scalar(select(func.count(BidSubmission.id)).where(BidSubmission.tender_id.in_([t.id for t in tenders]))) if tenders else 0
    with_bids = db.scalar(select(func.count(func.distinct(BidSubmission.tender_id))).where(BidSubmission.tender_id.in_([t.id for t in tenders]))) if tenders else 0
    avg_comp = (bids_per / with_bids) if with_bids else None
    score = None
    if tenders:
        import math

        score = max(0, min(100, round(35 * min(math.log10(1 + open_value / 1e5) / 4, 1) + 35 * max(min((growth + 1) / 2, 1), 0)
                                       + 30 * (1 - min((avg_comp or 4) / 10, 1)))))
    qty_by_month: dict[str, float] = defaultdict(float)
    for b, t in items:
        k = _month_key(t.published_date)
        if k and b.quantity:
            qty_by_month[k] += b.quantity
    return {
        "product": product,
        "window": window,
        "quantity_demanded": round(sum(b.quantity or 0 for b, _t in items), 2),
        "quantity_by_month": [{"month": m, "quantity": round(qty_by_month.get(m, 0), 2)} for m in months],
        "tender_count": len(tenders),
        "boq_lines": len(items),
        "total_value": sum(t.estimated_value or 0 for t in tenders),
        "open_tenders": [tender_brief(t) for t in sorted(open_tenders, key=lambda t: t.closing_date or now)[:20]],
        "open_value": open_value,
        "monthly": [{"month": m, **monthly.get(m, {"count": 0, "value": 0.0})} for m in months],
        "top_buyers": [{"buyer": buyer_brief(buyers[k]), "count": v} for k, v in by_buyer.most_common(10) if k in buyers],
        "states": [{"state": k, "count": v} for k, v in by_state.most_common()],
        "categories": [{"name": cats.get(k, "Other"), "count": v} for k, v in by_cat.most_common(8)],
        "frequent_suppliers": [{"name": k, "wins": v} for k, v in suppliers.most_common(10)],
        "price_table": price_table,
        "price_points": sorted(points, key=lambda p: p["date"] or "")[-300:],
        "approved_makes": [{"brand": k, "count": v} for k, v in makes.most_common(15)],
        "opportunity": {"score": score, "growth_90d": round(growth * 100, 1), "recent_90d": recent, "prior_90d": prior,
                        "avg_bidders": round(avg_comp, 1) if avg_comp else None, "open_value": open_value},
    }


def brand_lookup(db: Session, brand: str) -> dict:
    b = brand.strip()
    rows = db.execute(
        select(BoqItem, Tender).join(Tender, Tender.id == BoqItem.tender_id)
        .where(func.lower(cast(BoqItem.approved_makes, String)).like(f"%{b.lower()}%"))
        .order_by(Tender.published_date.desc())
    ).all()
    tenders: dict[int, Tender] = {}
    rivals: Counter = Counter()
    for item, t in rows:
        tenders[t.id] = t
        for m in item.approved_makes or []:
            if m.lower() != b.lower():
                rivals[m] += 1
    by_buyer = Counter(t.buyer_id for t in tenders.values() if t.buyer_id)
    buyers = {x.id: x for x in db.scalars(select(Buyer).where(Buyer.id.in_(list(by_buyer)))).all()} if by_buyer else {}
    # Rival-only: tenders listing a co-listed rival but not this brand.
    rival_only = 0
    if rivals:
        top_rivals = [r for r, _ in rivals.most_common(3)]
        cand = db.execute(select(BoqItem.tender_id, BoqItem.approved_makes).where(
            or_(*[func.lower(cast(BoqItem.approved_makes, String)).like(f"%{r.lower()}%") for r in top_rivals]))).all()
        rival_only = len({tid for tid, makes in cand if not any(m.lower() == b.lower() for m in (makes or []))})
    l1 = l1_map(db, list(tenders))
    return {
        "brand": b, "tenders": len(tenders), "authorities": len(by_buyer), "rival_only_tenders": rival_only,
        "co_listed_brands": [{"brand": k, "count": v} for k, v in rivals.most_common(10)],
        "top_authorities": [{"buyer": buyer_brief(buyers[k]), "count": v} for k, v in by_buyer.most_common(10) if k in buyers],
        "recent": [{**tender_brief(t), "l1": l1.get(t.id)} for t in list(tenders.values())[:30]],
    }
