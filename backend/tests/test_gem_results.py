"""GeM result-page parsing and result normalisation (sample HTML in GeM's layout, no network)."""
from app.ingestion.base import RawRecord
from app.ingestion.connectors.gem_results import GemResultsConnector, clean_seller, parse_result_page

TWO_PACKET = """<html><body><div>1. BID DETAILS - GEM/2026/B/1 Bid Number: GEM/2026/B/1 Bid Status: Active Quantity: 11
Bid End Date / Time: 01-10-2026 21:00:00 Bid Opening Date / Time: 02-10-2026 21:00:00 Buyer Details Name: X
Address: Plot 10, Rohtak, HARYANA, 124021 Ministry: Ministry Of Defence Department: Department Of Military Affairs
Organisation: Indian Army Office: Station Workshop Rohtak × Consignees</div>
<h4>2. TECHNICAL EVALUATION</h4><table><tr><th>S.No.</th><th>Seller Name</th><th>Offered Item</th><th>Participated On</th><th>MSE/MII Status</th><th>Status</th></tr>
<tr><td>1</td><td>ALPHA TRADERS Under PMA</td><td>-</td><td>29-09-2026</td><td>MSE</td><td>Qualified</td></tr>
<tr><td>2</td><td>BETA WORKS(MII) Under PMA</td><td>-</td><td>29-09-2026</td><td>N/A</td><td>Qualified</td></tr>
<tr><td>3</td><td>GAMMA LTD Under PMA</td><td>-</td><td>29-09-2026</td><td>N/A</td><td>Disqualified</td></tr></table>
<h4>3. FINANCIAL EVALUATION</h4><p>These are offered prices in bid and not approved / accepted prices.</p>
<table><tr><th>S.No.</th><th>Seller Name</th><th>Offered Item</th><th>Total Price</th><th>Rank</th></tr>
<tr><td>1</td><td>ALPHA TRADERS(MSE)( MSE Social Category:General ) Under PMA</td><td>Item Categories : CRANK SHAFT</td><td>` 49737.00</td><td>L1</td></tr>
<tr><td>2</td><td>BETA WORKS(MII) Under PMA</td><td>Item Categories : CRANK SHAFT</td><td>` 52,822.50</td><td>L2</td></tr></table>
View Contract</body></html>"""

LISTING = {"b_id": [1], "b_bid_number": ["GEM/2026/B/1"], "b_category_name": ["Crank shaft"], "b_bid_type": [1], "b_eval_type": [0],
           "final_start_date_sort": ["2026-09-21T20:47:07Z"], "final_end_date_sort": ["2026-10-01T21:00:00Z"],
           "ba_official_details_minName": ["Ministry of Defence"], "ba_official_details_deptName": ["Department of Military Affairs"]}


def test_clean_seller():
    assert clean_seller("NEMANI POLY PRODUCTS PRIVATE LIMITED (MSE,MII) Under PMA") == ("NEMANI POLY PRODUCTS PRIVATE LIMITED", True)
    assert clean_seller("THEJO ENGINEERING LIMITED(MII)") == ("THEJO ENGINEERING LIMITED", False)


def test_parse_two_packet_page():
    p = parse_result_page(TWO_PACKET)
    assert p["fields"]["Ministry"] == "Ministry Of Defence" and p["fields"]["Office"] == "Station Workshop Rohtak"
    assert p["technical"]["GAMMA LTD"]["status"] == "Disqualified"
    assert [(x["seller"], x["price"], x["rank"]) for x in p["financial"]] == [("ALPHA TRADERS", 49737.0, 1), ("BETA WORKS", 52822.5, 2)]
    assert p["has_contract"] and p["disclaimer"]


def test_normalize_awarded_result():
    c = GemResultsConnector()
    t = c.normalize(RawRecord(source_id="GEM/2026/B/1", payload={"listing": LISTING, "page": parse_result_page(TWO_PACKET),
                                                                  "result_url": "https://bidplus.gem.gov.in/bidding/bid/getBidResultView/1", "stage": "awarded"}))
    assert t.status == "awarded" and t.state == "Haryana" and t.organisation == "Station Workshop Rohtak"
    r = t.result
    assert r.stage == "awarded" and r.awarded_value == 49737.0 and r.outcome_complete
    out = {b.bidder: (b.outcome, b.rank) for b in r.bids}
    assert out == {"ALPHA TRADERS": ("won", 1), "BETA WORKS": ("lost", 2), "GAMMA LTD": ("tech_rejected", None)}


def test_under_evaluation_keeps_outcomes_pending():
    c = GemResultsConnector()
    t = c.normalize(RawRecord(source_id="GEM/2026/B/1", payload={"listing": LISTING, "page": parse_result_page(TWO_PACKET),
                                                                  "result_url": "u", "stage": "financial_evaluation"}))
    assert t.status == "under_evaluation" and t.result.awarded_value is None
    assert {b.outcome for b in t.result.bids if b.rank} == {"pending"}


def test_tracked_tender_notifies_l1_and_award(client, admin):
    """Save a tender, then its GeM result arrives: the tracker notifies status change with L1/award details."""
    from sqlalchemy import select

    from app.core.db import SessionLocal
    from app.ingestion.runner import upsert, Caches, validate
    from app.models import Notification, SavedTender, Tender, User, WorkspaceMember
    from app.services.alerts import status_monitor

    db = SessionLocal()
    try:
        c = GemResultsConnector()
        listing = dict(LISTING, b_bid_number=["GEM/2026/B/TRACK1"], b_id=[991])
        open_t = c.gem.normalize(RawRecord(source_id="GEM/2026/B/TRACK1", payload=listing))
        open_t.status = "active"
        upsert(db, validate(open_t), Caches(db), None)
        db.commit()
        t = db.scalar(select(Tender).where(Tender.source_tender_id == "GEM/2026/B/TRACK1"))
        user = db.scalar(select(User).where(User.email == "admin@test.local"))
        ws = db.scalar(select(WorkspaceMember.workspace_id).where(WorkspaceMember.user_id == user.id))
        db.add(SavedTender(user_id=user.id, workspace_id=ws, tender_id=t.id, last_known_status="active", last_known_closing=t.closing_date))
        db.commit()
        awarded = c.normalize(RawRecord(source_id="GEM/2026/B/TRACK1", payload={"listing": listing, "page": parse_result_page(TWO_PACKET),
                                                                                "result_url": "u", "stage": "awarded"}))
        upsert(db, validate(awarded), Caches(db), None)
        db.commit()
        assert status_monitor(db) >= 1
        n = db.scalars(select(Notification).where(Notification.user_id == user.id, Notification.link == f"/tenders/{t.id}")).all()[-1]
        assert "awarded" in n.body.lower() and "ALPHA TRADERS" in n.body
    finally:
        db.close()


def test_deep_scan_resumes_from_cursor(tmp_path):
    """Run 1 stops when its page budget is spent; run 2 continues from the saved day/page instead of restarting."""
    import json

    import httpx

    from app.ingestion.connectors.gem_results import GemResultsConnector

    seen_pages = []

    def handler(req: httpx.Request):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /resources/\n")
        if req.url.path == "/all-bids":
            return httpx.Response(200, text='{"csrf_bd_gem_nk": "3e6f51978e94976ece28dae0b9b27238"}')
        if "/bidding/bid/" in req.url.path:
            return httpx.Response(200, text=TWO_PACKET)
        payload = json.loads(httpx.QueryParams(req.content.decode())["payload"])
        day, page = payload["filter"]["byEndDate"]["from"], payload["page"]
        seen_pages.append((day, page))
        docs = [dict(LISTING, b_id=[int(day.replace("-", "")) * 10 + page], b_bid_number=[f"GEM/{day}/{page}"], b_buyer_status=[3])]
        return httpx.Response(200, json={"code": 200, "response": {"response": {"numFound": 30, "start": (page - 1) * 10, "docs": docs}}})

    cursor = tmp_path / "cursor.json"
    mk = lambda: GemResultsConnector(days_back=5, max_pages=4, max_results=100, delay=0, recent_days=1, recent_pages=1,
                                     cursor_file=cursor, client=httpx.Client(transport=httpx.MockTransport(handler)))
    first = [r.source_id for r in mk().fetch()]
    assert len(first) == 4 and json.loads(cursor.read_text())["page"] >= 1
    seen_pages.clear()
    second = [r.source_id for r in mk().fetch()]
    deep_first_run = set(first[1:])
    assert not deep_first_run & set(second[1:])  # deep scan moved on instead of re-reading the same pages


SCHEDULE_PAGE = """<html><body>BID DETAILS - GEM/2026/B/9 Bid Number: GEM/2026/B/9 Quantity: 5 Ministry: Ministry Of Defence
<table><tr><th>S.No.</th><th>Seller Name</th><th>Offered Item</th><th>Participated On</th><th>EMD Status</th><th>MSE/MII Status</th><th>Status</th></tr>
<tr><td>1</td><td>ACME LTD Under PMA</td><td>-</td><td>x</td><td>x</td><td>N/A</td><td>Evaluated</td></tr>
<tr><td>2</td><td>BETA CO(MSE) Under PMA</td><td>-</td><td>x</td><td>x</td><td>MSE</td><td>Evaluated</td></tr></table>
<table><tr><th>S.No.</th><th>Schedule Title</th><th>L1 Seller Name</th><th>Total L1 Price</th><th>Schedule Status</th></tr>
<tr><td>1</td><td>Schedule 1</td><td>ACME LTD</td><td>1000.00</td><td>Awarded</td></tr>
<tr><td>2</td><td>Schedule 2</td><td>BETA CO(MSE)</td><td>300.00</td><td>Evaluation in Progress</td></tr>
<tr><td>3</td><td>Schedule 3</td><td>ACME LTD</td><td>500.00</td><td>Evaluation in Progress</td></tr></table></body></html>"""


def test_schedule_wise_result():
    p = parse_result_page(SCHEDULE_PAGE)
    assert len(p["schedules"]) == 3
    listing = dict(LISTING, b_eval_type=[1], b_bid_number=["GEM/2026/B/9"])
    t = GemResultsConnector().normalize(RawRecord(source_id="GEM/2026/B/9", payload={"listing": listing, "page": p, "result_url": "u",
                                                                                      "stage": "financial_evaluation"}))
    bids = {b.bidder: b for b in t.result.bids}
    assert bids["ACME LTD"].quoted_price == 1500 and bids["ACME LTD"].rank == 1 and bids["ACME LTD"].outcome == "won"
    assert bids["BETA CO"].quoted_price == 300 and bids["BETA CO"].outcome == "pending"
    assert t.result.awarded_value == 1000  # only the awarded schedule counts
