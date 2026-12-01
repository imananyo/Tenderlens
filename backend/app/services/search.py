"""Tender search: SQL filters + keyword relevance + optional semantic (embedding) blending."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Select, and_, exists, func, not_, or_, select
from sqlalchemy.orm import Session, joinedload

from app.ai.embeddings import HASH_DIMS, cosine, embed_query_like
from app.core.db import utcnow
from app.models import BoqItem, Buyer, Category, Portal, SavedTender, Tender
from app.services.query_parser import TenderQuery, closing_window

MAX_RANK_CANDIDATES = 3000
SEMANTIC_POOL = 4000


def stem(word: str) -> str:
    w = word.lower()
    if len(w) > 5 and w.endswith("ies"):
        return w[:-3]
    if len(w) > 4 and w.endswith("es") and w[-3] in "sxz":
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def phrase_words(p: str) -> list[str]:
    return [stem(w) for w in re.findall(r"[a-z0-9][a-z0-9\-/\.]*", p.lower()) if len(w) > 1]


def _like(col, word: str):
    return col.like(f"%{word}%")


def _keyword_clause(q: TenderQuery):
    clauses = []
    if q.any_of:
        alts = []
        for p in q.any_of:
            words = phrase_words(p)
            if not words:
                continue
            text_match = and_(*[_like(Tender.search_text, w) for w in words])
            if q.search_boq:
                boq_match = exists().where(BoqItem.tender_id == Tender.id, and_(*[_like(func.lower(BoqItem.description), w) for w in words]))
                alts.append(or_(text_match, boq_match))
            else:
                alts.append(text_match)
        if alts:
            clauses.append(or_(*alts))
    for e in q.exact:
        clauses.append(_like(Tender.search_text, e.lower()))
    return clauses


def build_filters(db: Session, q: TenderQuery, user_id: int | None = None, include_keywords: bool = True) -> list:
    f: list = []
    now = utcnow()
    if q.scope in ("india", "global"):
        f.append(Tender.scope == q.scope)
    if q.tender_id:
        tid = q.tender_id.upper()
        f.append(or_(func.upper(Tender.public_id) == tid, func.upper(Tender.source_tender_id) == tid, func.upper(Tender.reference_number) == tid))
    if include_keywords:
        f.extend(_keyword_clause(q))
    for e in q.exclude:
        for w in phrase_words(e) or [e.lower()]:
            f.append(not_(_like(Tender.search_text, w)))
    if q.states:
        f.append(Tender.state.in_(q.states))
    if q.cities:
        f.append(or_(*[func.lower(Tender.city) == c.lower() for c in q.cities]))
    if q.buyer_ids:
        f.append(Tender.buyer_id.in_(q.buyer_ids))
    if q.organisations:
        f.append(Tender.buyer_id.in_(select(Buyer.id).where(or_(*[func.lower(Buyer.name).like(f"%{o.lower()}%") for o in q.organisations]))))
    if q.portals:
        f.append(Tender.portal_id.in_(select(Portal.id).where(Portal.code.in_(q.portals))))
    if q.category_ids:
        f.append(Tender.category_id.in_(q.category_ids))
    if q.categories:
        f.append(Tender.category_id.in_(select(Category.id).where(Category.name.in_(q.categories))))
    if q.industries:
        f.append(Tender.category_id.in_(select(Category.id).where(Category.industry.in_(q.industries))))
    if q.statuses:
        f.append(Tender.status.in_(q.statuses))
    if q.procurement_types:
        f.append(Tender.procurement_type.in_(q.procurement_types))
    if q.tender_types:
        f.append(Tender.tender_type.in_(q.tender_types))
    if q.value_min is not None:
        f.append(Tender.estimated_value >= q.value_min)
    if q.value_max is not None:
        f.append(Tender.estimated_value <= q.value_max)
    if q.emd_min is not None:
        f.append(Tender.emd >= q.emd_min)
    if q.emd_max is not None:
        f.append(Tender.emd <= q.emd_max)  # includes bids that need no EMD (stored as 0)
    if q.emd_required == "no":
        f.append(Tender.emd == 0)
    elif q.emd_required == "yes":
        f.append(Tender.emd > 0)
    if q.published_from:
        f.append(Tender.published_date >= datetime.combine(q.published_from, datetime.min.time()))
    if q.published_to:
        f.append(Tender.published_date <= datetime.combine(q.published_to, datetime.max.time()))
    lo, hi = closing_window(q, now)
    if lo:
        f.append(Tender.closing_date >= lo)
    if hi:
        f.append(Tender.closing_date <= hi)
    if q.data_origins:
        f.append(Tender.data_origin.in_(q.data_origins))
    if q.countries:
        f.append(Tender.country.in_(q.countries))
    if q.funding_agencies:
        f.append(Tender.funding_agency.in_(q.funding_agencies))
    if q.sectors:
        f.append(or_(*[func.lower(Tender.sector).like(f"%{s.lower()}%") for s in q.sectors]))
    if user_id and q.exclude_rejected_for_user:
        f.append(Tender.id.not_in(select(SavedTender.tender_id).where(SavedTender.user_id == user_id, SavedTender.is_rejected.is_(True))))
    return f


def keyword_score(t: Tender, q: TenderQuery) -> float:
    if not q.any_of and not q.exact:
        return 0.0
    title = (t.title or "").lower()
    body = t.search_text or ""
    best = 0.0
    for p in q.any_of or q.exact:
        words = phrase_words(p)
        if not words:
            continue
        s = 0.0
        for w in words:
            if w in title:
                s += 2.0
            elif w in body:
                s += 1.0
        if p.lower() in title:
            s += 2.0
        best = max(best, s / (2.0 * len(words) + 2.0))
    return min(best, 1.0)


@dataclass
class SearchResult:
    total: int
    items: list[Tender]
    page: int
    page_size: int
    mode_used: str
    semantic_hits: int = 0


def _order(stmt: Select, sort: str) -> Select:
    if sort == "newest":
        return stmt.order_by(Tender.published_date.desc().nullslast(), Tender.id.desc())
    if sort == "closing_soon":
        return stmt.order_by(Tender.closing_date.asc().nullslast(), Tender.id)
    if sort == "value_desc":
        return stmt.order_by(Tender.estimated_value.desc().nullslast(), Tender.id)
    if sort == "value_asc":
        return stmt.order_by(Tender.estimated_value.asc().nullslast(), Tender.id)
    return stmt.order_by(Tender.published_date.desc().nullslast(), Tender.id.desc())


def search(db: Session, q: TenderQuery, page: int = 1, page_size: int = 20, user_id: int | None = None) -> SearchResult:
    page = max(page, 1)
    page_size = min(max(page_size, 1), 100)
    has_text = bool(q.any_of or q.exact)
    opts = (joinedload(Tender.buyer), joinedload(Tender.portal), joinedload(Tender.category))

    use_semantic = has_text and q.mode in ("semantic", "hybrid") and not q.tender_id
    if not use_semantic:
        filters = build_filters(db, q, user_id)
        total = db.scalar(select(func.count(Tender.id)).where(*filters)) or 0
        if has_text and q.sort == "relevance":
            cand = db.scalars(_order(select(Tender).options(*opts).where(*filters), "newest").limit(MAX_RANK_CANDIDATES)).unique().all()
            ranked = sorted(cand, key=lambda t: (-keyword_score(t, q), -(t.published_date or datetime.min).timestamp()))
            items = ranked[(page - 1) * page_size : page * page_size]
        else:
            items = db.scalars(_order(select(Tender).options(*opts).where(*filters), q.sort).offset((page - 1) * page_size).limit(page_size)).unique().all()
        return SearchResult(total=total, items=list(items), page=page, page_size=page_size, mode_used="keyword")

    # Hybrid / semantic: keyword matches plus semantically similar tenders inside the same structured filters.
    base_filters = build_filters(db, q, user_id, include_keywords=False)
    kw_filters = build_filters(db, q, user_id, include_keywords=True)
    kw_ids = set(db.scalars(select(Tender.id).where(*kw_filters).limit(MAX_RANK_CANDIDATES)).all()) if q.mode == "hybrid" else set()

    query_text = " ".join(q.any_of + q.exact)
    pool = db.execute(
        select(Tender.id, Tender.embedding).where(*base_filters, Tender.embedding.is_not(None)).order_by(Tender.published_date.desc()).limit(SEMANTIC_POOL)
    ).all()
    sims: dict[int, float] = {}
    qvec_cache: dict[int, list[float] | None] = {}
    for tid, emb in pool:
        if not emb:
            continue
        dims = len(emb)
        if dims not in qvec_cache:
            qvec_cache[dims] = embed_query_like(query_text, dims)
        qv = qvec_cache[dims]
        if qv is None:
            continue
        sims[tid] = cosine(qv, emb)
    threshold = 0.30 if not qvec_cache or HASH_DIMS in qvec_cache else 0.55
    sem_ids = {tid for tid, s in sims.items() if s >= threshold}
    sem_ids = set(sorted(sem_ids, key=lambda i: -sims[i])[:500])

    all_ids = kw_ids | sem_ids
    if not all_ids:
        return SearchResult(total=0, items=[], page=page, page_size=page_size, mode_used=q.mode, semantic_hits=0)
    rows = db.scalars(select(Tender).options(*opts).where(Tender.id.in_(all_ids))).unique().all()

    def score(t: Tender) -> float:
        kw = keyword_score(t, q) if t.id in kw_ids else 0.0
        sem = sims.get(t.id, 0.0)
        return (0.65 * kw + 0.35 * sem) if q.mode == "hybrid" else sem

    if q.sort == "relevance":
        rows = sorted(rows, key=lambda t: -score(t))
    else:
        key = {
            "newest": lambda t: -(t.published_date or datetime.min).timestamp(),
            "closing_soon": lambda t: (t.closing_date or datetime.max).timestamp() if t.closing_date else 9e12,
            "value_desc": lambda t: -(t.estimated_value or 0),
            "value_asc": lambda t: t.estimated_value or 9e18,
        }.get(q.sort, lambda t: -score(t))
        rows = sorted(rows, key=key)
    items = rows[(page - 1) * page_size : page * page_size]
    return SearchResult(total=len(rows), items=items, page=page, page_size=page_size, mode_used=q.mode, semantic_hits=len(sem_ids - kw_ids))


def facets(db: Session, q: TenderQuery, user_id: int | None = None) -> dict:
    filters = build_filters(db, q, user_id)

    def group(col, limit=15):
        rows = db.execute(select(col, func.count(Tender.id)).where(*filters).group_by(col).order_by(func.count(Tender.id).desc()).limit(limit)).all()
        return [{"value": r[0], "count": r[1]} for r in rows if r[0] is not None]

    portal_rows = db.execute(
        select(Portal.code, Portal.name, func.count(Tender.id)).join(Tender, Tender.portal_id == Portal.id).where(*filters).group_by(Portal.code, Portal.name).order_by(func.count(Tender.id).desc())
    ).all()
    cat_rows = db.execute(
        select(Category.name, func.count(Tender.id)).join(Tender, Tender.category_id == Category.id).where(*filters).group_by(Category.name).order_by(func.count(Tender.id).desc()).limit(20)
    ).all()
    return {
        "status": group(Tender.status),
        "state": group(Tender.state, 40),
        "procurement_type": group(Tender.procurement_type),
        "tender_type": group(Tender.tender_type),
        "data_origin": group(Tender.data_origin),
        "portal": [{"value": r[0], "label": r[1], "count": r[2]} for r in portal_rows],
        "category": [{"value": r[0], "count": r[1]} for r in cat_rows],
    }


def suggest(db: Session, prefix: str, limit: int = 8) -> list[dict]:
    p = prefix.strip().lower()
    if len(p) < 2:
        return []
    out: list[dict] = []
    for name, slug in db.execute(select(Buyer.name, Buyer.slug).where(func.lower(Buyer.name).like(f"%{p}%")).limit(4)).all():
        out.append({"type": "organisation", "label": name, "value": name, "slug": slug})
    for (name,) in db.execute(select(Category.name).where(func.lower(Category.name).like(f"%{p}%")).limit(3)).all():
        out.append({"type": "category", "label": name, "value": name})
    from app.services.geo import CITIES, STATES

    for s in STATES:
        if s.lower().startswith(p):
            out.append({"type": "state", "label": s, "value": s})
    for c in CITIES:
        if c.lower().startswith(p):
            out.append({"type": "city", "label": c, "value": c})
    for (title,) in db.execute(select(Tender.title).where(func.lower(Tender.title).like(f"%{p}%")).order_by(Tender.published_date.desc()).limit(4)).all():
        out.append({"type": "tender", "label": title[:110], "value": title[:60]})
    return out[:limit + 4]


def closing_soon_count(db: Session, days: int = 7) -> int:
    now = utcnow()
    return db.scalar(select(func.count(Tender.id)).where(Tender.status == "active", Tender.closing_date >= now, Tender.closing_date <= now + timedelta(days=days))) or 0
