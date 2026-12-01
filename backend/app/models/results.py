from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.models.account import TimestampMixin


class Bidder(TimestampMixin, Base):
    """A company that bids on tenders (competitor intelligence entity)."""

    __tablename__ = "bidders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(300))
    normalized_name: Mapped[str] = mapped_column(String(300), unique=True, index=True)
    slug: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    gstin: Mapped[str | None] = mapped_column(String(20), index=True)
    business_category: Mapped[str | None] = mapped_column(String(120))
    state: Mapped[str | None] = mapped_column(String(80))
    is_msme: Mapped[bool | None] = mapped_column(Boolean)
    data_origin: Mapped[str] = mapped_column(String(20), default="synthetic")

    aliases: Mapped[list[BidderAlias]] = relationship(back_populates="bidder", cascade="all, delete-orphan")


class BidderAlias(Base):
    __tablename__ = "bidder_aliases"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bidder_id: Mapped[int] = mapped_column(ForeignKey("bidders.id", ondelete="CASCADE"), index=True)
    alias: Mapped[str] = mapped_column(String(300))
    normalized_alias: Mapped[str] = mapped_column(String(300), unique=True, index=True)

    bidder: Mapped[Bidder] = relationship(back_populates="aliases")


class TenderResult(TimestampMixin, Base):
    """Outcome / award of contract (AOC) for a tender."""

    __tablename__ = "tender_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id", ondelete="CASCADE"), unique=True)
    stage: Mapped[str] = mapped_column(String(30), default="technical_evaluation")  # technical_evaluation | financial_evaluation | awarded | cancelled
    technical_opened_at: Mapped[datetime | None] = mapped_column(DateTime)
    financial_opened_at: Mapped[datetime | None] = mapped_column(DateTime)
    awarded_at: Mapped[datetime | None] = mapped_column(DateTime)
    awarded_value: Mapped[float | None] = mapped_column(Float)
    winner_bidder_id: Mapped[int | None] = mapped_column(ForeignKey("bidders.id", ondelete="SET NULL"), index=True)
    aoc_reference: Mapped[str | None] = mapped_column(String(200))
    num_bids: Mapped[int] = mapped_column(Integer, default=0)
    outcome_complete: Mapped[bool] = mapped_column(Boolean, default=False)  # all bidder outcomes known
    documents: Mapped[list] = mapped_column(JSON, default=list)  # [{name, url, kind}]
    data_origin: Mapped[str] = mapped_column(String(20), default="synthetic")

    winner: Mapped[Bidder | None] = relationship()


class BidSubmission(TimestampMixin, Base):
    __tablename__ = "bid_submissions"
    __table_args__ = (
        UniqueConstraint("tender_id", "bidder_id", name="uq_bid"),
        Index("ix_bid_tender_rank", "tender_id", "rank"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id", ondelete="CASCADE"), index=True)
    bidder_id: Mapped[int] = mapped_column(ForeignKey("bidders.id", ondelete="CASCADE"), index=True)
    quoted_price: Mapped[float | None] = mapped_column(Float)
    rank: Mapped[int | None] = mapped_column(Integer)  # 1 = L1
    technical_status: Mapped[str] = mapped_column(String(20), default="unknown")  # qualified | rejected | unknown
    financial_status: Mapped[str] = mapped_column(String(20), default="unknown")  # evaluated | rejected | unknown
    outcome: Mapped[str] = mapped_column(String(20), default="pending")  # won | lost | pending | tech_rejected
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime)

    bidder: Mapped[Bidder] = relationship()
    boq_prices: Mapped[list[BidBoqPrice]] = relationship(back_populates="submission", cascade="all, delete-orphan")


class BidBoqPrice(Base):
    __tablename__ = "bid_boq_prices"
    __table_args__ = (UniqueConstraint("submission_id", "boq_item_id", name="uq_bid_boq"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("bid_submissions.id", ondelete="CASCADE"), index=True)
    boq_item_id: Mapped[int] = mapped_column(ForeignKey("boq_items.id", ondelete="CASCADE"), index=True)
    unit_price: Mapped[float | None] = mapped_column(Float)
    total_price: Mapped[float | None] = mapped_column(Float)

    submission: Mapped[BidSubmission] = relationship(back_populates="boq_prices")


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    connector: Mapped[str] = mapped_column(String(40), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(20), default="running")  # running | success | partial | failed
    fetched: Mapped[int] = mapped_column(Integer, default=0)
    inserted: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    unchanged: Mapped[int] = mapped_column(Integer, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    message: Mapped[str] = mapped_column(Text, default="")


class IngestionError(Base):
    __tablename__ = "ingestion_errors"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("ingestion_runs.id", ondelete="CASCADE"), index=True)
    source_record_id: Mapped[str | None] = mapped_column(String(200))
    stage: Mapped[str] = mapped_column(String(30))  # fetch | normalize | validate | upsert
    error: Mapped[str] = mapped_column(Text)
    raw_excerpt: Mapped[str | None] = mapped_column(Text)
