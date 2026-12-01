from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.types import EmailStr

from sqlalchemy import func, select

from app.core.db import utcnow
from app.core.deps import Ctx, get_ctx
from app.core.security import hash_password, new_api_key
from app.models import ApiKey, AuditLog, CompanyProfile, User, WorkspaceMember
from app.models.account import ROLES
from app.services import plans
from app.services.serializers import iso

router = APIRouter(prefix="/api/workspace", tags=["workspace"])


@router.get("")
def workspace(ctx: Ctx = Depends(get_ctx)):
    ws = ctx.workspace
    sub = ws.subscription
    return {"id": ws.id, "name": ws.name, "slug": ws.slug, "role": ctx.role,
            "subscription": {"plan": sub.plan.code if sub else "free", "plan_name": sub.plan.name if sub else "Free", "status": sub.status if sub else "active",
                             "current_period_end": iso(sub.current_period_end) if sub else None, "seats": sub.seats if sub else 1},
            "usage": plans.usage_summary(ctx.db, ws)}


class WsUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=200)


@router.patch("")
def rename(body: WsUpdate, ctx: Ctx = Depends(get_ctx)):
    ctx.require_role("admin")
    ctx.workspace.name = body.name.strip()
    ctx.db.commit()
    return {"ok": True}


@router.get("/members")
def members(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(WorkspaceMember).where(WorkspaceMember.workspace_id == ctx.workspace.id)).all()
    return [{"id": m.id, "user_id": m.user_id, "email": m.user.email, "full_name": m.user.full_name, "role": m.role, "joined": iso(m.created_at)} for m in rows]


class MemberIn(BaseModel):
    email: EmailStr
    role: str = "analyst"
    full_name: str = ""
    temp_password: str | None = Field(default=None, min_length=8)


@router.post("/members")
def add_member(body: MemberIn, ctx: Ctx = Depends(get_ctx)):
    ctx.require_role("admin")
    if body.role not in ROLES or body.role == "owner":
        raise HTTPException(422, "Role must be admin, analyst or viewer")
    count = ctx.db.scalar(select(func.count(WorkspaceMember.id)).where(WorkspaceMember.workspace_id == ctx.workspace.id)) or 0
    try:
        plans.check_total(ctx.db, ctx.workspace.id, "seats", count)
    except plans.LimitExceeded as e:
        raise HTTPException(402, {"code": "limit_reached", "feature": "seats", "message": str(e)}) from e
    user = ctx.db.scalar(select(User).where(User.email == body.email.lower()))
    temp = None
    if user is None:
        import secrets

        temp = body.temp_password or ("Tl-" + secrets.token_urlsafe(8) + "9")
        user = User(email=body.email.lower(), full_name=body.full_name, password_hash=hash_password(temp))
        ctx.db.add(user)
        ctx.db.flush()
    if ctx.db.scalar(select(WorkspaceMember.id).where(WorkspaceMember.workspace_id == ctx.workspace.id, WorkspaceMember.user_id == user.id)):
        raise HTTPException(409, "Already a member")
    ctx.db.add(WorkspaceMember(workspace_id=ctx.workspace.id, user_id=user.id, role=body.role))
    ctx.db.add(AuditLog(user_id=ctx.user.id, workspace_id=ctx.workspace.id, action="member.add", target=user.email, meta={"role": body.role}))
    ctx.db.commit()
    return {"ok": True, "user_id": user.id, "temporary_password": temp}


class RoleIn(BaseModel):
    role: str


@router.patch("/members/{member_id}")
def change_role(member_id: int, body: RoleIn, ctx: Ctx = Depends(get_ctx)):
    ctx.require_role("admin")
    m = ctx.db.get(WorkspaceMember, member_id)
    if not m or m.workspace_id != ctx.workspace.id:
        raise HTTPException(404, "Member not found")
    if m.role == "owner" or body.role not in ROLES or body.role == "owner":
        raise HTTPException(422, "Cannot change owner or assign owner")
    m.role = body.role
    ctx.db.commit()
    return {"ok": True}


@router.delete("/members/{member_id}")
def remove_member(member_id: int, ctx: Ctx = Depends(get_ctx)):
    ctx.require_role("admin")
    m = ctx.db.get(WorkspaceMember, member_id)
    if not m or m.workspace_id != ctx.workspace.id:
        raise HTTPException(404, "Member not found")
    if m.role == "owner":
        raise HTTPException(422, "The owner cannot be removed")
    ctx.db.delete(m)
    ctx.db.commit()
    return {"ok": True}


class ProfileIn(BaseModel):
    legal_name: str | None = None
    gstin: str | None = None
    pan: str | None = None
    msme_udyam: str | None = None
    is_msme: bool | None = None
    is_startup: bool | None = None
    incorporation_year: int | None = None
    annual_turnover_inr: float | None = None
    avg_turnover_3y_inr: float | None = None
    net_worth_inr: float | None = None
    largest_similar_work_inr: float | None = None
    years_experience: int | None = None
    certifications: list[str] | None = None
    registrations: list[str] | None = None
    available_documents: list[str] | None = None
    states: list[str] | None = None
    categories: list[str] | None = None
    keywords: list[str] | None = None


def profile_out(p: CompanyProfile) -> dict:
    return {k: getattr(p, k) for k in ProfileIn.model_fields} | {"updated_at": iso(p.updated_at)}


@router.get("/company-profile")
def get_profile(ctx: Ctx = Depends(get_ctx)):
    p = ctx.db.scalar(select(CompanyProfile).where(CompanyProfile.workspace_id == ctx.workspace.id))
    if p is None:
        p = CompanyProfile(workspace_id=ctx.workspace.id)
        ctx.db.add(p)
        ctx.db.commit()
    return profile_out(p)


@router.put("/company-profile")
def put_profile(body: ProfileIn, ctx: Ctx = Depends(get_ctx)):
    ctx.require_role("analyst")
    p = ctx.db.scalar(select(CompanyProfile).where(CompanyProfile.workspace_id == ctx.workspace.id))
    if p is None:
        p = CompanyProfile(workspace_id=ctx.workspace.id)
        ctx.db.add(p)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
    ctx.db.commit()
    return profile_out(p)


@router.get("/usage")
def usage(ctx: Ctx = Depends(get_ctx)):
    return plans.usage_summary(ctx.db, ctx.workspace)


class KeyIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)


@router.get("/api-keys")
def list_keys(ctx: Ctx = Depends(get_ctx)):
    keys = ctx.db.scalars(select(ApiKey).where(ApiKey.workspace_id == ctx.workspace.id).order_by(ApiKey.id.desc())).all()
    return [{"id": k.id, "name": k.name, "prefix": k.prefix, "scopes": k.scopes, "created_at": iso(k.created_at), "last_used_at": iso(k.last_used_at),
             "revoked": k.revoked_at is not None} for k in keys]


@router.post("/api-keys")
def create_key(body: KeyIn, ctx: Ctx = Depends(get_ctx)):
    ctx.require_role("admin")
    active = ctx.db.scalar(select(func.count(ApiKey.id)).where(ApiKey.workspace_id == ctx.workspace.id, ApiKey.revoked_at.is_(None))) or 0
    try:
        plans.check_total(ctx.db, ctx.workspace.id, "api_keys", active)
    except plans.LimitExceeded as e:
        raise HTTPException(402, {"code": "limit_reached", "feature": "api_keys", "message": str(e)}) from e
    full, prefix, h = new_api_key()
    ctx.db.add(ApiKey(workspace_id=ctx.workspace.id, created_by=ctx.user.id, name=body.name, prefix=prefix, key_hash=h))
    ctx.db.commit()
    return {"key": full, "prefix": prefix, "note": "Copy this key now — it is not shown again."}


@router.delete("/api-keys/{key_id}")
def revoke_key(key_id: int, ctx: Ctx = Depends(get_ctx)):
    ctx.require_role("admin")
    k = ctx.db.get(ApiKey, key_id)
    if not k or k.workspace_id != ctx.workspace.id:
        raise HTTPException(404, "Key not found")
    k.revoked_at = utcnow()
    ctx.db.commit()
    return {"ok": True}
