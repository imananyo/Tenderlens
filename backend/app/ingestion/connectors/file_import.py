"""Import tenders from a file the user obtained themselves.

This is how portals that do not allow automated collection (IREPS and Maharashtra block all crawlers in
robots.txt; NIC search pages are CAPTCHA-protected) get into Tenderlens: the user signs in / searches on the
portal as normal, downloads or saves the result list, and uploads it (or drops it into the imports inbox).

Accepted: CSV, Excel (.xlsx/.xls) and saved web pages (.html/.htm). NIC/GePNIC listing pages (CPPP, eTenders and
state portals) are parsed with the same parser as the live connector; other pages use their first table whose
headings look like a tender list. Column names are matched case-insensitively against common aliases, including
IREPS and NIC headings.

Rows are stored as data_origin="unverified_import": they came from the official portal but via the user's file.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pandas as pd

from app.core.db import ist_now
from app.ingestion.base import BaseConnector, ConnectorInfo, RawRecord, TenderIn
from app.services.query_parser import to_amount

ALIASES = {
    "source_tender_id": ["tender_id", "tender id", "bid number", "bid no", "bid no.", "tender no", "tender no.", "tender number",
                         "nit no", "id", "source_tender_id", "tender reference number"],
    "combined_title": ["title and ref.no./tender id", "title and ref.no/tender id", "title and ref no./tender id"],
    "title": ["title", "tender title", "work description", "item", "items", "description of work", "name of work",
              "tender description", "brief description", "work name", "subject"],
    "description": ["description", "details", "scope"],
    "organisation": ["organisation", "organization", "department", "buyer", "ministry", "org name", "organisation name",
                     "organisation chain", "deptt./rly. unit", "deptt/rly unit", "dept./rly. unit", "railway unit",
                     "department name", "office"],
    "state": ["state", "location state"],
    "city": ["city", "district", "location", "work area"],
    "category": ["category", "product category", "work type", "tender category", "tender type"],
    "estimated_value": ["estimated_value", "value", "tender value", "estimated cost", "amount", "ecv",
                        "advertised value", "estimated value", "tender value in ₹", "approx. cost"],
    "emd": ["emd", "emd amount", "bid security", "earnest money"],
    "tender_fee": ["tender fee", "fee", "document fee", "tender document cost"],
    "published_date": ["published_date", "published", "publish date", "start date", "bid start date", "e-published date",
                       "published date", "date of publication"],
    "closing_date": ["closing_date", "closing", "closing date", "end date", "bid end date", "due date", "last date",
                     "bid submission closing date", "due date/time", "due date & time", "closing date & time",
                     "bid submission end date"],
    "bid_opening_date": ["opening date", "tender opening date", "bid opening date", "opening date & time"],
    "source_url": ["url", "link", "source_url", "source url"],
    "source_portal": ["portal", "source", "source_portal"],
    "procurement_type": ["type", "procurement type", "form of contract", "nature of work"],
}
TENDER_ID = re.compile(r"\[(\d{4}_[A-Za-z0-9&\-]+_\d+_\d+)\]")
BRACKETS = re.compile(r"\[([^\[\]]+)\]")


def _parse_value(v) -> float | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace("₹", "").replace("Rs.", "").replace("INR", "").strip()
    m = re.match(r"([\d,\.]+)\s*(cr|crore|crores|l|lakh|lakhs|lac)?", s, re.I)
    if not m:
        return None
    try:
        return to_amount(m.group(1), m.group(2))
    except ValueError:
        return None


def _parse_date(v) -> datetime | None:
    if v is None or (isinstance(v, float) and pd.isna(v)) or v == "":
        return None
    try:
        d = pd.to_datetime(v, dayfirst=True, errors="coerce")
        return None if pd.isna(d) else d.to_pydatetime().replace(tzinfo=None)
    except Exception:
        return None


def _clean(v) -> str | None:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = " ".join(str(v).split())
    return s if s and s.lower() != "nan" else None


def _norm_header(c) -> str:
    return " ".join(str(c).replace("\n", " ").split()).lower().strip()


def _map_columns(columns) -> dict[str, str]:
    cols = {_norm_header(c): c for c in columns}
    mapping: dict[str, str] = {}
    for field, names in ALIASES.items():
        for n in names:
            if n in cols and cols[n] not in mapping.values():
                mapping[field] = cols[n]
                break
    return mapping


class FileImportConnector(BaseConnector):
    def __init__(self, path: str | Path, portal: str = "import", data_origin: str = "unverified_import"):
        from app.ingestion.registry import PORTAL_CATALOGUE

        self.path = Path(path)
        self.portal = (portal or "import").lower().strip()
        cat = {c[0]: c for c in PORTAL_CATALOGUE}.get(self.portal)
        self.portal_url = cat[2] if cat else ""
        self.portal_state = cat[5] if cat else None
        self.info = ConnectorInfo(
            key="file_import", name="File import (CSV/XLSX/HTML)", official_source="User-provided file",
            access_method="Upload", data_origin=data_origin, enabled=True, verified=False,
            notes="Rows are marked unverified until reviewed.", schedule_minutes=0,
        )

    # -- reading -----------------------------------------------------------------
    def _html_rows(self) -> list[dict]:
        from app.ingestion.connectors.gepnic import parse_listing

        text = self.path.read_text(encoding="utf-8", errors="replace")
        rows, _next = parse_listing(text, self.portal_url or "https://example.invalid/")
        if rows:  # NIC/GePNIC "Latest Active Tenders" / search results page
            return [{"source_tender_id": r["tender_id"], "title": r["title"], "reference": r["reference"], "organisation": r["org_chain"],
                     "published_date": r["published"], "closing_date": r["closing"], "bid_opening_date": r["opening"]} for r in rows]
        from io import StringIO

        best: list[dict] = []
        for df in pd.read_html(StringIO(text)):
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = [" ".join(str(x) for x in c if "Unnamed" not in str(x)) for c in df.columns]
            mapping = _map_columns(df.columns)
            if ("title" in mapping or "combined_title" in mapping) and len(df) > len(best):
                best = [{f: row[c] for f, c in mapping.items()} for _, row in df.iterrows()]
        return best

    def _rows(self) -> list[dict]:
        ext = self.path.suffix.lower()
        if ext in (".html", ".htm"):
            return self._html_rows()
        df = pd.read_excel(self.path) if ext in (".xlsx", ".xls") else pd.read_csv(self.path)
        mapping = _map_columns(df.columns)
        return [{f: row[c] for f, c in mapping.items()} for _, row in df.iterrows()]

    def fetch(self, since=None, limit=None) -> Iterator[RawRecord]:
        for i, rec in enumerate(self._rows()):
            if limit and i >= limit:
                break
            combined = _clean(rec.pop("combined_title", None))
            if combined:  # NIC "[Title] [Ref No][2026_ORG_123_1]" cell
                tid = TENDER_ID.search(combined)
                parts = [p.strip() for p in BRACKETS.findall(combined)]
                rec.setdefault("title", parts[0] if parts else combined)
                if tid:
                    rec.setdefault("source_tender_id", tid.group(1))
                    rec.setdefault("reference", next((p for p in parts[1:] if p != tid.group(1)), None))
            sid = _clean(rec.get("source_tender_id")) or f"{self.path.stem}-{i}"
            yield RawRecord(source_id=sid, payload=rec)

    def normalize(self, raw: RawRecord) -> TenderIn | None:
        p = raw.payload
        title = _clean(p.get("title"))
        if not title:
            return None
        closing = _parse_date(p.get("closing_date"))
        status = "active" if closing is None or closing >= ist_now() else "closed"
        ptype = (_clean(p.get("procurement_type")) or "goods").lower()
        url = _clean(p.get("source_url")) or ""
        org = _clean(p.get("organisation"))
        chain = [c.strip() for c in (org or "").split("||") if c.strip()]
        return TenderIn(
            source_portal=(_clean(p.get("source_portal")) or self.portal).lower(),
            source_tender_id=(_clean(p.get("source_tender_id")) or raw.source_id)[:150], title=title[:500],
            reference_number=_clean(p.get("reference")),
            description=_clean(p.get("description")) or "",
            organisation=chain[-1] if chain else None, parent_organisation=chain[0] if len(chain) > 1 else None,
            department=chain[1] if len(chain) > 2 else None,
            state=_clean(p.get("state")) or self.portal_state, city=_clean(p.get("city")),
            category=_clean(p.get("category")),
            procurement_type="works" if "work" in ptype else "services" if "serv" in ptype else "goods",
            estimated_value=_parse_value(p.get("estimated_value")), emd=_parse_value(p.get("emd")), tender_fee=_parse_value(p.get("tender_fee")),
            published_date=_parse_date(p.get("published_date")), closing_date=closing, bid_opening_date=_parse_date(p.get("bid_opening_date")),
            status=status, source_url=url if url.startswith("http") else (self.portal_url or ""), data_origin=self.info.data_origin,
        )
