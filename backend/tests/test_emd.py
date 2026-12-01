"""EMD filter: reading EMD from GeM bid PDFs, keeping it across re-ingestion, and filtering on it — no network."""
import httpx
from sqlalchemy import select

from app.ai.extractors import PageRef
from app.ai.gem_form import extract_gem
from app.services.query_parser import parse
from tests.test_gem import doc, make


def _pdf(*lines: str) -> bytes:
    import pymupdf

    d = pymupdf.open()
    page = d.new_page()
    y = 72
    for line in lines:
        page.insert_text((72, y), line, fontsize=10)
        y += 14
    data = d.tobytes()
    d.close()
    return data


def _fields(text: str) -> dict:
    g = extract_gem([PageRef(doc="bid.pdf", doc_id=1, page=1, label="p1", text=text)])
    return {f.field: f for sec in g.values() for f in sec}


def test_gem_form_emd_variants():
    assert "emd_required" in _fields("Bid Details\nEMD Detail\nRequired\nNo\nePBG Detail\nRequired\nNo\n")
    single = _fields("EMD Detail\nAdvisory Bank\nState Bank of India\nEMD Amount\n58,000\n")["emd"]
    assert single.normalized == 58000
    grouped = _fields("EMD Detail\nAdvisory Bank\nSBI\nG1 PIPE FITTINGS\nEMD Amount (In INR)\n28800\n"
                      "G2 PIPES\nEMD Amount (In INR)\n12000\n")["emd"]
    assert grouped.normalized == 40800 and "2 groups" in grouped.value


def test_parser_reads_emd_phrases():
    q = parse("solar panels no EMD")
    assert q.emd_required == "no" and q.any_of == ["solar panels"] and q.exclude == []
    q = parse("laptops emd under 50000 in Delhi")
    assert q.emd_max == 50000 and q.states == ["Delhi"] and q.value_max is None
    q = parse("road works emd above 2 lakh worth above 1 cr")
    assert q.emd_min == 2e5 and q.value_min == 1e7
    assert parse("printers emd required").emd_required == "yes"


def test_fill_emd_from_bid_pdfs_survives_reingest_and_filters(client):
    from app.core.db import SessionLocal
    from app.ingestion.runner import run_connector
    from app.models import Tender
    from app.services.emd import fill_gem_emd

    bids = [doc(910001), doc(910002), doc(910003), doc(910004)]
    db = SessionLocal()
    try:
        run_connector(db, make([bids], []))
    finally:
        db.close()

    pdfs = {
        "910001": _pdf("Bid Number: GEM/2026/B/910001", "EMD Detail", "Advisory Bank", "State Bank of India", "EMD Amount", "45000"),
        "910002": _pdf("Bid Number: GEM/2026/B/910002", "Bid Details", "EMD Detail", "Required", "No"),
        "910003": _pdf("Bid Number: GEM/2026/B/910003", "Type of Bid", "Single Packet Bid"),
    }
    fetched = []

    def handler(req: httpx.Request):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /resources/\n")
        bid = req.url.path.rsplit("/", 1)[-1]
        fetched.append(bid)
        if bid == "910004":
            return httpx.Response(503)  # GeM down: not marked checked, retried next run
        if bid in pdfs:
            return httpx.Response(200, content=pdfs[bid], headers={"content-type": "application/pdf"})
        return httpx.Response(404)

    stats = fill_gem_emd(max_bids=500, delay=0, client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert stats["with_emd"] >= 1 and stats["no_emd"] >= 1 and stats["failed"] >= 1

    def row(i):
        s = SessionLocal()
        try:
            return s.scalar(select(Tender).where(Tender.source_tender_id == f"GEM/2026/B/{i}"))
        finally:
            s.close()

    assert row(910001).emd == 45000 and row(910001).emd_checked_at is not None
    assert row(910002).emd == 0
    assert row(910003).emd is None and row(910003).emd_checked_at is not None  # read, but the bid does not say
    assert row(910004).emd_checked_at is None

    # a second run only fetches what is still unchecked
    fetched.clear()
    fill_gem_emd(max_bids=500, delay=0, client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert "910001" not in fetched and "910004" in fetched

    # GeM's hourly listing has no EMD: re-ingesting must not wipe the amount read from the PDF
    db = SessionLocal()
    try:
        run_connector(db, make([[doc(910001, b_total_quantity=[300])]], []))
    finally:
        db.close()
    assert row(910001).emd == 45000

    def search(filters):
        r = client.post("/api/tenders/search", json={"q": "", "page_size": 100, "filters": {"portals": ["gem"], **filters}})
        assert r.status_code == 200, r.text
        return {t["source_tender_id"] if "source_tender_id" in t else t["title"]: t for t in r.json()["items"]}, r.json()["items"]

    _, none_items = search({"emd_required": "no"})
    assert none_items and all(t["emd"] == 0 for t in none_items)
    _, req_items = search({"emd_required": "yes", "emd_min": 40000, "emd_max": 50000})
    assert req_items and all(40000 <= t["emd"] <= 50000 for t in req_items)
    _, low_items = search({"emd_max": 10000})
    assert all(t["emd"] is not None and t["emd"] <= 10000 for t in low_items)
    assert any(t["emd"] == 0 for t in low_items)  # "no EMD" counts as under any maximum
