"""Celery wiring for production (TASK_BACKEND=celery, REDIS_URL set).

Run:  celery -A app.worker.celery_app worker -l info   and   celery -A app.worker.celery_app beat -l info
"""
from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings
from app.worker import jobs

_s = get_settings()
celery = Celery("tenderlens", broker=_s.redis_url or "redis://localhost:6379/0", backend=_s.redis_url or "redis://localhost:6379/0")
celery.conf.update(timezone="Asia/Kolkata", task_acks_late=True, worker_prefetch_multiplier=1, task_default_retry_delay=60)


@celery.task(name="tenderlens.analyse", autoretry_for=(ConnectionError,), retry_backoff=True, max_retries=3)
def analyse_task(report_id: int) -> None:
    jobs.analyse(report_id)


@celery.task(name="tenderlens.ingest", autoretry_for=(ConnectionError,), retry_backoff=True, max_retries=3)
def ingest_task(connector_key: str, limit: int | None = None) -> dict:
    return jobs.ingest(connector_key, limit)


@celery.task(name="tenderlens.daily_alerts")
def daily_alerts_task() -> dict:
    return jobs.daily_alerts()


@celery.task(name="tenderlens.weekly_alerts")
def weekly_alerts_task() -> dict:
    return jobs.weekly_alerts()


@celery.task(name="tenderlens.gem_reconcile")
def gem_reconcile_task() -> dict:
    return jobs.gem_reconcile()


@celery.task(name="tenderlens.import_inbox")
def import_inbox_task() -> dict:
    return jobs.import_inbox()


@celery.task(name="tenderlens.tracking")
def tracking_task() -> dict:
    return jobs.tracking()


celery.conf.beat_schedule = {
    "daily-alerts": {"task": "tenderlens.daily_alerts", "schedule": crontab(minute=0, hour=_s.daily_alert_hour_ist)},
    "weekly-alerts": {"task": "tenderlens.weekly_alerts", "schedule": crontab(minute=5, hour=_s.daily_alert_hour_ist, day_of_week="mon")},
    "tracking": {"task": "tenderlens.tracking", "schedule": crontab(minute=0)},
    "gem-reconcile": {"task": "tenderlens.gem_reconcile", "schedule": crontab(minute=30, hour=1)},
    "import-inbox": {"task": "tenderlens.import_inbox", "schedule": 600},
}


def _ingest_schedule() -> dict:
    from app.ingestion.registry import connectors

    out = {}
    for key, c in connectors().items():
        if c.info.enabled and c.info.schedule_minutes:
            out[f"ingest-{key}"] = {"task": "tenderlens.ingest", "schedule": c.info.schedule_minutes * 60, "args": (key,)}
    return out


celery.conf.beat_schedule.update(_ingest_schedule())
