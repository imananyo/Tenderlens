"""Public API (API-key auth): /api/v1/*. Read-only tender access for integrations."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from app.core.deps import Ctx, get_api_key_ctx
from app.models import Tender
from app.services import analytics, search
from app.services.query_parser import parse
from app.services.serializers import tender_brief, tender_full

router = APIRouter(prefix="/api/v1", tags=["public-api"])


@router.get("/tenders")
def tenders(q: str = "", state: str | None = None, status: str | None = None, page: int = 1, page_size: int = Query(20, le=100),
            include_demo: bool = False, ctx: Ctx = Depends(get_api_key_ctx)):
    query = parse(q)
    if state:
        query.states.append(state)
    if status:
        query.statuses = [status]
    if not include_demo:
        query.data_origins = ["verified", "unverified_import"]
    query.scope = "all"
    res = search.search(ctx.db, query, page=page, page_size=page_size)
    return {"total": res.total, "page": page, "items": [tender_brief(t) for t in res.items]}


@router.get("/tenders/{public_id}")
def tender(public_id: str, ctx: Ctx = Depends(get_api_key_ctx)):
    t = ctx.db.scalar(select(Tender).where(Tender.public_id == public_id.upper()))
    if not t:
        raise HTTPException(404, "Tender not found")
    d = tender_full(t)
    d["l1"] = analytics.l1_map(ctx.db, [t.id]).get(t.id)
    return d
