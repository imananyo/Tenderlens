from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import func, select

from app.ai.embeddings import embed_texts
from app.core.deps import Ctx, require_admin
from app.ingestion.connectors.file_import import FileImportConnector
from app.ingestion.registry import connectors
from app.ingestion.runner import run_connector
from app.models import (
    AnalysisReport,
    Bidder,
    Buyer,
    IngestionError,
    IngestionRun,
    Plan,
    PlanFeature,
    SourceFreshness,
    Tender,
    UsageEvent,
    User,
    Workspace,
)
from app.services import alerts
from app.services.notify import list_outbox
from app.services.serializers import iso
from app.worker.jobs import enqueue_ingest, scheduler_status

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/overview")
def overview(ctx: Ctx = Depends(require_admin)):
    db = ctx.db
    origin = dict(db.execute(select(Tender.data_origin, func.count(Tender.id)).group_by(Tender.data_origin)).all())
    usage = db.execute(select(UsageEvent.feature, func.sum(UsageEvent.quantity)).group_by(UsageEvent.feature)).all()
    return {
        "users": db.scalar(select(func.count(User.id))), "workspaces": db.scalar(select(func.count(Workspace.id))),
        "tenders": db.scalar(select(func.count(Tender.id))), "buyers": db.scalar(select(func.count(Buyer.id))), "bidders": db.scalar(select(func.count(Bidder.id))),
        "analyses": db.scalar(select(func.count(AnalysisReport.id))), "data_origin": origin, "usage": {u[0]: int(u[1] or 0) for u in usage},
        "scheduler": scheduler_status(),
    }


@router.get("/users")
def users(ctx: Ctx = Depends(require_admin)):
    rows = ctx.db.scalars(select(User).order_by(User.id.desc()).limit(500)).all()
    return [{"id": u.id, "email": u.email, "full_name": u.full_name, "is_active": u.is_active, "is_platform_admin": u.is_platform_admin,
             "created_at": iso(u.created_at), "last_login_at": iso(u.last_login_at),
             "workspaces": [{"id": m.workspace_id, "name": m.workspace.name, "role": m.role,
                             "plan": m.workspace.subscription.plan.code if m.workspace.subscription else "free"} for m in u.memberships]} for u in rows]


class UserPatch(BaseModel):
    is_active: bool | None = None
    is_platform_admin: bool | None = None


@router.patch("/users/{uid}")
def patch_user(uid: int, body: UserPatch, ctx: Ctx = Depends(require_admin)):
    u = ctx.db.get(User, uid)
    if not u:
        raise HTTPException(404, "User not found")
    if u.id == ctx.user.id and body.is_platform_admin is False:
        raise HTTPException(422, "You cannot remove your own admin role")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(u, k, v)
    ctx.db.commit()
    return {"ok": True}


@router.get("/plans")
def plans(ctx: Ctx = Depends(require_admin)):
    from app.api.billing import plan_out

    return [plan_out(p) | {"id": p.id, "is_active": p.is_active} for p in ctx.db.scalars(select(Plan).order_by(Plan.sort_order)).all()]


class PlanPatch(BaseModel):
    price_inr_year: int | None = None
    description: str | None = None
    is_active: bool | None = None
    limits: dict[str, int | None] | None = None


@router.patch("/plans/{code}")
def patch_plan(code: str, body: PlanPatch, ctx: Ctx = Depends(require_admin)):
    p = ctx.db.scalar(select(Plan).where(Plan.code == code))
    if not p:
        raise HTTPException(404, "Plan not found")
    for k in ("price_inr_year", "description", "is_active"):
        v = getattr(body, k)
        if v is not None:
            setattr(p, k, v)
    for feature, limit in (body.limits or {}).items():
        pf = ctx.db.scalar(select(PlanFeature).where(PlanFeature.plan_id == p.id, PlanFeature.feature == feature))
        if pf is None:
            from app.services.plans import FEATURES

            label, period = FEATURES.get(feature, (feature, "month"))
            pf = PlanFeature(plan_id=p.id, feature=feature, label=label, period=period)
            ctx.db.add(pf)
        pf.limit_value = limit
    ctx.db.commit()
    return {"ok": True}


@router.get("/sources")
def sources(ctx: Ctx = Depends(require_admin)):
    fresh = {f.connector: f for f in ctx.db.scalars(select(SourceFreshness)).all()}
    out = []
    for key, c in connectors().items():
        f = fresh.get(key)
        out.append({**c.describe(), "last_success_at": iso(f.last_success_at) if f else None, "last_attempt_at": iso(f.last_attempt_at) if f else None,
                    "consecutive_failures": f.consecutive_failures if f else 0, "records_total": f.records_total if f else 0,
                    "avg_duration_s": f.avg_duration_s if f else None})
    return out


class RunIn(BaseModel):
    limit: int | None = None


@router.post("/sources/{key}/run")
def run_source(key: str, body: RunIn, ctx: Ctx = Depends(require_admin)):
    c = connectors().get(key)
    if not c:
        raise HTTPException(404, "Unknown connector")
    if not c.info.enabled:
        raise HTTPException(409, f"{c.info.name} is disabled: {c.info.notes}")
    return {"queued_via": enqueue_ingest(key, body.limit)}


@router.get("/ingestion-runs")
def runs(ctx: Ctx = Depends(require_admin)):
    rows = ctx.db.scalars(select(IngestionRun).order_by(IngestionRun.id.desc()).limit(100)).all()
    return [{"id": r.id, "connector": r.connector, "status": r.status, "started_at": iso(r.started_at), "finished_at": iso(r.finished_at),
             "fetched": r.fetched, "inserted": r.inserted, "updated": r.updated, "unchanged": r.unchanged, "duplicates": r.duplicates,
             "failed": r.failed, "attempts": r.attempts, "message": r.message} for r in rows]


@router.get("/ingestion-runs/{rid}/errors")
def run_errors(rid: int, ctx: Ctx = Depends(require_admin)):
    rows = ctx.db.scalars(select(IngestionError).where(IngestionError.run_id == rid).limit(200)).all()
    return [{"id": e.id, "stage": e.stage, "source_record_id": e.source_record_id, "error": e.error, "raw_excerpt": e.raw_excerpt} for e in rows]


@router.post("/import")
async def import_file(file: UploadFile = File(...), portal: str = Form("import"), ctx: Ctx = Depends(require_admin)):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".csv", ".xlsx", ".xls", ".html", ".htm"):
        raise HTTPException(415, "Upload a CSV, Excel or saved web page (.html) file")
    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
        tmp.write(await file.read())
        path = tmp.name
    try:
        run = run_connector(ctx.db, FileImportConnector(path, portal=portal.lower().strip() or "import"), on_new=alerts.match_new)
    finally:
        Path(path).unlink(missing_ok=True)
    return {"run_id": run.id, "status": run.status, "message": run.message}


@router.get("/outbox")
def outbox(ctx: Ctx = Depends(require_admin)):
    return list_outbox()


@router.post("/reindex-embeddings")
def reindex(provider: str = "ollama", limit: int = 2000, ctx: Ctx = Depends(require_admin)):
    """Re-embed tenders (e.g. upgrade hash vectors to Ollama nomic-embed-text)."""
    rows = ctx.db.scalars(select(Tender).order_by(Tender.published_date.desc()).limit(limit)).all()
    done = 0
    for i in range(0, len(rows), 64):
        batch = rows[i:i + 64]
        vecs = embed_texts([f"{t.title}. {t.description[:600]}" for t in batch], prefer=provider)
        for t, v in zip(batch, vecs):
            t.embedding = v
        done += len(batch)
        ctx.db.commit()
    return {"reindexed": done, "dims": len(rows[0].embedding) if rows and rows[0].embedding else None}


@router.post("/jobs/{name}")
def run_job(name: str, ctx: Ctx = Depends(require_admin)):
    from app.worker import jobs

    fn = {"daily_alerts": jobs.daily_alerts, "weekly_alerts": jobs.weekly_alerts, "tracking": jobs.tracking}.get(name)
    if not fn:
        raise HTTPException(404, "Unknown job")
    return fn()
