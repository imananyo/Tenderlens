"""Connector framework.

A connector knows one procurement source. It yields raw records (`fetch`) and converts them to the
common `TenderIn` schema (`normalize`). Everything else — validation, dedupe, upsert, change detection,
retries, logging and freshness — is handled by `runner.py`, identically for every source.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class BidIn(BaseModel):
    bidder: str
    gstin: str | None = None
    state: str | None = None
    business_category: str | None = None
    is_msme: bool | None = None
    quoted_price: float | None = None
    rank: int | None = None
    technical_status: str = "unknown"
    financial_status: str = "unknown"
    outcome: str = "pending"
    rejection_reason: str | None = None
    boq_unit_prices: dict[str, float] = Field(default_factory=dict)  # line_no -> unit price


class ResultIn(BaseModel):
    stage: str = "technical_evaluation"
    technical_opened_at: datetime | None = None
    financial_opened_at: datetime | None = None
    awarded_at: datetime | None = None
    awarded_value: float | None = None
    aoc_reference: str | None = None
    outcome_complete: bool = False
    documents: list[dict] = Field(default_factory=list)
    bids: list[BidIn] = Field(default_factory=list)


class BoqIn(BaseModel):
    line_no: str
    description: str
    quantity: float | None = None
    unit: str | None = None
    estimated_rate: float | None = None
    estimated_amount: float | None = None
    product_key: str | None = None
    approved_makes: list[str] = Field(default_factory=list)


class CorrigendumIn(BaseModel):
    published_date: datetime | None = None
    title: str
    changes: list[dict] = Field(default_factory=list)


class DocumentIn(BaseModel):
    name: str
    url: str = ""
    doc_type: str = "other"
    size_bytes: int | None = None
    is_mandatory: bool = False


class TenderIn(BaseModel):
    """Common tender schema shared by every source."""

    source_portal: str
    source_tender_id: str
    reference_number: str | None = None
    title: str
    description: str = ""
    organisation: str | None = None
    organisation_kind: str = "department"
    parent_organisation: str | None = None
    department: str | None = None
    state: str | None = None
    city: str | None = None
    country: str = "India"
    scope: str = "india"
    category: str | None = None
    industry: str | None = None
    procurement_type: str = "goods"
    tender_type: str = "open"
    form_of_contract: str | None = None
    estimated_value: float | None = None
    currency: str = "INR"
    emd: float | None = None
    tender_fee: float | None = None
    published_date: datetime | None = None
    closing_date: datetime | None = None
    bid_opening_date: datetime | None = None
    pre_bid_date: datetime | None = None
    period_of_work_days: int | None = None
    bid_validity_days: int | None = None
    status: str = "active"
    eligibility: str = ""
    scope_of_work: str = ""
    required_documents: list[dict] = Field(default_factory=list)
    documents: list[DocumentIn] = Field(default_factory=list)
    source_url: str = ""
    funding_agency: str | None = None
    sector: str | None = None
    data_origin: str = "verified"
    last_updated: datetime | None = None
    boq: list[BoqIn] = Field(default_factory=list)
    corrigenda: list[CorrigendumIn] = Field(default_factory=list)
    result: ResultIn | None = None


@dataclass
class RawRecord:
    source_id: str
    payload: Any
    fetched_at: datetime = field(default_factory=datetime.utcnow)


@dataclass
class ConnectorInfo:
    key: str
    name: str
    official_source: str
    access_method: str
    scope: str = "india"
    data_origin: str = "verified"
    enabled: bool = True
    verified: bool = False
    notes: str = ""
    schedule_minutes: int = 360
    allowed_hosts: tuple[str, ...] = ()


class BaseConnector:
    info: ConnectorInfo

    def fetch(self, since: datetime | None = None, limit: int | None = None) -> Iterator[RawRecord]:
        raise NotImplementedError

    def normalize(self, raw: RawRecord) -> TenderIn | None:
        raise NotImplementedError

    def describe(self) -> dict:
        i = self.info
        return {
            "key": i.key, "name": i.name, "official_source": i.official_source, "access_method": i.access_method,
            "scope": i.scope, "data_origin": i.data_origin, "enabled": i.enabled, "verified": i.verified,
            "notes": i.notes, "schedule_minutes": i.schedule_minutes,
        }


class ValidationFailed(ValueError):
    pass


VALID_STATUS = {"active", "closed", "under_evaluation", "awarded", "cancelled"}
VALID_PROC = {"works", "goods", "services"}


def validate(t: TenderIn) -> TenderIn:
    errs = []
    if not t.source_tender_id.strip():
        errs.append("missing source_tender_id")
    if len((t.title or "").strip()) < 5:
        errs.append("title too short")
    if t.status not in VALID_STATUS:
        errs.append(f"invalid status {t.status}")
    if t.procurement_type not in VALID_PROC:
        t.procurement_type = "goods" if t.procurement_type is None else ("services" if "serv" in t.procurement_type.lower() else "works" if "work" in t.procurement_type.lower() else "goods")
    for f in ("estimated_value", "emd", "tender_fee"):
        v = getattr(t, f)
        if v is not None and v < 0:
            errs.append(f"{f} negative")
    if t.published_date and t.closing_date and t.closing_date < t.published_date:
        errs.append("closing_date before published_date")
    if t.data_origin not in ("verified", "synthetic", "unverified_import"):
        errs.append("invalid data_origin")
    if t.source_url and not t.source_url.startswith(("http://", "https://")):
        errs.append("source_url must be http(s)")
    if errs:
        raise ValidationFailed("; ".join(errs))
    t.title = " ".join(t.title.split())
    return t
