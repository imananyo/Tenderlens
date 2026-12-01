from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.types import EmailStr

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db, utcnow
from app.core.deps import Ctx, get_ctx
from app.core.security import create_token, decode_token, hash_password, verify_password
from app.core.utils import slugify
from app.models import CompanyProfile, Plan, Subscription, User, Workspace, WorkspaceMember

router = APIRouter(prefix="/api/auth", tags=["auth"])


class SignupIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=200)
    company_name: str = Field(default="", max_length=200)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class RefreshIn(BaseModel):
    refresh_token: str


def _tokens(user: User, ws_id: int | None) -> dict:
    return {"access_token": create_token(user.id, "access", ws_id), "refresh_token": create_token(user.id, "refresh", ws_id), "token_type": "bearer"}


def user_out(db: Session, user: User) -> dict:
    memberships = db.scalars(select(WorkspaceMember).where(WorkspaceMember.user_id == user.id)).all()
    return {
        "id": user.id, "email": user.email, "full_name": user.full_name, "phone": user.phone, "is_platform_admin": user.is_platform_admin,
        "preferences": user.preferences or {},
        "workspaces": [{"id": m.workspace.id, "name": m.workspace.name, "role": m.role,
                        "plan": (m.workspace.subscription.plan.code if m.workspace.subscription else "free")} for m in memberships],
    }


def create_account(db: Session, email: str, password: str, full_name: str, company_name: str, admin: bool = False) -> tuple[User, Workspace]:
    if db.scalar(select(User).where(User.email == email.lower())):
        raise HTTPException(409, "An account with this email already exists")
    user = User(email=email.lower(), full_name=full_name.strip(), password_hash=hash_password(password), is_platform_admin=admin)
    db.add(user)
    db.flush()
    name = company_name.strip() or (f"{full_name.strip()}'s workspace" if full_name.strip() else email.split("@")[0])
    base = slugify(name)[:80]
    slug, i = base, 1
    while db.scalar(select(Workspace.id).where(Workspace.slug == slug)):
        i += 1
        slug = f"{base}-{i}"
    ws = Workspace(name=name, slug=slug, owner_id=user.id)
    db.add(ws)
    db.flush()
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="owner"))
    db.add(CompanyProfile(workspace_id=ws.id, legal_name=company_name.strip()))
    free = db.scalar(select(Plan).where(Plan.code == "free"))
    if free:
        db.add(Subscription(workspace_id=ws.id, plan_id=free.id, status="active", seats=1))
    db.commit()
    return user, ws


@router.post("/signup")
def signup(body: SignupIn, db: Session = Depends(get_db)):
    if not re.search(r"[A-Za-z]", body.password) or not re.search(r"\d", body.password):
        raise HTTPException(422, "Password must contain letters and numbers")
    user, ws = create_account(db, body.email, body.password, body.full_name, body.company_name)
    return {**_tokens(user, ws.id), "user": user_out(db, user)}


@router.post("/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.lower()))
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Incorrect email or password")
    if not user.is_active:
        raise HTTPException(403, "Account disabled")
    user.last_login_at = utcnow()
    db.commit()
    m = db.scalar(select(WorkspaceMember).where(WorkspaceMember.user_id == user.id))
    return {**_tokens(user, m.workspace_id if m else None), "user": user_out(db, user)}


@router.post("/refresh")
def refresh(body: RefreshIn, db: Session = Depends(get_db)):
    try:
        payload = decode_token(body.refresh_token)
    except Exception:
        raise HTTPException(401, "Invalid refresh token") from None
    if payload.get("typ") != "refresh":
        raise HTTPException(401, "Wrong token type")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active:
        raise HTTPException(401, "User not found")
    return _tokens(user, payload.get("ws"))


@router.get("/me")
def me(ctx: Ctx = Depends(get_ctx)):
    out = user_out(ctx.db, ctx.user)
    out["current_workspace"] = {"id": ctx.workspace.id, "name": ctx.workspace.name, "role": ctx.role}
    return out


class MeUpdate(BaseModel):
    full_name: str | None = None
    phone: str | None = None
    preferences: dict | None = None
    current_password: str | None = None
    new_password: str | None = Field(default=None, min_length=8)


@router.patch("/me")
def update_me(body: MeUpdate, ctx: Ctx = Depends(get_ctx)):
    u = ctx.user
    if body.full_name is not None:
        u.full_name = body.full_name.strip()
    if body.phone is not None:
        u.phone = body.phone.strip() or None
    if body.preferences is not None:
        u.preferences = {**(u.preferences or {}), **body.preferences}
    if body.new_password:
        if not body.current_password or not verify_password(body.current_password, u.password_hash):
            raise HTTPException(400, "Current password is incorrect")
        u.password_hash = hash_password(body.new_password)
    ctx.db.commit()
    return user_out(ctx.db, u)
