"""Ingestion runner: validate → dedupe → upsert → change detection → logs/freshness → alert hook."""
from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai.embeddings import hash_embed
from app.core.db import utcnow
from app.core.logging import log
from app.core.utils import clean_ws, normalize_company, sha256_text, slugify
from app.ingestion.base import BaseConnector, RawRecord, TenderIn, ValidationFailed, validate
from app.models import (
    BidBoqPrice,
    Bidder,
    BidderAlias,
    BidSubmission,
    BoqItem,
    Buyer,
    Category,
    Corrigendum,
    IngestionError,
    IngestionRun,
    Portal,
    SourceFreshness,
    Tender,
    TenderChange,
    TenderDocument,
    TenderResult,
)

logger = logging.getLogger("tenderlens.ingestion")

TRACKED_FIELDS = ("title", "status", "closing_date", "estimated_value", "emd", "tender_fee", "bid_opening_date", "description")


class Caches:
    def __init__(self, db: Session):
        self.db = db
        self.portals: dict[str, Portal] = {p.code: p for p in db.scalars(select(Portal)).all()}
        self.buyers: dict[str, Buyer] = {}
        self.categories: dict[str, Category] = {}
        self.bidders: dict[str, Bidder] = {}

    def portal(self, code: str, scope: str) -> Portal:
        p = self.portals.get(code)
        if p is None:
            p = Portal(code=code, name=code.upper(), scope=scope)
            self.db.add(p)
            self.db.flush()
            self.portals[code] = p
        return p

    def buyer(self, name: str | None, kind: str, state: str | None, country: str, parent: str | None) -> Buyer | None:
        if not name:
            return None
        slug = slugify(name)
        b = self.buyers.get(slug) or self.db.scalar(select(Buyer).where(Buyer.slug == slug))
        if b is None:
            parent_b = self.buyer(parent, "ministry", None, country, None) if parent and parent != name else None
            b = Buyer(name=clean_ws(name), slug=slug, kind=kind, state=state, country=country, parent_id=parent_b.id if parent_b else None)
            self.db.add(b)
            self.db.flush()
        self.buyers[slug] = b
        return b

    def category(self, name: str | None, industry: str | None, ptype: str) -> Category | None:
        if not name:
            return None
        slug = slugify(name)
        c = self.categories.get(slug) or self.db.scalar(select(Category).where(Category.slug == slug))
        if c is None:
            c = Category(name=name, slug=slug, industry=industry or "General", procurement_type=ptype)
            self.db.add(c)
            self.db.flush()
        self.categories[slug] = c
        return c

    def bidder(self, name: str, gstin: str | None, state: str | None, category: str | None, is_msme: bool | None, origin: str) -> Bidder:
        norm = normalize_company(name) or name.lower()
        b = self.bidders.get(norm)
        if b is None:
            b = self.db.scalar(select(Bidder).where(Bidder.normalized_name == norm))
            if b is None:
                alias = self.db.scalar(select(BidderAlias).where(BidderAlias.normalized_alias == norm))
                b = alias.bidder if alias else None
            if b is None and gstin:
                b = self.db.scalar(select(Bidder).where(Bidder.gstin == gstin))
            if b is None:
                slug = slugify(name)
                if self.db.scalar(select(Bidder.id).where(Bidder.slug == slug)):
                    slug = f"{slug}-{sha256_text(norm)[:6]}"
                b = Bidder(name=clean_ws(name), normalized_name=norm, slug=slug, gstin=gstin, state=state,
                           business_category=category, is_msme=is_msme, data_origin=origin)
                self.db.add(b)
                self.db.flush()
            self.bidders[norm] = b
        return b


def fingerprint(t: TenderIn) -> str:
    closing = t.closing_date.date().isoformat() if t.closing_date else ""
    return sha256_text(normalize_company(t.title)[:180], (t.organisation or "").lower(), closing, t.estimated_value or "")


def content_hash(t: TenderIn) -> str:
    return sha256_text(t.model_dump_json(exclude={"last_updated"}))


def _search_text(t: TenderIn) -> str:
    parts = [t.title, t.description, t.organisation, t.department, t.category, t.city, t.state, t.country, t.reference_number,
             t.source_tender_id, t.scope_of_work[:2000], t.sector, t.funding_agency]
    return clean_ws(" ".join(p for p in parts if p)).lower()


def _apply_fields(row: Tender, t: TenderIn, caches: Caches) -> None:
    portal = caches.portal(t.source_portal, t.scope)
    buyer = caches.buyer(t.organisation, t.organisation_kind, t.state, t.country, t.parent_organisation)
    cat = caches.category(t.category, t.industry, t.procurement_type)
    row.portal_id = portal.id
    row.source_tender_id = t.source_tender_id
    row.reference_number = t.reference_number
    row.title = t.title
    row.description = t.description
    row.buyer_id = buyer.id if buyer else None
    row.department = t.department
    row.state = t.state
    row.city = t.city
    row.country = t.country
    row.scope = t.scope
    row.category_id = cat.id if cat else None
    row.procurement_type = t.procurement_type
    row.tender_type = t.tender_type
    row.form_of_contract = t.form_of_contract
    row.estimated_value = t.estimated_value
    row.currency = t.currency
    if t.emd is not None or row.emd_checked_at is None:
        row.emd = t.emd  # listings without EMD (GeM) must not wipe the amount read from the bid document
    row.tender_fee = t.tender_fee
    row.published_date = t.published_date
    row.closing_date = t.closing_date
    row.bid_opening_date = t.bid_opening_date
    row.pre_bid_date = t.pre_bid_date
    row.period_of_work_days = t.period_of_work_days
    row.bid_validity_days = t.bid_validity_days
    row.status = t.status
    row.eligibility = t.eligibility
    row.scope_of_work = t.scope_of_work
    row.required_documents = t.required_documents
    row.source_url = t.source_url
    row.funding_agency = t.funding_agency
    row.sector = t.sector
    row.data_origin = t.data_origin
    row.search_text = _search_text(t)
    row.embedding = hash_embed(f"{t.title}. {t.category or ''}. {t.description[:600]}")


def _replace_children(db: Session, row: Tender, t: TenderIn, caches: Caches) -> None:
    db.execute(delete(TenderDocument).where(TenderDocument.tender_id == row.id))
    db.execute(delete(Corrigendum).where(Corrigendum.tender_id == row.id))
    old_items = db.scalars(select(BoqItem.id).where(BoqItem.tender_id == row.id)).all()
    if old_items:
        db.execute(delete(BidBoqPrice).where(BidBoqPrice.boq_item_id.in_(old_items)))
    db.execute(delete(BoqItem).where(BoqItem.tender_id == row.id))
    for d in t.documents:
        db.add(TenderDocument(tender_id=row.id, name=d.name, url=d.url, doc_type=d.doc_type, size_bytes=d.size_bytes, is_mandatory=d.is_mandatory))
    for c in t.corrigenda:
        db.add(Corrigendum(tender_id=row.id, published_date=c.published_date, title=c.title, changes=c.changes))
    boq_map: dict[str, BoqItem] = {}
    for b in t.boq:
        item = BoqItem(tender_id=row.id, line_no=b.line_no, description=b.description, quantity=b.quantity, unit=b.unit,
                       estimated_rate=b.estimated_rate, estimated_amount=b.estimated_amount, product_key=b.product_key,
                       approved_makes=b.approved_makes)
        db.add(item)
        boq_map[b.line_no] = item
    db.flush()

    if t.result is None:
        return
    r = t.result
    res = db.scalar(select(TenderResult).where(TenderResult.tender_id == row.id))
    if res is None:
        res = TenderResult(tender_id=row.id)
        db.add(res)
    res.stage = r.stage
    res.technical_opened_at = r.technical_opened_at
    res.financial_opened_at = r.financial_opened_at
    res.awarded_at = r.awarded_at
    res.awarded_value = r.awarded_value
    res.aoc_reference = r.aoc_reference
    res.outcome_complete = r.outcome_complete
    res.documents = r.documents
    res.num_bids = len(r.bids)
    res.data_origin = t.data_origin
    db.execute(delete(BidSubmission).where(BidSubmission.tender_id == row.id))
    db.flush()
    winner_id = None
    seen_bidders: set[int] = set()
    for bid in r.bids:
        bidder = caches.bidder(bid.bidder, bid.gstin, bid.state, bid.business_category, bid.is_msme, t.data_origin)
        if bidder.id in seen_bidders:  # two spellings of one company in the same tender -> keep the first
            continue
        seen_bidders.add(bidder.id)
        sub = BidSubmission(tender_id=row.id, bidder_id=bidder.id, quoted_price=bid.quoted_price, rank=bid.rank,
                            technical_status=bid.technical_status, financial_status=bid.financial_status, outcome=bid.outcome,
                            rejection_reason=bid.rejection_reason)
        db.add(sub)
        db.flush()
        if bid.outcome == "won":
            winner_id = bidder.id
        for line_no, price in bid.boq_unit_prices.items():
            item = boq_map.get(line_no)
            if item is not None:
                total = price * item.quantity if item.quantity else None
                db.add(BidBoqPrice(submission_id=sub.id, boq_item_id=item.id, unit_price=price, total_price=total))
    res.winner_bidder_id = winner_id


def upsert(db: Session, t: TenderIn, caches: Caches, run: IngestionRun | None) -> str:
    """Returns inserted | updated | unchanged | duplicate."""
    portal = caches.portal(t.source_portal, t.scope)
    row = db.scalar(select(Tender).where(Tender.portal_id == portal.id, Tender.source_tender_id == t.source_tender_id))
    fp = fingerprint(t)
    chash = content_hash(t)
    now = utcnow()
    if row is None:
        dup = db.scalar(select(Tender).where(Tender.fingerprint == fp))
        if dup is not None and dup.portal_id != portal.id:
            # same tender cross-posted on another portal (e.g. a state tender mirrored on CPPP)
            dup.last_seen_at = now
            return "duplicate"
        if dup is not None:
            # same portal, different tender ID: a genuinely separate tender that happens to share
            # title/buyer/closing date (common on GeM) — keep it, with a fingerprint unique to its ID
            fp = sha256_text(fp, t.source_portal, t.source_tender_id)
        row = Tender(public_id="pending", portal_id=portal.id, source_tender_id=t.source_tender_id, title=t.title,
                     fingerprint=fp, content_hash=chash, last_updated=t.last_updated or now, last_seen_at=now)
        _apply_fields(row, t, caches)
        db.add(row)
        db.flush()
        yy = (t.published_date or now).strftime("%y")
        row.public_id = f"TL-{yy}-{row.id:06d}"
        _replace_children(db, row, t, caches)
        return "inserted"

    row.last_seen_at = now
    if row.content_hash == chash:
        return "unchanged"
    before = {f: getattr(row, f) for f in TRACKED_FIELDS}
    _apply_fields(row, t, caches)
    row.fingerprint = fp if not db.scalar(select(Tender.id).where(Tender.fingerprint == fp, Tender.id != row.id)) else row.fingerprint
    row.content_hash = chash
    row.last_updated = t.last_updated or now
    for f in TRACKED_FIELDS:
        a, b = before[f], getattr(row, f)
        if (a.isoformat() if isinstance(a, datetime) else a) != (b.isoformat() if isinstance(b, datetime) else b):
            db.add(TenderChange(tender_id=row.id, field=f, before=None if a is None else str(a)[:2000],
                                after=None if b is None else str(b)[:2000], ingestion_run_id=run.id if run else None))
    _replace_children(db, row, t, caches)
    return "updated"


def run_connector(db: Session, connector: BaseConnector, since: datetime | None = None, limit: int | None = None,
                  max_attempts: int = 3, on_new=None) -> IngestionRun:
    info = connector.info
    run = IngestionRun(connector=info.key, started_at=utcnow(), params={"since": since.isoformat() if since else None, "limit": limit, "pid": os.getpid()})
    db.add(run)
    db.commit()
    t0 = time.time()
    caches = Caches(db)
    new_ids: list[int] = []
    attempt = 0
    records = []
    seen_ids: set[str] = set()

    def process(raw: RawRecord) -> None:
        try:
            t = connector.normalize(raw)
            if t is None:
                run.failed += 1
                db.add(IngestionError(run_id=run.id, source_record_id=raw.source_id, stage="normalize", error="normalize returned None"))
                return
            t = validate(t)
            with db.begin_nested():
                outcome = upsert(db, t, caches, run)
            if outcome == "inserted":
                run.inserted += 1
                new_ids.append(db.scalar(select(Tender.id).where(Tender.source_tender_id == t.source_tender_id).order_by(Tender.id.desc())))
            elif outcome == "updated":
                run.updated += 1
            elif outcome == "duplicate":
                run.duplicates += 1
            else:
                run.unchanged += 1
        except ValidationFailed as e:
            run.failed += 1
            db.add(IngestionError(run_id=run.id, source_record_id=raw.source_id, stage="validate", error=str(e), raw_excerpt=str(raw.payload)[:500]))
        except Exception as e:
            run.failed += 1
            db.add(IngestionError(run_id=run.id, source_record_id=raw.source_id, stage="upsert", error=repr(e)[:2000], raw_excerpt=str(raw.payload)[:500]))

    # Records are saved as they arrive (committed every 50), so long runs show progress and a failure
    # late in a run keeps everything already read. A failed fetch is retried; records seen earlier in the
    # run are skipped on the retry.
    completed = False
    while attempt < max_attempts and not completed:
        attempt += 1
        try:
            for raw in connector.fetch(since=since, limit=limit):
                if raw.source_id in seen_ids:
                    continue
                seen_ids.add(raw.source_id)
                records.append(raw.source_id)
                run.fetched = len(records)
                process(raw)
                # Commit every record: the next record may take seconds (or hang) to download, and an open
                # transaction would keep row locks the whole time, blocking the API and the other jobs.
                db.commit()
            completed = True
        except Exception as e:  # network or source failure -> retry with backoff
            db.add(IngestionError(run_id=run.id, stage="fetch", error=f"attempt {attempt}: {e!r}"[:2000]))
            db.commit()
            log(logger, "fetch failed", logging.WARNING, connector=info.key, attempt=attempt, error=str(e), saved_so_far=len(records))
            if attempt < max_attempts:
                time.sleep(min(2 ** attempt, 10))
    run.attempts = attempt
    run.fetched = len(records)
    run.finished_at = utcnow()
    if not completed and not records:
        run.status = "failed"
    elif not completed:
        run.status = "partial"
    elif run.failed:
        run.status = "partial"
    else:
        run.status = "success"
    run.message = f"{run.inserted} new, {run.updated} updated, {run.unchanged} unchanged, {run.duplicates} duplicates, {run.failed} failed"
    fr = db.scalar(select(SourceFreshness).where(SourceFreshness.connector == info.key))
    if fr is None:
        fr = SourceFreshness(connector=info.key)
        db.add(fr)
    fr.last_attempt_at = run.finished_at
    dur = time.time() - t0
    fr.avg_duration_s = dur if fr.avg_duration_s is None else round(0.7 * fr.avg_duration_s + 0.3 * dur, 2)
    if run.status in ("success", "partial"):
        fr.last_success_at = run.finished_at
        fr.consecutive_failures = 0
        p = caches.portals.get(info.key)
        if p:
            p.last_success_at = run.finished_at
    else:
        fr.consecutive_failures = (fr.consecutive_failures or 0) + 1
    fr.records_total = (fr.records_total or 0) + run.inserted
    db.commit()
    log(logger, "ingestion finished", connector=info.key, status=run.status, message=run.message, seconds=round(dur, 2))
    if on_new and new_ids:
        try:
            on_new(db, [i for i in new_ids if i])
        except Exception as e:  # alert matching must never fail the ingestion
            log(logger, "on_new hook failed", logging.ERROR, error=repr(e))
    return run


def close_orphaned_runs(db: Session) -> int:
    """Mark runs left 'running' by a process that no longer exists (crash, restart) as interrupted."""
    from app.core.utils import pid_alive

    n = 0
    for run in db.scalars(select(IngestionRun).where(IngestionRun.status == "running")).all():
        pid = (run.params or {}).get("pid")
        legacy_stale = pid is None and run.started_at and utcnow() - run.started_at > timedelta(hours=12)
        if legacy_stale or (pid is not None and not pid_alive(pid)):
            run.status, run.finished_at = "interrupted", run.finished_at or utcnow()
            run.message = run.message or "process stopped before the run finished"
            n += 1
    db.commit()
    return n
