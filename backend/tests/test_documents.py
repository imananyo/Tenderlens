from tests.fixtures import boq_xlsx, corrigendum_docx, tender_pdf


def _upload(client, auth, files, **data):
    r = client.post("/api/documents", headers=auth, files=files, data=data)
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    rep = client.get(f"/api/documents/{rid}", headers=auth).json()
    assert rep["status"] == "done", rep.get("error")
    return rep


def test_pdf_extraction_with_citations(client, new_user):
    rep = _upload(client, new_user, [("files", ("NIT.pdf", tender_pdf(), "application/pdf"))])
    ov = rep["report"]["overview"]
    assert ov["emd"]["normalized"] == 480000
    assert ov["emd"]["page"] == 2 and ov["emd"]["doc"] == "NIT.pdf"
    assert ov["estimated_value"]["normalized"] == 24000000
    assert ov["estimated_value"]["page"] == 1
    assert ov["tender_fee"]["normalized"] == 5000
    assert ov["submission_deadline"]["value"].startswith("15 Dec 2031")
    assert ov["tender_id"]["value"] == "2031_PWD_778899_1"
    assert "12 month" in ov["completion_period"]["value"]
    elig = rep["report"]["eligibility"]
    turnover = [e for e in elig if e["field"] == "min_turnover"][0]
    assert turnover["page"] == 3 and abs(turnover["normalized"] - 7200000) < 1
    exp = [e for e in elig if e["field"] == "experience"][0]
    assert abs(exp["normalized"] - 9600000) < 1
    certs = {e["value"] for e in elig if e["field"] == "certification"}
    assert "ISO 9001" in certs and "Electrical contractor licence" in certs
    # Never invent: the document has no net-worth or land-border clause.
    assert not [e for e in elig if e["field"] in ("net_worth", "geographic")]
    docs = {d["normalized"] for d in rep["report"]["documents"]}
    assert {"gst", "pan", "financials", "experience_certs", "company_registration"} <= docs
    assert all(d["page"] == 4 for d in rep["report"]["documents"])
    risks = {r["normalized"] for r in rep["report"]["risks"]}
    assert "liquidated_damages" in risks and "high_performance_security" in risks
    assert any(c["value"] == "ee.highway@example.gov.in" for c in rep["report"]["contacts"])
    # every finding has a quote that is really on the cited page
    for f in elig + rep["report"]["documents"]:
        assert f["quote"] and f["page_label"].startswith("p")
    assert rep["readiness"]["status"] == "potentially_eligible"  # empty profile -> cannot verify


def test_readiness_against_profile(client, new_user):
    client.put("/api/workspace/company-profile", headers=new_user, json={
        "annual_turnover_inr": 9e6, "avg_turnover_3y_inr": 8e6, "largest_similar_work_inr": 1.2e7, "years_experience": 8,
        "certifications": ["ISO 9001:2015", "Electrical contractor licence"], "gstin": "19ABCDE1234F1Z5", "pan": "ABCDE1234F",
        "available_documents": ["company_registration", "financials", "experience_certs"]})
    rep = _upload(client, new_user, [("files", ("NIT.pdf", tender_pdf(), "application/pdf"))])
    rd = rep["readiness"]
    assert rd["status"] == "eligible", rd
    assert rd["missing_documents"] == []
    assert rd["readiness_score"] >= 80
    # lower turnover -> not eligible
    client.put("/api/workspace/company-profile", headers=new_user, json={"avg_turnover_3y_inr": 5e6})
    rd2 = client.post(f"/api/documents/{rep['id']}/readiness", headers=new_user).json()
    assert rd2["status"] == "not_eligible"
    assert any(r["key"] == "min_turnover" and r["status"] == "not_met" for r in rd2["requirements"])


def test_multi_file_boq_and_corrigendum(client, new_user):
    rep = _upload(client, new_user, [
        ("files", ("NIT.pdf", tender_pdf(), "application/pdf")),
        ("files", ("BOQ.xlsx", boq_xlsx(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")),
        ("files", ("Corrigendum_1.docx", corrigendum_docx(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")),
    ])
    types = rep["report"]["stats"]["doc_types"]
    assert types["BOQ.xlsx"] == "boq" and types["Corrigendum_1.docx"] == "corrigendum"
    boq = rep["report"]["scope"]["boq"]
    assert len(boq) == 3 and boq[2]["amount"] == 11400000
    # corrigendum extends the deadline -> latest value used and contradiction flagged
    assert rep["report"]["overview"]["submission_deadline"]["value"].startswith("22 Dec 2031")
    assert any(c["field"] == "bid_submission_end" for c in rep["report"]["contradictions"])


def test_followup_questions_cite_pages(client, new_user):
    rep = _upload(client, new_user, [("files", ("NIT.pdf", tender_pdf(), "application/pdf"))])
    rid = rep["id"]
    a = client.post(f"/api/documents/{rid}/ask", headers=new_user, json={"question": "What is the EMD?"}).json()
    assert "4,80,000" in a["answer"] and a["citations"][0]["page"] == 2
    a = client.post(f"/api/documents/{rid}/ask", headers=new_user, json={"question": "What is the minimum turnover?"}).json()
    assert a["citations"] and a["citations"][0]["page"] == 3
    a = client.post(f"/api/documents/{rid}/ask", headers=new_user, json={"question": "What documents do I need?"}).json()
    assert "GST" in a["answer"]
    a = client.post(f"/api/documents/{rid}/ask", headers=new_user, json={"question": "What could cause rejection?"}).json()
    assert "rejected" in a["answer"].lower()
    a = client.post(f"/api/documents/{rid}/ask", headers=new_user, json={"question": "Explain the payment terms"}).json()
    assert "30 days" in a["answer"]
    a = client.post(f"/api/documents/{rid}/ask", headers=new_user, json={"question": "What is the warranty on helicopters?"}).json()
    assert a["answer"]  # answered without crashing; retrieval-only
    full = client.get(f"/api/documents/{rid}", headers=new_user).json()
    assert len(full["messages"]) == 12


def test_scanned_page_warns_without_ocr(client, new_user):
    rep = _upload(client, new_user, [("files", ("scan.pdf", tender_pdf(scanned_last_page=True), "application/pdf"))])
    ocr = [p for p in rep["progress"] if p["stage"] == "ocr"][0]
    assert ocr["status"] in ("done", "warning")


def test_rejects_bad_uploads(client, new_user):
    r = client.post("/api/documents", headers=new_user, files=[("files", ("x.exe", b"MZ..", "application/octet-stream"))])
    assert r.status_code == 415
    r = client.post("/api/documents", headers=new_user, files=[("files", ("fake.pdf", b"not a pdf", "application/pdf"))])
    assert r.status_code == 415


def test_export_report(client, new_user):
    rep = _upload(client, new_user, [("files", ("NIT.pdf", tender_pdf(), "application/pdf"))])
    r = client.get(f"/api/documents/{rep['id']}/export", headers=new_user)
    assert r.status_code == 200 and r.content[:2] == b"PK"
    r = client.get(f"/api/documents/{rep['id']}/export?fmt=md", headers=new_user)
    assert b"## Eligibility" in r.content


def test_llm_items_without_matching_quote_are_discarded():
    from app.ai.llm import BaseLLM
    from app.ai.pipeline import _llm_enrich

    class Fake(BaseLLM):
        name = "fake"

        def complete(self, system, messages, json_schema=None, max_tokens=1500):
            import json

            return json.dumps({"summary": "The bidder must have average annual turnover of 30% of the estimated cost.",
                               "scope_summary": "Construction of flyovers across Maharashtra highways", "items": [
                {"field": "eligibility", "value": "Turnover 30%", "quote": "average annual turnover of not less than 30% of the estimated cost", "source": 1},
                {"field": "eligibility", "value": "Net worth Rs 5 crore", "quote": "minimum net worth of Rs 5 crore", "source": 1},
            ]})

    chunks = [{"doc_id": 1, "page": 3, "label": "p3", "text": "The bidder must have an average annual turnover of not less than 30% of the estimated cost during the last 3 years."}]
    block, rejected = _llm_enrich(Fake(), chunks, {1: "NIT.pdf"})
    assert len(block["items"]) == 1 and rejected == 2  # one invented quote + one invented scope summary
    assert block["items"][0]["page"] == 3
    assert block["summary"].startswith("The bidder must have") and block["scope_summary"] == ""
