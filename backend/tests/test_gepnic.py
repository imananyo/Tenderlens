"""GePNIC connector: parsing, pagination, maintenance detection and robots.txt — no network."""
from datetime import datetime

import httpx
import pytest

from app.ingestion.connectors.gepnic import GepnicConnector, RobotsDisallowed, SourceUnavailable, parse_listing

PAGE1 = """<html><body><table id="table" class="list_table">
<tr class="list_header"><td>S.No</td><td>e-Published Date</td><td>Closing Date</td><td>Opening Date</td><td>Title and Ref.No./Tender ID</td><td>Organisation Chain</td></tr>
<tr class="even"><td>1.</td><td>27-Nov-2026 06:00 PM</td><td>18-Dec-2099 03:00 PM</td><td>19-Dec-2099 03:30 PM</td>
<td><a href="/nicgep/app?component=%24DirectLink&amp;page=FrontEndLatestActiveTenders&amp;sp=S1">[Construction of CC road in Ward 12]</a> [PWD/RD/45/2026-27][2026_PWD_812345_1]</td>
<td>Public Works Department||Roads Division||Executive Engineer Bankura</td></tr>
<tr class="odd"><td>2.</td><td>26-Nov-2026 11:00 AM</td><td>05-Dec-2099 05:00 PM</td><td>06-Dec-2099 11:00 AM</td>
<td><a href="/nicgep/app?sp=S2">[Supply of laboratory chemicals]</a> [MED/CHEM/2026][2026_HFW_812300_1]</td>
<td>Health and Family Welfare</td></tr>
</table><a id="linkFwd" href="/nicgep/app?page=FrontEndLatestActiveTenders&amp;service=page&amp;p=2">Next &gt;</a></body></html>"""
PAGE2 = """<html><body><table id="table"><tr class="even"><td>3.</td><td>25-Nov-2026 10:00 AM</td><td>30-Dec-2099 01:00 PM</td><td>31-Dec-2099 01:00 PM</td>
<td><a href="/x">[Hiring of security services for district hospital]</a> [DH/SEC/9][2026_HFW_812100_1]</td><td>Health and Family Welfare||District Hospital</td></tr></table></body></html>"""
MAINT = "<html><head><title>Portal Maintenance</title></head><body>Portal Under Maintenance</body></html>"


def make(handler) -> GepnicConnector:
    return GepnicConnector("wbtenders", "West Bengal e-Tender", "https://wbtenders.gov.in/nicgep/app", state="West Bengal",
                           delay=0, client=httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True))


def test_parse_listing_rows_and_next():
    rows, nxt = parse_listing(PAGE1, "https://wbtenders.gov.in/nicgep/app?page=FrontEndLatestActiveTenders&service=page")
    assert [r["tender_id"] for r in rows] == ["2026_PWD_812345_1", "2026_HFW_812300_1"]
    assert rows[0]["title"] == "Construction of CC road in Ward 12" and rows[0]["reference"] == "PWD/RD/45/2026-27"
    assert nxt and nxt.endswith("p=2")


def test_fetch_paginates_and_normalizes():
    def handler(req: httpx.Request):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /resources/\n")
        return httpx.Response(200, text=PAGE2 if "p=2" in str(req.url) else PAGE1)

    c = make(handler)
    recs = list(c.fetch())
    assert len(recs) == 3
    t = c.normalize(recs[0])
    assert t.source_portal == "wbtenders" and t.state == "West Bengal" and t.procurement_type == "works"
    assert t.organisation == "Executive Engineer Bankura" and t.parent_organisation == "Public Works Department"
    assert t.published_date == datetime(2026, 11, 27, 18, 0) and t.status == "active"
    assert c.normalize(recs[1]).procurement_type == "goods"
    assert c.normalize(recs[2]).procurement_type == "services"


def test_maintenance_page_is_source_unavailable():
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        if req.url.path == "/Announcement.html":
            return httpx.Response(200, text=MAINT)
        return httpx.Response(302, headers={"Location": "https://wbtenders.gov.in/Announcement.html"})

    with pytest.raises(SourceUnavailable):
        list(make(handler).fetch())


def test_robots_disallow_stops_run():
    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /\n")
        raise AssertionError("listing must not be requested when robots.txt disallows it")

    with pytest.raises(RobotsDisallowed):
        list(make(handler).fetch())


def test_failed_first_run_is_recorded(db_session=None):
    """Regression: the first-ever failure of a source used to crash before the run was saved."""
    from app.core.db import SessionLocal
    from app.ingestion.runner import run_connector

    db = SessionLocal()
    try:
        c = make(lambda req: httpx.Response(503))
        c.code = c.info.key = "gepnic_regression"
        run = run_connector(db, c, max_attempts=1)
        assert run.status == "failed"
    finally:
        db.close()


def test_runner_keeps_records_saved_before_a_late_failure():
    """Streaming runner: a source that fails after some pages keeps what it already saved."""
    from app.core.db import SessionLocal
    from app.ingestion.runner import run_connector

    calls = {"n": 0}

    def handler(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        calls["n"] += 1
        if "p=2" in str(req.url):
            return httpx.Response(503)
        return httpx.Response(200, text=PAGE1.replace("2026_PWD_812345_1", "2026_PWD_9000001_1").replace("2026_HFW_812300_1", "2026_HFW_9000002_1"))

    db = SessionLocal()
    try:
        c = make(handler)
        c.code = c.info.key = "gepnic_stream"
        run = run_connector(db, c, max_attempts=2)
        assert run.inserted == 2 and run.status == "partial"
    finally:
        db.close()
