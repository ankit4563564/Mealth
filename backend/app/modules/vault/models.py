"""Medical Vault tables.

Three strict layers (docs/vault/VAULT_ARCHITECTURE.md):

* **Source**: the original file (``document_versions``, object storage), its pages, text,
  OCR words and boxes (``document_pages``). Never modified after processing.
* **Interpreted**: what the pipeline believes (``document_classifications``,
  ``extracted_items``, ``extracted_fields``), with confidence, evidence and validation.
  The extracted value of a field is immutable; reviews change ``current_*`` columns and
  every change is appended to ``extraction_corrections``.
* **Confirmed**: facts a person confirmed (``confirmed_facts``). Only this layer may feed
  other modules, through ``vault_domain_events``.

Every table carries ``family_id`` and is protected by row-level security (migration 0003).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

DOCUMENT_STATUSES = (
    "uploading",
    "uploaded",
    "processing",
    "partial",
    "awaiting_review",
    "verified",
    "failed",
    "cancelled",
)
PROCESSING_STAGES = (
    "queued",
    "verifying",
    "reading",
    "classifying",
    "extracting",
    "indexing",
    "done",
)
CATEGORIES = (
    "prescription",
    "lab_report",
    "imaging_report",
    "consultation_note",
    "discharge_summary",
    "vaccination_record",
    "investigation_order",
    "referral",
    "medical_bill",
    "other",
)
FIELD_STATUSES = ("extracted", "needs_review", "conflicting", "unreadable", "confirmed", "rejected")
ITEM_KINDS = (
    "report_info",
    "lab_result",
    "medication",
    "investigation_order",
    "follow_up",
    "imaging_study",
    "vaccination",
    "admission",
    "procedure",
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class MedicalDocument(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "medical_documents"

    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    member_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("family_members.id"))
    uploaded_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(Text)
    category: Mapped[str | None] = mapped_column(Text)
    # 'model' when set by the classifier, 'user' once a person chose it.
    category_source: Mapped[str | None] = mapped_column(Text)
    document_date: Mapped[date | None]
    status: Mapped[str] = mapped_column(Text, server_default="uploading")
    processing_stage: Mapped[str | None] = mapped_column(Text)
    searchable: Mapped[bool] = mapped_column(server_default="false")
    failure_code: Mapped[str | None] = mapped_column(Text)
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("document_versions.id", use_alter=True, ondelete="SET NULL")
    )
    page_count: Mapped[int | None] = mapped_column(SmallInteger)
    content_sha256: Mapped[str] = mapped_column(Text)
    # Unverified text from the source layer; searchable but labelled as such.
    search_vector: Mapped[Any | None] = mapped_column(TSVECTOR)
    version: Mapped[int] = mapped_column(server_default="1")
    deleted_at: Mapped[datetime | None]
    purge_after: Mapped[datetime | None]

    __table_args__ = (
        CheckConstraint(_in("status", DOCUMENT_STATUSES), name="status_valid"),
        CheckConstraint(
            f"processing_stage IS NULL OR {_in('processing_stage', PROCESSING_STAGES)}",
            name="stage_valid",
        ),
        CheckConstraint(
            f"category IS NULL OR {_in('category', CATEGORIES)}", name="category_valid"
        ),
        CheckConstraint(
            "category_source IS NULL OR category_source IN ('model', 'user')",
            name="category_source_valid",
        ),
        CheckConstraint("char_length(title) BETWEEN 1 AND 120", name="title_length"),
        CheckConstraint("content_sha256 ~ '^[0-9a-f]{64}$'", name="sha256_format"),
        CheckConstraint("(deleted_at IS NULL) = (purge_after IS NULL)", name="purge_with_delete"),
        Index(
            "ix_medical_documents_family_id_member_id_created_at",
            "family_id",
            "member_id",
            text("created_at DESC"),
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_medical_documents_family_id_created_at",
            "family_id",
            text("created_at DESC"),
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_medical_documents_family_id_content_sha256",
            "family_id",
            "content_sha256",
            postgresql_where=text("deleted_at IS NULL AND status <> 'cancelled'"),
        ),
        Index("ix_medical_documents_search_vector", "search_vector", postgresql_using="gin"),
        Index(
            "ix_medical_documents_purge_after",
            "purge_after",
            postgresql_where=text("purge_after IS NOT NULL"),
        ),
    )


class DocumentVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One uploaded file. The original bytes live in object storage under ``storage_key``."""

    __tablename__ = "document_versions"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("medical_documents.id", ondelete="CASCADE")
    )
    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    version_number: Mapped[int] = mapped_column(SmallInteger)
    storage_key: Mapped[str] = mapped_column(Text, unique=True)
    original_filename: Mapped[str] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(Text)
    # pending → uploaded (client finished) → verified (worker checked bytes)
    #         ↘ aborted (cancelled)        ↘ rejected (checksum/signature mismatch)
    upload_status: Mapped[str] = mapped_column(Text, server_default="pending")
    multipart_upload_id: Mapped[str | None] = mapped_column(Text)
    part_size: Mapped[int | None]
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    idempotency_key: Mapped[str] = mapped_column(Text)
    uploaded_at: Mapped[datetime | None]
    verified_at: Mapped[datetime | None]
    rejection_reason: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint(
            "upload_status IN ('pending', 'uploaded', 'verified', 'rejected', 'aborted')",
            name="upload_status_valid",
        ),
        CheckConstraint("size_bytes > 0", name="size_positive"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256_format"),
        CheckConstraint("char_length(idempotency_key) BETWEEN 8 AND 100", name="idempotency_key"),
        UniqueConstraint("document_id", "version_number"),
        UniqueConstraint("family_id", "created_by_user_id", "idempotency_key"),
    )


class DocumentTag(Base):
    __tablename__ = "document_tags"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("medical_documents.id", ondelete="CASCADE"), primary_key=True
    )
    tag: Mapped[str] = mapped_column(Text, primary_key=True)
    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))

    __table_args__ = (
        CheckConstraint("tag ~ '^[a-z0-9][a-z0-9 _-]{0,29}$'", name="tag_format"),
        Index("ix_document_tags_family_id_tag", "family_id", "tag"),
    )


class DocumentEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only history of a document (uploads, edits, processing, reviews)."""

    __tablename__ = "document_events"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("medical_documents.id", ondelete="CASCADE")
    )
    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    event: Mapped[str] = mapped_column(Text)
    # Identifiers and enum values only; never document content.
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))

    __table_args__ = (
        Index("ix_document_events_document_id_created_at", "document_id", "created_at"),
    )


class DocumentPage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Source layer: one page of a version, its text and (for OCR) words with boxes."""

    __tablename__ = "document_pages"

    version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE")
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("medical_documents.id", ondelete="CASCADE")
    )
    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    page_number: Mapped[int] = mapped_column(SmallInteger)
    width: Mapped[int] = mapped_column()
    height: Mapped[int] = mapped_column()
    page_text: Mapped[str] = mapped_column(Text, server_default="")
    text_source: Mapped[str] = mapped_column(Text)
    engine: Mapped[str] = mapped_column(Text)
    mean_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    # [{"t": text, "b": [x, y, w, h], "c": confidence, "l": line_no}] in page pixels.
    words: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    quality: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    preview_key: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("text_source IN ('native', 'ocr', 'handwriting')", name="source_valid"),
        UniqueConstraint("version_id", "page_number"),
        Index("ix_document_pages_document_id", "document_id"),
    )


class ExtractionRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "extraction_runs"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("medical_documents.id", ondelete="CASCADE")
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="CASCADE")
    )
    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    pipeline_version: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, server_default="running")
    stage: Mapped[str | None] = mapped_column(Text)
    attempt: Mapped[int] = mapped_column(server_default="1")
    error_code: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    finished_at: Mapped[datetime | None]
    # Per-stage durations in milliseconds, for performance measurement.
    timings: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))

    __table_args__ = (
        CheckConstraint(
            "status IN ('running', 'succeeded', 'failed', 'superseded')", name="status_valid"
        ),
        Index("ix_extraction_runs_document_id_created_at", "document_id", "created_at"),
    )


class DocumentClassification(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "document_classifications"

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("medical_documents.id", ondelete="CASCADE")
    )
    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("extraction_runs.id", ondelete="CASCADE")
    )
    category: Mapped[str] = mapped_column(Text)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    model_version: Mapped[str] = mapped_column(Text)
    # Signals behind the decision, e.g. [{"signal": "keyword", "value": "hemoglobin"}].
    reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    source: Mapped[str] = mapped_column(Text)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))

    __table_args__ = (
        CheckConstraint(_in("category", CATEGORIES), name="category_valid"),
        CheckConstraint("source IN ('model', 'user')", name="source_valid"),
        CheckConstraint(
            "(source = 'user') = (created_by_user_id IS NOT NULL)", name="user_source_has_user"
        ),
        Index("ix_document_classifications_document_id", "document_id"),
    )


class ExtractedItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Interpreted layer: one extracted thing (a lab result, a medicine, a vaccination…)."""

    __tablename__ = "extracted_items"

    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("extraction_runs.id", ondelete="CASCADE"))
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("medical_documents.id", ondelete="CASCADE")
    )
    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(SmallInteger)
    # pending (some fields unreviewed) | confirmed | rejected
    review_status: Mapped[str] = mapped_column(Text, server_default="pending")
    confirmed_fact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("confirmed_facts.id", use_alter=True, ondelete="SET NULL")
    )

    __table_args__ = (
        CheckConstraint(_in("kind", ITEM_KINDS), name="kind_valid"),
        CheckConstraint(
            "review_status IN ('pending', 'confirmed', 'rejected')", name="review_status_valid"
        ),
        Index("ix_extracted_items_document_id_position", "document_id", "position"),
    )


class ExtractedField(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "extracted_fields"

    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("extracted_items.id", ondelete="CASCADE"))
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("medical_documents.id", ondelete="CASCADE")
    )
    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(SmallInteger)
    # As the pipeline read it. Never updated (no UPDATE grant on these columns).
    extracted_value: Mapped[str | None] = mapped_column(Text)
    extracted_normalized: Mapped[Any | None] = mapped_column(JSONB)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    initial_status: Mapped[str] = mapped_column(Text)
    # Evidence in the source layer.
    page_number: Mapped[int | None] = mapped_column(SmallInteger)
    bbox: Mapped[list[int] | None] = mapped_column(JSONB)
    source_text: Mapped[str | None] = mapped_column(Text)
    validation: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    # Review state. Changed only through the review API, with a correction row each time.
    status: Mapped[str] = mapped_column(Text)
    current_value: Mapped[str | None] = mapped_column(Text)
    current_normalized: Mapped[Any | None] = mapped_column(JSONB)
    reviewed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None]
    version: Mapped[int] = mapped_column(server_default="1")

    __table_args__ = (
        CheckConstraint(_in("status", FIELD_STATUSES), name="status_valid"),
        CheckConstraint(_in("initial_status", FIELD_STATUSES), name="initial_status_valid"),
        CheckConstraint("confidence IS NULL OR confidence BETWEEN 0 AND 1", name="confidence"),
        UniqueConstraint("item_id", "name"),
        Index("ix_extracted_fields_document_id", "document_id"),
    )


class ExtractionCorrection(UUIDPrimaryKeyMixin, Base):
    """Append-only provenance for every review action on a field."""

    __tablename__ = "extraction_corrections"

    field_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("extracted_fields.id", ondelete="CASCADE")
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("medical_documents.id", ondelete="CASCADE")
    )
    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(Text)
    previous_status: Mapped[str] = mapped_column(Text)
    new_status: Mapped[str] = mapped_column(Text)
    previous_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=text("now()"))

    __table_args__ = (
        CheckConstraint(
            "action IN ('confirm', 'correct', 'reject', 'mark_unreadable', 'reopen')",
            name="action_valid",
        ),
        CheckConstraint("note IS NULL OR char_length(note) <= 500", name="note_length"),
        Index("ix_extraction_corrections_field_id", "field_id"),
    )


class ConfirmedFact(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Confirmed layer: a fact a person verified against the source document."""

    __tablename__ = "confirmed_facts"

    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    member_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("family_members.id"))
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("medical_documents.id", ondelete="CASCADE")
    )
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("extracted_items.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(Text)
    schema_version: Mapped[int] = mapped_column(SmallInteger, server_default="1")
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    effective_date: Mapped[date | None]
    confirmed_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    retracted_at: Mapped[datetime | None]

    __table_args__ = (
        CheckConstraint(_in("kind", ITEM_KINDS), name="kind_valid"),
        Index(
            "uq_confirmed_facts_item_id_live",
            "item_id",
            unique=True,
            postgresql_where=text("retracted_at IS NULL"),
        ),
        Index("ix_confirmed_facts_family_id_member_id_kind", "family_id", "member_id", "kind"),
    )


class VaultDomainEvent(UUIDPrimaryKeyMixin, Base):
    """Outbox of events for other modules (Timeline, Medications, Ask…). Ids only."""

    __tablename__ = "vault_domain_events"

    family_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("families.id", ondelete="CASCADE"))
    event_type: Mapped[str] = mapped_column(Text)
    aggregate_id: Mapped[uuid.UUID]
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    occurred_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    dispatched_at: Mapped[datetime | None]

    __table_args__ = (
        Index(
            "ix_vault_domain_events_undispatched",
            "occurred_at",
            postgresql_where=text("dispatched_at IS NULL"),
        ),
    )
