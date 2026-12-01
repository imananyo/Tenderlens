"""AI tender document analysis pipeline.

Stages: extract → ocr → classify → chunk → extract_structured → llm_enrich → report → readiness → index.
Progress is persisted after every stage so the UI can show live status.
"""
from __future__ import annotations

import logging
import re
import traceback
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai import extractors as ex
from app.ai import gem_form
from app.ai.extract import classify, extract
from app.ai.llm import BaseLLM, get_llm
from app.ai.rag import chunk_pages, embed_chunk
from app.ai.readiness import assess
from app.core.db import SessionLocal, utcnow
from app.core.logging import log
from app.models import AnalysisDocument, AnalysisReport, CompanyProfile, DocumentChunk, DocumentExtraction, Notification, Tender

logger = logging.getLogger("tenderlens.pipeline")

STAGES = [
    ("extract", "Extract text"), ("ocr", "OCR scanned pages"), ("classify", "Identify document types"),
    ("chunk", "Split into sections"), ("extract_structured", "Extract requirements with citations"),
    ("llm_enrich", "AI summary (grounded)"), ("report", "Assemble report"), ("readiness", "Bid readiness check"), ("index", "Index for Q&A"),
]


def _progress(db: Session, rep: AnalysisReport, stage: str, status: str, detail: str = "") -> None:
    prog = [p for p in (rep.progress or []) if p["stage"] != stage]
    prog.append({"stage": stage, "label": dict(STAGES)[stage], "status": status, "detail": detail, "at": utcnow().isoformat()})
    order = [s for s, _ in STAGES]
    rep.progress = sorted(prog, key=lambda p: order.index(p["stage"]))
    db.commit()


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower()).strip()


LLM_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "scope_summary": {"type": "string"},
        "items": {"type": "array", "items": {"type": "object", "properties": {
            "field": {"type": "string"}, "value": {"type": "string"}, "quote": {"type": "string"}, "source": {"type": "integer"}},
            "required": ["field", "value", "quote", "source"]}},
    },
    "required": ["summary", "items"],
}
LLM_SYSTEM = (
    "You extract facts from Indian government tender documents. Use ONLY the numbered sources. "
    "For every item give the exact quote copied verbatim from the source and the source number. "
    "Do not invent requirements, amounts, dates or conditions. If something is not stated, omit it. "
    "Fields allowed: eligibility, scope, deliverable, technical_requirement, payment_terms, risk, required_document. Keep the summary under 120 words."
)


STOPWORDS = set("""about above after again against also among another being below between both could does during each either
every from further have having here into itself more most must other over same shall should some such than that their them
then there these they this those through under until upon very were what when where which while will with within would your
tender bidder bidders bids required requirement requirements including include includes based services service supply""".split())


def grounded(text: str, corpus_norm: str, min_share: float = 0.7) -> bool:
    """A model-written sentence is kept only if it does not introduce facts absent from the documents.

    Every number must appear in the documents, and at least `min_share` of its content words (5+ letters, not
    stop-words) must too. Catches invented buyers, places and scopes (e.g. "state governments", "IT systems").
    """
    t = _norm(text)
    nums = re.findall(r"\d[\d,.]*\d|\d", t)
    if any(n.replace(",", "") not in corpus_norm.replace(",", "") for n in nums):
        return False
    words = [w for w in re.findall(r"[a-z]{5,}", t) if w not in STOPWORDS]
    if not words:
        return True
    present = sum(1 for w in words if w in corpus_norm)
    return present / len(words) >= min_share


def _llm_enrich(llm: BaseLLM, chunks: list[dict], docs: dict[int, str]) -> tuple[dict, int]:
    keys = re.compile(r"(eligib|qualif|scope of|turnover|experience|payment|technical specification|deliverable|penalt|liquidated|documents? to be submitted)", re.I)
    ranked = sorted(chunks, key=lambda c: -len(keys.findall(c["text"])))[:8]
    ranked = sorted(ranked, key=lambda c: (c["doc_id"], c["page"]))
    sources = [f"[{i}] ({docs[c['doc_id']]} {c['label']})\n{c['text'][:1100]}" for i, c in enumerate(ranked, 1)]
    prompt = ("Sources:\n\n" + "\n\n".join(sources) + "\n\nReturn JSON with: summary (3-4 sentences: what is being bought, who buys, "
              "the key requirements), scope_summary (1-2 sentences), items (at most 10; each quote under 30 words, copied exactly "
              "from one source; never repeat a sentence).")
    data = llm.complete_json(LLM_SYSTEM, prompt, LLM_SCHEMA, max_tokens=1800)
    kept, rejected = [], 0
    for it in data.get("items", []) or []:
        try:
            idx = int(it.get("source", 0))
        except (TypeError, ValueError):
            rejected += 1
            continue
        quote = _norm(it.get("quote", ""))
        if not (1 <= idx <= len(ranked)) or len(quote) < 12:
            rejected += 1
            continue
        src = ranked[idx - 1]
        if quote not in _norm(src["text"]):
            rejected += 1  # quote not on the cited page -> discard (prevents invented requirements)
            continue
        kept.append({"field": str(it.get("field", "other"))[:40], "label": str(it.get("field", "")).replace("_", " ").title(),
                     "value": str(it.get("value", ""))[:300], "quote": it.get("quote", "")[:500], "doc": docs[src["doc_id"]],
                     "doc_id": src["doc_id"], "page": src["page"], "page_label": src["label"], "method": "llm", "confidence": 0.7})
    corpus = _norm(" ".join(c["text"] for c in chunks))
    summary = (data.get("summary") or "").strip()
    scope_summary = (data.get("scope_summary") or "").strip()
    if summary and not grounded(summary, corpus):
        summary, rejected = "", rejected + 1
    if scope_summary and not grounded(scope_summary, corpus):
        scope_summary, rejected = "", rejected + 1
    return {"summary": summary, "scope_summary": scope_summary, "items": kept,
            "sources": [{"n": i, "doc": docs[c["doc_id"]], "page": c["page"], "page_label": c["label"]} for i, c in enumerate(ranked, 1)]}, rejected


def run_analysis(report_id: int, llm_override: str | None = None) -> None:
    db = SessionLocal()
    try:
        rep = db.get(AnalysisReport, report_id)
        if rep is None:
            return
        rep.status = "running"
        rep.error = None
        db.commit()
        _run(db, rep, llm_override)
    except Exception as e:  # never leave a report stuck in "running"
        db.rollback()
        rep = db.get(AnalysisReport, report_id)
        if rep:
            rep.status = "failed"
            rep.error = f"{e.__class__.__name__}: {e}"
            rep.finished_at = utcnow()
            db.commit()
        log(logger, "analysis failed", logging.ERROR, report_id=report_id, error=repr(e), tb=traceback.format_exc()[-2000:])
    finally:
        db.close()


def _run(db: Session, rep: AnalysisReport, llm_override: str | None) -> None:
    docs = list(rep.documents)
    if not docs:
        raise ValueError("No documents uploaded")

    # 1-2. extract (+ OCR)
    _progress(db, rep, "extract", "running")
    page_refs: list[ex.PageRef] = []
    tables_by_doc: dict[int, list] = {}
    ocr_total, warnings = 0, []
    for d in docs:
        result = extract(Path(d.stored_path))
        db.execute(delete(DocumentExtraction).where(DocumentExtraction.document_id == d.id))
        db.add(DocumentExtraction(document_id=d.id, method=result.method,
                                  pages=[{"page": p.page, "label": p.label, "text": p.text, "chars": len(p.text), "ocr": p.ocr} for p in result.pages],
                                  tables=result.tables[:200], ocr_pages=[p.page for p in result.pages if p.ocr], warnings=result.warnings,
                                  char_count=result.char_count))
        d.page_count = len(result.pages)
        ocr_total += sum(1 for p in result.pages if p.ocr)
        warnings += [f"{d.filename}: {w}" for w in result.warnings]
        for p in result.pages:
            page_refs.append(ex.PageRef(doc=d.filename, doc_id=d.id, page=p.page, label=p.label, text=p.text))
        tables_by_doc[d.id] = result.tables
        d.doc_type, _scores = classify(d.filename, result)
    db.commit()
    total_chars = sum(len(p.text) for p in page_refs)
    _progress(db, rep, "extract", "done", f"{len(page_refs)} pages, {total_chars:,} characters")
    _progress(db, rep, "ocr", "done" if not any("could not be read" in w for w in warnings) else "warning",
              f"{ocr_total} page(s) OCR'd" if ocr_total else ("; ".join(w for w in warnings if "OCR" in w) or "Not needed"))
    _progress(db, rep, "classify", "done", ", ".join(f"{d.filename}: {d.doc_type}" for d in docs))
    if total_chars < 50:
        raise ValueError("No readable text found. If the files are scans, install Tesseract OCR and retry.")

    # 4. chunk
    _progress(db, rep, "chunk", "running")
    all_chunks = []
    for d in docs:
        pages = [{"page": p.page, "label": p.label, "text": p.text} for p in page_refs if p.doc_id == d.id]
        for c in chunk_pages(pages):
            c["doc_id"] = d.id
            all_chunks.append(c)
    _progress(db, rep, "chunk", "done", f"{len(all_chunks)} sections")

    # 5. deterministic extraction
    _progress(db, rep, "extract_structured", "running")
    ordered = sorted(page_refs, key=lambda p: ({"nit": 0, "rfp": 1, "eligibility": 2, "corrigendum": 3}.get(next(d.doc_type for d in docs if d.id == p.doc_id), 5), p.doc_id, p.page))
    fields = ex.extract_fields(ordered)
    identity = ex.extract_identity(ordered)
    est = ex.best(fields, "estimated_value")
    tender = db.get(Tender, rep.tender_id) if rep.tender_id else None
    est_value = est.normalized if est else (tender.estimated_value if tender else None)
    eligibility = ex.extract_eligibility(ordered, est_value)
    documents = ex.extract_documents(ordered)
    risks = ex.extract_risks(ordered)
    payment = ex.extract_payment_terms(ordered)
    scope = ex.extract_scope(ordered)
    contacts = ex.extract_contacts(ordered)
    boq = []
    for d in docs:
        boq += ex.extract_boq(tables_by_doc.get(d.id, []), d.filename, d.id)
    # GeM bid documents are a fixed form: read it field by field and let those values replace the
    # sentence-based guesses taken from the same document (which mostly pick up GTC boilerplate).
    bid_facts: list = []
    for d in docs:
        dpages = [p for p in ordered if p.doc_id == d.id]
        if not gem_form.is_gem_bid(dpages):
            continue
        g = gem_form.extract_gem(dpages)
        # only the form's own values count for this document (sentence rules mis-read GTC text, e.g. "7 Days" for clarifications)
        fields = g["fields"] + [f for f in fields if f.doc_id != d.id]
        identity = g["identity"] + [f for f in identity if f.doc_id != d.id]
        eligibility = g["eligibility"] + [f for f in eligibility if f.doc_id != d.id or f.field in ("net_worth", "jv", "disqualification")]
        documents = g["documents"] + [f for f in documents if f.doc_id != d.id]
        payment = g["payment"] + [f for f in payment if f.doc_id != d.id]
        bid_facts += g["facts"]
        est = ex.best(fields, "estimated_value") or est
    buyer_terms = ex.extract_buyer_terms(ordered)
    documents = documents + [f for f in buyer_terms["documents"] if f.value.lower() not in {d.value.lower() for d in documents}]
    eligibility = eligibility + buyer_terms["eligibility"]
    contradictions = ex.contradictions(fields + eligibility)
    n_found = len(fields) + len(eligibility) + len(documents) + len(risks)
    _progress(db, rep, "extract_structured", "done", f"{n_found} cited findings, {len(boq)} BOQ lines")

    # 6. LLM enrichment (optional, grounded)
    llm = get_llm(llm_override)
    rep.llm_provider = llm.name
    llm_block, rejected = None, 0
    if llm.available and all_chunks:
        _progress(db, rep, "llm_enrich", "running", f"{llm.name}")
        try:
            llm_block, rejected = _llm_enrich(llm, all_chunks, {d.id: d.filename for d in docs})
            _progress(db, rep, "llm_enrich", "done", f"{len(llm_block['items'])} grounded items kept, {rejected} discarded (quote not found on cited page)")
        except Exception as e:
            _progress(db, rep, "llm_enrich", "warning", f"AI step skipped: {e.__class__.__name__}")
    else:
        _progress(db, rep, "llm_enrich", "skipped", "No AI model connected — rule-based extraction only")

    # 7. report
    def d(f):
        return f.dict() if f else None

    deadline = ex.best(fields, "bid_submission_end", "latest_doc") if any(x.doc_id and next(dd.doc_type for dd in docs if dd.id == x.doc_id) == "corrigendum" for x in fields if x.field == "bid_submission_end") else ex.best(fields, "bid_submission_end")
    overview = {
        "title": d(ex.best(identity, "title")), "tender_id": d(ex.best(identity, "tender_id")), "organisation": d(ex.best(identity, "organisation")),
        "estimated_value": d(est), "emd": d(ex.best(fields, "emd")), "tender_fee": d(ex.best(fields, "tender_fee")),
        "submission_deadline": d(deadline), "bid_opening": d(ex.best(fields, "bid_opening")), "pre_bid": d(ex.best(fields, "pre_bid")),
        "publication": d(ex.best(fields, "publication")), "completion_period": d(ex.best(fields, "completion_period")),
        "bid_validity": d(ex.best(fields, "bid_validity")), "performance_security": d(ex.best(fields, "performance_security")),
    }
    key_dates = [f.dict() for f in fields if f.unit == "date"]
    key_dates = list({(x["field"], x["normalized"]): x for x in key_dates}.values())
    financials = [f.dict() for f in fields if f.field in ("estimated_value", "emd", "tender_fee", "performance_security")]
    financials = list({(x["field"], str(x["normalized"])): x for x in financials}.values())
    elig_list = [f.dict() for f in eligibility if f.field != "disqualification"]
    disq = [f.dict() for f in eligibility if f.field == "disqualification"][:12]
    llm_items = llm_block["items"] if llm_block else []
    summary_text = (llm_block or {}).get("summary") or ""
    summary_method = f"llm:{llm.name}" if summary_text else "rule"
    if bid_facts:  # GeM bid: always summarise from the form's own verified values (small local models mis-summarise GeM forms)
        summary_method = "gem_form"
        facts = {f.field: f.value for f in bid_facts}
        el = {f.field: f.value for f in eligibility}
        parts = [f"GeM {facts.get('bid_type', 'bid').lower()} {overview['tender_id']['value'] if overview['tender_id'] else ''}".strip()
                 + (f" for {overview['title']['value'][:160]}" if overview["title"] else "")
                 + (f" (quantity {facts['quantity']})" if facts.get("quantity") else "")
                 + (f", issued by {overview['organisation']['value']}" if overview["organisation"] else "") + "."]
        if overview["submission_deadline"]:
            parts.append(f"Bids close {overview['submission_deadline']['value']}"
                         + (f" and open {overview['bid_opening']['value']}" if overview["bid_opening"] else "") + ".")
        money = [f"EMD {overview['emd']['value']}" if overview["emd"] else "", f"ePBG {overview['performance_security']['value']}" if overview["performance_security"] else ""]
        if any(money):
            parts.append("; ".join(m for m in money if m) + ".")
        need = [f"turnover {el['min_turnover']}" if el.get("min_turnover") else "", el.get("experience", "")]
        if any(need):
            parts.append("Requires " + " and ".join(n for n in need if n) + (" (MSE/startup relaxation available)." if el.get("mse_relaxation") == "Yes" else "."))
        if facts.get("evaluation_method"):
            parts.append(f"Evaluation: {facts['evaluation_method']}" + (", followed by a reverse auction." if facts.get("bid_to_ra") == "Yes" else "."))
        summary_text = " ".join(parts)
    if not summary_text:
        bits = []
        if overview["title"]:
            bits.append(overview["title"]["value"])
        if overview["organisation"]:
            bits.append(f"issued by {overview['organisation']['value']}")
        if overview["estimated_value"]:
            bits.append(f"estimated at {overview['estimated_value']['value']}")
        if overview["submission_deadline"]:
            bits.append(f"bids due {overview['submission_deadline']['value']}")
        summary_text = ("; ".join(bits) + ".") if bits else "Summary unavailable — see the extracted sections below."
    report = {
        "generated_at": utcnow().isoformat(),
        "summary": {"text": summary_text, "method": summary_method,
                    "sources": (llm_block or {}).get("sources", [])},
        "overview": overview,
        "key_dates": key_dates,
        "financials": financials,
        "eligibility": elig_list + [x for x in llm_items if x["field"] in ("eligibility", "technical_requirement")],
        "disqualification": disq,
        "scope": {"summary": (f"Items: {overview['title']['value']}" if (bid_facts and overview["title"]) else None)
                  or (llm_block or {}).get("scope_summary") or (scope[0].value if scope else ""),
                  "items": [f.dict() for f in scope] + [x for x in llm_items if x["field"] in ("scope", "deliverable")],
                  "boq": boq[:400], "boq_summary": {"lines": len(boq), "total_amount": sum(i.get("amount") or 0 for i in boq)}},
        "documents": [f.dict() for f in documents] + [x for x in llm_items if x["field"] == "required_document"],
        "risks": [f.dict() for f in risks] + [{**x, "severity": "check"} for x in llm_items if x["field"] == "risk"],
        "payment_terms": [f.dict() for f in payment] + [x for x in llm_items if x["field"] == "payment_terms"],
        "contradictions": contradictions,
        "bid_facts": [f.dict() for f in bid_facts],
        "contacts": [f.dict() for f in contacts],
        "warnings": warnings,
        "stats": {"documents": len(docs), "pages": len(page_refs), "ocr_pages": ocr_total, "chars": total_chars,
                  "doc_types": {dd.filename: dd.doc_type for dd in docs}, "llm_items_kept": len(llm_items), "llm_items_rejected": rejected},
    }
    if overview["title"] and (not rep.title or rep.title.startswith("Analysis of")):
        rep.title = overview["title"]["value"][:280]
    # attachments that could not be fetched automatically (set when the bundle was downloaded) survive re-analysis
    report["pending_manual_documents"] = (rep.report or {}).get("pending_manual_documents", [])
    rep.report = report
    # GeM listings carry no EMD: keep what the bid form says on the tender so the EMD filter can use it
    if tender is not None and tender.emd is None:
        emd_f = ex.best(fields, "emd")
        if emd_f and emd_f.method == "gem_form" and emd_f.normalized is not None:
            tender.emd, tender.emd_checked_at = float(emd_f.normalized), utcnow()
        elif any(f.field == "emd_required" and f.method == "gem_form" for f in bid_facts):
            tender.emd, tender.emd_checked_at = 0.0, utcnow()
    db.commit()
    _progress(db, rep, "report", "done", f"{len(report['eligibility'])} eligibility items, {len(report['documents'])} documents, {len(report['risks'])} risks")

    # 8. readiness
    profile = db.scalar(select(CompanyProfile).where(CompanyProfile.workspace_id == rep.workspace_id))
    closing = None
    if deadline and deadline.normalized:
        try:
            closing = datetime.fromisoformat(str(deadline.normalized))
        except ValueError:
            closing = None
    if closing is None and tender is not None:
        closing = tender.closing_date
    rep.readiness = assess(report, profile, closing)
    db.commit()
    _progress(db, rep, "readiness", "done", rep.readiness["status_label"])

    # 9. index chunks for Q&A
    db.execute(delete(DocumentChunk).where(DocumentChunk.report_id == rep.id))
    for i, c in enumerate(all_chunks):
        db.add(DocumentChunk(report_id=rep.id, document_id=c["doc_id"], page=c["page"], ordinal=i, section=c.get("section"),
                             text=c["text"], embedding=embed_chunk(c["text"])))
    rep.status = "done"
    rep.finished_at = utcnow()
    db.commit()
    _progress(db, rep, "index", "done", f"{len(all_chunks)} sections indexed")
    if rep.user_id:
        db.add(Notification(user_id=rep.user_id, kind="analysis_done", title=f"Analysis ready: {rep.title[:120]}",
                            body=rep.readiness.get("basis", ""), link=f"/analysis/{rep.id}"))
        db.commit()


def refresh_readiness(db: Session, rep: AnalysisReport) -> dict:
    profile = db.scalar(select(CompanyProfile).where(CompanyProfile.workspace_id == rep.workspace_id))
    closing = None
    sd = (rep.report or {}).get("overview", {}).get("submission_deadline")
    if sd and sd.get("normalized"):
        try:
            closing = datetime.fromisoformat(sd["normalized"])
        except ValueError:
            closing = None
    rep.readiness = assess(rep.report or {}, profile, closing)
    db.commit()
    return rep.readiness


def create_report(db: Session, workspace_id: int, user_id: int | None, files: list[tuple[str, bytes, str]], tender_id: int | None,
                  title: str | None, uploads_dir: Path) -> AnalysisReport:
    import hashlib
    import uuid

    rep = AnalysisReport(workspace_id=workspace_id, user_id=user_id, tender_id=tender_id,
                         title=title or f"Analysis of {files[0][0]}", status="queued",
                         progress=[{"stage": s, "label": label, "status": "pending", "detail": "", "at": None} for s, label in STAGES])
    db.add(rep)
    db.flush()
    add_files(db, rep, files, uploads_dir)
    db.refresh(rep)
    return rep


def add_files(db: Session, rep: AnalysisReport, files: list[tuple[str, bytes, str]], uploads_dir: Path) -> int:
    """Store more documents on a report (skipping exact duplicates). The caller re-runs the analysis."""
    import hashlib
    import uuid

    folder = uploads_dir / f"report-{rep.id}"
    folder.mkdir(parents=True, exist_ok=True)
    have = {d.sha256 for d in db.scalars(select(AnalysisDocument).where(AnalysisDocument.report_id == rep.id)).all()}
    added = 0
    for name, content, mime in files:
        digest = hashlib.sha256(content).hexdigest()
        if digest in have:
            continue
        have.add(digest)
        added += 1
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).name)[:120] or f"file-{uuid.uuid4().hex[:6]}"
        path = folder / safe
        if path.exists():
            path = folder / f"{path.stem}-{uuid.uuid4().hex[:6]}{path.suffix}"
        path.write_bytes(content)
        db.add(AnalysisDocument(report_id=rep.id, filename=name[:300], stored_path=str(path), sha256=digest,
                                mime=mime or "", size_bytes=len(content)))
    db.commit()
    return added
