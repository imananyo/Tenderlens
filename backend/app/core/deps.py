from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db, utcnow
from app.core.security import decode_token, hash_api_key
from app.models import ApiKey, User, Workspace, WorkspaceMember
from app.services import plans

ROLE_RANK = {"viewer": 0, "analyst": 1, "admin": 2, "owner": 3}


@dataclass
class Ctx:
    user: User
    workspace: Workspace
    role: str
    db: Session

    def require_role(self, minimum: str) -> None:
        if ROLE_RANK.get(self.role, -1) < ROLE_RANK[minimum]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires {minimum} role")

    def meter(self, feature: str, quantity: int = 1, meta: dict | None = None) -> None:
        try:
            plans.check_and_record(self.db, self.workspace.id, self.user.id, feature, quantity, meta)
        except plans.LimitExceeded as e:
            raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED, {"code": "limit_reached", "feature": e.feature,
                                                                   "limit": e.limit, "used": e.used, "message": str(e)}) from e


def _resolve_membership(db: Session, user: User, ws_header: str | None) -> tuple[Workspace, str]:
    q = select(WorkspaceMember).where(WorkspaceMember.user_id == user.id)
    if ws_header and ws_header.isdigit():
        q = q.where(WorkspaceMember.workspace_id == int(ws_header))
    m = db.scalars(q.order_by(WorkspaceMember.id)).first()
    if m is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No workspace membership")
    return m.workspace, m.role


def _user_from_bearer(db: Session, authorization: str | None) -> User | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = decode_token(token)
    except Exception:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token") from None
    if payload.get("typ") != "access":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong token type")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found")
    return user


def get_ctx(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
    x_workspace: str | None = Header(default=None),
) -> Ctx:
    user = _user_from_bearer(db, authorization)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required")
    ws, role = _resolve_membership(db, user, x_workspace)
    return Ctx(user=user, workspace=ws, role=role, db=db)


def get_optional_ctx(
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
    x_workspace: str | None = Header(default=None),
) -> Ctx | None:
    if not authorization:
        return None
    try:
        return get_ctx(db, authorization, x_workspace)
    except HTTPException:
        return None


def require_admin(ctx: Ctx = Depends(get_ctx)) -> Ctx:
    if not ctx.user.is_platform_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Platform admin only")
    return ctx


def get_api_key_ctx(db: Session = Depends(get_db), x_api_key: str | None = Header(default=None)) -> Ctx:
    if not x_api_key:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "X-API-Key header required")
    key = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_api_key(x_api_key), ApiKey.revoked_at.is_(None)))
    if key is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid API key")
    key.last_used_at = utcnow()
    db.commit()
    ws = db.get(Workspace, key.workspace_id)
    user = db.get(User, key.created_by) if key.created_by else None
    if ws is None or user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "API key owner missing")
    return Ctx(user=user, workspace=ws, role="viewer", db=db)
