from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, utcnow
from app.models.account import TimestampMixin


class SavedTender(TimestampMixin, Base):
    __tablename__ = "saved_tenders"
    __table_args__ = (UniqueConstraint("user_id", "tender_id", name="uq_saved_tender"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id", ondelete="CASCADE"), index=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    pipeline_stage: Mapped[str] = mapped_column(String(30), default="interested")  # interested | preparing | submitted | won | lost | rejected
    is_rejected: Mapped[bool] = mapped_column(Boolean, default=False)  # "not relevant" -> hidden from searches
    remind_days_before: Mapped[list] = mapped_column(JSON, default=lambda: [3, 1])
    last_known_status: Mapped[str | None] = mapped_column(String(20))
    last_known_closing: Mapped[datetime | None] = mapped_column(DateTime)

    tender = relationship("Tender")


class SavedSearch(TimestampMixin, Base):
    __tablename__ = "saved_searches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    query: Mapped[dict] = mapped_column(JSON, default=dict)


class Alert(TimestampMixin, Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    criteria: Mapped[dict] = mapped_column(JSON, default=dict)  # TenderQuery-compatible dict
    frequency: Mapped[str] = mapped_column(String(10), default="daily")  # instant | daily | weekly
    channels: Mapped[list] = mapped_column(JSON, default=lambda: ["in_app", "email"])
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    include_demo_data: Mapped[bool] = mapped_column(Boolean, default=False)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_matched_tender_id: Mapped[int | None] = mapped_column(Integer)
    total_matches_sent: Mapped[int] = mapped_column(Integer, default=0)


class AlertDelivery(Base):
    """Which tenders were already sent for an alert (prevents repeats)."""

    __tablename__ = "alert_deliveries"
    __table_args__ = (UniqueConstraint("alert_id", "tender_id", name="uq_alert_delivery"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    alert_id: Mapped[int] = mapped_column(ForeignKey("alerts.id", ondelete="CASCADE"), index=True)
    tender_id: Mapped[int] = mapped_column(ForeignKey("tenders.id", ondelete="CASCADE"))
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30))  # alert_match | deadline | status_change | analysis_done | system
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str | None] = mapped_column(String(300))
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    email_status: Mapped[str] = mapped_column(String(20), default="none")  # none | queued | sent | outbox | failed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class AnalysisReport(TimestampMixin, Base):
    """An AI tender document analysis (one or more uploaded files)."""

    __tablename__ = "analysis_reports"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    tender_id: Mapped[int | None] = mapped_column(ForeignKey("tenders.id", ondelete="SET NULL"), index=True)
    title: Mapped[str] = mapped_column(String(300), default="Untitled analysis")
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued | running | done | failed
    progress: Mapped[list] = mapped_column(JSON, default=list)  # [{stage, status, detail, at}]
    report: Mapped[dict] = mapped_column(JSON, default=dict)
    readiness: Mapped[dict] = mapped_column(JSON, default=dict)
    llm_provider: Mapped[str | None] = mapped_column(String(40))
    error: Mapped[str | None] = mapped_column(Text)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)

    documents: Mapped[list[AnalysisDocument]] = relationship(back_populates="report", cascade="all, delete-orphan")


class AnalysisDocument(TimestampMixin, Base):
    __tablename__ = "analysis_documents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("analysis_reports.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(300))
    stored_path: Mapped[str] = mapped_column(String(600))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    mime: Mapped[str] = mapped_column(String(120), default="")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    doc_type: Mapped[str] = mapped_column(String(40), default="other")
    page_count: Mapped[int] = mapped_column(Integer, default=0)

    report: Mapped[AnalysisReport] = relationship(back_populates="documents")
    extraction: Mapped[DocumentExtraction | None] = relationship(back_populates="document", uselist=False, cascade="all, delete-orphan")


class DocumentExtraction(TimestampMixin, Base):
    __tablename__ = "document_extractions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("analysis_documents.id", ondelete="CASCADE"), unique=True)
    method: Mapped[str] = mapped_column(String(40), default="text")  # text | ocr | mixed | table
    pages: Mapped[list] = mapped_column(JSON, default=list)  # [{page, text, chars, ocr}]
    tables: Mapped[list] = mapped_column(JSON, default=list)
    ocr_pages: Mapped[list] = mapped_column(JSON, default=list)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    char_count: Mapped[int] = mapped_column(Integer, default=0)

    document: Mapped[AnalysisDocument] = relationship(back_populates="extraction")


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("analysis_reports.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("analysis_documents.id", ondelete="CASCADE"), index=True)
    page: Mapped[int] = mapped_column(Integer)
    ordinal: Mapped[int] = mapped_column(Integer)
    section: Mapped[str | None] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list | None] = mapped_column(JSON)


class AnalysisMessage(Base):
    __tablename__ = "analysis_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("analysis_reports.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AssistantThread(TimestampMixin, Base):
    __tablename__ = "assistant_threads"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200), default="New conversation")
    context: Mapped[dict] = mapped_column(JSON, default=dict)  # last filters etc.

    messages: Mapped[list[AssistantMessage]] = relationship(back_populates="thread", cascade="all, delete-orphan", order_by="AssistantMessage.id")


class AssistantMessage(Base):
    __tablename__ = "assistant_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    thread_id: Mapped[int] = mapped_column(ForeignKey("assistant_threads.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # user | assistant | tool
    content: Mapped[str] = mapped_column(Text)
    tool_calls: Mapped[list] = mapped_column(JSON, default=list)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)  # structured results for UI
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    thread: Mapped[AssistantThread] = relationship(back_populates="messages")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    workspace_id: Mapped[int | None] = mapped_column(ForeignKey("workspaces.id", ondelete="SET NULL"))
    action: Mapped[str] = mapped_column(String(80))
    target: Mapped[str | None] = mapped_column(String(120))
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class SourceFreshness(Base):
    __tablename__ = "source_freshness"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    connector: Mapped[str] = mapped_column(String(40), unique=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime)
    records_total: Mapped[int] = mapped_column(Integer, default=0)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    avg_duration_s: Mapped[float | None] = mapped_column(Float)
