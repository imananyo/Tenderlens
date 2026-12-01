"""World Bank procurement notices — official public JSON API (verified 2026-11-28).

API: https://search.worldbank.org/api/v2/procnotices?format=json
Notices published under World Bank-financed projects. Open-access data; we page politely (rows<=100, 1 req/s).
"""
from __future__ import annotations

import html
import re
import time
from collections.abc import Iterator
from datetime import datetime, timedelta

import httpx

from app.ingestion.base import BaseConnector, ConnectorInfo, RawRecord, TenderIn

API = "https://search.worldbank.org/api/v2/procnotices"
DETAIL = "https://projects.worldbank.org/en/projects-operations/procurement-detail/{id}"
GROUP = {"GO": "goods", "CW": "works", "CS": "services", "NC": "services"}
GROUP_LABEL = {"GO": "Goods", "CW": "Civil works", "CS": "Consulting services", "NC": "Non-consulting services"}
OPEN_TYPES = ["Invitation for Bids", "Request for Expression of Interest", "Invitation for Prequalification"]


def _date(s: str | None) -> datetime | None:
    if not s:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%d-%b-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _text(h: str) -> str:
    t = re.sub(r"<[^>]+>", " ", h or "")
    return re.sub(r"\s+", " ", html.unescape(t)).strip()


class WorldBankConnector(BaseConnector):
    info = ConnectorInfo(
        key="worldbank", name="World Bank procurement notices", official_source="https://projects.worldbank.org/en/projects-operations/procurement",
        access_method="Official public JSON API (search.worldbank.org/api/v2/procnotices)", scope="global", data_origin="verified",
        enabled=True, verified=True, notes="Open notices (IFB/REOI/prequalification). Values are rarely published in notices.",
        schedule_minutes=360, allowed_hosts=("search.worldbank.org",),
    )

    def __init__(self, rows: int = 100, max_pages: int = 5, india_pages: int = 10, client: httpx.Client | None = None, sleep: float = 1.0):
        self.rows, self.max_pages, self.india_pages, self.sleep = rows, max_pages, india_pages, sleep
        self.client = client or httpx.Client(timeout=40, headers={"User-Agent": "Tenderlens/1.0 (procurement research)"})

    def fetch(self, since: datetime | None = None, limit: int | None = None) -> Iterator[RawRecord]:
        """Two passes: India-financed projects (deep, up to a year back) then the latest global notices."""
        got = 0
        seen: set[str] = set()
        passes = [({"project_ctry_name_exact": "India"}, since or (datetime.utcnow() - timedelta(days=365)), self.india_pages),
                  ({}, since or (datetime.utcnow() - timedelta(days=45)), self.max_pages)]
        for extra, cutoff, pages in passes:
            for rec in self._pages(extra, cutoff, pages):
                if rec.source_id in seen:
                    continue
                seen.add(rec.source_id)
                yield rec
                got += 1
                if limit and got >= limit:
                    return

    def _pages(self, extra: dict, since: datetime, max_pages: int) -> Iterator[RawRecord]:
        for ntype in OPEN_TYPES:
            for page in range(max_pages):
                params = {"format": "json", "rows": self.rows, "os": page * self.rows, "notice_type_exact": ntype,
                          "srt": "noticedate", "order": "desc", **extra}
                r = self.client.get(API, params=params)
                r.raise_for_status()
                notices = r.json().get("procnotices") or []
                if not notices:
                    break
                stop = False
                for n in notices:
                    nd = _date(n.get("noticedate"))
                    if nd and nd < since:
                        stop = True
                        break
                    yield RawRecord(source_id=n.get("id", ""), payload=n)
                if stop:
                    break
                time.sleep(self.sleep)

    def normalize(self, raw: RawRecord) -> TenderIn | None:
        n = raw.payload
        nid = n.get("id")
        if not nid:
            return None
        title = n.get("bid_description") or n.get("project_name") or ""
        country = n.get("project_ctry_name") or n.get("contact_ctry_name") or "Unknown"
        published = _date(n.get("noticedate"))
        deadline = _date(n.get("submission_deadline_date"))
        if deadline and n.get("submission_deadline_time"):
            try:
                hh, mm = n["submission_deadline_time"].split(":")[:2]
                deadline = deadline.replace(hour=int(hh), minute=int(mm))
            except ValueError:
                pass
        now = datetime.utcnow()
        status = "active" if (deadline is None or deadline >= now) else "closed"
        body = _text(n.get("notice_text", ""))
        return TenderIn(
            source_portal="worldbank", source_tender_id=nid, reference_number=n.get("bid_reference_no"),
            title=title[:500], description=f"{n.get('notice_type', '')} — {n.get('project_name', '')}. {body[:3000]}",
            organisation=n.get("contact_organization") or f"Implementing agency, {country}", organisation_kind="agency",
            country=country, scope="india" if country == "India" else "global",
            state=None, city=None, category=GROUP_LABEL.get(n.get("procurement_group", ""), "General"),
            form_of_contract=n.get("procurement_method_name"),
            industry="International", procurement_type=GROUP.get(n.get("procurement_group", ""), "goods"),
            tender_type="eoi" if "Expression" in (n.get("notice_type") or "") else "open",
            estimated_value=None, currency="USD", published_date=published, closing_date=deadline, status=status,
            funding_agency="World Bank", sector=n.get("project_name"), source_url=DETAIL.format(id=nid),
            data_origin="verified", last_updated=published,
        )
