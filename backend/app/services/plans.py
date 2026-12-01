"""Plan catalogue defaults + usage metering.

Limits live in the `plan_features` table; the values below are only the seed defaults.
`limit_value` None = unlimited, 0 = not included.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.models import Plan, PlanFeature, Subscription, UsageEvent, Workspace

FEATURES: dict[str, tuple[str, str]] = {
    # key: (label, period)
    "ai_analysis": ("AI document analyses", "month"),
    "competitor_lookups": ("Competitor profile views", "month"),
    "analytics_reports": ("Analytics reports", "month"),
    "exports": ("Excel / CSV exports", "month"),
    "export_rows": ("Rows per export", "total"),
    "alerts": ("Active alerts", "total"),
    "saved_searches": ("Saved searches", "total"),
    "assistant_messages": ("AI assistant questions", "month"),
    "seats": ("Team members", "total"),
    "api_keys": ("API keys", "total"),
    "global_tenders": ("Global tenders", "total"),
}

DEFAULT_PLANS = [
    {
        "code": "free", "name": "Free", "price": 0, "sort": 0, "highlight": False,
        "description": "Search Indian tenders, daily alerts and a taste of AI analysis.",
        "limits": {"ai_analysis": 2, "competitor_lookups": 5, "analytics_reports": 3, "exports": 5, "export_rows": 100,
                   "alerts": 2, "saved_searches": 5, "assistant_messages": 25, "seats": 1, "api_keys": 0, "global_tenders": None},
    },
    {
        "code": "pro", "name": "Pro", "price": 3999, "sort": 1, "highlight": False,
        "description": "For individual bid managers who need document analysis and competitor checks.",
        "limits": {"ai_analysis": 15, "competitor_lookups": 40, "analytics_reports": 40, "exports": 60, "export_rows": 2000,
                   "alerts": 15, "saved_searches": 50, "assistant_messages": 400, "seats": 1, "api_keys": 0, "global_tenders": None},
    },
    {
        "code": "enterprise", "name": "Enterprise", "price": 11999, "sort": 2, "highlight": True,
        "description": "For bid teams: shared workspace, analytics without limits and API access.",
        "limits": {"ai_analysis": 60, "competitor_lookups": 200, "analytics_reports": None, "exports": 400, "export_rows": 10000,
                   "alerts": 60, "saved_searches": None, "assistant_messages": 2500, "seats": 5, "api_keys": 2, "global_tenders": None},
    },
    {
        "code": "enterprise_plus", "name": "Enterprise Plus", "price": 24999, "sort": 3, "highlight": False,
        "description": "High-volume teams: 4x Enterprise limits and more seats.",
        "limits": {"ai_analysis": 240, "competitor_lookups": 800, "analytics_reports": None, "exports": None, "export_rows": 50000,
                   "alerts": 250, "saved_searches": None, "assistant_messages": None, "seats": 20, "api_keys": 10, "global_tenders": None},
    },
]


def seed_plans(db: Session) -> None:
    for p in DEFAULT_PLANS:
        plan = db.scalar(select(Plan).where(Plan.code == p["code"]))
        if plan is None:
            plan = Plan(code=p["code"], name=p["name"], description=p["description"], price_inr_year=p["price"],
                        sort_order=p["sort"], is_highlighted=p["highlight"])
            db.add(plan)
            db.flush()
        existing = {f.feature for f in plan.features}
        for key, limit in p["limits"].items():
            if key not in existing:
                label, period = FEATURES[key]
                db.add(PlanFeature(plan_id=plan.id, feature=key, label=label, limit_value=limit, period=period))
    db.commit()


def workspace_plan(db: Session, workspace_id: int) -> Plan:
    sub = db.scalar(select(Subscription).where(Subscription.workspace_id == workspace_id))
    if sub and sub.status == "active":
        return sub.plan
    plan = db.scalar(select(Plan).where(Plan.code == "free"))
    assert plan is not None, "plans not seeded"
    return plan


def unlimited_workspace(db: Session, workspace_id: int) -> bool:
    """Quotas are off for the whole install (ENFORCE_PLAN_LIMITS=false) or for workspaces owned by a platform admin."""
    from app.core.config import get_settings
    from app.models import User, Workspace

    if not get_settings().enforce_plan_limits:
        return True
    return bool(db.scalar(select(User.is_platform_admin).join(Workspace, Workspace.owner_id == User.id).where(Workspace.id == workspace_id)))


def feature_limit(db: Session, workspace_id: int, feature: str) -> tuple[int | None, str]:
    plan = workspace_plan(db, workspace_id)
    if unlimited_workspace(db, workspace_id):
        pf = db.scalar(select(PlanFeature).where(PlanFeature.plan_id == plan.id, PlanFeature.feature == feature))
        return None, (pf.period if pf else "month")
    pf = db.scalar(select(PlanFeature).where(PlanFeature.plan_id == plan.id, PlanFeature.feature == feature))
    if pf is None:
        return 0, "month"
    return pf.limit_value, pf.period


def _period_start(now: datetime) -> datetime:
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def usage_count(db: Session, workspace_id: int, feature: str) -> int:
    start = _period_start(utcnow())
    total = db.scalar(
        select(func.coalesce(func.sum(UsageEvent.quantity), 0)).where(
            UsageEvent.workspace_id == workspace_id, UsageEvent.feature == feature, UsageEvent.created_at >= start
        )
    )
    return int(total or 0)


class LimitExceeded(Exception):
    def __init__(self, feature: str, limit: int, used: int):
        self.feature, self.limit, self.used = feature, limit, used
        super().__init__(f"Plan limit reached for {FEATURES.get(feature, (feature,))[0]}: {used}/{limit}")


def check_and_record(db: Session, workspace_id: int, user_id: int | None, feature: str, quantity: int = 1, meta: dict | None = None) -> None:
    limit, period = feature_limit(db, workspace_id, feature)
    if period == "month" and limit is not None:
        used = usage_count(db, workspace_id, feature)
        if used + quantity > limit:
            raise LimitExceeded(feature, limit, used)
    db.add(UsageEvent(workspace_id=workspace_id, user_id=user_id, feature=feature, quantity=quantity, meta=meta or {}))
    db.commit()


def check_total(db: Session, workspace_id: int, feature: str, current_count: int) -> None:
    limit, _ = feature_limit(db, workspace_id, feature)
    if limit is not None and current_count >= limit:
        raise LimitExceeded(feature, limit, current_count)


def usage_summary(db: Session, ws: Workspace) -> dict:
    plan = workspace_plan(db, ws.id)
    unlimited = unlimited_workspace(db, ws.id)
    out = []
    for pf in sorted(plan.features, key=lambda f: list(FEATURES).index(f.feature) if f.feature in FEATURES else 99):
        used = usage_count(db, ws.id, pf.feature) if pf.period == "month" else None
        limit = None if unlimited and isinstance(pf.limit_value, int) else pf.limit_value
        out.append({"feature": pf.feature, "label": pf.label, "limit": limit, "period": pf.period, "used": used})
    return {"plan": {"code": plan.code, "name": plan.name}, "features": out, "unlimited": unlimited}
