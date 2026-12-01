from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db, utcnow
from app.core.deps import Ctx, get_ctx
from app.models import AuditLog, Payment, Plan, Subscription
from app.payments.gateway import SandboxGateway, get_gateway
from app.services.serializers import iso

router = APIRouter(prefix="/api/billing", tags=["billing"])


def plan_out(p: Plan) -> dict:
    gst = round(p.price_inr_year * p.gst_percent / 100)
    return {"code": p.code, "name": p.name, "description": p.description, "price_inr_year": p.price_inr_year, "gst_percent": p.gst_percent,
            "gst_inr": gst, "total_inr": p.price_inr_year + gst, "highlighted": p.is_highlighted,
            "features": [{"feature": f.feature, "label": f.label, "limit": f.limit_value, "period": f.period} for f in p.features]}


@router.get("/plans")
def plans(db: Session = Depends(get_db)):
    return [plan_out(p) for p in db.scalars(select(Plan).where(Plan.is_active.is_(True)).order_by(Plan.sort_order)).all()]


class CheckoutIn(BaseModel):
    plan: str
    years: int = 1


@router.post("/checkout")
def checkout(body: CheckoutIn, ctx: Ctx = Depends(get_ctx)):
    ctx.require_role("admin")
    plan = ctx.db.scalar(select(Plan).where(Plan.code == body.plan, Plan.is_active.is_(True)))
    if not plan:
        raise HTTPException(404, "Plan not found")
    if plan.price_inr_year == 0:
        _activate(ctx, plan, 1)
        return {"activated": True, "plan": plan.code}
    years = 2 if body.years == 2 else 1
    base = plan.price_inr_year * years * (0.8 if years == 2 else 1.0)
    amount = round(base * (1 + plan.gst_percent / 100), 2)
    gw = get_gateway()
    order = gw.create_order(amount, receipt=f"ws{ctx.workspace.id}", notes={"plan": plan.code, "years": years})
    ctx.db.add(Payment(workspace_id=ctx.workspace.id, plan_id=plan.id, gateway=gw.name, gateway_order_id=order.order_id, amount_inr=amount,
                       raw={"years": years}))
    ctx.db.commit()
    return {"order_id": order.order_id, "amount_inr": amount, "gateway": gw.name, "checkout": order.checkout}


class SandboxPayIn(BaseModel):
    order_id: str
    card_number: str


@router.post("/sandbox/pay")
def sandbox_pay(body: SandboxPayIn, ctx: Ctx = Depends(get_ctx)):
    pay = ctx.db.scalar(select(Payment).where(Payment.gateway_order_id == body.order_id, Payment.workspace_id == ctx.workspace.id))
    if not pay:
        raise HTTPException(404, "Order not found")
    gw = SandboxGateway()
    res = gw.pay(body.order_id, body.card_number)
    if not res["ok"]:
        pay.status = "failed"
        ctx.db.commit()
        raise HTTPException(402, res["error"])
    return {"payment_id": res["payment_id"], "signature": res["signature"]}


class VerifyIn(BaseModel):
    order_id: str
    payment_id: str
    signature: str


def _activate(ctx: Ctx, plan: Plan, years: int) -> Subscription:
    sub = ctx.db.scalar(select(Subscription).where(Subscription.workspace_id == ctx.workspace.id))
    now = utcnow()
    if sub is None:
        sub = Subscription(workspace_id=ctx.workspace.id, plan_id=plan.id)
        ctx.db.add(sub)
    sub.plan_id = plan.id
    sub.status = "active"
    sub.current_period_start = now
    sub.current_period_end = now + timedelta(days=365 * years) if plan.price_inr_year else None
    seats = next((f.limit_value for f in plan.features if f.feature == "seats"), 1)
    sub.seats = seats or 1
    ctx.db.add(AuditLog(user_id=ctx.user.id, workspace_id=ctx.workspace.id, action="subscription.activate", target=plan.code))
    ctx.db.commit()
    return sub


@router.post("/verify")
def verify(body: VerifyIn, ctx: Ctx = Depends(get_ctx)):
    pay = ctx.db.scalar(select(Payment).where(Payment.gateway_order_id == body.order_id, Payment.workspace_id == ctx.workspace.id))
    if not pay:
        raise HTTPException(404, "Order not found")
    if not get_gateway().verify(body.order_id, body.payment_id, body.signature):
        pay.status = "failed"
        ctx.db.commit()
        raise HTTPException(400, "Payment signature invalid")
    pay.status = "paid"
    pay.gateway_payment_id = body.payment_id
    plan = ctx.db.get(Plan, pay.plan_id)
    sub = _activate(ctx, plan, int((pay.raw or {}).get("years", 1)))
    return {"ok": True, "plan": plan.code, "current_period_end": iso(sub.current_period_end)}


@router.get("/payments")
def payments(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(Payment).where(Payment.workspace_id == ctx.workspace.id).order_by(Payment.id.desc())).all()
    return [{"id": p.id, "order_id": p.gateway_order_id, "amount_inr": p.amount_inr, "status": p.status, "gateway": p.gateway, "created_at": iso(p.created_at)} for p in rows]
