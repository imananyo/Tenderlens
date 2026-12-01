"""Assistant, alerts, notifications and dashboard endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import joinedload

from app.ai.assistant import run_turn
from app.core.db import utcnow
from app.core.deps import Ctx, get_ctx
from app.models import Alert, AnalysisReport, AssistantMessage, AssistantThread, Notification, SavedTender, Tender
from app.services import alerts as alert_svc
from app.services import plans
from app.services.serializers import iso, tender_brief

router = APIRouter(prefix="/api", tags=["engage"])


# ---------------- assistant ----------------
@router.get("/assistant/threads")
def threads(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(AssistantThread).where(AssistantThread.user_id == ctx.user.id).order_by(AssistantThread.updated_at.desc()).limit(50)).all()
    return [{"id": t.id, "title": t.title, "updated_at": iso(t.updated_at)} for t in rows]


@router.get("/assistant/threads/{tid}")
def thread(tid: int, ctx: Ctx = Depends(get_ctx)):
    t = ctx.db.get(AssistantThread, tid)
    if not t or t.user_id != ctx.user.id:
        raise HTTPException(404, "Conversation not found")
    return {"id": t.id, "title": t.title, "messages": [{"id": m.id, "role": m.role, "content": m.content, "tool_calls": m.tool_calls, "payload": m.payload,
                                                       "created_at": iso(m.created_at)} for m in t.messages]}


class AskIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    thread_id: int | None = None


@router.post("/assistant/ask")
def assistant_ask(body: AskIn, ctx: Ctx = Depends(get_ctx)):
    ctx.meter("assistant_messages")
    if body.thread_id:
        t = ctx.db.get(AssistantThread, body.thread_id)
        if not t or t.user_id != ctx.user.id:
            raise HTTPException(404, "Conversation not found")
    else:
        t = AssistantThread(user_id=ctx.user.id, workspace_id=ctx.workspace.id, title=body.message[:80], context={})
        ctx.db.add(t)
        ctx.db.flush()
    ctx.db.add(AssistantMessage(thread_id=t.id, role="user", content=body.message))
    answer, calls, payload, new_ctx = run_turn(ctx.db, ctx.workspace.id, ctx.user.id, body.message, t.context or {})
    t.context = new_ctx
    t.updated_at = utcnow()
    msg = AssistantMessage(thread_id=t.id, role="assistant", content=answer, tool_calls=calls, payload=_compact(payload))
    ctx.db.add(msg)
    ctx.db.commit()
    return {"thread_id": t.id, "answer": answer, "tool_calls": calls, "payload": msg.payload}


def _compact(p: dict) -> dict:
    """Keep the UI payload small (lists of tenders/bidders only)."""
    keep = {}
    for k in ("tool", "total", "description", "items", "rows", "stats", "winners", "market", "top_buyers", "top_states", "readiness", "tender", "company", "kpis", "origins"):
        if k in p:
            keep[k] = p[k]
    return keep


# ---------------- alerts ----------------
class AlertIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    criteria: dict = Field(default_factory=dict)
    frequency: str = "daily"
    channels: list[str] = Field(default_factory=lambda: ["in_app", "email"])
    is_active: bool = True
    include_demo_data: bool = False


def _alert_out(a: Alert) -> dict:
    return {"id": a.id, "name": a.name, "criteria": a.criteria, "frequency": a.frequency, "channels": a.channels, "is_active": a.is_active,
            "include_demo_data": a.include_demo_data, "last_run_at": iso(a.last_run_at), "total_matches_sent": a.total_matches_sent, "created_at": iso(a.created_at)}


@router.get("/alerts")
def list_alerts(ctx: Ctx = Depends(get_ctx)):
    return [_alert_out(a) for a in ctx.db.scalars(select(Alert).where(Alert.user_id == ctx.user.id).order_by(Alert.id.desc())).all()]


@router.post("/alerts")
def create_alert(body: AlertIn, ctx: Ctx = Depends(get_ctx)):
    if body.frequency not in ("instant", "daily", "weekly"):
        raise HTTPException(422, "frequency must be instant, daily or weekly")
    n = ctx.db.scalar(select(func.count(Alert.id)).where(Alert.workspace_id == ctx.workspace.id, Alert.is_active.is_(True))) or 0
    try:
        plans.check_total(ctx.db, ctx.workspace.id, "alerts", n)
    except plans.LimitExceeded as e:
        raise HTTPException(402, {"code": "limit_reached", "feature": "alerts", "message": str(e)}) from e
    a = Alert(user_id=ctx.user.id, workspace_id=ctx.workspace.id, **body.model_dump())
    ctx.db.add(a)
    ctx.db.commit()
    return _alert_out(a)


def _alert(ctx: Ctx, aid: int) -> Alert:
    a = ctx.db.get(Alert, aid)
    if not a or a.user_id != ctx.user.id:
        raise HTTPException(404, "Alert not found")
    return a


@router.put("/alerts/{aid}")
def update_alert(aid: int, body: AlertIn, ctx: Ctx = Depends(get_ctx)):
    a = _alert(ctx, aid)
    for k, v in body.model_dump().items():
        setattr(a, k, v)
    ctx.db.commit()
    return _alert_out(a)


@router.delete("/alerts/{aid}")
def delete_alert(aid: int, ctx: Ctx = Depends(get_ctx)):
    ctx.db.delete(_alert(ctx, aid))
    ctx.db.commit()
    return {"ok": True}


@router.get("/alerts/{aid}/preview")
def preview_alert(aid: int, ctx: Ctx = Depends(get_ctx)):
    return alert_svc.preview(ctx.db, _alert(ctx, aid))


@router.post("/alerts/preview")
def preview_criteria(body: AlertIn, ctx: Ctx = Depends(get_ctx)):
    tmp = Alert(user_id=ctx.user.id, workspace_id=ctx.workspace.id, **body.model_dump())
    tmp.id = -1
    return alert_svc.preview(ctx.db, tmp)


@router.post("/alerts/{aid}/send-now")
def send_now(aid: int, ctx: Ctx = Depends(get_ctx)):
    a = _alert(ctx, aid)
    tenders = alert_svc.matching_tenders(ctx.db, a, limit=200)
    sent = alert_svc._deliver(ctx.db, a, tenders, digest=True)
    a.last_run_at = utcnow()
    ctx.db.commit()
    return {"sent": sent}


# ---------------- notifications ----------------
@router.get("/notifications")
def notifications(unread_only: bool = False, ctx: Ctx = Depends(get_ctx)):
    q = select(Notification).where(Notification.user_id == ctx.user.id)
    if unread_only:
        q = q.where(Notification.is_read.is_(False))
    rows = ctx.db.scalars(q.order_by(Notification.id.desc()).limit(100)).all()
    unread = ctx.db.scalar(select(func.count(Notification.id)).where(Notification.user_id == ctx.user.id, Notification.is_read.is_(False))) or 0
    return {"unread": unread, "items": [{"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "link": n.link, "is_read": n.is_read,
                                         "email_status": n.email_status, "created_at": iso(n.created_at)} for n in rows]}


@router.post("/notifications/read")
def mark_read(ids: list[int] | None = None, ctx: Ctx = Depends(get_ctx)):
    q = update(Notification).where(Notification.user_id == ctx.user.id)
    if ids:
        q = q.where(Notification.id.in_(ids))
    ctx.db.execute(q.values(is_read=True))
    ctx.db.commit()
    return {"ok": True}


# ---------------- dashboard ----------------
@router.get("/dashboard")
def dashboard(ctx: Ctx = Depends(get_ctx)):
    db = ctx.db
    now = utcnow()
    saved = db.scalars(select(SavedTender).options(joinedload(SavedTender.tender)).where(SavedTender.user_id == ctx.user.id, SavedTender.is_rejected.is_(False))).unique().all()
    upcoming = sorted([s for s in saved if s.tender and s.tender.closing_date and s.tender.closing_date >= now and s.tender.status == "active"],
                      key=lambda s: s.tender.closing_date)[:8]
    pipeline: dict[str, int] = {}
    for s in saved:
        pipeline[s.pipeline_stage] = pipeline.get(s.pipeline_stage, 0) + 1
    alerts = db.scalars(select(Alert).where(Alert.user_id == ctx.user.id)).all()
    reports = db.scalars(select(AnalysisReport).where(AnalysisReport.workspace_id == ctx.workspace.id).order_by(AnalysisReport.id.desc()).limit(5)).all()
    notes = db.scalars(select(Notification).where(Notification.user_id == ctx.user.id).order_by(Notification.id.desc()).limit(6)).all()
    from app.models import CompanyProfile

    prof = db.scalar(select(CompanyProfile).where(CompanyProfile.workspace_id == ctx.workspace.id))
    recommended = []
    if prof and (prof.keywords or prof.categories or prof.states):
        from app.services.query_parser import TenderQuery
        from app.services.search import search

        q = TenderQuery(any_of=[k.lower() for k in (prof.keywords or [])], categories=prof.categories or [], states=prof.states or [], statuses=["active"], sort="closing_soon", mode="keyword")
        recommended = [tender_brief(t) for t in search(db, q, page_size=8, user_id=ctx.user.id).items]
    return {
        "saved_count": len(saved), "pipeline": pipeline,
        "upcoming_deadlines": [{"saved_id": s.id, "tender": tender_brief(s.tender)} for s in upcoming],
        "alerts": {"total": len(alerts), "active": sum(1 for a in alerts if a.is_active)},
        "recent_reports": [{"id": r.id, "title": r.title, "status": r.status, "readiness": (r.readiness or {}).get("status_label")} for r in reports],
        "notifications": [{"id": n.id, "title": n.title, "kind": n.kind, "link": n.link, "is_read": n.is_read, "created_at": iso(n.created_at)} for n in notes],
        "recommended": recommended, "profile_complete": bool(prof and prof.annual_turnover_inr and (prof.keywords or prof.categories)),
        "active_tenders": db.scalar(select(func.count(Tender.id)).where(Tender.status == "active")) or 0,
    }
