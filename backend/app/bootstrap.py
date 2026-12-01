"""Database setup and seeding: migrations, plans, portals, admin user, demo data."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import Base, SessionLocal, get_engine
from app.core.logging import log

logger = logging.getLogger("tenderlens.bootstrap")
BACKEND_DIR = Path(__file__).resolve().parent.parent


def migrate() -> None:
    """Apply Alembic migrations (falls back to create_all for throwaway test databases)."""
    s = get_settings()
    if s.environment == "test":
        import app.models  # noqa: F401

        Base.metadata.create_all(get_engine())
        return
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", s.sqlalchemy_url)
    cfg.attributes["skip_logging"] = True  # keep our JSON logging configuration
    command.upgrade(cfg, "head")


def seed(demo: bool | None = None, demo_count: int | None = None) -> dict:
    from app.ingestion.connectors.synthetic import SyntheticConnector
    from app.ingestion.registry import seed_portals
    from app.ingestion.runner import run_connector
    from app.models import Tender, User
    from app.services.plans import seed_plans

    s = get_settings()
    db = SessionLocal()
    out = {}
    try:
        seed_plans(db)
        seed_portals(db)
        admin_email = os.environ.get("ADMIN_EMAIL", "admin@tenderlens.local")
        if not db.scalar(select(User).where(User.is_platform_admin.is_(True))):
            from app.api.auth import create_account
            from app.models import Plan, Subscription

            pw = os.environ.get("ADMIN_PASSWORD", "Admin@12345")
            user, ws = create_account(db, admin_email, pw, "Platform Admin", "Tenderlens Admin", admin=True)
            ent = db.scalar(select(Plan).where(Plan.code == "enterprise_plus"))
            sub = db.scalar(select(Subscription).where(Subscription.workspace_id == ws.id))
            if ent and sub:
                sub.plan_id = ent.id
                db.commit()
            out["admin"] = admin_email
        want_demo = s.seed_demo_data if demo is None else demo
        if want_demo and not db.scalar(select(func.count(Tender.id)).where(Tender.data_origin == "synthetic")):
            run = run_connector(db, SyntheticConnector(count=demo_count or int(os.environ.get("DEMO_COUNT", "3000")), global_count=150))
            out["demo"] = run.message
        return out
    finally:
        db.close()


def init(demo: bool | None = None) -> dict:
    migrate()
    res = seed(demo)
    log(logger, "bootstrap complete", **{k: str(v) for k, v in res.items()})
    return res


if __name__ == "__main__":  # python -m app.bootstrap
    from app.core.logging import setup_logging

    setup_logging()
    print(init())
