"""Fill in tender EMD (bid security) from GeM bid documents.

GeM's bid listing has no EMD field; the amount (or "EMD Detail Required: No") is printed only in each bid's public
PDF. This job reads the PDFs of open GeM bids that have not been checked yet, newest first, at a polite rate, and
stores the result on the tender so the EMD filter can use it:

    emd = amount in INR   -> EMD required (group-wise bids: total of all groups)
    emd = 0               -> the bid says no EMD is required
    emd = None            -> checked, but the document does not state it (or is not a readable PDF)

Every bid is read once (emd_checked_at). robots.txt is honoured; a run stops early if GeM keeps failing.
"""
from __future__ import annotations

import logging
import time

import httpx
from sqlalchemy import select

from app.ai.extractors import PageRef
from app.ai.fetch_docs import GEM_HOSTS, UA, _Robots
from app.ai.gem_form import extract_gem
from app.core.db import SessionLocal, ist_now, utcnow
from app.core.logging import log
from app.models import Portal, Tender

logger = logging.getLogger("tenderlens.emd")
MAX_CONSECUTIVE_FAILURES = 8


def emd_from_pdf(data: bytes) -> float | None:
    """EMD in INR from a GeM bid PDF: amount, 0 when not required, None when the document does not say."""
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as doc:
        pages = [PageRef(doc="bid", doc_id=0, page=i + 1, label="Bid document", text=p.get_text() or "") for i, p in enumerate(doc)]
    found = extract_gem(pages)
    for f in found["fields"]:
        if f.field == "emd" and f.normalized is not None:
            return float(f.normalized)
    if any(f.field == "emd_required" for f in found["facts"]):
        return 0.0
    return None


def _get(client: httpx.Client, url: str, attempts: int = 3) -> httpx.Response | None:
    for i in range(attempts):
        try:
            return client.get(url)
        except httpx.HTTPError:
            time.sleep(4 * (i + 1))  # GeM often drops connections; back off and retry
    return None


def fill_gem_emd(max_bids: int = 1000, delay: float = 1.5, client: httpx.Client | None = None) -> dict:
    from urllib.parse import urlparse

    client = client or httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": UA})
    robots = _Robots(client)
    db = SessionLocal()
    stats = {"checked": 0, "with_emd": 0, "no_emd": 0, "not_stated": 0, "failed": 0}
    try:
        rows = db.execute(
            select(Tender.id, Tender.source_url).join(Portal, Portal.id == Tender.portal_id)
            # bids only: reverse-auction documents (showradocumentPdf) never state EMD — it belongs to the parent bid
            .where(Portal.code == "gem", Tender.status == "active", Tender.emd_checked_at.is_(None),
                   Tender.source_url.like("%/showbidDocument/%"),
                   Tender.closing_date >= ist_now())
            .order_by(Tender.published_date.desc().nulls_last()).limit(max_bids)
        ).all()
        failures = 0
        for n, (tid, url) in enumerate(rows):
            if urlparse(url or "").hostname not in GEM_HOSTS or not robots.allowed(url):
                emd = None
            else:
                r = _get(client, url)
                if r is None or r.status_code >= 500:
                    stats["failed"] += 1
                    failures += 1
                    if failures >= MAX_CONSECUTIVE_FAILURES:
                        log(logger, "GeM keeps failing; stopping this EMD run early", logging.WARNING, **stats)
                        break
                    continue  # not marked checked: retried next run
                failures = 0
                try:
                    emd = emd_from_pdf(r.content) if r.status_code == 200 and r.content.startswith(b"%PDF") else None
                except Exception as e:  # a broken PDF must not stop the run
                    log(logger, "could not read bid PDF", logging.WARNING, tender_id=tid, error=str(e))
                    emd = None
            t = db.get(Tender, tid)
            t.emd, t.emd_checked_at = emd, utcnow()
            stats["checked"] += 1
            stats["with_emd" if emd else "no_emd" if emd == 0 else "not_stated"] += 1
            if n % 25 == 24:
                db.commit()
            time.sleep(delay)
        db.commit()
        log(logger, "GeM EMD run finished", **stats)
        return stats
    finally:
        db.close()
