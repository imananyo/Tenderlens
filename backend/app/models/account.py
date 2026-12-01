from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, utcnow


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class User(TimestampMixin, Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    phone: Mapped[str | None] = mapped_column(String(40))
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)

    memberships: Mapped[list[WorkspaceMember]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Workspace(TimestampMixin, Base):
    """A customer organisation (multi-user account)."""

    __tablename__ = "workspaces"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    members: Mapped[list[WorkspaceMember]] = relationship(back_populates="workspace", cascade="all, delete-orphan")
    company_profile: Mapped[CompanyProfile | None] = relationship(back_populates="workspace", uselist=False, cascade="all, delete-orphan")
    subscription: Mapped[Subscription | None] = relationship(back_populates="workspace", uselist=False, cascade="all, delete-orphan")


ROLES = ("owner", "admin", "analyst", "viewer")


class WorkspaceMember(TimestampMixin, Base):
    __tablename__ = "workspace_members"
    __table_args__ = (UniqueConstraint("workspace_id", "user_id", name="uq_member"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20), default="analyst")

    workspace: Mapped[Workspace] = relationship(back_populates="members")
    user: Mapped[User] = relationship(back_populates="memberships")


class CompanyProfile(TimestampMixin, Base):
    """The bidding company's facts, used by bid-readiness checks."""

    __tablename__ = "company_profiles"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True)
    legal_name: Mapped[str] = mapped_column(String(255), default="")
    gstin: Mapped[str | None] = mapped_column(String(20))
    pan: Mapped[str | None] = mapped_column(String(12))
    msme_udyam: Mapped[str | None] = mapped_column(String(40))
    is_msme: Mapped[bool] = mapped_column(Boolean, default=False)
    is_startup: Mapped[bool] = mapped_column(Boolean, default=False)
    incorporation_year: Mapped[int | None] = mapped_column(Integer)
    annual_turnover_inr: Mapped[float | None] = mapped_column(Float)  # latest FY
    avg_turnover_3y_inr: Mapped[float | None] = mapped_column(Float)
    net_worth_inr: Mapped[float | None] = mapped_column(Float)
    largest_similar_work_inr: Mapped[float | None] = mapped_column(Float)
    years_experience: Mapped[int | None] = mapped_column(Integer)
    certifications: Mapped[list] = mapped_column(JSON, default=list)  # ["ISO 9001", "BIS", ...]
    registrations: Mapped[list] = mapped_column(JSON, default=list)  # ["GST", "PAN", "EPF", "Class A contractor"]
    available_documents: Mapped[list] = mapped_column(JSON, default=list)
    states: Mapped[list] = mapped_column(JSON, default=list)
    categories: Mapped[list] = mapped_column(JSON, default=list)
    keywords: Mapped[list] = mapped_column(JSON, default=list)

    workspace: Mapped[Workspace] = relationship(back_populates="company_profile")


class Plan(TimestampMixin, Base):
    __tablename__ = "plans"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)  # free, pro, enterprise, enterprise_plus
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Text, default="")
    price_inr_year: Mapped[int] = mapped_column(Integer, default=0)
    gst_percent: Mapped[float] = mapped_column(Float, default=18.0)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_highlighted: Mapped[bool] = mapped_column(Boolean, default=False)

    features: Mapped[list[PlanFeature]] = relationship(back_populates="plan", cascade="all, delete-orphan")


class PlanFeature(Base):
    """Configurable limit per plan. limit_value None = unlimited, 0 = not included."""

    __tablename__ = "plan_features"
    __table_args__ = (UniqueConstraint("plan_id", "feature", name="uq_plan_feature"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id", ondelete="CASCADE"), index=True)
    feature: Mapped[str] = mapped_column(String(60))
    label: Mapped[str] = mapped_column(String(120), default="")
    limit_value: Mapped[int | None] = mapped_column(Integer)
    period: Mapped[str] = mapped_column(String(10), default="month")  # month | total

    plan: Mapped[Plan] = relationship(back_populates="features")


class Subscription(TimestampMixin, Base):
    __tablename__ = "subscriptions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"))
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | past_due | cancelled
    current_period_start: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    current_period_end: Mapped[datetime | None] = mapped_column(DateTime)
    seats: Mapped[int] = mapped_column(Integer, default=1)

    workspace: Mapped[Workspace] = relationship(back_populates="subscription")
    plan: Mapped[Plan] = relationship()


class Payment(TimestampMixin, Base):
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"))
    gateway: Mapped[str] = mapped_column(String(30), default="sandbox")
    gateway_order_id: Mapped[str] = mapped_column(String(80), unique=True)
    gateway_payment_id: Mapped[str | None] = mapped_column(String(80))
    amount_inr: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="created")  # created | paid | failed
    raw: Mapped[dict] = mapped_column(JSON, default=dict)


class UsageEvent(Base):
    __tablename__ = "usage_events"
    __table_args__ = (Index("ix_usage_ws_feature_time", "workspace_id", "feature", "created_at"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    feature: Mapped[str] = mapped_column(String(60))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ApiKey(TimestampMixin, Base):
    __tablename__ = "api_keys"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(120))
    prefix: Mapped[str] = mapped_column(String(16), index=True)
    key_hash: Mapped[str] = mapped_column(String(128), unique=True)
    scopes: Mapped[list] = mapped_column(JSON, default=lambda: ["tenders:read"])
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
