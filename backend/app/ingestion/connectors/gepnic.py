"""NIC GePNIC e-procurement portals (CPPP/eProcure, CPSE eTenders and most state portals).

What we read: the public "Latest Active Tenders" listing (page=FrontEndLatestActiveTenders), which any
visitor can open without signing in or solving a CAPTCHA. We do NOT touch tender search, document
download or bidder pages (CAPTCHA/login protected), and we never solve or bypass a CAPTCHA.

Politeness: robots.txt is checked before every run (a Disallow stops the run), one request every
`delay` seconds, a page cap per run, and a descriptive User-Agent. Maintenance pages are detected and
reported as "source unavailable" so the scheduler simply retries on the next cycle.
"""
from __future__ import annotations

import re
import time
import urllib.robotparser
from collections.abc import Iterator
from datetime import datetime
from urllib.parse import urljoin, urlparse

import httpx
from lxml import html as lh

from app.core.db import ist_now
from app.ingestion.base import BaseConnector, ConnectorInfo, RawRecord, TenderIn

UA = "Tenderlens/1.0 (+tender aggregator; respects robots.txt)"
LISTING = "?page=FrontEndLatestActiveTenders&service=page"
TENDER_ID = re.compile(r"\[(\d{4}_[A-Za-z0-9&\-]+_\d+_\d+)\]")
BRACKETS = re.compile(r"\[([^\[\]]+)\]")
WORKS = re.compile(r"\b(construction|civil|repair|renovation|road|building|work|works|bridge|drain|pipeline|laying|maintenance of)\b", re.I)
SERVICES = re.compile(r"\b(service|services|hiring|consultan|manpower|outsourc|annual maintenance|amc|security|housekeeping|catering|survey)\b", re.I)


class SourceUnavailable(RuntimeError):
    """Portal is down for maintenance or returned a server error."""


class RobotsDisallowed(RuntimeError):
    pass


def parse_date(s: str | None) -> datetime | None:
    s = " ".join((s or "").split())
    for fmt in ("%d-%b-%Y %I:%M %p", "%d-%b-%Y %H:%M", "%d-%b-%Y", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def classify(title: str) -> str:
    if SERVICES.search(title):
        return "services"
    if WORKS.search(title):
        return "works"
    return "goods"


def is_maintenance(resp: httpx.Response) -> bool:
    if "Announcement.html" in str(resp.url):
        return True
    head = resp.text[:4000].lower()
    return "portal maintenance" in head or "under maintenance" in head


def parse_listing(page_html: str, page_url: str) -> tuple[list[dict], str | None]:
    """Return (rows, next_page_url) from a GePNIC Latest Active Tenders page."""
    doc = lh.fromstring(page_html)
    rows: list[dict] = []
    table = doc.xpath("//table[@id='table']") or doc.xpath("//table[contains(@class,'list_table')]")
    trs = table[0].xpath(".//tr[td]") if table else []
    for tr in trs:
        tds = tr.xpath("./td")
        if len(tds) < 6:
            continue
        cell = [" ".join(td.text_content().split()) for td in tds]
        title_td = tds[4]
        link = title_td.xpath(".//a/@href")
        text = cell[4]
        tid = TENDER_ID.search(text)
        if not tid:
            continue
        parts = [p.strip() for p in BRACKETS.findall(text)]
        title = parts[0] if parts else text
        ref = next((p for p in parts[1:] if p != tid.group(1)), None)
        rows.append({
            "tender_id": tid.group(1), "title": title, "reference": ref,
            "published": cell[1], "closing": cell[2], "opening": cell[3],
            "org_chain": cell[5], "link": urljoin(page_url, link[0]) if link else None,
        })
    nxt = doc.xpath("//a[@id='linkFwd']/@href") or doc.xpath("//a[normalize-space(text())='Next >' or normalize-space(text())='Next']/@href")
    return rows, (urljoin(page_url, nxt[0]) if nxt else None)


class GepnicConnector(BaseConnector):
    def __init__(self, code: str, name: str, app_url: str, state: str | None = None, max_pages: int = 40,
                 delay: float = 2.0, client: httpx.Client | None = None):
        self.code, self.app_url, self.state = code, app_url.rstrip("/"), state
        self.max_pages, self.delay = max_pages, delay
        host = urlparse(app_url).hostname or ""
        self.home = f"https://{host}/"
        self.client = client or httpx.Client(timeout=40, follow_redirects=True, headers={"User-Agent": UA})
        self.info = ConnectorInfo(
            key=code, name=name, official_source=self.home,
            access_method="Public 'Latest Active Tenders' listing (no login, no CAPTCHA); robots.txt respected",
            scope="india", data_origin="verified", enabled=True, verified=False,
            notes="NIC GePNIC portal. Tender search and document downloads are CAPTCHA-protected and are not automated; "
                  "open the tender on the portal with its Tender ID to read documents and bid.",
            schedule_minutes=120, allowed_hosts=(host,),
        )

    # -- politeness -------------------------------------------------------
    def _check_robots(self, url: str) -> None:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = self.client.get(urljoin(self.home, "/robots.txt"))
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except httpx.HTTPError:
            rp.parse([])
        if not rp.can_fetch(UA, url):
            raise RobotsDisallowed(f"robots.txt on {self.home} disallows {url}")

    def _get(self, url: str) -> httpx.Response:
        r = self.client.get(url)
        if is_maintenance(r):
            raise SourceUnavailable(f"{self.info.name} is under maintenance")
        if r.status_code >= 500:
            raise SourceUnavailable(f"{self.info.name} returned HTTP {r.status_code}")
        r.raise_for_status()
        return r

    # -- connector --------------------------------------------------------
    def fetch(self, since: datetime | None = None, limit: int | None = None) -> Iterator[RawRecord]:
        url = self.app_url + LISTING
        self._check_robots(url)
        got, seen = 0, set()
        for _ in range(self.max_pages):
            r = self._get(url)
            rows, nxt = parse_listing(r.text, str(r.url))
            for row in rows:
                if row["tender_id"] in seen:
                    continue
                seen.add(row["tender_id"])
                yield RawRecord(source_id=row["tender_id"], payload=row)
                got += 1
                if limit and got >= limit:
                    return
            if not rows or not nxt or nxt == url:
                return
            url = nxt
            time.sleep(self.delay)

    def normalize(self, raw: RawRecord) -> TenderIn | None:
        p = raw.payload
        chain = [c.strip() for c in (p.get("org_chain") or "").split("||") if c.strip()]
        published, closing = parse_date(p.get("published")), parse_date(p.get("closing"))
        now = datetime.utcnow()
        title = p.get("title") or ""
        return TenderIn(
            source_portal=self.code, source_tender_id=p["tender_id"], reference_number=p.get("reference"),
            title=title[:500],
            description=f"{title}. Organisation: {' > '.join(chain) or 'not stated'}. Tender ID {p['tender_id']} on {self.info.name}.",
            organisation=chain[-1] if chain else None, parent_organisation=chain[0] if len(chain) > 1 else None,
            department=chain[1] if len(chain) > 2 else None, organisation_kind="department",
            state=self.state, country="India", scope="india", procurement_type=classify(title),
            published_date=published, closing_date=closing, bid_opening_date=parse_date(p.get("opening")),
            status="active" if closing is None or closing >= ist_now() else "closed",
            source_url=self.home, data_origin="verified", last_updated=published,
        )
