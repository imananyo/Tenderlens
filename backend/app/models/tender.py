from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, utcnow
from app.models.account import TimestampMixin

DATA_ORIGINS = ("verified", "synthetic", "unverified_import")
TENDER_STATUSES = ("active", "closed", "under_evaluation", "awarded", "cancelled")


class Portal(TimestampMixin, Base):
    __tablename__ = "portals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)  # gem, cppp, ireps, worldbank ...
    name: Mapped[str] = mapped_column(String(200))
    base_url: Mapped[str] = mapped_column(String(300), default="")
    scope: Mapped[str] = mapped_column(String(20), default="india")  # india | global
    kind: Mapped[str] = mapped_column(String(30), default="central")  # central | state | psu | multilateral
    state: Mapped[str | None] = mapped_column(String(80))
    access_method: Mapped[str] = mapped_column(String(200), default="")
    connector_key: Mapped[str | None] = mapped_column(String(40))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime)


class Buyer(TimestampMixin, Base):
    """Government organisation / department / PSU that publishes tenders."""

    __tablename__ = "buyers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(300))
    slug: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    short_name: Mapped[str | None] = mapped_column(String(60))
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("buyers.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(30), default="department")  # ministry | department | psu | local_body | agency | multilateral
    state: Mapped[str | None] = mapped_column(String(80), index=True)
    country: Mapped[str] = mapped_column(String(80), default="India")
    website: Mapped[str | None] = mapped_column(String(300))
    address: Mapped[str | None] = mapped_column(Text)

    parent: Mapped[Buyer | None] = relationship(remote_side="Buyer.id")


class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(160), unique=True)
    slug: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    industry: Mapped[str] = mapped_column(String(80), default="General")
    procurement_type: Mapped[str] = mapped_column(String(20), default="goods")  # works | goods | services
    keywords: Mapped[list] = mapped_column(JSON, default=list)


class Tender(TimestampMixin, Base):
    __tablename__ = "tenders"
    __table_args__ = (
        UniqueConstraint("portal_id", "source_tender_id", name="uq_tender_source"),
        Index("ix_tender_status_closing", "status", "closing_date"),
        Index("ix_tender_published", "published_date"),
        Index("ix_tender_scope_status", "scope", "status"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    public_id: Mapped[str] = mapped_column(String(24), unique=True, index=True)  # TL-26-000123
    portal_id: Mapped[int] = mapped_column(ForeignKey("portals.id"), index=True)
    source_tender_id: Mapped[str] = mapped_column(String(160))
    reference_number: Mapped[str | None] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")
    buyer_id: Mapped[int | None] = mapped_column(ForeignKey("buyers.id", ondelete="SET NULL"), index=True)
    department: Mapped[str | None] = mapped_column(String(300))
    state: Mapped[str | None] = mapped_column(String(80), index=True)
    city: Mapped[str | None] = mapped_column(String(120), index=True)
    country: Mapped[str] = mapped_column(String(80), default="India", index=True)
    scope: Mapped[str] = mapped_column(String(10), default="india")  # india | global
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"), index=True)
    procurement_type: Mapped[str] = mapped_column(String(20), default="goods")
    tender_type: Mapped[str] = mapped_column(String(30), default="open")  # open | limited | single | eoi | auction | rfq
    form_of_contract: Mapped[str | None] = mapped_column(String(60))
    estimated_value: Mapped[float | None] = mapped_column(Float, index=True)
    currency: Mapped[str] = mapped_column(String(8), default="INR")
    emd: Mapped[float | None] = mapped_column(Float, index=True)  # 0 = bid says no EMD required
    emd_checked_at: Mapped[datetime | None] = mapped_column(DateTime)  # when the bid document was read for EMD
    tender_fee: Mapped[float | None] = mapped_column(Float)
    published_date: Mapped[datetime | None] = mapped_column(DateTime)
    closing_date: Mapped[datetime | None] = mapped_column(DateTime)
    bid_opening_date: Mapped[datetime | None] = mapped_column(DateTime)
    pre_bid_date: Mapped[datetime | None] = mapped_column(DateTime)
    period_of_work_days: Mapped[int | None] = mapped_column(Integer)
    bid_validity_days: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    eligibility: Mapped[str] = mapped_column(Text, default="")
    scope_of_work: Mapped[str] = mapped_column(Text, default="")
    required_documents: Mapped[list] = mapped_column(JSON, default=list)
    funding_agency: Mapped[str | None] = mapped_column(String(160))
    sector: Mapped[str | None] = mapped_column(String(120))
    source_url: Mapped[str] = mapped_column(String(600), default="")
    data_origin: Mapped[str] = mapped_column(String(20), default="synthetic", index=True)
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    embedding: Mapped[list | None] = mapped_column(JSON)
    search_text: Mapped[str] = mapped_column(Text, default="")  # lower-cased denormalised text for LIKE search
    last_updated: Mapped[datetime] = mapped_column(DateTime, default=utcnow)  # last time the source changed
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)  # last ingestion that saw it

    portal: Mapped[Portal] = relationship()
    buyer: Mapped[Buyer | None] = relationship()
    category: Mapped[Category | None] = relationship()
    documents: Mapped[list[TenderDocument]] = relationship(back_populates="tender", cascade="all, delete-orphan")
    boq_items: Mapped[list[BoqItem]] = relationship(back_populates="tender", cascade="all, delete-orphan", order_by="BoqItem.line_no")
    corrigenda: Mapped[list[Corrigendum]] = relationship(back_populates="tender", cascade="all, delete-orphan")


class TenderDocument(TimestampMixin, Base):
    __tablename__ = "tender_documents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(300))
    doc_type: Mapped[str] = mapped_column(String(40), default="other")  # nit | rfp | boq | spec | corrigendum | other
    url: Mapped[str] = mapped_column(String(600), default="")
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, default=False)

    tender: Mapped[Tender] = relationship(back_populates="documents")


class Corrigendum(TimestampMixin, Base):
    __tablename__ = "corrigenda"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id", ondelete="CASCADE"), index=True)
    published_date: Mapped[datetime | None] = mapped_column(DateTime)
    title: Mapped[str] = mapped_column(String(300))
    changes: Mapped[list] = mapped_column(JSON, default=list)  # [{field, before, after}]

    tender: Mapped[Tender] = relationship(back_populates="corrigenda")


class TenderChange(Base):
    """Change detection log written by the ingestion runner."""

    __tablename__ = "tender_changes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id", ondelete="CASCADE"), index=True)
    field: Mapped[str] = mapped_column(String(60))
    before: Mapped[str | None] = mapped_column(Text)
    after: Mapped[str | None] = mapped_column(Text)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    ingestion_run_id: Mapped[int | None] = mapped_column(ForeignKey("ingestion_runs.id", ondelete="SET NULL"))


class BoqItem(Base):
    __tablename__ = "boq_items"
    __table_args__ = (UniqueConstraint("tender_id", "line_no", name="uq_boq_line"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id", ondelete="CASCADE"), index=True)
    line_no: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(Text)
    quantity: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(40))
    estimated_rate: Mapped[float | None] = mapped_column(Float)
    estimated_amount: Mapped[float | None] = mapped_column(Float)
    product_key: Mapped[str | None] = mapped_column(String(120), index=True)  # normalised product name for price history
    approved_makes: Mapped[list] = mapped_column(JSON, default=list)

    tender: Mapped[Tender] = relationship(back_populates="boq_items")
