import io
from datetime import datetime, timedelta

from sqlalchemy import select

from app.ingestion.base import BaseConnector, ConnectorInfo, RawRecord, TenderIn
from app.ingestion.connectors.file_import import FileImportConnector
from app.ingestion.connectors.worldbank import WorldBankConnector
from app.ingestion.runner import run_connector
from app.models import IngestionError, Tender, TenderChange


class ListConnector(BaseConnector):
    def __init__(self, records, fail_times=0):
        self.records, self.fail_times, self.calls = records, fail_times, 0
        self.info = ConnectorInfo(key="testsrc", name="Test source", official_source="test", access_method="test")

    def fetch(self, since=None, limit=None):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ConnectionError("temporary outage")
        for r in self.records:
            yield RawRecord(source_id=r["source_tender_id"], payload=r)

    def normalize(self, raw):
        return TenderIn(**raw.payload)


def rec(i, **kw):
    base = dict(source_portal="testportal", source_tender_id=f"T-{i}", title=f"Supply of test widgets batch {i}", organisation="Test Department",
                state="Kerala", estimated_value=100000 + i, published_date=datetime(2026, 1, 1), closing_date=datetime(2099, 1, 10, 15, 0),
                data_origin="verified", source_url="https://example.org/t")
    base.update(kw)
    return base


def test_insert_unchanged_update_and_change_log(db):
    r1 = run_connector(db, ListConnector([rec(1), rec(2)]))
    assert r1.inserted == 2 and r1.status == "success"
    r2 = run_connector(db, ListConnector([rec(1), rec(2)]))
    assert r2.unchanged == 2
    r3 = run_connector(db, ListConnector([rec(1, closing_date=datetime(2099, 1, 20, 15, 0), title="Supply of test widgets batch 1 (revised)")]))
    assert r3.updated == 1
    t = db.scalar(select(Tender).where(Tender.source_tender_id == "T-1"))
    fields = {c.field for c in db.scalars(select(TenderChange).where(TenderChange.tender_id == t.id)).all()}
    assert {"closing_date", "title"} <= fields
    assert t.public_id.startswith("TL-")


def test_duplicate_detection_across_sources(db):
    a = rec(50, source_portal="portal-a")
    b = rec(50, source_portal="portal-b", source_tender_id="OTHER-50")
    r = run_connector(db, ListConnector([a, b]))
    assert r.inserted == 1 and r.duplicates == 1


def test_validation_errors_logged(db):
    bad = rec(60, title="x")
    worse = rec(61, published_date=datetime(2026, 5, 1), closing_date=datetime(2026, 4, 1))
    r = run_connector(db, ListConnector([bad, worse, rec(62)]))
    assert r.inserted == 1 and r.failed == 2 and r.status == "partial"
    errs = db.scalars(select(IngestionError).where(IngestionError.run_id == r.id)).all()
    assert {e.stage for e in errs} == {"validate"}


def test_retry_then_success(db, monkeypatch):
    import app.ingestion.runner as runner

    monkeypatch.setattr(runner.time, "sleep", lambda s: None)
    c = ListConnector([rec(70)], fail_times=2)
    r = run_connector(db, c)
    assert r.attempts == 3 and r.inserted == 1


def test_worldbank_normalize_from_recorded_payload():
    raw = RawRecord(source_id="OP001", payload={
        "id": "OP001", "notice_type": "Invitation for Bids", "noticedate": "26-Nov-2026", "submission_deadline_date": "2099-12-01T00:00:00Z",
        "submission_deadline_time": "11:00", "project_ctry_name": "Bangladesh", "project_name": "SMART", "bid_reference_no": "PKSF/G-11",
        "bid_description": "Procurement of Cyber Security Solution License", "procurement_group": "GO", "procurement_method_name": "Request for Bids",
        "contact_organization": "Palli Karma-Sahayak Foundation", "notice_text": "<p>e-GP Tender Notice</p>"})
    t = WorldBankConnector(client=object()).normalize(raw)
    assert t.scope == "global" and t.country == "Bangladesh" and t.status == "active" and t.closing_date.hour == 11
    assert t.source_url.endswith("/OP001") and t.data_origin == "verified" and t.procurement_type == "goods"


def test_file_import_marks_unverified(db, tmp_path):
    p = tmp_path / "list.csv"
    p.write_text("Tender ID,Title,Organisation,State,Tender Value,Closing Date,URL\n"
                 "IMP-1,Supply of office chairs for district office,Collectorate Pune,Maharashtra,4.5 lakh,31/12/2099,https://example.org/1\n"
                 "IMP-2,Repair of school building roof,Zilla Parishad,Maharashtra,12 L,15/01/2099,https://example.org/2\n", encoding="utf-8")
    r = run_connector(db, FileImportConnector(p))
    assert r.inserted == 2
    t = db.scalar(select(Tender).where(Tender.source_tender_id == "IMP-1"))
    assert t.data_origin == "unverified_import" and t.estimated_value == 450000 and t.status == "active"


def test_admin_sources_and_import(client, admin, auth):
    assert client.get("/api/admin/sources", headers=auth).status_code == 403
    s = client.get("/api/admin/sources", headers=admin).json()
    assert {x["key"] for x in s} >= {"worldbank", "gem", "cppp"}
    assert client.post("/api/admin/sources/ireps/run", json={}, headers=admin).status_code == 409
    csv = b"Tender ID,Title,Organisation,Closing Date\nAD-1,Supply of water tankers,Municipal Board,31/12/2099\n"
    r = client.post("/api/admin/import", headers=admin, files={"file": ("x.csv", io.BytesIO(csv), "text/csv")}).json()
    assert r["status"] == "success"
    runs = client.get("/api/admin/ingestion-runs", headers=admin).json()
    assert runs and runs[0]["connector"] == "file_import"
