from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.db import get_db, utcnow
from app.core.deps import Ctx, get_ctx, get_optional_ctx
from app.models import Category, Portal, SavedSearch, SavedTender, SourceFreshness, Tender
from app.services import analytics, exports, plans, results, search
from app.services.query_parser import TenderQuery, merge_filters, parse
from app.services.serializers import iso, tender_brief, tender_full

router = APIRouter(prefix="/api/tenders", tags=["tenders"])


class SearchIn(BaseModel):
    q: str = ""
    filters: dict = Field(default_factory=dict)
    page: int = 1
    page_size: int = 20
    mode: str = "hybrid"
    sort: str = "relevance"
    with_facets: bool = True


def build_query(body: SearchIn) -> TenderQuery:
    q = parse(body.q)
    q = merge_filters(q, body.filters)
    q.mode = body.mode if body.mode in ("keyword", "semantic", "hybrid") else "hybrid"
    q.sort = body.sort
    if "scope" not in body.filters:
        q.scope = "india"
    return q


def _saved_ids(db: Session, user_id: int | None, ids: list[int]) -> set[int]:
    if not user_id or not ids:
        return set()
    return set(db.scalars(select(SavedTender.tender_id).where(SavedTender.user_id == user_id, SavedTender.tender_id.in_(ids), SavedTender.is_rejected.is_(False))).all())


@router.post("/search")
def do_search(body: SearchIn, db: Session = Depends(get_db), ctx: Ctx | None = Depends(get_optional_ctx)):
    q = build_query(body)
    uid = ctx.user.id if ctx else None
    res = search.search(db, q, page=body.page, page_size=body.page_size, user_id=uid)
    items = [tender_brief(t) for t in res.items]
    l1 = analytics.l1_map(db, [t["id"] for t in items])
    saved = _saved_ids(db, uid, [t["id"] for t in items])
    for t in items:
        t["l1"] = l1.get(t["id"])
        t["saved"] = t["id"] in saved
    out = {"total": res.total, "page": res.page, "page_size": res.page_size, "items": items, "query": q.model_dump(mode="json"),
           "description": q.describe(), "mode_used": res.mode_used, "semantic_hits": res.semantic_hits}
    if body.with_facets:
        out["facets"] = search.facets(db, q, uid)
    return out


@router.get("/suggest")
def suggest(q: str = Query("", max_length=100), db: Session = Depends(get_db)):
    return search.suggest(db, q)


@router.post("/parse")
def parse_query(body: SearchIn):
    q = build_query(body)
    return {"query": q.model_dump(mode="json"), "description": q.describe()}


@router.post("/export")
def export(body: SearchIn, fmt: str = Query("xlsx", pattern="^(xlsx|csv)$"), ctx: Ctx = Depends(get_ctx)):
    limit, _ = plans.feature_limit(ctx.db, ctx.workspace.id, "export_rows")
    rows = min(limit or 50000, 50000)
    ctx.meter("exports", meta={"q": body.q, "fmt": fmt})
    q = build_query(body)
    res = search.search(ctx.db, q, page=1, page_size=100, user_id=ctx.user.id)
    items_t = list(res.items)
    page = 2
    while len(items_t) < min(res.total, rows) and page <= 500:
        more = search.search(ctx.db, q, page=page, page_size=100, user_id=ctx.user.id).items
        if not more:
            break
        items_t.extend(more)
        page += 1
    items = [tender_brief(t) for t in items_t[:rows]]
    l1 = analytics.l1_map(ctx.db, [t["id"] for t in items])
    for t in items:
        t["l1"] = l1.get(t["id"])
    data, mime, name = exports.tenders_export(items, fmt, {"Search": q.describe(), "Rows": f"{len(items)} of {res.total} (plan limit {rows})"})
    return Response(content=data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    now = utcnow()
    by_status = dict(db.execute(select(Tender.status, func.count(Tender.id)).where(Tender.scope == "india").group_by(Tender.status)).all())
    by_origin = dict(db.execute(select(Tender.data_origin, func.count(Tender.id)).group_by(Tender.data_origin)).all())
    portals = db.execute(
        select(Portal.code, Portal.name, Portal.kind, Portal.scope, func.count(Tender.id)).outerjoin(Tender, Tender.portal_id == Portal.id)
        .group_by(Portal.code, Portal.name, Portal.kind, Portal.scope).order_by(func.count(Tender.id).desc())
    ).all()
    states = db.execute(select(Tender.state, func.count(Tender.id)).where(Tender.status == "active", Tender.state.is_not(None)).group_by(Tender.state).order_by(func.count(Tender.id).desc())).all()
    cats = db.execute(select(Category.name, Category.industry, func.count(Tender.id)).join(Tender, Tender.category_id == Category.id)
                      .where(Tender.status == "active").group_by(Category.name, Category.industry).order_by(func.count(Tender.id).desc()).limit(24)).all()
    fresh = db.scalars(select(SourceFreshness)).all()
    return {
        "by_status": by_status, "by_origin": by_origin,
        "active": by_status.get("active", 0),
        "closing_7d": search.closing_soon_count(db, 7),
        "published_today": db.scalar(select(func.count(Tender.id)).where(Tender.published_date >= now - timedelta(days=1))) or 0,
        "portals": [{"code": p[0], "name": p[1], "kind": p[2], "scope": p[3], "count": p[4]} for p in portals],
        "states": [{"state": s[0], "count": s[1]} for s in states],
        "categories": [{"name": c[0], "industry": c[1], "count": c[2]} for c in cats],
        "freshness": [{"connector": f.connector, "last_success_at": iso(f.last_success_at), "last_attempt_at": iso(f.last_attempt_at),
                       "records_total": f.records_total, "consecutive_failures": f.consecutive_failures} for f in fresh],
    }


def _get(db: Session, tender_id: int) -> Tender:
    t = db.scalar(select(Tender).options(joinedload(Tender.buyer), joinedload(Tender.portal), joinedload(Tender.category)).where(Tender.id == tender_id))
    if not t:
        raise HTTPException(404, "Tender not found")
    return t


@router.get("/{tender_id}")
def get_tender(tender_id: int, db: Session = Depends(get_db), ctx: Ctx | None = Depends(get_optional_ctx)):
    t = _get(db, tender_id)
    d = tender_full(t)
    d["result"] = results.tender_result(db, t)
    d["changes"] = results.tender_changes(db, t.id)
    d["portal_info"] = {"name": t.portal.name, "base_url": t.portal.base_url, "access_method": t.portal.access_method} if t.portal else None
    if ctx:
        st = db.scalar(select(SavedTender).where(SavedTender.user_id == ctx.user.id, SavedTender.tender_id == t.id))
        d["saved"] = {"id": st.id, "notes": st.notes, "pipeline_stage": st.pipeline_stage, "is_rejected": st.is_rejected} if st else None
    similar = search.search(db, TenderQuery(any_of=[" ".join(t.title.split()[:4])], statuses=["active"], scope=t.scope, mode="hybrid"), page_size=6)
    d["similar"] = [tender_brief(x) for x in similar.items if x.id != t.id][:5]
    return d


@router.get("/{tender_id}/boq-comparison")
def boq_comparison(tender_id: int, db: Session = Depends(get_db)):
    t = _get(db, tender_id)
    return results.boq_comparison(db, t)


@router.get("/{tender_id}/boq-comparison/export")
def boq_comparison_export(tender_id: int, ctx: Ctx = Depends(get_ctx)):
    t = _get(ctx.db, tender_id)
    ctx.meter("exports", meta={"tender_id": tender_id, "kind": "boq"})
    data = exports.boq_comparison_export(tender_brief(t), results.boq_comparison(ctx.db, t))
    return Response(content=data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{t.public_id}-boq-comparison.xlsx"'})


class SaveIn(BaseModel):
    notes: str | None = None
    pipeline_stage: str | None = None
    is_rejected: bool | None = None
    remind_days_before: list[int] | None = None


@router.put("/{tender_id}/save")
def save_tender(tender_id: int, body: SaveIn, ctx: Ctx = Depends(get_ctx)):
    t = _get(ctx.db, tender_id)
    st = ctx.db.scalar(select(SavedTender).where(SavedTender.user_id == ctx.user.id, SavedTender.tender_id == t.id))
    if st is None:
        st = SavedTender(user_id=ctx.user.id, workspace_id=ctx.workspace.id, tender_id=t.id, last_known_status=t.status, last_known_closing=t.closing_date)
        ctx.db.add(st)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(st, k, v)
    ctx.db.commit()
    return {"id": st.id, "notes": st.notes, "pipeline_stage": st.pipeline_stage, "is_rejected": st.is_rejected}


@router.delete("/{tender_id}/save")
def unsave(tender_id: int, ctx: Ctx = Depends(get_ctx)):
    st = ctx.db.scalar(select(SavedTender).where(SavedTender.user_id == ctx.user.id, SavedTender.tender_id == tender_id))
    if st:
        ctx.db.delete(st)
        ctx.db.commit()
    return {"ok": True}


saved_router = APIRouter(prefix="/api/saved", tags=["saved"])


@saved_router.get("/tenders")
def saved_tenders(stage: str | None = None, include_rejected: bool = False, ctx: Ctx = Depends(get_ctx)):
    q = select(SavedTender).options(joinedload(SavedTender.tender)).where(SavedTender.user_id == ctx.user.id)
    if not include_rejected:
        q = q.where(SavedTender.is_rejected.is_(False))
    if stage:
        q = q.where(SavedTender.pipeline_stage == stage)
    rows = ctx.db.scalars(q.order_by(SavedTender.updated_at.desc())).unique().all()
    return [{"id": s.id, "notes": s.notes, "pipeline_stage": s.pipeline_stage, "is_rejected": s.is_rejected, "saved_at": iso(s.created_at),
             "remind_days_before": s.remind_days_before, "tender": tender_brief(s.tender)} for s in rows if s.tender]


class SavedSearchIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    query: dict


@saved_router.get("/searches")
def saved_searches(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(SavedSearch).where(SavedSearch.user_id == ctx.user.id).order_by(SavedSearch.id.desc())).all()
    return [{"id": r.id, "name": r.name, "query": r.query, "created_at": iso(r.created_at)} for r in rows]


@saved_router.post("/searches")
def create_saved_search(body: SavedSearchIn, ctx: Ctx = Depends(get_ctx)):
    n = ctx.db.scalar(select(func.count(SavedSearch.id)).where(SavedSearch.workspace_id == ctx.workspace.id)) or 0
    try:
        plans.check_total(ctx.db, ctx.workspace.id, "saved_searches", n)
    except plans.LimitExceeded as e:
        raise HTTPException(402, {"code": "limit_reached", "feature": "saved_searches", "message": str(e)}) from e
    s = SavedSearch(user_id=ctx.user.id, workspace_id=ctx.workspace.id, name=body.name, query=body.query)
    ctx.db.add(s)
    ctx.db.commit()
    return {"id": s.id}


@saved_router.delete("/searches/{sid}")
def delete_saved_search(sid: int, ctx: Ctx = Depends(get_ctx)):
    s = ctx.db.get(SavedSearch, sid)
    if not s or s.user_id != ctx.user.id:
        raise HTTPException(404, "Not found")
    ctx.db.delete(s)
    ctx.db.commit()
    return {"ok": True}
