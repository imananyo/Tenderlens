"""Competitor, buyer, analytics, product and global-tender endpoints."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import Ctx, get_ctx
from app.core.utils import normalize_company
from app.ingestion.registry import connectors
from app.models import Bidder, BidderAlias, Buyer, SourceFreshness, Tender
from app.services import analytics, exports
from app.services.query_parser import merge_filters, parse
from app.services.serializers import iso

router = APIRouter(prefix="/api", tags=["intelligence"])


# ---- competitors ----
@router.get("/companies")
def companies(q: str = "", limit: int = Query(20, le=100), db: Session = Depends(get_db)):
    return analytics.company_search(db, q, limit)


def _bidder(db: Session, ident: str) -> Bidder:
    b = db.get(Bidder, int(ident)) if ident.isdigit() else db.scalar(select(Bidder).where(Bidder.slug == ident))
    if not b:
        raise HTTPException(404, "Company not found")
    return b


@router.get("/companies/{ident}")
def company(ident: str, window: str = "all", ctx: Ctx = Depends(get_ctx)):
    b = _bidder(ctx.db, ident)
    ctx.meter("competitor_lookups", meta={"bidder_id": b.id})
    return analytics.company_profile(ctx.db, b, window)


@router.get("/companies/{a}/vs/{b}")
def head_to_head(a: str, b: str, ctx: Ctx = Depends(get_ctx)):
    return analytics.head_to_head(ctx.db, _bidder(ctx.db, a), _bidder(ctx.db, b))


class AliasIn(BaseModel):
    alias: str = Field(min_length=2, max_length=300)


@router.post("/companies/{ident}/aliases")
def add_alias(ident: str, body: AliasIn, ctx: Ctx = Depends(get_ctx)):
    ctx.require_role("analyst")
    b = _bidder(ctx.db, ident)
    norm = normalize_company(body.alias)
    if ctx.db.scalar(select(BidderAlias.id).where(BidderAlias.normalized_alias == norm)) or norm == b.normalized_name:
        raise HTTPException(409, "Alias already known")
    ctx.db.add(BidderAlias(bidder_id=b.id, alias=body.alias.strip(), normalized_alias=norm))
    ctx.db.commit()
    return {"ok": True}


# ---- buyers / organisations ----
@router.get("/buyers")
def buyers(q: str = "", state: str | None = None, limit: int = Query(30, le=100), db: Session = Depends(get_db)):
    return analytics.buyer_search(db, q, state, limit)


@router.get("/buyers/{ident}")
def buyer(ident: str, window: str = "12m", db: Session = Depends(get_db)):
    b = db.get(Buyer, int(ident)) if ident.isdigit() else db.scalar(select(Buyer).where(Buyer.slug == ident))
    if not b:
        raise HTTPException(404, "Organisation not found")
    return analytics.buyer_profile(db, b, window)


# ---- analytics ----
class AnalyticsIn(BaseModel):
    q: str = ""
    filters: dict = Field(default_factory=dict)
    window: str = "6m"
    date_from: date | None = None
    date_to: date | None = None
    feed_status: str | None = None
    feed_limit: int = Field(50, ge=1, le=1000)


def _analytics(body: AnalyticsIn, db: Session) -> dict:
    q = merge_filters(parse(body.q), body.filters)
    q.statuses = [s for s in q.statuses if s]  # analytics spans all stages unless filtered
    if "scope" not in body.filters:
        q.scope = "india"
    return analytics.tender_analytics(db, q, window=body.window, date_from=body.date_from, date_to=body.date_to, feed_status=body.feed_status,
                                      feed_limit=body.feed_limit)


@router.post("/analytics")
def run_analytics(body: AnalyticsIn, ctx: Ctx = Depends(get_ctx)):
    ctx.meter("analytics_reports", meta={"q": body.q, "window": body.window})
    return _analytics(body, ctx.db)


@router.post("/analytics/export")
def export_analytics(body: AnalyticsIn, ctx: Ctx = Depends(get_ctx)):
    ctx.meter("exports", meta={"kind": "analytics", "q": body.q})
    data = exports.analytics_export(_analytics(body, ctx.db))
    return Response(content=data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="tenderlens-analytics.xlsx"'})


# ---- products / manufacturers ----
@router.get("/products")
def product(q: str = Query(..., min_length=2), window: str = "24m", db: Session = Depends(get_db)):
    return analytics.product_intelligence(db, q, window)


@router.get("/brands")
def brand(q: str = Query(..., min_length=2), db: Session = Depends(get_db)):
    return analytics.brand_lookup(db, q)


# ---- global tenders ----
@router.get("/global/options")
def global_options(db: Session = Depends(get_db)):
    def distinct(col):
        return [r[0] for r in db.execute(select(col, func.count(Tender.id)).where(Tender.scope == "global", col.is_not(None)).group_by(col).order_by(func.count(Tender.id).desc()).limit(200)).all()]

    reg = connectors()
    fresh = {f.connector: f for f in db.scalars(select(SourceFreshness)).all()}
    sources = []
    for key, c in reg.items():
        if c.info.scope != "global":
            continue
        f = fresh.get(key)
        sources.append({**c.describe(), "last_success_at": iso(f.last_success_at) if f else None,
                        "records": db.scalar(select(func.count(Tender.id)).join(Tender.portal).where(Tender.scope == "global", Tender.portal.has(code=key))) or 0})
    return {"countries": distinct(Tender.country), "agencies": distinct(Tender.funding_agency), "sectors": distinct(Tender.sector),
            "sources": sources, "integrated_sources": [s["name"] for s in sources if s["enabled"]]}
