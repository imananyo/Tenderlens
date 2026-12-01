"""GeM connector against a recorded-shape response — no network."""
import json
from datetime import datetime

import httpx

from app.ingestion.connectors.gem import GemConnector, guess_state

PAGE = '<script>var x = {"csrf_bd_gem_nk": "3e6f51978e94976ece28dae0b9b27238"};</script>'


def doc(i, bid_type=1, start="2026-11-28T10:00:00Z", end="2099-12-10T15:00:00Z", **kw):
    d = {"id": str(i), "b_id": [i], "b_bid_number": [f"GEM/2026/B/{i}"], "b_category_name": ["LED Street Light, Poles"],
         "b_total_quantity": [200], "b_bid_type": [bid_type], "b_eval_type": [0], "final_start_date_sort": [start],
         "final_end_date_sort": [end], "ba_official_details_minName": ["Ministry of Defence"],
         "ba_official_details_deptName": ["Department of Military Affairs"], "is_rc_bid": [0], "ba_is_global_tendering": [0]}
    d.update(kw)
    return d


def make(pages, calls):
    def handler(req: httpx.Request):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /resources/\n")
        if req.url.path == "/all-bids":
            return httpx.Response(200, text=PAGE)
        body = dict(x.split("=", 1) for x in req.content.decode().split("&"))
        assert body["csrf_bd_gem_nk"] == "3e6f51978e94976ece28dae0b9b27238"
        page = json.loads(httpx.QueryParams(req.content.decode())["payload"])["page"]
        calls.append(page)
        docs = pages[page - 1] if page <= len(pages) else []
        total = sum(len(p) for p in pages)
        return httpx.Response(200, json={"code": 200, "response": {"response": {"numFound": total, "start": (page - 1) * 10, "docs": docs}}})
    return GemConnector(delay=0, client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_fetch_all_pages_and_normalize():
    calls = []
    c = make([[doc(i) for i in range(1, 11)], [doc(11, bid_type=2), doc(12, ba_official_details_deptName=["Forest and Environment Department Odisha"], ba_official_details_minName=[])]], calls)
    recs = list(c.fetch())
    assert len(recs) == 12 and calls == [1, 2]
    t = c.normalize(recs[0])
    assert t.source_portal == "gem" and t.source_tender_id == "GEM/2026/B/1" and t.status == "active"
    assert t.source_url == "https://bidplus.gem.gov.in/showbidDocument/1" and t.documents[0].url == t.source_url
    assert t.organisation == "Department of Military Affairs" and t.parent_organisation == "Ministry of Defence"
    assert t.published_date == datetime(2026, 11, 28, 10, 0)
    ra = c.normalize(recs[10])
    assert ra.tender_type == "reverse_auction" and ra.source_url.endswith("/showradocumentPdf/11")
    assert c.normalize(recs[11]).state == "Odisha"


def test_incremental_stops_at_since():
    calls = []
    old = [doc(i, start="2026-01-01T00:00:00Z") for i in range(20, 30)]
    c = make([[doc(1)], old, [doc(99)]], calls)
    recs = list(c.fetch(since=datetime(2026, 11, 1)))
    assert [r.source_id for r in recs] == ["GEM/2026/B/1"] and calls == [1, 2]


def test_guess_state():
    assert guess_state("PWD Tamil Nadu") == "Tamil Nadu" and guess_state("Ministry of Railways") is None


def test_cancelled_mode_marks_bids_cancelled():
    calls = []
    c = make([[doc(1)]], calls)
    c2 = GemConnector(delay=0, client=c.client, status_type="cancelled_bids")
    recs = list(c2.fetch())
    t = c2.normalize(recs[0])
    assert t.status == "cancelled" and c2.info.key == "gem_cancelled" and t.source_portal == "gem"


def test_ist_closing_and_extension_tracked():
    """An Indian tender closing 2h from now (IST) stays active; a re-read with an extended deadline is recorded."""
    from datetime import timedelta

    from sqlalchemy import select

    from app.core.db import SessionLocal, ist_now, utcnow
    from app.ingestion.runner import run_connector
    from app.models import Tender, TenderChange
    from app.services.alerts import refresh_statuses

    close = (ist_now() + timedelta(hours=2)).replace(microsecond=0)
    assert close > utcnow() + timedelta(hours=5)  # i.e. naive UTC comparison would have been wrong
    calls = []
    first = make([[doc(777001, end=close.strftime("%Y-%m-%dT%H:%M:%SZ"))]], calls)
    db = SessionLocal()
    try:
        run_connector(db, first)
        refresh_statuses(db)
        t = db.scalar(select(Tender).where(Tender.source_tender_id == "GEM/2026/B/777001"))
        assert t.status == "active"
        later = (close + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
        run = run_connector(db, make([[doc(777001, end=later)]], []))
        assert run.updated == 1
        db.refresh(t)
        ch = db.scalars(select(TenderChange).where(TenderChange.tender_id == t.id, TenderChange.field == "closing_date")).all()
        assert ch and t.closing_date == close + timedelta(days=7)
    finally:
        db.close()


def test_source_lock_is_exclusive():
    from app.worker.jobs import source_lock

    with source_lock("unit-test") as a:
        assert a
        with source_lock("unit-test") as b:
            assert not b
    with source_lock("unit-test") as c:
        assert c


def test_same_portal_lookalike_bids_are_not_dropped_as_duplicates():
    from app.core.db import SessionLocal
    from app.ingestion.runner import run_connector

    same = dict(end="2099-11-30T21:00:00Z", b_category_name=["Washing Machine Fully Automatic"])
    db = SessionLocal()
    try:
        run = run_connector(db, make([[doc(880001, **same), doc(880002, **same)]], []))
        assert run.inserted == 2 and run.duplicates == 0
    finally:
        db.close()


def test_lock_left_by_dead_process_is_taken_over():
    from app.core.config import get_settings
    from app.worker.jobs import source_lock

    path = get_settings().data_dir / ".lock-dead-holder"
    path.write_text("999999")  # a PID that is not running
    with source_lock("dead-holder") as ok:
        assert ok


def test_orphaned_runs_marked_interrupted():
    from app.core.db import SessionLocal, utcnow
    from app.ingestion.runner import close_orphaned_runs
    from app.models import IngestionRun

    db = SessionLocal()
    try:
        run = IngestionRun(connector="gem", started_at=utcnow(), status="running", params={"pid": 999999})
        db.add(run)
        db.commit()
        assert close_orphaned_runs(db) >= 1
        db.refresh(run)
        assert run.status == "interrupted"
    finally:
        db.close()
