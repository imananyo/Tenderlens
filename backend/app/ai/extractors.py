"""Deterministic, citation-bearing extraction from tender documents.

Every finding carries the exact quote, file and page it came from. Nothing is inferred without a quote,
so requirements never appear unless the document states them.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from datetime import datetime

from app.services.query_parser import UNIT

AMOUNT = (
    r"(?:rs\.?|inr|₹|rupees)\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(crores?|cr\.?|lakhs?|lacs?|lac|l\b)?(?:\s*/-)?"
    r"|([0-9][0-9,]*(?:\.[0-9]+)?)\s*(crores?|cr\.?|lakhs?|lacs?)\b"
)
DATE_PATTERNS = [
    r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b",
    r"\b(\d{1,2})(?:st|nd|rd|th)?[\s\-]+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)[,\s\-]+(\d{4})\b",
]
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


@dataclass
class Finding:
    field: str
    label: str
    value: str
    quote: str
    doc: str
    doc_id: int
    page: int
    page_label: str
    normalized: float | str | None = None
    unit: str | None = None  # inr | percent | days | months | years | date
    method: str = "rule"
    confidence: float = 0.8
    group: str | None = None
    severity: str | None = None
    extra: dict = field(default_factory=dict)

    def dict(self) -> dict:
        return asdict(self)


@dataclass
class PageRef:
    doc: str
    doc_id: int
    page: int
    label: str
    text: str


def parse_amount(num: str, unit: str | None) -> float | None:
    try:
        n = float(num.replace(",", ""))
    except ValueError:
        return None
    u = (unit or "").lower().rstrip(".")
    if u.startswith("cr"):
        return n * 1e7
    if u.startswith("la") or u == "l":
        return n * 1e5
    return n


def first_amount(text: str) -> tuple[float, str] | None:
    m = re.search(AMOUNT, text, re.I)
    if not m:
        return None
    num, unit = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
    v = parse_amount(num, unit)
    return (v, m.group(0).strip()) if v is not None else None


def parse_date(text: str) -> tuple[datetime, str] | None:
    for pat in DATE_PATTERNS:
        m = re.search(pat, text, re.I)
        if not m:
            continue
        try:
            d, mo, y = m.group(1), m.group(2), m.group(3)
            mon = int(mo) if mo.isdigit() else MONTHS[mo[:3].lower()]
            return datetime(int(y), mon, int(d)), m.group(0)
        except (ValueError, KeyError):
            continue
    return None


ABBREV = re.compile(r"\b(Rs|No|Nos|Sl|Dt|viz|approx|Ltd|Pvt|Co|Govt|Dept|Min|Max|Cl|Sec|vs|etc|i\.e|e\.g|M/s)\.", re.I)


def sentences(text: str) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text)
    text = ABBREV.sub(lambda m: m.group(1) + "․", text)  # protect abbreviation dots from the splitter
    parts = re.split(r"(?<=[.;])\s+(?=[A-Z0-9(])|\n{2,}|\n(?=\s*(?:\d+[.)]|[a-z][.)]|[ivx]+[.)]|•|-)\s)", text)
    out = []
    for p in parts:
        p = " ".join(p.split()).replace("․", ".")
        if 12 <= len(p) <= 900:
            out.append(p)
        elif len(p) > 900:
            out.extend(" ".join(x.split()) for x in re.split(r"(?<=\.)\s+", p) if 12 <= len(x) <= 900)
    return out


def _mk(field_: str, label: str, value: str, quote: str, ref: PageRef, **kw) -> Finding:
    return Finding(field=field_, label=label, value=value, quote=quote[:600], doc=ref.doc, doc_id=ref.doc_id, page=ref.page, page_label=ref.label, **kw)


# ---------------------------------------------------------------------------------------------------------
FIELD_RULES = [
    # field, label, trigger regex, kind
    ("emd", "EMD / bid security", r"\b(?:emd|earnest\s+money(?:\s+deposit)?|bid\s+security|bid\s+guarantee)\b", "amount"),
    ("estimated_value", "Estimated contract value", r"\b(?:estimated\s+(?:cost|value|contract\s+value|amount)|e\.?c\.?v\.?|approximate\s+(?:cost|value)|tender\s+value|estimated\s+project\s+cost|put\s+to\s+tender)\b", "amount"),
    ("tender_fee", "Tender document fee", r"\b(?:tender\s+(?:document\s+)?fee|cost\s+of\s+(?:the\s+)?(?:tender|bid|rfp)\s+document|document\s+fee|tender\s+processing\s+fee)\b", "amount"),
    ("performance_security", "Performance security", r"\b(?:performance\s+(?:security|guarantee|bank\s+guarantee)|security\s+deposit)\b", "percent_or_amount"),
    ("bid_submission_end", "Bid submission deadline", r"\b(?:last\s+date|bid\s+submission\s+end|submission\s+end|closing\s+date|due\s+date|bid\s+due\s+date|deadline\s+for\s+submission|last\s+date\s+and\s+time)\b", "date"),
    ("bid_opening", "Bid opening date", r"\b(?:bid\s+opening|opening\s+of\s+(?:technical\s+)?bids?|technical\s+bid\s+opening|date\s+of\s+opening)\b", "date"),
    ("pre_bid", "Pre-bid meeting", r"\bpre[-\s]?bid\s+(?:meeting|conference)\b", "date"),
    ("publication", "Publication date", r"\b(?:publish(?:ed|ing)?\s+date|date\s+of\s+(?:issue|publication)|nit\s+date)\b", "date"),
    ("completion_period", "Completion period / duration", r"\b(?:period\s+of\s+completion|completion\s+period|time\s+(?:allowed|for\s+completion)|contract\s+(?:period|duration)|delivery\s+period|period\s+of\s+(?:work|contract))\b", "duration"),
    ("bid_validity", "Bid validity", r"\bbid\s+validity|validity\s+of\s+(?:bids?|offer)\b", "duration"),
]


def _duration(text: str) -> tuple[float, str, str] | None:
    m = re.search(r"\b(\d{1,4})\s*\(?[a-z\s]*\)?\s*(days?|months?|years?|weeks?)\b", text, re.I)
    if not m:
        return None
    n = float(m.group(1))
    unit = m.group(2).lower().rstrip("s")
    days = n * {"day": 1, "week": 7, "month": 30, "year": 365}[unit]
    return days, f"{int(n)} {unit}{'s' if n != 1 else ''}", m.group(0)


def extract_fields(pages: list[PageRef]) -> list[Finding]:
    out: list[Finding] = []
    for ref in pages:
        for s in sentences(ref.text):
            for fld, label, trig, kind in FIELD_RULES:
                tm = re.search(trig, s, re.I)
                if not tm:
                    continue
                tail = s[tm.start():]
                if kind == "amount":
                    a = first_amount(tail)
                    if a and a[0] > 0:
                        out.append(_mk(fld, label, a[1], s, ref, normalized=a[0], unit="inr"))
                elif kind == "percent_or_amount":
                    pm = re.search(r"(\d+(?:\.\d+)?)\s*%", tail)
                    if pm:
                        out.append(_mk(fld, label, f"{pm.group(1)}%", s, ref, normalized=float(pm.group(1)), unit="percent"))
                    else:
                        a = first_amount(tail)
                        if a:
                            out.append(_mk(fld, label, a[1], s, ref, normalized=a[0], unit="inr"))
                elif kind == "date":
                    d = parse_date(tail)
                    if d:
                        tmatch = re.search(r"\b(\d{1,2})[:.](\d{2})\s*(?:hrs|hours|am|pm|a\.m\.|p\.m\.)?", tail[tail.find(d[1]):][:40], re.I)
                        value = d[0].strftime("%d %b %Y") + (f" {tmatch.group(1)}:{tmatch.group(2)}" if tmatch else "")
                        out.append(_mk(fld, label, value, s, ref, normalized=d[0].isoformat(), unit="date"))
                elif kind == "duration":
                    du = _duration(tail)
                    if du:
                        out.append(_mk(fld, label, du[1], s, ref, normalized=du[0], unit="days"))
    return out


# ---------------------------------------------------------------------------------------------------------
def extract_identity(pages: list[PageRef]) -> list[Finding]:
    out = []
    for ref in pages[:6]:
        txt = ref.text
        for pat, fld, label in [
            (r"(?:tender|nit|bid|rfp|e-?tender)\s*(?:id|no\.?|number|reference(?:\s+no\.?)?)\s*[:.\-]?\s*([A-Z0-9][A-Z0-9/_\-\.]{4,60})", "tender_id", "Tender ID / reference"),
            (r"\b(GEM/\d{4}/[A-Z]/\d+)\b", "tender_id", "GeM bid number"),
            (r"\b(\d{4}_[A-Z][A-Z0-9]+_\d+_\d+)\b", "tender_id", "Tender ID"),
        ]:
            for m in re.finditer(pat, txt, re.I):
                val = m.group(1).strip(" .:-")
                if len(val) >= 5 and re.search(r"\d", val):
                    line = txt[max(0, m.start() - 60): m.end() + 40].replace("\n", " ")
                    out.append(_mk(fld, label, val, " ".join(line.split()), ref, confidence=0.75))
                    break
        for pat in [r"(?:name\s+of\s+(?:the\s+)?work|name\s+of\s+(?:the\s+)?project|tender\s+for|bid\s+for|subject)\s*[:\-]\s*(.{15,240})",
                    r"((?:supply|construction|procurement|design|providing|hiring|selection|development|installation|repair|maintenance)\b.{20,220})"]:
            m = re.search(pat, txt, re.I)
            if m:
                title = " ".join(m.group(1).split()).strip(" .:-")
                title = re.split(r"\s{2,}|\n", title)[0][:220]
                out.append(_mk("title", "Tender title", title, " ".join(m.group(0).split())[:400], ref, confidence=0.6))
                break
        m = re.search(r"((?:office\s+of\s+the\s+)?(?:[A-Z][a-zA-Z&\.,]*\s){0,8}(?:Department|Corporation|Limited|Ltd\.?|Authority|Board|Directorate|Commission|Municipal(?:ity| Corporation)|Railway|Nigam|Mandal|Council|Ministry|Organisation|Organization|Agency|Institute)(?:\s+of\s+[A-Z][a-zA-Z]+(?:\s+[A-Z][a-zA-Z]+){0,4})?)", txt)
        if m and len(m.group(1)) > 8:
            out.append(_mk("organisation", "Organisation", " ".join(m.group(1).split())[:200], " ".join(txt[max(0, m.start() - 30): m.end() + 30].split()), ref, confidence=0.55))
    # keep first per field
    seen, uniq = set(), []
    for f in out:
        if f.field not in seen:
            seen.add(f.field)
            uniq.append(f)
    return uniq


# ---------------------------------------------------------------------------------------------------------
TURNOVER_TRIG = r"\b(?:annual\s+(?:financial\s+)?turnover|average\s+(?:annual\s+)?turnover|turnover)\b"
EXPERIENCE_TRIG = r"\b(?:similar\s+(?:nature\s+of\s+)?works?|work\s+experience|experience\s+of|completed\s+(?:at\s+least|a\s+minimum)|past\s+performance|similar\s+(?:supply|services|projects?|contracts?))\b"
NETWORTH_TRIG = r"\bnet[\s-]?worth\b"
CERT_PATTERNS = [
    (r"\bISO\s*[:\-]?\s*(9001|14001|45001|27001|50001|13485|22000)(?::\s*20\d\d)?", "ISO {0}"),
    (r"\bBIS\b|\bBureau of Indian Standards\b|\bISI\s+mark", "BIS / ISI certification"),
    (r"\bCMMI\s*(?:level|lvl|ml)?\s*([2-5])", "CMMI Level {0}"),
    (r"\bOEM\s+(?:authori[sz]ation|certificate)|\bmanufacturer'?s?\s+authori[sz]ation\b|\bMAF\b", "OEM / manufacturer authorisation"),
    (r"\bNSIC\b", "NSIC registration"),
    (r"\b(?:udyam|MSME|MSE)\s+(?:registration|certificate)", "Udyam / MSME registration"),
    (r"\belectrical\s+(?:contractor'?s?\s+)?licen[cs]e\b", "Electrical contractor licence"),
    (r"\b(?:class|category)\s*[- ]?(?:[IVX]+|[A-E]\d?)\s+(?:contractor|registration)\b|\bregistered\s+contractor\b", "Contractor registration class"),
    (r"\bEPF\b|\bprovident\s+fund\s+registration", "EPF registration"),
    (r"\bESI(?:C)?\b", "ESIC registration"),
    (r"\bPSARA\b", "PSARA licence"),
    (r"\blabou?r\s+licen[cs]e\b", "Labour licence"),
    (r"\bCDSCO\b|\bdrug\s+licen[cs]e", "Drug / CDSCO licence"),
    (r"\bBEE\s+(?:star\s+)?(?:rating|label)", "BEE star rating"),
    (r"\bMNRE\b", "MNRE approval / empanelment"),
    (r"\bstartup\s+india\b|\bDPIIT\b", "DPIIT startup recognition"),
]


def extract_eligibility(pages: list[PageRef], estimated_value: float | None) -> list[Finding]:
    out: list[Finding] = []
    for ref in pages:
        for s in sentences(ref.text):
            low = s.lower()
            if re.search(TURNOVER_TRIG, low) and re.search(r"(minimum|at\s+least|not\s+less\s+than|should\s+be|shall\s+be|must|average|≥|>=|required|of\s+rs|of\s+inr|₹|%)", low):
                tail = s[re.search(TURNOVER_TRIG, s, re.I).start():]
                pm = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:\(?\s*[a-z ]{0,20}\)?\s*)?of\s+(?:the\s+)?(?:estimated|tender|bid|project|contract|put|ecv|annual)", tail, re.I)
                a = first_amount(tail)
                years = re.search(r"(?:last|preceding|past|immediately\s+preceding)\s+(\w+)\s+(?:\(\d\)\s*)?(?:financial\s+|f\.?y\.?\s*)?years?", low)
                ext = {"years": years.group(1) if years else None}
                if pm:
                    pct = float(pm.group(1))
                    ext["percent_of_value"] = pct
                    req = estimated_value * pct / 100 if estimated_value else None
                    out.append(_mk("min_turnover", "Minimum turnover", f"{pct:g}% of estimated value" + (f" (≈ ₹{req / 1e5:,.2f} L)" if req else ""), s, ref,
                                   normalized=req, unit="inr", group="financial", extra=ext))
                elif a and a[0] >= 1e4:
                    out.append(_mk("min_turnover", "Minimum turnover", a[1], s, ref, normalized=a[0], unit="inr", group="financial", extra=ext))
            if re.search(NETWORTH_TRIG, low):
                a = first_amount(s)
                neg = re.search(r"positive|not\s+(?:be\s+)?negative|should\s+not\s+be\s+eroded", low)
                if a or neg:
                    out.append(_mk("net_worth", "Net worth", a[1] if a else "Positive net worth", s, ref,
                                   normalized=a[0] if a else 0.0, unit="inr", group="financial"))
            if re.search(EXPERIENCE_TRIG, low) and re.search(r"(completed|executed|experience|supplied|similar)", low) and re.search(r"(\d|one|two|three)", low):
                pm = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(?:of\s+(?:the\s+)?(?:estimated|tender|bid|put|ecv|project|contract))", s, re.I)
                a = first_amount(s)
                yrs = re.search(r"(?:last|past|preceding)\s+(\d+|one|two|three|four|five|seven|ten)\s+years?", low)
                ext = {"years": yrs.group(1) if yrs else None}
                count = re.search(r"\b(one|two|three|1|2|3)\s+similar", low)
                if count:
                    ext["count"] = count.group(1)
                if pm:
                    pct = float(pm.group(1))
                    req = estimated_value * pct / 100 if estimated_value else None
                    ext["percent_of_value"] = pct
                    out.append(_mk("experience", "Similar work experience", f"Similar work(s) of {pct:g}% of estimated value" + (f" (≈ ₹{req / 1e5:,.2f} L)" if req else ""),
                                   s, ref, normalized=req, unit="inr", group="technical", extra=ext))
                elif a and a[0] >= 1e4:
                    out.append(_mk("experience", "Similar work experience", f"Similar work(s) of {a[1]}", s, ref, normalized=a[0], unit="inr", group="technical", extra=ext))
                elif yrs:
                    out.append(_mk("experience", "Similar work experience", f"Experience in last {yrs.group(1)} years", s, ref, group="technical", extra=ext, confidence=0.6))
            if re.search(r"\b(?:land\s+border|bordering\s+countr|rule\s+144\s*\(xi\))", low):
                out.append(_mk("geographic", "Land-border country restriction", "Bidders from countries sharing a land border need registration with the competent authority", s, ref, group="geographic"))
            elif re.search(r"\b(?:registered\s+(?:office|in)\s+(?:the\s+)?state|local\s+(?:supplier|contractor)|office\s+in\s+the\s+state|make\s+in\s+india|class[-\s]?i\s+local\s+supplier)\b", low):
                out.append(_mk("geographic", "Location / local content requirement", s[:160], s, ref, group="geographic", confidence=0.7))
            for pat, label in CERT_PATTERNS:
                m = re.search(pat, s, re.I)
                if m and re.search(r"(must|shall|should|required|mandatory|submit|valid|copy|certificate|registration|registered|licen)", low):
                    name = label.format(*(g for g in m.groups() if g)) if m.groups() else label
                    out.append(_mk("certification", "Required certification / registration", name, s, ref, normalized=name, group="certification"))
            if re.search(r"\b(?:shall|will|liable\s+to)\s+be\s+(?:summarily\s+)?(?:rejected|disqualified|treated\s+as\s+non[-\s]?responsive)|\bblack[-\s]?listed\b|\bdebarred\b|\bnot\s+(?:be\s+)?(?:eligible|considered)\b", low):
                out.append(_mk("disqualification", "Disqualification condition", s[:220], s, ref, group="disqualification", severity="high"))
            if re.search(r"\b(?:joint\s+venture|consortium|\bjv\b)", low) and re.search(r"(not\s+(?:be\s+)?(?:allowed|permitted|accepted)|allowed|permitted)", low):
                allowed = not re.search(r"not\s+(?:be\s+)?(?:allowed|permitted|accepted)", low)
                out.append(_mk("jv", "Joint venture / consortium", "JV/consortium allowed" if allowed else "JV/consortium not allowed", s, ref, group="technical"))
    return _dedupe(out)


DOC_CATALOGUE = [
    ("company_registration", "Company registration / incorporation", r"(certificate\s+of\s+incorporation|registration\s+certificate|partnership\s+deed|memorandum\s+of\s+association|proof\s+of\s+registration)"),
    ("gst", "GST registration certificate", r"\bGST(?:IN)?\b(?:\s+registration)?"),
    ("pan", "PAN card", r"\bPAN\b"),
    ("financials", "Audited financial statements / balance sheets", r"(audited\s+(?:balance\s+sheets?|financial\s+statements?|accounts)|balance\s+sheets?|profit\s+(?:and|&)\s+loss|CA\s+certificate\s+(?:for|of)\s+turnover|turnover\s+certificate)"),
    ("itr", "Income tax returns", r"\b(income\s+tax\s+returns?|ITR)\b"),
    ("experience_certs", "Experience / completion certificates", r"(experience\s+certificates?|completion\s+certificates?|work\s+orders?|performance\s+certificates?|client\s+certificates?)"),
    ("emd_proof", "EMD / bid security or exemption proof", r"(EMD|earnest\s+money|bid\s+security)(?:.{0,60})(?:receipt|proof|instrument|bank\s+guarantee|exemption|declaration|DD|demand\s+draft|FDR)"),
    ("msme", "MSME / Udyam certificate (for exemptions)", r"(udyam|MSME|MSE|NSIC)\s+(?:registration\s+)?certificate"),
    ("technical_docs", "Technical bid / specifications compliance", r"(technical\s+(?:bid|proposal|compliance)|compliance\s+(?:sheet|statement)|data\s*sheets?|catalogues?|brochures?)"),
    ("oem_auth", "OEM authorisation", r"(OEM\s+authori[sz]ation|manufacturer'?s?\s+authori[sz]ation)"),
    ("poa", "Power of attorney / authorisation", r"(power\s+of\s+attorney|board\s+resolution|letter\s+of\s+authori[sz]ation)"),
    ("affidavit", "Affidavit / undertaking (non-blacklisting etc.)", r"(affidavit|undertaking|self[-\s]declaration)"),
    ("integrity_pact", "Integrity pact", r"integrity\s+pact"),
    ("price_bid", "Price bid / BOQ", r"(price\s+bid|financial\s+bid|BOQ|bill\s+of\s+quantities)"),
    ("bank_solvency", "Bank solvency certificate", r"solvency\s+certificate"),
    ("labour", "Labour / EPF / ESIC registrations", r"(labou?r\s+licen[cs]e|EPF\s+registration|ESIC?\s+registration)"),
]


def extract_documents(pages: list[PageRef]) -> list[Finding]:
    out = []
    seen: set[str] = set()
    list_head = re.compile(r"(documents?\s+(?:to\s+be\s+(?:submitted|uploaded|enclosed)|required)|following\s+documents|check\s*-?\s*list|list\s+of\s+documents|enclosures)", re.I)
    for ref in pages:
        head = list_head.search(ref.text)
        in_list_from = head.start() if head else None
        pos = 0
        for s in sentences(ref.text):
            low = s.lower()
            found_at = ref.text.find(s[:25], pos)
            if found_at >= 0:
                pos = found_at
            context = re.search(r"(submit|upload|enclose|attach|copy\s+of|self[-\s]attested|scanned|documents?\s+(?:required|to\s+be)|checklist|along\s+with|furnish)", low)
            in_list = in_list_from is not None and pos >= in_list_from and len(s) < 220
            if not context and not in_list:
                continue
            for key, label, pat in DOC_CATALOGUE:
                if key in seen:
                    continue
                if re.search(pat, s, re.I):
                    seen.add(key)
                    out.append(_mk("required_document", "Required document", label, s, ref, normalized=key, group="documents"))
    return out


RISK_RULES = [
    ("liquidated_damages", "Liquidated damages / penalty", r"(liquidated\s+damages?|\bLD\b|penalty)\s.{0,120}?(\d+(?:\.\d+)?)\s*%", "medium"),
    ("high_performance_security", "High performance security", r"performance\s+(?:security|guarantee).{0,80}?(\d+(?:\.\d+)?)\s*%", "check"),
    ("no_price_variation", "Fixed price — no price variation", r"(no\s+price\s+(?:variation|escalation)|prices?\s+shall\s+(?:remain\s+)?(?:be\s+)?firm|firm\s+price|fixed\s+price)", "medium"),
    ("payment_delay", "Long payment cycle", r"payment.{0,80}?within\s+(\d{2,3})\s+days", "check"),
    ("mandatory_site_visit", "Mandatory site visit", r"(site\s+visit|site\s+inspection).{0,60}?(mandatory|compulsory|must)", "medium"),
    ("reverse_auction", "Reverse auction", r"reverse\s+auction", "low"),
    ("unlimited_liability", "Unlimited / uncapped liability", r"(unlimited\s+liability|liability\s+shall\s+not\s+be\s+limited)", "high"),
    ("termination_convenience", "Termination for convenience", r"terminat\w+\s+(?:the\s+contract\s+)?(?:for|at)\s+(?:its\s+)?convenience", "medium"),
    ("forfeiture", "EMD / security forfeiture", r"(forfeit\w*)", "medium"),
    ("arbitration_excluded", "No arbitration", r"(no\s+arbitration|arbitration\s+(?:shall\s+not|will\s+not)|not\s+be\s+subject\s+to\s+arbitration)", "high"),
    ("blacklisting", "Blacklisting clause", r"(black[-\s]?list\w*|debar\w*)", "medium"),
    ("retention", "Retention money", r"retention\s+money.{0,80}?(\d+(?:\.\d+)?)\s*%", "low"),
    ("warranty_long", "Long warranty / defect liability", r"(warranty|defect\s+liability\s+period|guarantee\s+period).{0,60}?(\d+)\s*(years?|months?)", "check"),
    ("option_clause", "Quantity can change (option clause)",
     r"increase\s+or\s+decrease\s+the\s+(?:contract\s+)?quantity(?:\s+or\s+contract\s+duration)?(?:\s+to\s+be\s+ordered)?\s+up\s+to\s+(\d+)\s*(?:%|percent)", "medium"),
]


def extract_risks(pages: list[PageRef]) -> list[Finding]:
    out = []
    seen: dict[str, int] = {}
    for ref in pages:
        for s in sentences(ref.text):
            for key, label, pat, sev in RISK_RULES:
                m = re.search(pat, s, re.I)
                if not m or seen.get(key, 0) >= 2:
                    continue
                severity = sev
                value = label
                if key == "high_performance_security":
                    pct = float(m.group(1))
                    if pct <= 5:
                        continue
                    severity = "medium" if pct <= 10 else "high"
                    value = f"Performance security of {pct:g}%"
                elif key == "payment_delay":
                    days = int(m.group(1))
                    if days < 45:
                        continue
                    severity = "medium" if days <= 90 else "high"
                    value = f"Payment within {days} days"
                elif key == "warranty_long":
                    n = int(m.group(2))
                    yrs = n if m.group(3).lower().startswith("y") else n / 12
                    if yrs < 3:
                        continue
                    severity = "medium"
                    value = f"Warranty / DLP of {n} {m.group(3)}"
                elif key == "liquidated_damages":
                    value = f"Liquidated damages / penalty ({m.group(2)}%)"
                elif key == "option_clause":
                    pct = int(m.group(1))
                    severity = "high" if pct > 25 else "medium"
                    value = f"Buyer may increase or decrease the quantity by up to {pct}% when placing the order — plan capacity and pricing for it"
                seen[key] = seen.get(key, 0) + 1
                out.append(_mk("risk", label, value, s, ref, normalized=key, group="risk", severity=severity))
    return out


DOC_LIST_HEAD = re.compile(r"documents?\s+(?:are|is)?\s*(?:required|to\s+be\s+submitted|needed)\s+(?:to\s+be\s+)?(?:attached|submitted|uploaded|enclosed|furnished)?", re.I)
SUB_ITEM = re.compile(r"^\s*(\d{1,2})\.(\d{1,2})\.?\s*(.+)$")
TOP_ITEM = re.compile(r"^\s*(\d{1,2})\.\s+\S")
LOCAL_OFFICE = re.compile(r"(?:main\s+office|head\s*office|\bHQ\b|registered\s+office|branch\s+office|office)[^.\n]{0,60}?"
                          r"(?:should|must|shall)\s+be\s+(?:located\s+|situated\s+)?in\s+([A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+)?)", re.S)
LOCAL_REG = re.compile(r"registered\s+with\s+the\s+(?:appropriate|concerned|competent)\s+authorities\s+in\s+([A-Z][A-Za-z]+)")
MIN_SERVICE_CHARGE = re.compile(r"service\s+charges?[^.\n]{0,80}?minimum\s+(?:of\s+)?([\d.]+)\s*%", re.I | re.S)
SOLVENCY = re.compile(r"solvency\s+certificate[^.\n]{0,160}", re.I)


def _looks_like_text(s: str) -> bool:
    """Reject OCR noise ('(e  e   np  i  o', '%.Asperformat...'): needs 2+ real words and mostly letters."""
    words = re.findall(r"[A-Za-z]{3,}", s)
    letters = sum(c.isalpha() for c in s)
    return len(s) >= 8 and len(words) >= 2 and s[:1].isalnum() and letters / max(len(s.replace(" ", "")), 1) > 0.7 \
        and not any(len(w) > 25 for w in words)


def extract_buyer_terms(pages: list[PageRef]) -> dict[str, list[Finding]]:
    """Buyer-added terms (GeM ATC, SLA, scope documents): numbered document lists, local-office rules,
    minimum service charge and solvency requirements — the conditions that most often decide eligibility."""
    docs, elig = [], []
    for ref in pages:
        lines = ref.text.splitlines()
        for i, line in enumerate(lines):
            if not DOC_LIST_HEAD.search(line):
                continue
            block = lines[i + 1:i + 60]
            for j, nxt in enumerate(block):
                if TOP_ITEM.match(nxt) and not SUB_ITEM.match(nxt):
                    break
                m = SUB_ITEM.match(nxt)
                if not m:
                    continue
                text = m.group(3).strip()
                for cont in block[j + 1:j + 3]:  # items wrapped onto the next line(s)
                    if SUB_ITEM.match(cont) or TOP_ITEM.match(cont) or len(text) > 180 or text.endswith((".", ")")):
                        break
                    text += " " + cont.strip()
                item = re.sub(r"\((?:copy|original)\s+re?r?quired\)|\s*as\s*per\s*format\s*attach.*$", "", text, flags=re.I).strip(" .,-:")
                item = re.sub(r"(?:\s+\S{1,2})+$", "", " ".join(item.split())).strip(" .,-:")  # trailing OCR crumbs
                if _looks_like_text(item):
                    docs.append(_mk("required_document", "Required document", item[:180], text, ref, group="submission", confidence=0.75))
        flat = " ".join(ref.text.split())
        for m in LOCAL_OFFICE.finditer(flat):
            elig.append(_mk("geographic", "Local office requirement", f"Bidder's office must be in {m.group(1)}", m.group(0), ref,
                            group="geographic", confidence=0.8, severity="check"))
        for m in LOCAL_REG.finditer(flat):
            elig.append(_mk("geographic", "Local registration requirement", f"Firm must be registered with the authorities in {m.group(1)}",
                            flat[max(0, m.start() - 60):m.end() + 80], ref, group="geographic", confidence=0.8))
        for m in MIN_SERVICE_CHARGE.finditer(flat):
            elig.append(_mk("commercial_condition", "Minimum service charge", f"Quoted service charge must be at least {m.group(1)}%",
                            m.group(0), ref, normalized=float(m.group(1)), unit="percent", group="financial", confidence=0.8))
        for m in SOLVENCY.finditer(flat):
            docs.append(_mk("required_document", "Required document", "Solvency certificate" + (" (up to the estimated contract cost)" if re.search(r"estimated\s+cost", m.group(0), re.I) else ""),
                            m.group(0), ref, group="financial", confidence=0.75))
    return {"documents": _dedupe(docs), "eligibility": _dedupe(elig)}


def extract_payment_terms(pages: list[PageRef]) -> list[Finding]:
    out = []
    for ref in pages:
        for s in sentences(ref.text):
            if re.search(r"\bpayment", s, re.I) and re.search(r"(\d+\s*%|within\s+\d+\s+days|on\s+(?:delivery|completion|acceptance)|milestone|running\s+account|RA\s+bill|advance)", s, re.I):
                out.append(_mk("payment_terms", "Payment terms", s[:200], s, ref, group="financial"))
                if len(out) >= 8:
                    return out
    return out


def extract_scope(pages: list[PageRef]) -> list[Finding]:
    out = []
    for ref in pages:
        txt = ref.text
        m = re.search(r"(scope\s+of\s+(?:the\s+)?(?:work|supply|services|contract)|brief\s+description|description\s+of\s+(?:the\s+)?work|work\s+description)\s*[:\-]?\s*(.{40,1500})", txt, re.I | re.S)
        if m:
            body = " ".join(m.group(2).split())
            body = re.split(r"\b(?:eligibility|qualification|instructions\s+to|general\s+conditions|terms\s+and\s+conditions)\b", body, flags=re.I)[0]
            out.append(_mk("scope", "Scope of work", body[:700], " ".join(m.group(0).split())[:600], ref, group="scope"))
        for s in sentences(txt):
            if re.search(r"\b(deliverables?|the\s+contractor\s+shall|the\s+bidder\s+shall\s+(?:supply|provide|install|design|execute)|shall\s+include)\b", s, re.I) and len(out) < 12:
                out.append(_mk("deliverable", "Deliverable / obligation", s[:220], s, ref, group="scope", confidence=0.65))
    return _dedupe(out)[:14]


def extract_contacts(pages: list[PageRef]) -> list[Finding]:
    out, seen = [], set()
    for ref in pages:
        for m in re.finditer(r"[\w.+-]+@[\w-]+\.[\w.-]+", ref.text):
            e = m.group(0).strip(".")
            if e.lower() not in seen:
                seen.add(e.lower())
                ctx = " ".join(ref.text[max(0, m.start() - 120): m.end() + 40].split())
                out.append(_mk("contact_email", "Contact email", e, ctx, ref, group="contacts"))
        for m in re.finditer(r"(?:\+91[\s-]?)?(?:0\d{2,4}[\s-]?\d{6,8}|[6-9]\d{9})\b", ref.text):
            ph = m.group(0)
            if ph not in seen:
                seen.add(ph)
                ctx = " ".join(ref.text[max(0, m.start() - 100): m.end() + 20].split())
                if re.search(r"(phone|tel|mobile|contact|ph\.?|fax)", ctx, re.I):
                    out.append(_mk("contact_phone", "Contact phone", ph, ctx, ref, group="contacts"))
        if len(out) > 10:
            break
    return out[:10]


BOQ_HEAD = {"desc": r"(description|item|particulars|specification|name)", "qty": r"(qty|quantity)", "unit": r"(unit|uom)", "rate": r"(rate|unit\s+price|price)", "amount": r"(amount|total|value)"}


def _num(s: str) -> float | None:
    s = (s or "").replace(",", "").replace("₹", "").replace("Rs.", "").strip()
    m = re.match(r"^-?\d+(?:\.\d+)?$", s)
    return float(s) if m else None


def extract_boq(tables: list[dict], doc: str, doc_id: int) -> list[dict]:
    items = []
    for t in tables:
        rows = t["rows"]
        header_idx, cols = None, {}
        for hi, row in enumerate(rows[:8]):
            found = {}
            for ci, cell in enumerate(row):
                for key, pat in BOQ_HEAD.items():
                    if key not in found and re.search(pat, cell or "", re.I):
                        found[key] = ci
            if "desc" in found and ("qty" in found or "rate" in found):
                header_idx, cols = hi, found
                break
        if header_idx is None:
            continue
        for row in rows[header_idx + 1:]:
            desc = row[cols["desc"]] if cols["desc"] < len(row) else ""
            if not desc or len(desc) < 3:
                continue
            qty = _num(row[cols["qty"]]) if "qty" in cols and cols["qty"] < len(row) else None
            rate = _num(row[cols["rate"]]) if "rate" in cols and cols["rate"] < len(row) else None
            amt = _num(row[cols["amount"]]) if "amount" in cols and cols["amount"] < len(row) else None
            if qty is None and rate is None and amt is None:
                continue
            items.append({"description": " ".join(desc.split())[:300], "quantity": qty, "unit": row[cols["unit"]] if "unit" in cols and cols["unit"] < len(row) else None,
                          "rate": rate, "amount": amt if amt is not None else (qty * rate if qty and rate else None),
                          "doc": doc, "doc_id": doc_id, "page": t.get("page")})
        if len(items) > 400:
            break
    return items


def _dedupe(fs: list[Finding]) -> list[Finding]:
    seen, out = set(), []
    for f in fs:
        key = (f.field, str(f.normalized if f.normalized is not None else f.value).lower()[:80])
        if key in seen:
            continue
        seen.add(key)
        out.append(f)
    return out


def contradictions(findings: list[Finding]) -> list[dict]:
    """Same field with materially different values in different places."""
    by: dict[str, list[Finding]] = {}
    for f in findings:
        if f.field in ("emd", "estimated_value", "tender_fee", "bid_submission_end", "bid_opening", "min_turnover", "completion_period", "performance_security"):
            by.setdefault(f.field, []).append(f)
    out = []
    for fld, fs in by.items():
        vals: dict[str, Finding] = {}
        for f in fs:
            key = f"{float(f.normalized):.0f}" if isinstance(f.normalized, (int, float)) else str(f.normalized)[:10]
            vals.setdefault(key, f)
        if len(vals) > 1:
            items = list(vals.values())[:4]
            out.append({"field": fld, "label": items[0].label, "values": [{"value": f.value, "doc": f.doc, "page": f.page, "page_label": f.page_label, "quote": f.quote} for f in items]})
    return out


def best(findings: list[Finding], field_: str, prefer: str = "first") -> Finding | None:
    fs = [f for f in findings if f.field == field_]
    if not fs:
        return None
    if prefer == "max":
        return max(fs, key=lambda f: f.normalized if isinstance(f.normalized, (int, float)) else 0)
    if prefer == "latest_doc":
        return fs[-1]
    return fs[0]
