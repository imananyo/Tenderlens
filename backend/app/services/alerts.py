"""Alert matching, daily digests, deadline reminders and saved-tender status monitoring."""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.db import ist_now, utcnow
from app.core.logging import log
from app.core.utils import format_inr
from app.models import Alert, AlertDelivery, Notification, SavedTender, Tender, User
from app.services.exports import tenders_export
from app.services.notify import send_email
from app.services.query_parser import TenderQuery
from app.services.search import build_filters
from app.services.serializers import tender_brief

logger = logging.getLogger("tenderlens.alerts")


def alert_query(alert: Alert) -> TenderQuery:
    c = dict(alert.criteria or {})
    q = TenderQuery.model_validate({k: v for k, v in c.items() if k in TenderQuery.model_fields})
    if c.get("keywords"):
        kws = c["keywords"] if isinstance(c["keywords"], list) else [k.strip() for k in str(c["keywords"]).split(",")]
        q.any_of = list(dict.fromkeys(q.any_of + [k.lower() for k in kws if k]))
    if c.get("negative_keywords"):
        neg = c["negative_keywords"] if isinstance(c["negative_keywords"], list) else str(c["negative_keywords"]).split(",")
        q.exclude = list(dict.fromkeys(q.exclude + [k.strip().lower() for k in neg if k.strip()]))
    if not alert.include_demo_data:
        q.data_origins = [o for o in (q.data_origins or ["verified", "unverified_import"]) if o != "synthetic"]
    if not q.statuses:
        q.statuses = ["active"]
    q.scope = c.get("scope", "all")
    q.exclude_rejected_for_user = False
    return q


def matching_tenders(db: Session, alert: Alert, extra_filters: list | None = None, limit: int = 500) -> list[Tender]:
    q = alert_query(alert)
    filters = build_filters(db, q, None) + (extra_filters or [])
    delivered = select(AlertDelivery.tender_id).where(AlertDelivery.alert_id == alert.id)
    stmt = (select(Tender).options(joinedload(Tender.buyer), joinedload(Tender.portal), joinedload(Tender.category))
            .where(*filters, Tender.id.not_in(delivered)).order_by(Tender.published_date.desc()).limit(limit))
    return list(db.scalars(stmt).unique().all())


def _deliver(db: Session, alert: Alert, tenders: list[Tender], digest: bool) -> int:
    if not tenders:
        return 0
    user = db.get(User, alert.user_id)
    for t in tenders:
        db.add(AlertDelivery(alert_id=alert.id, tender_id=t.id))
    items = [tender_brief(t) for t in tenders]
    title = f"{len(tenders)} new tender{'s' if len(tenders) != 1 else ''} for “{alert.name}”"
    body = "\n".join(f"• {t['title'][:100]} — {t['estimated_value_display']}, closes {(t['closing_date'] or '')[:10]}" for t in items[:10])
    n = Notification(user_id=alert.user_id, kind="alert_match", title=title, body=body, link=f"/alerts?alert={alert.id}",
                     data={"alert_id": alert.id, "tender_ids": [t.id for t in tenders[:200]]})
    db.add(n)
    if "email" in (alert.channels or []) and user:
        data, mime, fname = tenders_export(items, "xlsx", {"Alert": alert.name})
        lines = [f"{i + 1}. {t['title']}\n   {t['buyer']['name'] if t['buyer'] else ''} | {t['state'] or t['country']} | "
                 f"{t['estimated_value_display']} | closes {(t['closing_date'] or '')[:10]}\n   {t['source_url']}" for i, t in enumerate(items[:25])]
        text = (f"Hello {user.full_name or ''},\n\n{title}.\n\n" + "\n".join(lines) +
                ("\n\n(Full list attached as Excel.)" if digest or len(items) > 25 else "") + "\n\n— Tenderlens alerts")
        n.email_status = send_email(user.email, f"[Tenderlens] {title}", text, attachments=[(fname, data, mime)])
    alert.total_matches_sent = (alert.total_matches_sent or 0) + len(tenders)
    alert.last_matched_tender_id = tenders[0].id
    return len(tenders)


def match_new(db: Session, tender_ids: list[int]) -> int:
    """Instant alerts: called by the ingestion runner with newly inserted tenders."""
    sent = 0
    for alert in db.scalars(select(Alert).where(Alert.is_active.is_(True), Alert.frequency == "instant")).all():
        sent += _deliver(db, alert, matching_tenders(db, alert, [Tender.id.in_(tender_ids)]), digest=False)
        alert.last_run_at = utcnow()
    db.commit()
    return sent


def run_digests(db: Session, frequency: str = "daily") -> dict:
    window = timedelta(days=1 if frequency == "daily" else 7)
    out = {"alerts": 0, "tenders": 0}
    for alert in db.scalars(select(Alert).where(Alert.is_active.is_(True), Alert.frequency == frequency)).all():
        since = alert.last_run_at or (utcnow() - window)
        tenders = matching_tenders(db, alert, [Tender.created_at >= since])
        out["tenders"] += _deliver(db, alert, tenders, digest=True)
        out["alerts"] += 1
        alert.last_run_at = utcnow()
    db.commit()
    log(logger, "digests sent", frequency=frequency, **out)
    return out


def preview(db: Session, alert: Alert, limit: int = 20) -> dict:
    q = alert_query(alert)
    filters = build_filters(db, q, None)
    from sqlalchemy import func

    total = db.scalar(select(func.count(Tender.id)).where(*filters)) or 0
    items = db.scalars(select(Tender).where(*filters).order_by(Tender.published_date.desc()).limit(limit)).all()
    return {"total": total, "description": q.describe(), "items": [tender_brief(t) for t in items]}


def deadline_reminders(db: Session) -> int:
    now = utcnow()
    count = 0
    rows = db.scalars(select(SavedTender).options(joinedload(SavedTender.tender)).where(SavedTender.is_rejected.is_(False))).unique().all()
    for st in rows:
        t = st.tender
        ref = ist_now() if t is not None and t.scope == "india" else now
        if not t or not t.closing_date or t.closing_date < ref or t.status != "active":
            continue
        days_left = (t.closing_date - ref).total_seconds() / 86400
        for d in sorted(st.remind_days_before or [3, 1]):
            if days_left <= d:
                key = f"deadline:{t.id}:{d}"
                exists = db.scalar(select(Notification.id).where(Notification.user_id == st.user_id, Notification.kind == "deadline",
                                                                 Notification.link == f"/tenders/{t.id}", Notification.title.like(f"%{d} day%")))
                if not exists:
                    db.add(Notification(user_id=st.user_id, kind="deadline", title=f"Closes in under {d} day{'s' if d != 1 else ''}: {t.title[:120]}",
                                        body=f"Closing {t.closing_date:%d %b %Y %H:%M}. Value {format_inr(t.estimated_value)}.",
                                        link=f"/tenders/{t.id}", data={"key": key}))
                    count += 1
                break
    db.commit()
    return count


def _sentence(text: str) -> str:
    """Upper-case only the first letter (str.capitalize() would lower-case company names)."""
    return (text[:1].upper() + text[1:] + ".") if text else ""


def _l1_line(db: Session, t: Tender) -> str | None:
    """'L1 Acme Ltd at ₹49,737 (3 bids)' or 'awarded to Acme Ltd at ₹49,737' for a tender with result data."""
    from app.models import Bidder, BidSubmission

    rows = db.execute(select(Bidder.name, BidSubmission.quoted_price, BidSubmission.rank, BidSubmission.outcome)
                      .join(Bidder, Bidder.id == BidSubmission.bidder_id).where(BidSubmission.tender_id == t.id)).all()
    if not rows:
        return None
    won = next((r for r in rows if r[3] == "won"), None)
    l1 = won or next((r for r in rows if r[2] == 1), None)
    if not l1:
        return f"{len(rows)} bids received"
    price = f" at {format_inr(l1[1])}" if l1[1] else ""
    return (f"awarded to {l1[0]}{price}" if won else f"L1 is {l1[0]}{price}") + f" ({len(rows)} bids)"


def status_monitor(db: Session) -> int:
    count = 0
    rows = db.scalars(select(SavedTender).options(joinedload(SavedTender.tender))).unique().all()
    for st in rows:
        t = st.tender
        if not t:
            continue
        changes = []
        if st.last_known_status and st.last_known_status != t.status:
            changes.append(f"status {st.last_known_status} → {t.status}")
        if st.last_known_closing and t.closing_date and st.last_known_closing != t.closing_date:
            changes.append(f"closing date {st.last_known_closing:%d %b} → {t.closing_date:%d %b %Y}")
        if changes and t.status in ("under_evaluation", "awarded"):
            l1 = _l1_line(db, t)
            if l1:
                changes.append(l1)
        if changes:
            db.add(Notification(user_id=st.user_id, kind="status_change", title=f"Update on saved tender: {t.title[:120]}",
                                body=_sentence("; ".join(changes)), link=f"/tenders/{t.id}"))
            count += 1
        st.last_known_status = t.status
        st.last_known_closing = t.closing_date
    db.commit()
    return count


def refresh_statuses(db: Session) -> int:
    """Move tenders whose closing date passed from active to closed (sources may lag).

    Indian portals publish closing times in IST wall-clock, so Indian tenders are compared with IST now;
    international notices keep UTC.
    """
    now = utcnow()
    rows = db.scalars(select(Tender).where(Tender.status == "active", or_(
        and_(Tender.scope == "india", Tender.closing_date < ist_now()),
        and_(Tender.scope != "india", Tender.closing_date < now)))).all()
    for t in rows:
        t.status = "closed"
        t.last_updated = now
    db.commit()
    return len(rows)
