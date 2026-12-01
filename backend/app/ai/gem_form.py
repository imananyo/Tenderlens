"""Structured extraction for GeM bid documents (bidplus.gem.gov.in "Bid Document" PDFs).

GeM bid documents are a fixed bilingual form: each row is "<Hindi label>/<English label>" followed by its value.
The generic sentence-based extractors miss most of it (no sentences, labels and values on separate lines), so this
module reads the English labels directly and cites the page each value came from.

Only facts printed in the form are returned; nothing is inferred. Labels that are absent from a given bid simply
produce no finding.
"""
from __future__ import annotations

import re
from datetime import datetime

from app.ai.extractors import Finding, PageRef, _mk

DEVANAGARI = re.compile(r"[ऀ-ॿ‌‍]+")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
DT = r"(\d{2}-\d{2}-\d{4}\s+\d{2}:\d{2}:\d{2})"
STOP = (r"(?=\s+(?:Bid Details|EMD Detail|ePBG Detail|Bid Number|Dated:|Bid Document|MSE Relaxation|Startup Relaxation|"
        r"Document required|Do you want|Minimum number|Bid to RA|Type of Bid|Primary product|Time allowed|Inspection Required|"
        r"Payment Timelines|Evaluation Method|Arbitration Clause|Mediation Clause|Minimum Average|OEM Average|Years of Past|"
        r"Past Experience|Estimated Bid Value|Contract Period|Item Category|GeMARPTS|Total Quantity|Office Name|Contact details|"
        r"MII Purchase|MSE Purchase|Buyer Added|Consignees|Pre-Qualification|Past Performance|Advisory Bank|Beneficiary|\d+\s*/\s*\d+\s*$)|$)")


def clean_page(text: str) -> str:
    """English-only, single-line view of a GeM form page (Hindi labels and PDF control bytes removed)."""
    t = CONTROL.sub("", text or "")
    t = DEVANAGARI.sub(" ", t)
    lines = []
    for line in t.splitlines():
        line = re.sub(r"[ \t]+", " ", line).strip(" /|%'*!\"=,-")
        if line and re.search(r"[A-Za-z0-9]", line):
            lines.append(line)
    flat = re.sub(r"\s+", " ", " ".join(lines))
    # Hindi glyphs in GeM PDFs often decode to stray ASCII ("W [", "] '", "G '", "5 V (") before the "/English label".
    flat = re.sub(r"(?:(?<=\s)|^)(?:[^\w\s]{1,3}|[A-Z](?=\s+[^\w\s]))(?=\s)", " ", flat)
    flat = re.sub(r"\s/(?=[A-Z])", " ", flat)
    return re.sub(r"\s+", " ", flat).strip()


def is_gem_bid(pages: list[PageRef]) -> bool:
    head = " ".join(clean_page(p.text) for p in pages[:2])
    return bool(re.search(r"Bid Number:\s*GEM/\d{4}/[BR]/\d+", head)) and "Bid End Date/Time" in head


def _date(s: str) -> datetime | None:
    try:
        return datetime.strptime(re.sub(r"\s+", " ", s.strip()), "%d-%m-%Y %H:%M:%S")
    except ValueError:
        return None


def _lakh(s: str) -> float | None:
    m = re.search(r"([\d,]+(?:\.\d+)?)", s or "")
    if not m:
        return None
    n = float(m.group(1).replace(",", ""))
    return n * 1e5 if re.search(r"lakh|lac", s, re.I) else n


def extract_gem(pages: list[PageRef]) -> dict[str, list[Finding]]:
    """Return findings grouped like the generic extractors: fields, identity, eligibility, documents, payment, facts."""
    out: dict[str, list[Finding]] = {k: [] for k in ("fields", "identity", "eligibility", "documents", "payment", "facts")}
    seen: set[str] = set()

    def find(pattern: str, flags=re.I):
        for ref in pages:
            flat = clean_page(ref.text)
            m = re.search(pattern, flat, flags)
            if m:
                return m, ref
        return None, None

    def add(section: str, field_: str, label: str, value: str, m, ref, **kw):
        key = f"{section}:{field_}:{value}"
        if key in seen or not value:
            return
        seen.add(key)
        kw.setdefault("confidence", 0.95)
        kw.setdefault("method", "gem_form")
        out[section].append(_mk(field_, label, value, m.group(0).strip()[:600], ref, **kw))

    # --- identity
    m, ref = find(r"Bid Number:\s*(GEM/\d{4}/[BR]/\d+)")
    if m:
        add("identity", "tender_id", "Bid number", m.group(1), m, ref)
    m, ref = find(r"Item Category\s+(.+?)" + STOP)
    if m:
        add("identity", "title", "Items", m.group(1).strip(" ,")[:300], m, ref)
    for label, pat in (("Ministry / State", r"Ministry/State Name\s+(.+?)(?=\s+(?:Department Name|Organisation Name|Office Name)|$)"),
                       ("Department", r"Department Name\s+(.+?)(?=\s+(?:Organisation Name|Office Name|Contact|Total Quantity)|$)"),
                       ("Organisation", r"Organisation Name\s+(.+?)(?=\s+(?:Office Name|Contact|Total Quantity)|$)"),
                       ("Office", r"Office Name\s+(.+?)(?=\s+(?:Contact details|Total Quantity|Buyer|Contract Period|Item Category|"
                                  r"Minimum Average|Years of Past|MSE Relaxation|Bid Number)|$)")):
        m, ref = find(pat)
        label_like = r"(?:Contact|Buyer|Total|Contract Period|Item Category|Minimum|Years of|MSE|Startup|Bid Number)\b"
        if m and "*" not in m.group(1) and not re.match(label_like, m.group(1)):
            add("identity", "organisation" if label == "Organisation" else "buyer_" + label.split()[0].lower(), label, m.group(1).strip()[:200], m, ref)

    # --- dates and validity
    for field_, label, pat in (("bid_submission_end", "Bid submission deadline", r"Bid End Date/Time\s+" + DT),
                               ("bid_opening", "Bid opening date", r"Bid Opening\s+Date/Time\s+" + DT)):
        m, ref = find(pat)
        if m and (d := _date(m.group(1))):
            add("fields", field_, label, d.strftime("%d %b %Y %H:%M"), m, ref, normalized=d.isoformat(), unit="date")
    m, ref = find(r"Bid Offer\s+Validity\s*\(From End Date\)\s+(\d+)\s*\(?Days")
    if m:
        add("fields", "bid_validity", "Bid validity", f"{m.group(1)} days from bid end date", m, ref, normalized=float(m.group(1)), unit="days")
    m, ref = find(r"Contract Period\s+(\d+\s*(?:Year|Month|Day)\(?s?\)?(?:\s*\d+\s*(?:Month|Day)\(?s?\)?)*)")
    if m:
        add("fields", "completion_period", "Contract period", re.sub(r"\(s(?!\))", "(s)", m.group(1).strip()), m, ref)

    # --- money
    m, ref = find(r"Estimated Bid Value\s+([\d,]+(?:\.\d+)?)")
    if m:
        v = float(m.group(1).replace(",", ""))
        add("fields", "estimated_value", "Estimated bid value", f"₹{v:,.0f}", m, ref, normalized=v, unit="inr")
    emd_pat = r"EMD Amount\s*(?:\(In INR\))?\s+([\d,]+(?:\.\d+)?)"
    m, ref = find(emd_pat)
    if m:
        # Group-wise bids list one "EMD Amount (In INR)" per group: the total is the EMD for bidding every group.
        amounts = [float(x.replace(",", "")) for p in pages for x in re.findall(emd_pat, clean_page(p.text), re.I)]
        v = sum(amounts) if len(amounts) > 1 else float(m.group(1).replace(",", ""))
        label = f"₹{v:,.0f}" + (f" (total of {len(amounts)} groups)" if len(amounts) > 1 else "")
        add("fields", "emd", "EMD / bid security", label, m, ref, normalized=v, unit="inr")
    else:
        m, ref = find(r"EMD\s+(?:Detail\s+)?Required\s+(No)\b")
        if m:
            add("facts", "emd_required", "EMD required", "No", m, ref)
    m, ref = find(r"ePBG Percentage\s*\(?%?\)?\s+(\d+(?:\.\d+)?)")
    if m:
        dm, _r = find(r"Duration of ePBG\s+required\s*\(Months\)\.?\s+(\d+)")
        extra = f" for {dm.group(1)} months" if dm else ""
        add("fields", "performance_security", "Performance security (ePBG)", f"{float(m.group(1)):g}% of order value{extra}", m, ref,
            normalized=float(m.group(1)), unit="percent")

    # --- eligibility
    m, ref = find(r"Minimum Average Annual Turnover of the\s+bidder\s*(?:\(?For[^)]{0,40}?Years\)?)?\s+([\d.,]+\s*(?:Lakh\s*\(\s*s\s*\)?|Lakhs?|Lac)?)")
    if m:
        add("eligibility", "min_turnover", "Minimum average annual turnover (3 years)", m.group(1).strip(), m, ref,
            normalized=_lakh(m.group(1)), unit="inr", group="financial")
    m, ref = find(r"OEM Average Turnover\s*\(Last 3 Years\)\s+([\d.,]+\s*(?:Lakh\s*\(s\)|Lakhs?)?)")
    if m:
        add("eligibility", "oem_turnover", "OEM average turnover (3 years)", m.group(1).strip(), m, ref, normalized=_lakh(m.group(1)), unit="inr", group="financial")
    m, ref = find(r"Years of Past Experience Required\s+for same/similar\s+(?:service|product)s?\s+(\d+)\s*Year")
    if m:
        add("eligibility", "experience", "Past experience required", f"{m.group(1)} year(s) of same/similar work", m, ref,
            group="technical", extra={"years": m.group(1)})
    m, ref = find(r"Past Performance\s+(\d+)\s*%")
    if m:
        add("eligibility", "past_performance", "Past performance", f"Supplied at least {m.group(1)}% of bid quantity in one of the last 3 years", m, ref, group="technical")
    for field_, label, pat in (("mse_relaxation", "MSE relaxation (experience & turnover)", r"MSE Relaxation for Years of\s+Experience and Turnover\s+(Yes|No)"),
                               ("startup_relaxation", "Startup relaxation (experience & turnover)", r"Startup Relaxation for Years of\s+Experience and Turnover\s+(Yes|No)"),
                               ("mii_preference", "Make in India (MII) purchase preference", r"MII Purchase Preference\s+(Yes|No)"),
                               ("mse_preference", "MSE purchase preference", r"MSE Purchase Preference\s+(Yes|No)")):
        m, ref = find(pat)
        if m:
            add("eligibility", field_, label, m.group(1), m, ref, group="policy")

    # --- documents the seller must upload
    m, ref = find(r"Document required\s+from seller\s+(.+?)(?=\s+(?:\*\s*In case|In case any bidder|Do you want|Minimum number|Bid to RA)|$)")
    if m:
        for doc in [d.strip(" ,.") for d in re.split(r",(?![^()]*\))", m.group(1)) if d.strip(" ,.")]:
            add("documents", "required_document", "Required document", doc[:160], m, ref, group="submission")

    # --- process facts
    for field_, label, pat in (("bid_type", "Type of bid", r"Type of Bid\s+(Two Packet Bid|Single Packet Bid)"),
                               ("bid_to_ra", "Reverse auction after bid", r"Bid to RA enabled\s+(Yes|No)"),
                               ("evaluation_method", "Evaluation method", r"Evaluation Method\s+(.+?)(?=\s+(?:Arbitration|Mediation|Bid Details|EMD Detail)|$)"),
                               ("inspection", "Inspection required", r"Inspection Required.{0,80}?GeM\)\s+(Yes|No)"),
                               ("arbitration", "Arbitration clause", r"Arbitration Clause\s+(Yes|No)"),
                               ("mediation", "Mediation clause", r"Mediation Clause\s+(Yes|No)"),
                               ("clarification_time", "Time for technical clarifications", r"Time allowed for Technical\s+Clarifications during technical evaluation\s+(\d+\s*Days?)"),
                               ("quantity", "Total quantity", r"Total Quantity\s+(\d[\d,]*)")):
        m, ref = find(pat)
        if m:
            add("facts", field_, label, m.group(1).strip()[:200], m, ref, group="process")
    m, ref = find(r"Payment Timelines\s+(.+?)(?=\s+(?:Evaluation Method|Arbitration|Bid Details|Inspection)|$)")
    if m:
        add("payment", "payment_terms", "Payment terms", m.group(1).strip()[:300], m, ref, group="commercial")
    return out
