"""Report Q&A from verified facts, adding documents to a report, and GeM bundle download rules."""
from app.ai.rag import structured_answer

REPORT = {
    "overview": {
        "emd": {"value": "₹200,000", "doc": "bid.pdf", "page": 2, "page_label": "p2", "quote": "EMD Amount 200000"},
        "submission_deadline": {"value": "11 Jan 2027 12:00", "doc": "bid.pdf", "page": 1, "page_label": "p1", "quote": "Bid End Date/Time 11-01-2027 12:00:00"},
        "organisation": {"value": "Indian Army", "doc": "bid.pdf", "page": 1, "page_label": "p1", "quote": "Organisation Name Indian Army"},
    },
    "bid_facts": [{"field": "bid_to_ra", "value": "No", "doc": "bid.pdf", "page": 2, "page_label": "p2", "quote": "Bid to RA enabled No"}],
    "eligibility": [], "documents": [],
}


def test_multi_fact_question_answers_every_part():
    text, cites = structured_answer(REPORT, {}, "What is the EMD amount and when does the bid close?")
    assert "₹200,000" in text and "11 Jan 2027 12:00" in text and {c["page"] for c in cites} == {1, 2}


def test_missing_fact_is_reported_not_invented():
    text, _ = structured_answer(REPORT, {}, "What is the ePBG and is there a reverse auction?")
    assert "Performance security: not found" in text and "Reverse auction after bid: No" in text


def test_add_documents_and_rerun(client, auth):
    pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
    r = client.post("/api/documents", files=[("files", ("a.txt", b"EMD Rs. 50,000 is payable. Last date of submission: 10/01/2099.", "text/plain"))], headers=auth)
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert client.get(f"/api/documents/{rid}", headers=auth).json()["status"] == "done"
    add = client.post(f"/api/documents/{rid}/files", files=[("files", ("b.txt", b"Performance security of 3% is required.", "text/plain")),
                                                         ("files", ("a-copy.txt", b"EMD Rs. 50,000 is payable. Last date of submission: 10/01/2099.", "text/plain"))], headers=auth)
    assert add.status_code == 200 and add.json()["added"] == 1  # exact duplicate skipped
    rep = client.get(f"/api/documents/{rid}", headers=auth).json()
    assert len(rep["documents"]) == 2 and rep["status"] == "done"


def test_from_tender_requires_a_gem_bid(client, auth):
    from sqlalchemy import select

    from app.core.db import SessionLocal
    from app.models import Tender

    db = SessionLocal()
    t = db.scalar(select(Tender).where(~Tender.source_url.like("%bidplus.gem.gov.in%")).limit(1))
    db.close()
    r = client.post(f"/api/documents/from-tender/{t.id}", headers=auth)
    assert r.status_code == 422 and "GeM bids only" in r.json()["detail"]


def test_model_summaries_must_be_grounded():
    from app.ai.pipeline import _norm, grounded

    corpus = _norm("Facility Management Service Manpower based PARA LEGAL MTS. Indian Army. 2 years of similar experience. Turnover 100 Lakh.")
    assert not grounded("The service involves installing office supplies and IT systems in state governments.", corpus)
    assert not grounded("Bidders need 5 years of experience.", corpus)
    assert grounded("Manpower based facility management (para legal, MTS) for the Indian Army; 2 years of similar experience.", corpus)


def test_buyer_terms_from_ocr_text():
    from app.ai.extractors import PageRef, extract_buyer_terms

    text = ("ADDITIONAL TERMS AND CONDITION (ATC)\n1. The following document are required to be attached /with bid documents: -\n"
            "1.1PAN Card and Aadhar Card in the name of registered firm (Copy required)\n1.2 Cancelled cheque of firm. (Copy required)\n"
            "1.3 (e  e   np  i  o\n1.8Submit a certificate indicating quotes service charge for the bid is minimum\n"
            "3.85%.As per format attached as Annexure IV.\n2. Non submission may lead to rejection.\n"
            "7. Main Office/ HQ of service provider for Registration should be in Delhi only and must provide GSTIN.\n"
            "9. Solvency certificate issued by the bank/CA certifying solvency upto the amount equal to estimated cost of contract.\n")
    out = extract_buyer_terms([PageRef(doc="atc.pdf", doc_id=2, page=1, label="p1", text=text)])
    docs = [f.value for f in out["documents"]]
    assert "PAN Card and Aadhar Card in the name of registered firm" in docs and "Cancelled cheque of firm" in docs
    assert not any("np" in d.split() for d in docs)  # OCR noise rejected
    assert any(d.startswith("Solvency certificate (up to the estimated") for d in docs)
    el = {f.label: f.value for f in out["eligibility"]}
    assert el["Minimum service charge"] == "Quoted service charge must be at least 3.85%"
    assert el["Local office requirement"] == "Bidder's office must be in Delhi"


def test_location_and_turnover_questions_use_verified_findings():
    rep = dict(REPORT, eligibility=[
        {"field": "geographic", "value": "Bidder's office must be in Delhi", "doc": "atc.pdf", "page": 2, "page_label": "p2", "quote": "Main Office/ HQ ... should be in Delhi only"},
        {"field": "min_turnover", "value": "100 Lakh (s)", "doc": "bid.pdf", "page": 1, "page_label": "p1", "quote": "Minimum Average Annual Turnover 100 Lakh (s)"}])
    text, _ = structured_answer(rep, {}, "Do I need an office in Delhi?")
    assert "must be in Delhi" in text
    text, cites = structured_answer(rep, {}, "What is the EMD and turnover?")
    assert "₹200,000" in text and "100 Lakh" in text and len(cites) == 2
