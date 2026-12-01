"""Document-grounded Q&A over analysis chunks with page citations."""
from __future__ import annotations

import math
import re
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embeddings import cosine, embed_query_like, hash_embed
from app.ai.llm import BaseLLM, LLMUnavailable
from app.core.utils import format_inr
from app.models import AnalysisReport, DocumentChunk

CHUNK_CHARS = 1200
OVERLAP = 150
STOP = set("the a an of to in for and or on with by is are be shall will this that as at from any all which what who how do does i my me we our it its".split())


def chunk_pages(pages: list[dict]) -> list[dict]:
    out = []
    for p in pages:
        text = p["text"] or ""
        if not text.strip():
            continue
        start = 0
        while start < len(text):
            end = min(len(text), start + CHUNK_CHARS)
            if end < len(text):
                cut = text.rfind("\n", start + CHUNK_CHARS // 2, end)
                if cut == -1:
                    cut = text.rfind(". ", start + CHUNK_CHARS // 2, end)
                end = cut + 1 if cut != -1 else end
            seg = text[start:end].strip()
            if seg:
                heading = re.search(r"^\s*(?:##\s*)?((?:\d+(?:\.\d+)*\.?\s+)?[A-Z][A-Za-z /&-]{3,60})\s*$", seg, re.M)
                out.append({"page": p["page"], "label": p["label"], "text": seg, "section": heading.group(1).strip() if heading else None})
            if end >= len(text):
                break
            start = max(end - OVERLAP, start + 1)
    return out


def _terms(text: str) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP and len(w) > 1]
    return [w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words]


EXPAND = {
    "emd": ["earnest", "money", "deposit", "bid", "security"], "eligible": ["eligibility", "qualification", "criteria", "turnover", "experience"],
    "eligibility": ["qualification", "criteria", "turnover", "experience"], "turnover": ["annual", "average", "financial"],
    "documents": ["submit", "certificate", "copy", "upload", "enclose"], "document": ["submit", "certificate", "copy"],
    "rejection": ["rejected", "disqualified", "non", "responsive"], "reject": ["rejected", "disqualified"], "boq": ["quantity", "item", "rate", "bill"],
    "payment": ["paid", "invoice", "bill", "release"], "technical": ["specification", "standard", "requirement"], "deadline": ["last", "date", "submission", "closing"],
}


def retrieve(chunks: list[DocumentChunk], question: str, k: int = 6) -> list[tuple[DocumentChunk, float]]:
    q_terms = _terms(question)
    for t in list(q_terms):
        q_terms.extend(EXPAND.get(t, []))
    if not chunks:
        return []
    df = Counter()
    toks = []
    for c in chunks:
        tt = _terms(c.text)
        toks.append(Counter(tt))
        df.update(set(tt))
    n = len(chunks)
    avg = sum(sum(t.values()) for t in toks) / n or 1
    qv = None
    scores = []
    for c, tf in zip(chunks, toks):
        length = sum(tf.values()) or 1
        bm = 0.0
        for t in set(q_terms):
            if t in tf:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                bm += idf * tf[t] * 2.2 / (tf[t] + 1.2 * (0.25 + 0.75 * length / avg))
        sem = 0.0
        if c.embedding:
            if qv is None or len(qv) != len(c.embedding):
                qv = embed_query_like(question, len(c.embedding)) or []
            sem = cosine(qv, c.embedding) if qv else 0.0
        scores.append((c, bm + 3.0 * sem))
    scores.sort(key=lambda x: -x[1])
    return [s for s in scores[:k] if s[1] > 0.2]


SYSTEM = (
    "You answer questions about government tender documents. Use ONLY the numbered sources. "
    "Cite every statement with the source number in square brackets, e.g. [2]. "
    "If the sources do not contain the answer, reply exactly: Not found in the uploaded documents. "
    "Never guess amounts, dates or eligibility conditions. Be concise (under 180 words). Use Indian number formats (lakh, crore)."
)


def _fmt_finding(f: dict) -> str:
    return f"{f['value']} ({f['doc']} {f['page_label']})"


FACT_INTENTS = [
    # (question pattern, where to look, label)
    (r"\bemd\b|earnest|bid security", ("overview", "emd"), "EMD / bid security"),
    (r"deadline|last date|clos(?:e|ing)|due date|submission date|end date|when .*(?:submit|bid)", ("overview", "submission_deadline"), "Bid submission deadline"),
    (r"open(?:ing)?\b.*(?:date|bid)|when .*open", ("overview", "bid_opening"), "Bid opening"),
    (r"\bepbg\b|performance (?:security|guarantee|bank)|\bpbg\b", ("overview", "performance_security"), "Performance security"),
    (r"validity", ("overview", "bid_validity"), "Bid validity"),
    (r"contract period|duration|how long|completion period", ("overview", "completion_period"), "Contract period"),
    (r"estimated (?:value|cost)|tender value|budget", ("overview", "estimated_value"), "Estimated value"),
    (r"turnover", ("eligibility", "min_turnover"), "Minimum turnover"),
    (r"experience", ("eligibility", "experience"), "Experience required"),
    (r"\boffice\b|located|location|local|based in|head ?quarter|\bhq\b|registered (?:in|with)", ("eligibility", "geographic"), "Location requirement"),
    (r"service charge|margin|management fee", ("eligibility", "commercial_condition"), "Minimum service charge"),
    (r"solvency", ("documents", "required_document:solvency"), "Solvency certificate"),
    (r"\bmse\b|msme|startup|relaxation|exemption", ("eligibility", "mse_relaxation"), "MSE relaxation (experience & turnover)"),
    (r"type of bid|single packet|two packet|packet", ("bid_facts", "bid_type"), "Type of bid"),
    (r"evaluat|l1|lowest", ("bid_facts", "evaluation_method"), "Evaluation method"),
    (r"reverse auction|\bra\b", ("bid_facts", "bid_to_ra"), "Reverse auction after bid"),
    (r"quantity|how many", ("bid_facts", "quantity"), "Total quantity"),
    (r"arbitration", ("bid_facts", "arbitration"), "Arbitration clause"),
    (r"inspection", ("bid_facts", "inspection"), "Inspection required"),
    (r"who (?:is )?(?:the )?buy|buyer|organi[sz]ation|ministry|department", ("overview", "organisation"), "Buyer organisation"),
]


def fact_answers(report: dict, question: str) -> tuple[list[str], list[dict], int]:
    """Answer every fact the question asks about (e.g. "EMD and closing date") from verified findings.

    Returns (lines, citations, number of facts asked for). A fact that was asked for but not found is reported as such.
    """
    q = question.lower()
    lines, cites, asked = [], [], 0
    for pat, (section, key), label in FACT_INTENTS:
        if not re.search(pat, q):
            continue
        asked += 1
        src = report.get(section)
        field_, _, contains = key.partition(":")
        if isinstance(src, dict):
            found = [src[field_]] if src.get(field_) else []
        else:
            found = [x for x in (src or []) if x.get("field") == field_ and (not contains or contains in x.get("value", "").lower())]
        # several distinct statements (e.g. office in Delhi + registration in Delhi): list each, de-duplicated by value
        seen_vals: set[str] = set()
        shown = []
        for f in found:
            v = f["value"].lower()
            if v in seen_vals:
                continue
            seen_vals.add(v)
            shown.append(f)
        for f in shown[:4]:
            lines.append(f"{label}: {f['value']} ({f['doc']} {f['page_label']})")
            cites.append({"doc": f["doc"], "page": f["page"], "page_label": f["page_label"], "quote": f["quote"]})
        if not shown:
            lines.append(f"{label}: not found in the uploaded documents")
    return lines, cites, asked


def structured_answer(report: dict, readiness: dict, question: str) -> tuple[str, list[dict]] | None:
    """Answer common questions straight from validated findings (no LLM needed)."""
    q = question.lower()
    ov = report.get("overview", {})
    cites: list[dict] = []

    def cite(f):
        if f:
            cites.append({"doc": f["doc"], "page": f["page"], "page_label": f["page_label"], "quote": f["quote"]})

    simple = not re.search(r"documents?|papers?|eligib|qualify|reject|disqualif|\bboq\b|bill of quantit|payment", q)
    if simple:
        lines, fcites, asked = fact_answers(report, question)
        if asked:
            return ("\n".join(lines) if len(lines) > 1 else lines[0] + "."), fcites

    if re.search(r"\bemd\b|earnest|bid security", q):
        f = ov.get("emd")
        if not f:
            return "Not found in the uploaded documents: no EMD / bid security amount was detected.", []
        cite(f)
        return f"The EMD / bid security is {f['value']} ({f['doc']} {f['page_label']}).", cites
    if re.search(r"turnover", q):
        fs = [x for x in report.get("eligibility", []) if x["field"] == "min_turnover"]
        if not fs:
            return "Not found in the uploaded documents: no minimum turnover requirement was detected.", []
        for f in fs[:2]:
            cite(f)
        return "Minimum turnover requirement: " + "; ".join(_fmt_finding(f) for f in fs[:2]) + ".", cites
    if re.search(r"(what|which|list).*(documents?|papers?)|documents?\s+(do i need|required|needed)", q):
        ds = report.get("documents", [])
        if not ds:
            return "Not found in the uploaded documents: no explicit list of documents to submit was detected.", []
        for d in ds:
            cite(d)
        lines = [f"- {d['value']} ({d['doc']} {d['page_label']})" for d in ds]
        missing = readiness.get("missing_documents") or []
        extra = f"\n\nMissing from your profile: {', '.join(missing)}." if missing else ""
        return "Documents the tender asks for:\n" + "\n".join(lines) + extra, cites
    if re.search(r"am i eligible|do i (qualify|meet)|can i (bid|apply|participate)|eligib", q):
        if not readiness:
            return None
        lines = [f"Verdict: **{readiness['status_label']}** — {readiness['basis']}"]
        for r in readiness.get("requirements", [])[:8]:
            mark = {"met": "✔", "not_met": "✘", "unknown": "?", "info": "i"}[r["status"]]
            src = f" ({r['source']['doc']} {r['source']['page_label']})" if r.get("source") else ""
            lines.append(f"{mark} {r['label']}: {r['detail']}{src}")
            if r.get("source"):
                cites.append(r["source"])
        return "\n".join(lines), cites
    if re.search(r"deadline|last date|closing|due date|submission date", q):
        f = ov.get("submission_deadline")
        if not f:
            return "Not found in the uploaded documents: no bid submission deadline was detected.", []
        cite(f)
        return f"Bid submission deadline: {_fmt_finding(f)}.", cites
    if re.search(r"reject|disqualif|cause.*(fail|rejection)", q):
        ds = report.get("disqualification", [])[:6]
        rs = [r for r in report.get("risks", []) if r.get("severity") == "high"][:3]
        if not ds and not rs:
            return "Not found in the uploaded documents: no explicit rejection or disqualification conditions were detected.", []
        for d in ds + rs:
            cite(d)
        return "Conditions that can lead to rejection:\n" + "\n".join(f"- {d['quote'][:220]} ({d['doc']} {d['page_label']})" for d in ds + rs), cites
    if re.search(r"\bboq\b|bill of quantit|summari[sz]e.*(items|quantities)", q):
        boq = report.get("scope", {}).get("boq", [])
        if not boq:
            return "Not found in the uploaded documents: no bill of quantities table was detected.", []
        total = sum(i.get("amount") or 0 for i in boq)
        top = sorted(boq, key=lambda i: -(i.get("amount") or 0))[:6]
        cites.extend({"doc": i["doc"], "page": i["page"], "page_label": f"p{i['page']}", "quote": i["description"]} for i in top)
        lines = [f"- {i['description'][:90]} — {i.get('quantity') or '?'} {i.get('unit') or ''}" + (f", {format_inr(i['amount'])}" if i.get("amount") else "") for i in top]
        return f"The BOQ has {len(boq)} line items" + (f" totalling about {format_inr(total)}" if total else "") + ". Largest items:\n" + "\n".join(lines), cites
    if re.search(r"payment", q):
        ps = report.get("payment_terms", [])
        if not ps:
            return None
        for p in ps[:4]:
            cite(p)
        return "Payment terms found:\n" + "\n".join(f"- {p['quote'][:240]} ({p['doc']} {p['page_label']})" for p in ps[:4]), cites
    return None


def answer(db: Session, report: AnalysisReport, question: str, llm: BaseLLM) -> dict:
    chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.report_id == report.id)).all()
    docs = {d.id: d.filename for d in report.documents}
    hits = retrieve(chunks, question)
    structured = structured_answer(report.report or {}, report.readiness or {}, question)
    if structured and any(c.get("quote") for c in structured[1]):
        # verified, page-cited facts answer the question: no model needed (and no risk of it contradicting them)
        return {"answer": structured[0], "citations": structured[1], "method": "structured"}

    if llm.available and hits:
        sources = []
        for i, (c, _s) in enumerate(hits, 1):
            sources.append(f"[{i}] ({docs.get(c.document_id, 'doc')} p{c.page})\n{c.text}")
        hint = f"\nVerified facts already extracted (may help): {structured[0][:600]}" if structured else ""
        prompt = "Sources:\n\n" + "\n\n".join(sources) + f"\n\nQuestion: {question}{hint}"
        try:
            text = llm.complete(SYSTEM, [{"role": "user", "content": prompt}], max_tokens=500).strip()
            used = sorted({int(n) for n in re.findall(r"\[(\d+)\]", text) if 0 < int(n) <= len(hits)})
            if not used and "not found" not in text.lower():
                # an uncited answer is not grounded: fall back
                raise LLMUnavailable("uncited answer")
            cites = [{"n": n, "doc": docs.get(hits[n - 1][0].document_id, "doc"), "page": hits[n - 1][0].page,
                      "page_label": f"p{hits[n - 1][0].page}", "quote": hits[n - 1][0].text[:300]} for n in used]
            return {"answer": text, "citations": cites, "method": f"llm:{llm.name}"}
        except Exception:
            pass
    if structured:
        return {"answer": structured[0], "citations": structured[1], "method": "structured"}
    if not hits:
        return {"answer": "Not found in the uploaded documents.", "citations": [], "method": "retrieval"}
    # Extractive fallback: best matching sentences from the top chunks.
    q_terms = set(_terms(question))
    cand = []
    for c, sc in hits[:4]:
        for s in re.split(r"(?<=[.;])\s+", c.text):
            st = set(_terms(s))
            overlap = len(q_terms & st)
            if overlap and 20 < len(s) < 500:
                cand.append((overlap + sc / 10, s.strip(), c))
    cand.sort(key=lambda x: -x[0])
    picked = cand[:3]
    if not picked:
        return {"answer": "Not found in the uploaded documents.", "citations": [], "method": "retrieval"}
    lines = [f"- {s} [{i}]" for i, (_sc, s, _c) in enumerate(picked, 1)]
    cites = [{"n": i, "doc": docs.get(c.document_id, "doc"), "page": c.page, "page_label": f"p{c.page}", "quote": s[:300]} for i, (_sc, s, c) in enumerate(picked, 1)]
    return {"answer": "Most relevant passages (no AI model connected):\n" + "\n".join(lines), "citations": cites, "method": "extractive"}


def embed_chunk(text: str) -> list[float]:
    return hash_embed(text)
