"""GeM (Government e-Marketplace) — public "All Bids" listing on bidplus.gem.gov.in.

Access: the same public listing any visitor sees at https://bidplus.gem.gov.in/all-bids (no login, no
CAPTCHA). The page hands out a session cookie and a CSRF token; we use them exactly as the page does to
call its listing endpoint (/all-bids-data). robots.txt is checked each run (it currently only disallows
/resources/ and some EPBG service paths). Enabled with the platform owner's approval on 2026-11-28.

Politeness: one request every `delay` seconds, per-run page cap, incremental runs stop as soon as bids
older than the last successful run are reached.

GeM shows times with a "Z" suffix but renders them as Indian Standard Time (the page formats them with
timeZone: 'UTC'), so the values are IST wall-clock times and are stored as such — same as NIC portals.
"""
from __future__ import annotations

import dataclasses
import json
import re
import time
import urllib.robotparser
from collections.abc import Iterator
from datetime import datetime

import httpx

from app.core.db import ist_now
from app.ingestion.base import BaseConnector, BoqIn, ConnectorInfo, DocumentIn, RawRecord, TenderIn

BASE = "https://bidplus.gem.gov.in"
LISTING = BASE + "/all-bids"
DATA = BASE + "/all-bids-data"
UA = "Mozilla/5.0 (compatible; Tenderlens/1.0; +tender aggregator; respects robots.txt)"
CSRF = re.compile(r"csrf_bd_gem_nk['\"]\s*[:,]\s*['\"]([0-9a-f]{16,64})['\"]")
SERVICES = re.compile(r"\b(service|services|hiring|manpower|outsourc|maintenance|repair|cleaning|security|housekeeping|catering|consult|transport|survey|insurance|event)\b", re.I)
STATES = ["Andaman and Nicobar", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh", "Chhattisgarh",
          "Dadra and Nagar Haveli", "Daman and Diu", "Delhi", "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jammu and Kashmir",
          "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya",
          "Mizoram", "Nagaland", "Odisha", "Puducherry", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura",
          "Uttar Pradesh", "Uttarakhand", "West Bengal"]
STATE_RE = re.compile(r"\b(" + "|".join(re.escape(s) for s in sorted(STATES, key=len, reverse=True)) + r")\b", re.I)


def _one(v):
    return v[0] if isinstance(v, list) and v else (None if isinstance(v, list) else v)


def _date(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None


def guess_state(*texts: str | None) -> str | None:
    for t in texts:
        m = STATE_RE.search((t or "").replace("_", " "))
        if m:
            return next(s for s in STATES if s.lower() == m.group(1).lower())
    return None


def _pretty(s: str | None) -> str | None:
    """GeM sometimes sends enum-style names (MINISTRY_OF_DEFENCE)."""
    if s and s.isupper() and "_" in s:
        return s.replace("_", " ").title()
    return s


class GemConnector(BaseConnector):
    info = ConnectorInfo(
        key="gem", name="Government e-Marketplace (GeM)", official_source=LISTING,
        access_method="Public 'All Bids' listing on bidplus.gem.gov.in (no login, no CAPTCHA); robots.txt respected",
        scope="india", data_origin="verified", enabled=True, verified=True,
        notes="Ongoing bids and reverse auctions. Bid documents are public PDFs on GeM. Bidding requires a GeM seller account.",
        schedule_minutes=60, allowed_hosts=("bidplus.gem.gov.in",),
    )

    def __init__(self, max_pages: int = 150, delay: float = 1.5, client: httpx.Client | None = None,
                 status_type: str = "ongoing_bids"):
        """status_type: "ongoing_bids" (open bids/RAs) or "cancelled_bids" (GeM's Cancelled Bids/RA list)."""
        if status_type not in ("ongoing_bids", "cancelled_bids"):
            raise ValueError(status_type)
        self.max_pages, self.delay, self.status_type = max_pages, delay, status_type
        if status_type == "cancelled_bids":
            self.info = dataclasses.replace(GemConnector.info, key="gem_cancelled", name="GeM cancelled bids",
                                            notes="Marks GeM bids that the buyer cancelled.", schedule_minutes=0)
        self.client = client or httpx.Client(timeout=40, follow_redirects=True, headers={"User-Agent": UA})

    def _robots_ok(self, path: str) -> bool:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = self.client.get(BASE + "/robots.txt")
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except httpx.HTTPError:
            rp.parse([])
        return rp.can_fetch(UA, BASE + path)

    def _session(self) -> str:
        r = self.client.get(LISTING)
        r.raise_for_status()
        m = CSRF.search(r.text)
        if not m:
            raise RuntimeError("GeM listing page changed: CSRF token not found")
        return m.group(1)

    def _page(self, token: str, page: int) -> dict:
        payload = {"page": page, "param": {"searchBid": "", "searchType": "fullText"},
                   "filter": {"bidStatusType": self.status_type, "byType": "all", "highBidValue": "",
                              "byEndDate": {"from": "", "to": ""}, "sort": "Bid-Start-Date-Latest"}}
        r = self.client.post(DATA, data={"payload": json.dumps(payload), "csrf_bd_gem_nk": token},
                             headers={"X-Requested-With": "XMLHttpRequest", "Referer": LISTING})
        r.raise_for_status()
        d = r.json()
        if d.get("code") != 200:
            raise RuntimeError(f"GeM listing returned code {d.get('code')}: {d.get('message')}")
        return d["response"]["response"]

    def fetch(self, since: datetime | None = None, limit: int | None = None) -> Iterator[RawRecord]:
        for path in ("/all-bids", "/all-bids-data"):
            if not self._robots_ok(path):
                raise RuntimeError(f"robots.txt on bidplus.gem.gov.in disallows {path}")
        token = self._session()
        got, seen = 0, set()
        for page in range(1, self.max_pages + 1):
            try:
                resp = self._page(token, page)
            except (httpx.HTTPStatusError, RuntimeError):
                token = self._session()  # token/session expired: refresh once and retry the page
                resp = self._page(token, page)
            docs = resp.get("docs") or []
            if not docs:
                return
            older = 0
            for d in docs:
                bid_no = _one(d.get("b_bid_number"))
                if not bid_no or bid_no in seen:
                    continue
                seen.add(bid_no)
                start = _date(_one(d.get("final_start_date_sort")))
                if since and start and start < since:
                    older += 1
                    continue
                yield RawRecord(source_id=bid_no, payload=d)
                got += 1
                if limit and got >= limit:
                    return
            if since and older == len(docs):
                return
            if resp.get("start", 0) + len(docs) >= resp.get("numFound", 0):
                return
            time.sleep(self.delay)

    def normalize(self, raw: RawRecord) -> TenderIn | None:
        d = raw.payload
        bid_no = _one(d.get("b_bid_number"))
        b_id = _one(d.get("b_id"))
        if not bid_no or not b_id:
            return None
        btype = _one(d.get("b_bid_type"))
        is_ra = btype in (2, 5)
        doc = "showdirectradocumentPdf" if btype == 5 else "showradocumentPdf" if btype == 2 else "showbidDocument"
        if btype == 2 and (_one(d.get("b_eval_type")) or 0) > 0:
            doc = "list-ra-schedules"
        doc_url = f"{BASE}/{doc}/{b_id}"
        items = _one(d.get("b_category_name")) or _one(d.get("bd_category_name")) or "GeM bid"
        qty = _one(d.get("b_total_quantity"))
        ministry = _pretty(_one(d.get("ba_official_details_minName")))
        dept = _pretty(_one(d.get("ba_official_details_deptName")))
        start, end = _date(_one(d.get("final_start_date_sort"))), _date(_one(d.get("final_end_date_sort")))
        flags = [f for f, k in (("Reverse auction", is_ra), ("Rate contract", _one(d.get("is_rc_bid")) == 1),
                                ("Global tender", _one(d.get("ba_is_global_tendering")) == 1),
                                ("Limited tender", _one(d.get("ba_is_limited_tendering")) == 1)) if k]
        parent = _one(d.get("b_bid_number_parent"))
        desc = (f"{'Reverse auction' if is_ra else 'Bid'} {bid_no} on GeM for: {items}."
                + (f" Total quantity: {qty}." if qty else "")
                + (f" Buyer: {' / '.join(x for x in (ministry, dept) if x)}." if (ministry or dept) else "")
                + (f" Parent bid: {parent}." if parent else "")
                + (f" {', '.join(flags)}." if flags else ""))
        title = items if len(items) <= 300 else items[:297] + "..."
        return TenderIn(
            source_portal="gem", source_tender_id=bid_no, reference_number=bid_no,
            title=title, description=desc,
            organisation=dept or ministry, parent_organisation=ministry if dept else None, department=dept,
            organisation_kind="department", state=guess_state(dept, ministry), country="India", scope="india",
            category=items.split(",")[0][:120], procurement_type="services" if SERVICES.search(items) else "goods",
            tender_type="reverse_auction" if is_ra else ("limited" if _one(d.get("ba_is_limited_tendering")) == 1 else "open"),
            published_date=start, closing_date=end,
            status="cancelled" if self.status_type == "cancelled_bids" else ("active" if end is None or end >= ist_now() else "closed"),
            documents=[DocumentIn(name=f"{'RA' if is_ra else 'Bid'} document {bid_no}", url=doc_url, doc_type="bid_document", is_mandatory=True)],
            source_url=doc_url, data_origin="verified", last_updated=start,
            boq=[BoqIn(line_no="1", description=items[:500], quantity=float(qty) if qty else None, unit="units",
                       product_key=items.split(",")[0].strip().lower()[:120])],
        )
