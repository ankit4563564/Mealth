"""Medical Vault domain logic shared by the API and the worker."""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.vault.models import (
    DocumentEvent,
    DocumentTag,
    DocumentVersion,
    ExtractedField,
    ExtractedItem,
    MedicalDocument,
)
from app.modules.vault.schemas import DocumentSummary

PROCESS_JOB = "document.process"
PURGE_JOB = "document.purge"
DOCUMENTS_QUEUE = "documents"

OPEN_FIELD_STATUSES = ("extracted", "needs_review", "conflicting", "unreadable")

# Safe, user-facing explanations for failure codes. No technical detail.
FAILURE_MESSAGES = {
    "size_mismatch": "The upload was incomplete. Please upload the file again.",
    "unsupported_file": "This file is not a PDF, JPEG, PNG or HEIC image.",
    "checksum_mismatch": "The file changed during upload. Please upload it again.",
    "unreadable_file": "This file could not be opened. It may be damaged or password-protected.",
    "too_many_pages": "This document has more pages than Mealth can process at once.",
    "processing_error": "Processing stopped unexpectedly. You can try again.",
}


def storage_prefix(family_id: uuid.UUID, document_id: uuid.UUID) -> str:
    return f"families/{family_id}/documents/{document_id}/"


def original_key(family_id: uuid.UUID, document_id: uuid.UUID, version_number: int) -> str:
    return f"{storage_prefix(family_id, document_id)}v{version_number}/original"


def preview_key(
    family_id: uuid.UUID, document_id: uuid.UUID, version_number: int, page_number: int
) -> str:
    return f"{storage_prefix(family_id, document_id)}v{version_number}/pages/{page_number}.jpg"


def add_event(
    session: AsyncSession,
    document: MedicalDocument,
    event: str,
    actor_user_id: uuid.UUID | None,
    **details: Any,
) -> None:
    session.add(
        DocumentEvent(
            document_id=document.id,
            family_id=document.family_id,
            actor_user_id=actor_user_id,
            event=event,
            details=details,
        )
    )


async def summaries(
    session: AsyncSession, documents: list[MedicalDocument]
) -> list[DocumentSummary]:
    """Build list rows with tags, file facts and open review counts in three queries."""
    if not documents:
        return []
    ids = [d.id for d in documents]
    tags: dict[uuid.UUID, list[str]] = defaultdict(list)
    for document_id, tag in await session.execute(
        select(DocumentTag.document_id, DocumentTag.tag)
        .where(DocumentTag.document_id.in_(ids))
        .order_by(DocumentTag.tag)
    ):
        tags[document_id].append(tag)
    versions = {
        v.id: v
        for v in (
            await session.execute(
                select(DocumentVersion).where(
                    DocumentVersion.id.in_(
                        [d.current_version_id for d in documents if d.current_version_id]
                    )
                )
            )
        ).scalars()
    }
    open_counts = dict(
        (
            await session.execute(
                select(ExtractedField.document_id, func.count())
                .join(ExtractedItem, ExtractedItem.id == ExtractedField.item_id)
                .where(
                    ExtractedField.document_id.in_(ids),
                    ExtractedField.status.in_(OPEN_FIELD_STATUSES),
                    ExtractedItem.review_status == "pending",
                )
                .group_by(ExtractedField.document_id)
            )
        )
        .tuples()
        .all()
    )
    result = []
    for d in documents:
        version = versions.get(d.current_version_id) if d.current_version_id else None
        result.append(
            DocumentSummary(
                id=d.id,
                member_id=d.member_id,
                title=d.title,
                category=d.category,
                category_source=d.category_source,
                document_date=d.document_date,
                status=d.status,
                processing_stage=d.processing_stage,
                searchable=d.searchable,
                content_type=version.content_type if version else "",
                size_bytes=version.size_bytes if version else 0,
                page_count=d.page_count,
                tags=tags.get(d.id, []),
                needs_review=int(open_counts.get(d.id, 0)),
                created_at=d.created_at,
                updated_at=d.updated_at,
                version=d.version,
            )
        )
    return result
