"""Turns free text or filter dicts into a structured TenderQuery.

Deterministic on purpose: the AI assistant calls this first and only asks an LLM to refine
when the deterministic parse leaves meaningful text behind.

Syntax supported in the search box:
  solar panel, inverter      -> any of the phrases ("solar panel" OR "inverter"); words in a phrase are ANDed
  "exact phrase"             -> exact substring match
  -maintenance / not maintenance / excluding maintenance -> negative keyword
  > 50 lakh, < 2 cr, between 10 L and 1 Cr, worth more than 5 crore, above 1cr -> value range
  in West Bengal / Kolkata   -> state / city
  closing in next 15 days, closing this week, closing today -> closing window
  awarded / active / closed / under evaluation -> status
  works / goods / services   -> procurement type
  GeM / CPPP / IREPS ...     -> portal
  2026_NHAI_277028_1, GEM/2026/B/1234567, TL-26-000123 -> tender id
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field

from app.services.geo import CITIES, STATE_ALIASES, STATES

UNIT = {
    "cr": 1e7, "crore": 1e7, "crores": 1e7, "c": 1e7,
    "l": 1e5, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5,
    "k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9,
}
NUM = r"(\d+(?:[.,]\d+)*)\s*(crores?|cr|c|lakhs?|lacs?|lac|l|thousand|k|million|mn|m|billion|bn|b)?\b"

PORTAL_WORDS = {
    "gem": "gem", "government e-marketplace": "gem", "cppp": "cppp", "eprocure": "cppp", "etenders": "etenders",
    "ireps": "ireps", "railway": "ireps", "railways": "ireps", "defproc": "defproc", "pmgsy": "pmgsy",
    "world bank": "worldbank", "worldbank": "worldbank", "ungm": "ungm", "adb": "adb",
}
STATUS_WORDS = {
    "awarded": "awarded", "aoc": "awarded", "won": "awarded", "results": "awarded",
    "active": "active", "live": "active", "open": "active", "ongoing": "active",
    "closed": "closed", "expired": "closed", "under evaluation": "under_evaluation", "evaluation": "under_evaluation",
    "cancelled": "cancelled", "canceled": "cancelled",
}
PROC_WORDS = {"works": "works", "work": "works", "civil works": "works", "goods": "goods", "supply": "goods", "services": "services", "service": "services"}
TENDER_ID_PATTERNS = [
    r"\b\d{4}_[A-Z][A-Z0-9]+_\d+_\d+\b",
    r"\bGEM/\d{4}/[A-Z]/\d+\b",
    r"\bTL-\d{2}-\d{4,}\b",
]
FILLER = {
    "find", "show", "me", "list", "get", "search", "tenders", "tender", "bids", "bid", "for", "of", "the", "a", "an",
    "in", "at", "with", "worth", "value", "valued", "more", "than", "less", "above", "below", "over", "under", "and",
    "all", "any", "please", "which", "are", "is", "that", "from", "by", "related", "to", "government", "govt", "opportunities",
    "state", "india", "rs", "inr", "₹", "upto", "up", "within", "next", "days", "day", "closing", "due", "deadline",
    "between", "only", "latest", "new", "recent", "what", "who", "i", "my", "can", "could",
}


class TenderQuery(BaseModel):
    text: str = ""
    any_of: list[str] = Field(default_factory=list)  # phrases; a tender matches if it contains every word of at least one phrase
    exact: list[str] = Field(default_factory=list)
    exclude: list[str] = Field(default_factory=list)
    tender_id: str | None = None
    states: list[str] = Field(default_factory=list)
    cities: list[str] = Field(default_factory=list)
    buyer_ids: list[int] = Field(default_factory=list)
    organisations: list[str] = Field(default_factory=list)  # name contains
    portals: list[str] = Field(default_factory=list)  # portal codes
    category_ids: list[int] = Field(default_factory=list)
    categories: list[str] = Field(default_factory=list)  # names
    industries: list[str] = Field(default_factory=list)
    statuses: list[str] = Field(default_factory=list)
    procurement_types: list[str] = Field(default_factory=list)
    tender_types: list[str] = Field(default_factory=list)
    value_min: float | None = None
    value_max: float | None = None
    emd_min: float | None = None
    emd_max: float | None = None
    emd_required: str | None = None  # "yes" = EMD payable, "no" = bid needs no EMD
    published_from: date | None = None
    published_to: date | None = None
    closing_from: date | None = None
    closing_to: date | None = None
    closing_within_days: int | None = None
    data_origins: list[str] = Field(default_factory=list)
    scope: str = "india"  # india | global | all
    countries: list[str] = Field(default_factory=list)
    funding_agencies: list[str] = Field(default_factory=list)
    sectors: list[str] = Field(default_factory=list)
    search_boq: bool = False
    mode: str = "hybrid"  # keyword | semantic | hybrid
    sort: str = "relevance"  # relevance | newest | closing_soon | value_desc | value_asc
    exclude_rejected_for_user: bool = True

    def describe(self) -> str:
        bits = []
        if self.any_of:
            bits.append(" OR ".join(f'"{p}"' for p in self.any_of))
        if self.exact:
            bits.append("exact: " + ", ".join(self.exact))
        if self.exclude:
            bits.append("excluding " + ", ".join(self.exclude))
        if self.tender_id:
            bits.append(f"tender id {self.tender_id}")
        if self.states:
            bits.append("in " + ", ".join(self.states))
        if self.cities:
            bits.append("city " + ", ".join(self.cities))
        if self.organisations:
            bits.append("org " + ", ".join(self.organisations))
        if self.portals:
            bits.append("portal " + ", ".join(self.portals))
        if self.statuses:
            bits.append("status " + ", ".join(self.statuses))
        if self.procurement_types:
            bits.append(", ".join(self.procurement_types))
        if self.value_min is not None:
            bits.append(f"value ≥ {fmt_value(self.value_min)}")
        if self.value_max is not None:
            bits.append(f"value ≤ {fmt_value(self.value_max)}")
        if self.emd_required == "no":
            bits.append("no EMD")
        elif self.emd_required == "yes":
            bits.append("EMD required")
        if self.emd_min is not None:
            bits.append(f"EMD ≥ ₹{self.emd_min:,.0f}")
        if self.emd_max is not None:
            bits.append(f"EMD ≤ ₹{self.emd_max:,.0f}")
        if self.closing_within_days is not None:
            bits.append(f"closing within {self.closing_within_days} days")
        return "; ".join(bits) or "all tenders"


def fmt_value(v: float) -> str:
    if v >= 1e7:
        return f"₹{v / 1e7:g} Cr"
    if v >= 1e5:
        return f"₹{v / 1e5:g} L"
    return f"₹{v:,.0f}"


def to_amount(num: str, unit: str | None, default_unit: str | None = None) -> float:
    n = float(num.replace(",", ""))
    u = (unit or default_unit or "").lower()
    return n * UNIT.get(u, 1.0)


def _take(pattern: str, text: str, flags=re.I) -> tuple[re.Match | None, str]:
    m = re.search(pattern, text, flags)
    if not m:
        return None, text
    return m, (text[: m.start()] + " " + text[m.end():])


def parse(text: str, base: TenderQuery | None = None, today: date | None = None) -> TenderQuery:
    q = base.model_copy(deep=True) if base else TenderQuery()
    q.text = text
    today = today or date.today()
    t = " " + (text or "") + " "

    # tender ids (case-sensitive patterns)
    for pat in TENDER_ID_PATTERNS:
        m, t2 = _take(pat, t, flags=re.I)
        if m:
            q.tender_id = m.group(0).upper()
            t = t2

    # EMD (before negatives and value ranges, so "without EMD" / "EMD under 50000" are not read as those)
    m, t = _take(r"\b(?:no|without|nil|zero)\s+emd\b|\bemd\s+(?:not\s+required|exempt(?:ed)?|nil|free)\b|\bemd[- ]free\b", t)
    if m:
        q.emd_required = "no"
    m, t = _take(rf"\bemd\s+(?:<=?|less than|below|under|upto|up to|max(?:imum)?|within)\s*(?:rs\.?|₹|inr)?\s*{NUM}", t)
    if m:
        q.emd_max = to_amount(m.group(1), m.group(2))
    m, t = _take(rf"\bemd\s+(?:>=?|more than|above|over|at least|min(?:imum)?)\s*(?:rs\.?|₹|inr)?\s*{NUM}", t)
    if m:
        q.emd_min = to_amount(m.group(1), m.group(2))
    m, t = _take(r"\b(?:with\s+emd|emd\s+required)\b", t)
    if m and q.emd_required is None:
        q.emd_required = "yes"

    # negatives: -word, -"two words", not word, excluding word(s), except word
    for m in re.finditer(r'(?:^|\s)-"([^"]+)"', text or ""):
        q.exclude.append(m.group(1).strip().lower())
    t = re.sub(r'(?:^|\s)-"[^"]+"', " ", t)
    # exact phrases
    for m in re.finditer(r'"([^"]+)"', t):
        q.exact.append(m.group(1).strip())
    t = re.sub(r'"[^"]+"', " ", t)

    for m in re.finditer(r"(?:^|\s)-([a-zA-Z][\w]*)", t):
        q.exclude.append(m.group(1).strip().lower())
    t = re.sub(r"(?:^|\s)-([a-zA-Z][\w]*)", " ", t)
    neg = r"\b(?:not|excluding|exclude|except|without)\s+([a-z][a-z ]*?)(?=,|\s*$|\s+(?:in|with|worth|closing|and|above|below|over|under|more|less|between)\b|\s*[<>])"
    for m in re.finditer(neg, t, re.I):
        q.exclude.append(m.group(1).strip().lower())
    t = re.sub(neg, " ", t, flags=re.I)

    # upper-case state abbreviations in the original text (UP, MP, WB, TN, AP, HP, J&K)
    for abbr in re.findall(r"\b(UP|MP|WB|TN|AP|HP)\b|(J&K)", t):
        a = (abbr[0] or abbr[1]).lower()
        st = STATE_ALIASES.get(a)
        if st and st not in q.states:
            q.states.append(st)
    t = re.sub(r"\b(?:UP|MP|WB|TN|AP|HP)\b|J&K", " ", t)

    # value ranges
    m, t = _take(rf"between\s+(?:rs\.?|₹|inr)?\s*{NUM}\s+(?:and|to|-)\s+(?:rs\.?|₹|inr)?\s*{NUM}", t)
    if m:
        hi_unit = m.group(4)
        q.value_min = to_amount(m.group(1), m.group(2), hi_unit)
        q.value_max = to_amount(m.group(3), hi_unit)
    m, t = _take(rf"(?:>=?|more than|greater than|above|over|exceeding|at least|minimum|min)\s*(?:rs\.?|₹|inr)?\s*{NUM}", t)
    if m:
        q.value_min = to_amount(m.group(1), m.group(2))
    m, t = _take(rf"(?:<=?|less than|below|under|upto|up to|maximum|max|within)\s*(?:rs\.?|₹|inr)?\s*{NUM}(?!\s*days?)", t)
    if m and m.group(2):  # require a unit for "<" so "under 15 days" isn't a value
        q.value_max = to_amount(m.group(1), m.group(2))
    elif m:
        # put the text back: it wasn't a value
        t = t + " " + m.group(0)

    # closing window
    m, t = _take(r"clos(?:ing|es|e)\s+(?:in\s+)?(?:the\s+)?(?:next|within|in)\s+(\d+)\s+days?", t)
    if m:
        q.closing_within_days = int(m.group(1))
    else:
        m, t = _take(r"(?:next|within)\s+(\d+)\s+days?", t)
        if m:
            q.closing_within_days = int(m.group(1))
    m, t = _take(r"clos(?:ing|es)\s+(today|tomorrow|this week|this month)", t)
    if m:
        q.closing_within_days = {"today": 0, "tomorrow": 1, "this week": 7, "this month": 30}[m.group(1).lower()]
    m, t = _take(r"(?:published|posted)\s+(?:in\s+)?(?:the\s+)?(?:last|past)\s+(\d+)\s+days?", t)
    if m:
        q.published_from = today - timedelta(days=int(m.group(1)))
    m, t = _take(r"(?:published|posted)\s+today", t)
    if m:
        q.published_from = today

    low = t.lower()
    # statuses
    for word, st in sorted(STATUS_WORDS.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(word)}\b", low):
            if st not in q.statuses:
                q.statuses.append(st)
            low = re.sub(rf"\b{re.escape(word)}\b", " ", low)
    # portals
    for word, code in sorted(PORTAL_WORDS.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(word)}\b", low):
            if code not in q.portals:
                q.portals.append(code)
            low = re.sub(rf"\b{re.escape(word)}\b", " ", low)
    # states (longest first)
    for s in sorted(STATES, key=len, reverse=True):
        if re.search(rf"\b{re.escape(s.lower())}\b", low):
            q.states.append(s)
            low = re.sub(rf"\b{re.escape(s.lower())}\b", " ", low)
    for alias, s in STATE_ALIASES.items():
        if len(alias) > 2 and re.search(rf"(?<![\w&]){re.escape(alias)}(?![\w&])", low):
            if s not in q.states:
                q.states.append(s)
            low = re.sub(rf"(?<![\w&]){re.escape(alias)}(?![\w&])", " ", low)
    for city, state in CITIES.items():
        if re.search(rf"\b{re.escape(city.lower())}\b", low):
            if city not in q.cities:
                q.cities.append(city)
            low = re.sub(rf"\b{re.escape(city.lower())}\b", " ", low)
    # procurement type: only when used as a standalone qualifier
    for word, pt in sorted(PROC_WORDS.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(word)}\s+(?:tenders?|contracts?|only)\b", low):
            if pt not in q.procurement_types:
                q.procurement_types.append(pt)
            low = re.sub(rf"\b{re.escape(word)}\s+(?=(?:tenders?|contracts?|only)\b)", " ", low)

    # remaining keywords: commas split alternatives
    phrases = []
    for part in re.split(r",|\bor\b|;|\|", low):
        words = [w for w in re.findall(r"[a-z0-9][a-z0-9\-/\.]*", part) if w not in FILLER and not re.fullmatch(r"\d+", w)]
        if words:
            phrases.append(" ".join(words))
    for p in phrases:
        if p not in q.any_of:
            q.any_of.append(p)
    return q


def merge_filters(q: TenderQuery, filters: dict) -> TenderQuery:
    """Overlay explicit UI filters on a parsed query."""
    data = q.model_dump()
    for k, v in (filters or {}).items():
        if k not in data or v in (None, "", []):
            continue
        if isinstance(data[k], list):
            vals = v if isinstance(v, list) else [v]
            data[k] = list(dict.fromkeys([*data[k], *vals]))
        else:
            data[k] = v
    return TenderQuery.model_validate(data)


def closing_window(q: TenderQuery, now: datetime) -> tuple[datetime | None, datetime | None]:
    lo = datetime.combine(q.closing_from, datetime.min.time()) if q.closing_from else None
    hi = datetime.combine(q.closing_to, datetime.max.time()) if q.closing_to else None
    if q.closing_within_days is not None:
        lo = max(lo, now) if lo else now
        end = datetime.combine((now + timedelta(days=q.closing_within_days)).date(), datetime.max.time())
        hi = min(hi, end) if hi else end
    return lo, hi
