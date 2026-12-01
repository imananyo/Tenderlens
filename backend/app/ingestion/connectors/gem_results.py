"""GeM bid results — who bid, at what price, who is L1, and award status.

Source: GeM's public "Bid/RA Status" listing (bidplus.gem.gov.in/all-bids, filter bidStatusType=bidrastatus)
and each bid's public result page (/bidding/bid/getBidResultView/{id}, or getSinglePacketResultView for
single-packet bids). Both are visible to any visitor without login or CAPTCHA. Enabled with the platform
owner's approval (2026-11-28). robots.txt is checked each run.

Disclaimer carried into the data: GeM states that financial-evaluation prices are *offered* prices, which can
change if the buyer negotiates or asks for a price match. Rank L1 is the lowest offered price, not a contract.

Cost: one result page per bid, so runs are capped (`max_results`) and skip bids whose stage we already hold.
Schedule-wise bids (b_eval_type > 0, page getBidResultViewSchedule) list one L1 seller and price per schedule;
those are summed per seller.
"""
from __future__ import annotations

import dataclasses
import json
import re
import time
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
from lxml import html as lh

from app.core.db import ist_now
from app.ingestion.base import BaseConnector, BidIn, DocumentIn, RawRecord, ResultIn, TenderIn
from app.ingestion.connectors.gem import BASE, DATA, LISTING, SERVICES, GemConnector, _one, _pretty, guess_state

STAGE = {1: "technical_evaluation", 2: "financial_evaluation", 3: "awarded"}
PRICE = re.compile(r"([0-9][0-9,]*\.?[0-9]*)")
FIELD = re.compile(r"(Bid Number|RA Number|Quantity|Bid Start Date / Time|RA Start Date / Time|Bid End Date / Time|RA End Date / Time|"
                   r"Bid Opening Date / Time|Contract Duration|Address|Ministry|Department|Organisation|Office)\s*:\s*")
MSE = re.compile(r"\(\s*MSE Social Category[^)]*\)|\(\s*(?:MSE|MII)(?:\s*,\s*(?:MSE|MII))*\s*\)", re.I)


def clean_seller(raw: str) -> tuple[str, bool]:
    is_mse = any("MSE" in m.group(0).upper() for m in MSE.finditer(raw))
    name = MSE.sub("", raw)
    name = re.sub(r"\s+Under PMA\b.*$", "", name, flags=re.I)
    name = re.sub(r"\s*Item Categories\s*:.*$", "", name, flags=re.I)
    return " ".join(name.split()).strip(" ,-"), is_mse


def parse_price(s: str) -> float | None:
    m = PRICE.search((s or "").replace("`", " "))
    try:
        return float(m.group(1).replace(",", "")) if m else None
    except ValueError:
        return None


def _dt(s: str | None) -> datetime | None:
    for fmt in ("%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d-%m-%Y"):
        try:
            return datetime.strptime((s or "").strip(), fmt)
        except ValueError:
            continue
    return None


def parse_result_page(page: str) -> dict:
    """Extract header fields, technical evaluation and financial ranking from a GeM result page."""
    doc = lh.fromstring(page)
    for bad in doc.xpath("//script|//style"):
        bad.drop_tree()
    text = " ".join(doc.text_content().split())
    start = max(text.find("BID DETAILS"), text.find("RA DETAILS"), 0)
    body = text[start:start + 6000]
    fields: dict[str, str] = {}
    parts = FIELD.split(body)
    for i in range(1, len(parts) - 1, 2):
        val = re.split(r"\s+(?:Bid Status|RA Status|Bid Validity|RA Validity|Average Turn Over|Experience with|Project Experience|"
                       r"Buyer Details|Name|Consignees|Buyer Uploaded|\d\. )", parts[i + 1])[0]
        fields.setdefault(parts[i], val.strip(" �××"))

    tech: dict[str, dict] = {}
    fin: list[dict] = []
    schedules: list[dict] = []
    for tb in doc.xpath("//table"):
        rows = [[" ".join(c.text_content().split()) for c in r.xpath("./th|./td")] for r in tb.xpath(".//tr")]
        rows = [r for r in rows if any(r)]
        if not rows:
            continue
        head = [h.lower() for h in rows[0]]
        if "seller name" not in head and "l1 seller name" not in head:
            continue
        if "schedule title" in head and "l1 seller name" in head:
            ti, li = head.index("schedule title"), head.index("l1 seller name")
            pi = next((i for i, h in enumerate(head) if "l1 price" in h), None)
            sti = next((i for i, h in enumerate(head) if "status" in h), None)
            for r in rows[1:]:
                if len(r) <= li:
                    continue
                name, mse = clean_seller(r[li])
                schedules.append({"title": r[ti], "seller": name, "msme": mse,
                                  "price": parse_price(r[pi]) if pi is not None and len(r) > pi else None,
                                  "status": r[sti] if sti is not None and len(r) > sti else ""})
            continue
        si = head.index("seller name")
        if "total price" in head and "rank" in head:  # financial ranking (or single-packet evaluation)
            pi, ri = head.index("total price"), head.index("rank")
            sti = head.index("status") if "status" in head else None
            for r in rows[1:]:
                if len(r) <= max(si, pi, ri):
                    continue
                name, mse = clean_seller(r[si])
                rank = int(r[ri][1:]) if re.fullmatch(r"L\d+", r[ri] or "") else None
                fin.append({"seller": name, "msme": mse, "price": parse_price(r[pi]), "rank": rank,
                            "bid_price_only": "(Bid Price)" in r[pi], "status": r[sti] if sti is not None and len(r) > sti else None})
        elif "status" in head:  # technical evaluation
            sti = head.index("status")
            mi = next((i for i, h in enumerate(head) if "mse" in h), None)
            for r in rows[1:]:
                if len(r) <= max(si, sti):
                    continue
                name, mse = clean_seller(r[si])
                tech[name] = {"status": r[sti], "msme": mse or (mi is not None and len(r) > mi and "MSE" in r[mi])}
    return {"fields": fields, "technical": tech, "financial": fin, "schedules": schedules, "has_contract": "View Contract" in text,
            "disclaimer": "offered prices" in text.lower()}


class GemResultsConnector(BaseConnector):
    info = dataclasses.replace(GemConnector.info, key="gem_results", name="GeM bid results (L1 prices)",
                               access_method="Public Bid/RA Status listing and public bid result pages on bidplus.gem.gov.in",
                               notes="Sellers, offered prices, L1 rank and award status. Prices are offered prices, not contract values.",
                               schedule_minutes=60)

    def __init__(self, days_back: int = 120, max_pages: int = 1500, max_results: int = 1200, delay: float = 1.5,
                 known: dict[str, str] | None = None, client: httpx.Client | None = None, cursor_file: Path | None = None,
                 recent_days: int = 3, recent_pages: int = 30):
        """max_pages: listing pages scanned per run (10 bids each). The deep scan resumes from a saved cursor."""
        self.days_back, self.max_pages, self.max_results, self.delay = days_back, max_pages, max_results, delay
        self.recent_days, self.recent_pages = recent_days, recent_pages
        self.known = known or {}  # bid number -> result stage we already hold
        self.gem = GemConnector(delay=delay, client=client)
        self.client = self.gem.client
        if cursor_file is None:
            from app.core.config import get_settings

            cursor_file = get_settings().data_dir / "gem_results_cursor.json"
        self.cursor_file = cursor_file

    def _listing(self, token: str, page: int, frm: str, to: str) -> dict:
        payload = {"page": page, "param": {"searchBid": "", "searchType": "fullText"},
                   "filter": {"bidStatusType": "bidrastatus", "byType": "all", "highBidValue": "",
                              "byEndDate": {"from": frm, "to": to}, "sort": "Bid-End-Date-Latest"}}
        r = self.client.post(DATA, data={"payload": json.dumps(payload), "csrf_bd_gem_nk": token},
                             headers={"X-Requested-With": "XMLHttpRequest", "Referer": LISTING})
        r.raise_for_status()
        d = r.json()
        if d.get("code") != 200:
            raise RuntimeError(f"GeM status listing returned code {d.get('code')}")
        return d["response"]["response"]

    # -- cursor ----------------------------------------------------------------
    def _load_cursor(self) -> dict:
        try:
            return json.loads(self.cursor_file.read_text())
        except (OSError, ValueError):
            return {}

    def _save_cursor(self, day: date, page: int) -> None:
        try:
            self.cursor_file.write_text(json.dumps({"day": day.isoformat(), "page": page}))
        except OSError:
            pass

    def fetch(self, since: datetime | None = None, limit: int | None = None) -> Iterator[RawRecord]:
        """Each run: (1) the first pages of the last few days, where stages change fastest; (2) a deep scan of
        older days that resumes where the previous run stopped and wraps around, so every bid in the window is
        revisited about once per cycle."""
        for path in ("/all-bids", "/all-bids-data", "/bidding/bid/getBidResultView/1"):
            if not self.gem._robots_ok(path):
                raise RuntimeError(f"robots.txt on bidplus.gem.gov.in disallows {path}")
        today = ist_now().date()
        self._token = self.gem._session()
        self._pages_left = self.max_pages
        self._results_left = min(limit or self.max_results, self.max_results)
        days = [today - timedelta(days=d) for d in range(1, self.days_back + 1)]
        for day in days[: self.recent_days]:
            yield from self._scan_day(day, 1, self.recent_pages)
        deep = days[self.recent_days:]
        if not deep:
            return
        cur = self._load_cursor()
        try:
            cday, cpage = date.fromisoformat(cur["day"]), int(cur["page"])
        except (KeyError, ValueError, TypeError):
            cday, cpage = deep[0], 1
        if cday not in deep:
            cday, cpage = deep[0], 1
        order = deep[deep.index(cday):] + deep[: deep.index(cday)]
        for i, day in enumerate(order):
            first = cpage if i == 0 else 1
            last_page = yield from self._scan_day(day, first, None)
            if self._pages_left <= 0 or self._results_left <= 0:
                self._save_cursor(day, last_page)
                return
        self._save_cursor(deep[0], 1)  # completed a full cycle

    def _scan_day(self, day: date, first_page: int, max_day_pages: int | None):
        """Scan one closing day's listing from first_page. Returns the page to resume from."""
        page = first_page
        scanned = 0
        while self._pages_left > 0 and self._results_left > 0 and (max_day_pages is None or scanned < max_day_pages):
            try:
                resp = self._listing(self._token, page, day.isoformat(), day.isoformat())
            except (httpx.HTTPStatusError, RuntimeError):
                self._token = self.gem._session()
                resp = self._listing(self._token, page, day.isoformat(), day.isoformat())
            self._pages_left -= 1
            scanned += 1
            docs = resp.get("docs") or []
            for d in docs:
                status = _one(d.get("b_buyer_status")) or 0
                stage = STAGE.get(status)
                bid_no, b_id = _one(d.get("b_bid_number")), _one(d.get("b_id"))
                if not stage or not bid_no or not b_id:
                    continue
                if self.known.get(bid_no) == stage:
                    continue  # nothing new since we last read this result
                if (_one(d.get("b_eval_type")) or 0) > 0:
                    view = "getBidResultViewSchedule"
                else:
                    view = "getSinglePacketResultView" if _one(d.get("ba_is_single_packet")) == 1 else "getBidResultView"
                url = f"{BASE}/bidding/bid/{view}/{b_id}"
                time.sleep(self.delay)
                r = self.client.get(url)
                if r.status_code != 200:
                    continue
                parsed = parse_result_page(r.text)
                if not parsed["financial"] and not parsed["technical"] and not parsed["schedules"]:
                    continue
                self.known[bid_no] = stage
                self._results_left -= 1
                yield RawRecord(source_id=bid_no, payload={"listing": d, "page": parsed, "result_url": url, "stage": stage})
                if self._results_left <= 0:
                    return page
            if not docs or resp.get("start", 0) + len(docs) >= resp.get("numFound", 0):
                return 1  # day finished
            page += 1
            time.sleep(self.delay)
        return page

    def normalize(self, raw: RawRecord) -> TenderIn | None:
        base = self.gem.normalize(RawRecord(source_id=raw.source_id, payload=raw.payload["listing"]))
        if base is None:
            return None
        p, stage = raw.payload["page"], raw.payload["stage"]
        f = p["fields"]
        awarded = stage == "awarded"
        ministry = _pretty(f.get("Ministry")) or base.parent_organisation
        org = f.get("Organisation")
        office = f.get("Office") if f.get("Office") and "*" not in f.get("Office", "") else None
        address = f.get("Address") if f.get("Address") and set(f.get("Address", "")) != {"*"} else None
        bids: list[BidIn] = []
        schedule_award_total = 0.0
        seen: set[str] = set()
        for row in sorted(p["financial"], key=lambda x: x["rank"] or 999):
            name = row["seller"]
            if not name or name in seen:
                continue
            seen.add(name)
            t = p["technical"].get(name, {})
            single_status = (row.get("status") or "").lower()
            qualified = "disqual" not in (t.get("status", "") + single_status).lower()
            evaluated = "not evaluated" not in single_status
            outcome = ("won" if row["rank"] == 1 else "lost") if awarded and qualified and evaluated else "pending"
            bids.append(BidIn(bidder=name, is_msme=row["msme"] or t.get("msme") or None, quoted_price=row["price"], rank=row["rank"],
                              technical_status="qualified" if qualified else "rejected",
                              financial_status="evaluated" if evaluated else "unknown", outcome=outcome))
        if p.get("schedules"):
            # schedule-wise: total each seller's L1 schedules; the seller with the most L1 value ranks first
            per: dict[str, dict] = {}
            for sc in p["schedules"]:
                if not sc["seller"]:
                    continue
                d = per.setdefault(sc["seller"], {"value": 0.0, "awarded": 0.0, "n": 0, "msme": sc["msme"]})
                d["value"] += sc["price"] or 0
                d["n"] += 1
                if re.search(r"award|contract", sc["status"] or "", re.I):
                    d["awarded"] += sc["price"] or 0
            schedule_award_total = sum(d["value"] if awarded else d["awarded"] for d in per.values())
            for i, (name, d) in enumerate(sorted(per.items(), key=lambda x: -x[1]["value"])):
                seen.add(name)
                won = awarded or d["awarded"] > 0
                bids.append(BidIn(bidder=name, is_msme=d["msme"] or None, quoted_price=round(d["value"], 2), rank=1 if i == 0 else None,
                                  technical_status="qualified", financial_status="evaluated",
                                  outcome="won" if won else "pending",
                                  business_category=f"L1 in {d['n']} of {len(p['schedules'])} schedules"))
        for name, t in p["technical"].items():  # disqualified before the price stage
            if name in seen:
                continue
            seen.add(name)
            rejected = "disqual" in t["status"].lower() or "reject" in t["status"].lower()
            bids.append(BidIn(bidder=name, is_msme=t.get("msme") or None, technical_status="rejected" if rejected else "qualified",
                              outcome="tech_rejected" if rejected else "pending"))
        # unit prices only for single-item bids with a stated quantity (multi-item totals cannot be split)
        line = base.boq[0] if base.boq else None
        if line and line.quantity and "," not in line.description:
            for b in bids:
                if b.quoted_price:
                    b.boq_unit_prices = {"1": round(b.quoted_price / line.quantity, 2)}
        l1 = next((b for b in bids if b.rank == 1 and b.quoted_price), None)
        schedule_award = schedule_award_total if p.get("schedules") else 0
        opening = _dt(f.get("Bid Opening Date / Time"))
        base.result = ResultIn(
            stage=stage, technical_opened_at=opening, financial_opened_at=opening if stage != "technical_evaluation" else None,
            awarded_value=(schedule_award or None) if p.get("schedules") else (l1.quoted_price if (awarded and l1) else None), outcome_complete=awarded and all(b.outcome != "pending" for b in bids),
            documents=[{"name": "GeM result page", "url": raw.payload["result_url"], "kind": "result"}], bids=bids)
        base.status = "awarded" if awarded else "under_evaluation"
        base.parent_organisation = ministry or base.parent_organisation
        if org and org != base.organisation:
            base.department = base.department or org
        if office:
            base.organisation = office
        base.state = base.state or guess_state(address, office, org)
        base.procurement_type = "services" if SERVICES.search(base.title) else base.procurement_type
        base.documents = base.documents + [DocumentIn(name="Bid result (technical & financial evaluation)", url=raw.payload["result_url"], doc_type="result")]
        if p.get("disclaimer"):
            base.description += " GeM note: prices shown are offered prices and may change after negotiation or price match."
        return base
