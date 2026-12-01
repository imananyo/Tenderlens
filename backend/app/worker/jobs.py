"""Job functions shared by the in-process scheduler and Celery tasks."""
from __future__ import annotations

import logging
import os
import threading
import time
from contextlib import contextmanager
from datetime import timedelta

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal, utcnow
from app.core.logging import log
from app.ingestion.registry import connectors
from app.ingestion.runner import run_connector
from app.models import SourceFreshness
from app.services import alerts

logger = logging.getLogger("tenderlens.jobs")
LOCK_STALE_S = 6 * 3600


@contextmanager
def source_lock(name: str):
    """Cross-process lock (a file in the data dir) so two runs never write the same source at once.

    Yields True when acquired, False when another run holds it. Locks older than 6 hours are treated as
    abandoned (crashed process) and taken over.
    """
    from app.core.utils import pid_alive

    path = get_settings().data_dir / f".lock-{name}"
    try:
        if path.exists():
            try:
                holder = int(path.read_text().strip() or 0)
            except (OSError, ValueError):
                holder = 0
            if not pid_alive(holder) or time.time() - path.stat().st_mtime > LOCK_STALE_S:
                path.unlink(missing_ok=True)  # holder crashed or was stopped: take over
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        yield False
        return
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield True
    finally:
        path.unlink(missing_ok=True)


def ingest(connector_key: str, limit: int | None = None) -> dict:
    if connector_key == "gem_results":
        return gem_results(max_results=limit or 1200)
    if connector_key == "gem":
        with source_lock("gem") as ok:
            if not ok:
                log(logger, "skipped: GeM reconcile/backfill in progress", connector="gem")
                return {"skipped": "GeM reconcile in progress"}
            return _ingest(connector_key, limit)
    return _ingest(connector_key, limit)


def gem_reconcile(max_pages: int = 6000, cancelled_pages: int = 300) -> dict:
    """Daily full re-read of GeM.

    1. Walk every ongoing bid: catches deadline extensions and other edits to bids we already hold
       (the runner records each changed field in tender_changes).
    2. Walk GeM's Cancelled Bids/RA list (most recent first) and mark those bids cancelled.
    """
    from app.ingestion.connectors.gem import GemConnector

    with source_lock("gem") as ok:
        if not ok:
            return {"skipped": "another GeM run holds the lock"}
        db = SessionLocal()
        try:
            full = run_connector(db, GemConnector(max_pages=max_pages), since=None, on_new=alerts.match_new)
            canc = run_connector(db, GemConnector(max_pages=cancelled_pages, status_type="cancelled_bids"), since=None)
            out = {"ongoing": full.message, "cancelled": canc.message}
            log(logger, "gem reconcile finished", **out)
            return out
        finally:
            db.close()


def gem_results(max_results: int = 1200, days_back: int = 120) -> dict:
    """Read GeM bid results (sellers, offered prices, L1, award) for bids that closed recently.

    Bids whose result stage we already hold are skipped, so each run only fetches new or advanced results.
    """
    from app.ingestion.connectors.gem_results import GemResultsConnector
    from app.models import Portal, Tender, TenderResult

    with source_lock("gem_results") as ok:
        if not ok:
            return {"skipped": "another GeM results run holds the lock"}
        db = SessionLocal()
        try:
            known = dict(db.execute(select(Tender.source_tender_id, TenderResult.stage).join(TenderResult, TenderResult.tender_id == Tender.id)
                                    .join(Portal, Portal.id == Tender.portal_id).where(Portal.code == "gem")).all())
            run = run_connector(db, GemResultsConnector(max_results=max_results, days_back=days_back, known=known))
            return {"run_id": run.id, "status": run.status, "message": run.message}
        finally:
            db.close()


def gem_emd(max_bids: int = 1000) -> dict:
    """Read EMD from the bid PDFs of open GeM bids not checked yet (GeM's listing has no EMD field)."""
    from app.services.emd import fill_gem_emd

    with source_lock("gem_emd") as ok:
        if not ok:
            return {"skipped": "another GeM EMD run holds the lock"}
        return fill_gem_emd(max_bids=max_bids)


IMPORT_TYPES = {".csv", ".xlsx", ".xls", ".html", ".htm"}


def import_inbox() -> dict:
    """Import files dropped into <data_dir>/imports/<portal code>/ (e.g. imports/ireps/tenders.xlsx).

    Each file is imported once, then moved to done/ (or failed/ with the error beside it). The folder name sets
    the portal, so imported IREPS rows are filed under IREPS with its official site as the source link.
    """
    from app.ingestion.connectors.file_import import FileImportConnector

    root = get_settings().data_dir / "imports"
    root.mkdir(parents=True, exist_ok=True)
    for code in ("ireps", "mahatenders", "cppp", "gem", "import"):
        (root / code).mkdir(exist_ok=True)
    out: dict[str, str] = {}
    with source_lock("import_inbox") as ok:
        if not ok:
            return {"skipped": "import already running"}
        for folder in sorted(p for p in root.iterdir() if p.is_dir()):
            for f in sorted(folder.iterdir()):
                if not f.is_file() or f.suffix.lower() not in IMPORT_TYPES:
                    continue
                stamp = utcnow().strftime("%Y%m%d-%H%M%S")
                db = SessionLocal()
                try:
                    run = run_connector(db, FileImportConnector(f, portal=folder.name), max_attempts=1, on_new=alerts.match_new)
                    dest = folder / ("done" if run.status in ("success", "partial") else "failed")
                    out[f"{folder.name}/{f.name}"] = f"{run.status}: {run.message}"
                except Exception as e:
                    dest = folder / "failed"
                    out[f"{folder.name}/{f.name}"] = f"error: {e}"
                    (folder / "failed").mkdir(exist_ok=True)
                    (folder / "failed" / f"{stamp}-{f.name}.error.txt").write_text(repr(e), encoding="utf-8")
                finally:
                    db.close()
                dest.mkdir(exist_ok=True)
                f.replace(dest / f"{stamp}-{f.name}")
    if out:
        log(logger, "import inbox processed", files=len(out))
    return out


def _ingest(connector_key: str, limit: int | None = None) -> dict:
    db = SessionLocal()
    try:
        conn = connectors().get(connector_key)
        if conn is None:
            return {"error": f"unknown connector {connector_key}"}
        if not conn.info.enabled:
            return {"error": f"{connector_key} disabled: {conn.info.notes}"}
        fr = db.scalar(select(SourceFreshness).where(SourceFreshness.connector == connector_key))
        since = (fr.last_success_at - timedelta(days=2)) if fr and fr.last_success_at else None
        run = run_connector(db, conn, since=since, limit=limit, on_new=alerts.match_new)
        return {"run_id": run.id, "status": run.status, "message": run.message}
    finally:
        db.close()


def daily_alerts() -> dict:
    db = SessionLocal()
    try:
        return alerts.run_digests(db, "daily")
    finally:
        db.close()


def weekly_alerts() -> dict:
    db = SessionLocal()
    try:
        return alerts.run_digests(db, "weekly")
    finally:
        db.close()


def tracking() -> dict:
    db = SessionLocal()
    try:
        closed = alerts.refresh_statuses(db)
        reminders = alerts.deadline_reminders(db)
        changes = alerts.status_monitor(db)
        return {"closed": closed, "reminders": reminders, "status_changes": changes}
    finally:
        db.close()


def analyse(report_id: int) -> None:
    from app.ai.pipeline import run_analysis

    run_analysis(report_id)


def enqueue_analysis(report_id: int) -> str:
    s = get_settings()
    if s.task_backend == "celery":
        from app.worker.celery_app import analyse_task

        analyse_task.delay(report_id)
        return "celery"
    if s.environment == "test":
        analyse(report_id)
        return "sync"
    threading.Thread(target=analyse, args=(report_id,), daemon=True, name=f"analysis-{report_id}").start()
    return "thread"


def enqueue_ingest(connector_key: str, limit: int | None = None) -> str:
    s = get_settings()
    if s.task_backend == "celery":
        from app.worker.celery_app import ingest_task

        ingest_task.delay(connector_key, limit)
        return "celery"
    if s.environment == "test":
        ingest(connector_key, limit)
        return "sync"
    threading.Thread(target=ingest, args=(connector_key, limit), daemon=True, name=f"ingest-{connector_key}").start()
    return "thread"


_scheduler = None


def start_scheduler() -> None:
    """In-process scheduler used when Celery/Redis is not configured."""
    global _scheduler
    s = get_settings()
    if _scheduler is not None or not s.scheduler_enabled or s.task_backend == "celery" or s.environment == "test":
        return
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger

    from app.ingestion.runner import close_orphaned_runs

    db = SessionLocal()
    try:
        n = close_orphaned_runs(db)
        if n:
            log(logger, "marked orphaned ingestion runs as interrupted", count=n)
    except Exception as e:  # housekeeping must never stop the API from starting
        db.rollback()
        log(logger, "orphaned-run cleanup skipped", logging.WARNING, error=str(e))
    finally:
        db.close()
    sch = BackgroundScheduler(timezone="Asia/Kolkata")
    # every enabled live source on its own interval, start times staggered so portals are not hit together
    for n, (key, conn) in enumerate(k for k in connectors().items() if k[1].info.enabled and k[1].info.schedule_minutes):
        sch.add_job(ingest, "interval", minutes=conn.info.schedule_minutes, args=[key], id=f"ingest-{key}",
                    next_run_time=_ist_now() + timedelta(minutes=2 + n), max_instances=1, coalesce=True)
    if "gem" in connectors() and connectors()["gem"].info.enabled:
        sch.add_job(gem_reconcile, CronTrigger(hour=1, minute=30), id="gem-reconcile", max_instances=1, coalesce=True)
        sch.add_job(gem_emd, "interval", minutes=60, id="gem-emd", next_run_time=_ist_now() + timedelta(minutes=5),
                    max_instances=1, coalesce=True)
    sch.add_job(import_inbox, "interval", minutes=10, id="import-inbox", next_run_time=_ist_now() + timedelta(minutes=1),
                max_instances=1, coalesce=True)
    sch.add_job(daily_alerts, CronTrigger(hour=s.daily_alert_hour_ist, minute=0), id="daily-alerts", max_instances=1, coalesce=True)
    sch.add_job(weekly_alerts, CronTrigger(day_of_week="mon", hour=s.daily_alert_hour_ist, minute=5), id="weekly-alerts", max_instances=1)
    sch.add_job(tracking, "interval", minutes=60, id="tracking", next_run_time=_ist_now() + timedelta(minutes=1), max_instances=1, coalesce=True)
    sch.start()
    _scheduler = sch
    log(logger, "scheduler started", jobs=[j.id for j in sch.get_jobs()])


def scheduler_status() -> list[dict]:
    if _scheduler is None:
        return []
    return [{"id": j.id, "next_run": j.next_run_time.isoformat() if j.next_run_time else None} for j in _scheduler.get_jobs()]


def _ist_now():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo("Asia/Kolkata"))
