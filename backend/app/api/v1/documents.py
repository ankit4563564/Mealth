"""/api/v1/families/{family_id}/documents: the Medical Vault.

Upload flow (fast path; nothing slow happens inside a request):

1. ``POST …/documents/uploads`` validates the request, registers the document and returns
   signed URLs: one PUT for small files, one per part for large files (resumable).
2. The app uploads the bytes straight to private object storage.
3. ``POST …/documents/{id}/upload/complete`` checks size and file signature, marks the
   document uploaded and queues background processing. The document is already listed.

Every route resolves the family from the caller's membership (unknown or foreign family
→ 404) and checks a role permission; caregivers only see documents of the family members
assigned to them. Row-level security enforces the same rules again in PostgreSQL.
"""

from __future__ import annotations

import base64
import math
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response, status
from sqlalchemy import Select, delete, func, or_, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DbSession, Resources
from app.api.family_access import CurrentFamily, FamilyAccess
from app.core.errors import ApiError, ErrorDetail, ErrorResponse
from app.core.storage import ObjectNotFoundError, UploadedPart
from app.modules.audit import service as audit
from app.modules.audit.service import AuditAction
from app.modules.families.models import FamilyMember
from app.modules.families.permissions import Permission
from app.modules.vault import files
from app.modules.vault import service as vault
from app.modules.vault.models import (
    DocumentClassification,
    DocumentEvent,
    DocumentPage,
    DocumentTag,
    DocumentVersion,
    ExtractedField,
    ExtractedItem,
    MedicalDocument,
)
from app.modules.vault.schemas import (
    ClassificationOut,
    DocumentDetail,
    DocumentList,
    DocumentUpdate,
    HistoryEntry,
    HistoryOut,
    PageOut,
    PagesOut,
    PageTextOut,
    PartUrl,
    PartUrlsRequest,
    SignedUrl,
    TagsUpdate,
    UploadComplete,
    UploadCreate,
    UploadSession,
    VaultOverview,
    VersionOut,
)
from app.workers import queue

router = APIRouter(prefix="/families/{family_id}/documents", tags=["documents"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    401: {"model": ErrorResponse},
    403: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
}
_HIDDEN_STATUSES = ("cancelled",)
_ATTENTION_STATUSES = ("awaiting_review", "partial", "failed")
_PROCESSING_STATUSES = ("uploaded", "processing")
_RETRYABLE_STATUSES = ("failed", "partial", "awaiting_review", "verified")


def _now() -> datetime:
    return datetime.now(UTC)


def _not_found() -> ApiError:
    return ApiError(status.HTTP_404_NOT_FOUND, "document_not_found", "Document not found.")


async def _require_member(session: DbSession, access: FamilyAccess, member_id: uuid.UUID) -> None:
    """The member must be a live profile of this family that the caller may see.

    family_members is under RLS, so a caregiver only finds assigned members here.
    """
    found = await session.scalar(
        select(FamilyMember.id).where(
            FamilyMember.id == member_id,
            FamilyMember.family_id == access.family_id,
            FamilyMember.deleted_at.is_(None),
        )
    )
    if found is None:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "invalid_member",
            "Choose a family member you can add records for.",
            [ErrorDetail(field="member_id", message="unknown or not accessible")],
        )


async def _load(
    session: DbSession,
    access: FamilyAccess,
    document_id: uuid.UUID,
    *,
    include_deleted: bool = False,
    for_update: bool = False,
) -> MedicalDocument:
    query = select(MedicalDocument).where(
        MedicalDocument.id == document_id,
        MedicalDocument.family_id == access.family_id,
        MedicalDocument.status.not_in(_HIDDEN_STATUSES),
    )
    if not include_deleted:
        query = query.where(MedicalDocument.deleted_at.is_(None))
    if for_update:
        query = query.with_for_update()
    document = await session.scalar(query)
    if document is None:
        raise _not_found()
    return document


async def _current_version(session: DbSession, document: MedicalDocument) -> DocumentVersion:
    version = await session.get(DocumentVersion, document.current_version_id)
    if version is None:  # pragma: no cover - every visible document has a version
        raise _not_found()
    return version


def _signed_session(
    resources: Resources,
    document: MedicalDocument,
    version: DocumentVersion,
    uploaded: list[int] | None = None,
) -> UploadSession:
    settings = resources.settings
    ttl = settings.vault_upload_url_ttl_seconds
    expires_at = _now() + timedelta(seconds=ttl)
    storage = resources.storage
    if version.multipart_upload_id is None:
        return UploadSession(
            document_id=document.id,
            version_id=version.id,
            status=document.status,
            method="single",
            url=storage.presign_put(version.storage_key, version.content_type, ttl),
            headers={"Content-Type": version.content_type},
            expires_at=expires_at,
        )
    part_size = version.part_size or settings.vault_part_size_bytes
    count = math.ceil(version.size_bytes / part_size)
    done = set(uploaded or [])
    return UploadSession(
        document_id=document.id,
        version_id=version.id,
        status=document.status,
        method="multipart",
        part_size=part_size,
        part_count=count,
        parts=[
            PartUrl(
                number=n,
                url=storage.presign_part(version.storage_key, version.multipart_upload_id, n, ttl),
            )
            for n in range(1, count + 1)
            if n not in done
        ],
        uploaded_parts=sorted(done),
        expires_at=expires_at,
    )


async def _set_tags(session: DbSession, document: MedicalDocument, tags: list[str]) -> list[str]:
    wanted = sorted(set(tags))
    await session.execute(delete(DocumentTag).where(DocumentTag.document_id == document.id))
    for tag in wanted:
        session.add(DocumentTag(document_id=document.id, family_id=document.family_id, tag=tag))
    await session.flush()
    return wanted


async def _detail(
    session: DbSession, access: FamilyAccess, document: MedicalDocument
) -> DocumentDetail:
    (summary,) = await vault.summaries(session, [document])
    version = await _current_version(session, document)
    classification = await session.scalar(
        select(DocumentClassification)
        .where(DocumentClassification.document_id == document.id)
        .order_by(DocumentClassification.created_at.desc())
        .limit(1)
    )
    review_counts = dict(
        (
            await session.execute(
                select(ExtractedField.status, func.count())
                .join(ExtractedItem, ExtractedItem.id == ExtractedField.item_id)
                .where(ExtractedField.document_id == document.id)
                .group_by(ExtractedField.status)
            )
        )
        .tuples()
        .all()
    )
    return DocumentDetail(
        **summary.model_dump(),
        original_filename=version.original_filename,
        uploaded_by_user_id=document.uploaded_by_user_id,
        failure_code=document.failure_code,
        failure_message=vault.FAILURE_MESSAGES.get(document.failure_code or ""),
        classification=ClassificationOut(
            category=classification.category,
            confidence=float(classification.confidence)
            if classification.confidence is not None
            else None,
            model_version=classification.model_version,
            source=classification.source,
            reasons=classification.reasons,
            created_at=classification.created_at,
        )
        if classification
        else None,
        review_counts={k: int(v) for k, v in review_counts.items()},
        deleted_at=document.deleted_at,
        can_edit=access.can(Permission.RECORDS_EDIT),
        can_delete=access.can(Permission.RECORDS_DELETE),
    )


async def _enqueue_processing(
    session: DbSession, document: MedicalDocument, version: DocumentVersion, key: str
) -> None:
    await queue.enqueue(
        session,
        vault.PROCESS_JOB,
        {
            "document_id": str(document.id),
            "version_id": str(version.id),
            "family_id": str(document.family_id),
        },
        queue=vault.DOCUMENTS_QUEUE,
        idempotency_key=key,
        max_attempts=4,
    )


# --- upload --------------------------------------------------------------------------------
@router.post(
    "/uploads",
    status_code=status.HTTP_201_CREATED,
    response_model=UploadSession,
    responses={**_ERRORS, 409: {"model": ErrorResponse}, 413: {"model": ErrorResponse}},
    summary="Register a document and get signed upload URLs",
)
async def create_upload(
    body: UploadCreate,
    access: CurrentFamily,
    session: DbSession,
    resources: Resources,
    response: Response,
) -> UploadSession:
    await access.require(Permission.RECORDS_UPLOAD)
    settings = resources.settings
    if body.size_bytes > settings.vault_max_upload_bytes:
        raise ApiError(
            status.HTTP_413_CONTENT_TOO_LARGE,
            "file_too_large",
            f"Files can be up to {settings.vault_max_upload_bytes // (1024 * 1024)} MB.",
        )

    # Idempotent retry of the same upload: same session, fresh URLs.
    existing = (
        await session.execute(
            select(DocumentVersion, MedicalDocument)
            .join(MedicalDocument, MedicalDocument.id == DocumentVersion.document_id)
            .where(
                DocumentVersion.family_id == access.family_id,
                DocumentVersion.created_by_user_id == access.user_id,
                DocumentVersion.idempotency_key == body.idempotency_key,
            )
        )
    ).one_or_none()
    if existing is not None:
        version, document = existing
        if version.sha256 != body.sha256 or version.size_bytes != body.size_bytes:
            raise ApiError(
                status.HTTP_409_CONFLICT,
                "idempotency_key_reused",
                "This upload key was already used for a different file.",
            )
        response.status_code = status.HTTP_200_OK
        uploaded = (
            [
                p.number
                for p in await resources.storage.list_parts(
                    version.storage_key, version.multipart_upload_id
                )
            ]
            if version.multipart_upload_id and version.upload_status == "pending"
            else []
        )
        return _signed_session(resources, document, version, uploaded)

    await _require_member(session, access, body.member_id)

    if not body.allow_duplicate:
        duplicate = await session.scalar(
            select(MedicalDocument.id)
            .where(
                MedicalDocument.family_id == access.family_id,
                MedicalDocument.content_sha256 == body.sha256,
                MedicalDocument.deleted_at.is_(None),
                MedicalDocument.status.not_in(("cancelled", "failed")),
            )
            .limit(1)
        )
        if duplicate is not None:
            raise ApiError(
                status.HTTP_409_CONFLICT,
                "duplicate_document",
                "This file is already in your family's vault.",
                [ErrorDetail(field="document_id", message=str(duplicate), type="duplicate_of")],
            )

    filename = files.safe_filename(body.filename, body.content_type)
    document = MedicalDocument(
        id=uuid.uuid4(),
        family_id=access.family_id,
        member_id=body.member_id,
        uploaded_by_user_id=access.user_id,
        title=body.title or files.default_title(filename),
        category=body.category,
        category_source="user" if body.category else None,
        document_date=body.document_date,
        status="uploading",
        content_sha256=body.sha256,
    )
    session.add(document)
    await session.flush()
    multipart = body.size_bytes > settings.vault_multipart_threshold_bytes
    key = vault.original_key(access.family_id, document.id, 1)
    version = DocumentVersion(
        id=uuid.uuid4(),
        document_id=document.id,
        family_id=access.family_id,
        version_number=1,
        storage_key=key,
        original_filename=filename,
        content_type=body.content_type,
        size_bytes=body.size_bytes,
        sha256=body.sha256,
        created_by_user_id=access.user_id,
        idempotency_key=body.idempotency_key,
        part_size=settings.vault_part_size_bytes if multipart else None,
        multipart_upload_id=(
            await resources.storage.create_multipart(key, body.content_type) if multipart else None
        ),
    )
    session.add(version)
    try:
        await session.flush()
    except IntegrityError:
        # A concurrent request with the same idempotency key won the race.
        raise ApiError(
            status.HTTP_409_CONFLICT, "upload_in_progress", "This upload is already registered."
        ) from None
    document.current_version_id = version.id
    if body.tags:
        await _set_tags(session, document, body.tags)
    vault.add_event(session, document, "upload_started", access.user_id, version=1)
    return _signed_session(resources, document, version)


async def _uploading(
    session: DbSession, access: FamilyAccess, document_id: uuid.UUID
) -> tuple[MedicalDocument, DocumentVersion]:
    document = await _load(session, access, document_id, for_update=True)
    version = await _current_version(session, document)
    if document.uploaded_by_user_id != access.user_id and not access.can(Permission.RECORDS_EDIT):
        raise _not_found()
    return document, version


@router.get(
    "/{document_id}/upload",
    response_model=UploadSession,
    responses=_ERRORS,
    summary="Resume an upload: uploaded parts and fresh URLs for the rest",
)
async def resume_upload(
    document_id: uuid.UUID, access: CurrentFamily, session: DbSession, resources: Resources
) -> UploadSession:
    await access.require(Permission.RECORDS_UPLOAD)
    document, version = await _uploading(session, access, document_id)
    if document.status != "uploading":
        raise ApiError(status.HTTP_409_CONFLICT, "upload_finished", "This upload is finished.")
    uploaded = (
        [
            p.number
            for p in await resources.storage.list_parts(
                version.storage_key, version.multipart_upload_id
            )
        ]
        if version.multipart_upload_id
        else []
    )
    return _signed_session(resources, document, version, uploaded)


@router.post(
    "/{document_id}/upload/parts",
    response_model=list[PartUrl],
    responses=_ERRORS,
    summary="Fresh signed URLs for specific parts (e.g. after they expired)",
)
async def part_urls(
    document_id: uuid.UUID,
    body: PartUrlsRequest,
    access: CurrentFamily,
    session: DbSession,
    resources: Resources,
) -> list[PartUrl]:
    await access.require(Permission.RECORDS_UPLOAD)
    document, version = await _uploading(session, access, document_id)
    if document.status != "uploading" or version.multipart_upload_id is None:
        raise ApiError(status.HTTP_409_CONFLICT, "not_multipart", "No part upload in progress.")
    count = math.ceil(version.size_bytes / (version.part_size or 1))
    if any(n < 1 or n > count for n in body.part_numbers):
        raise ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_part", "Unknown part.")
    ttl = resources.settings.vault_upload_url_ttl_seconds
    return [
        PartUrl(
            number=n,
            url=resources.storage.presign_part(
                version.storage_key, version.multipart_upload_id, n, ttl
            ),
        )
        for n in sorted(set(body.part_numbers))
    ]


async def _reject(
    session: DbSession,
    resources: Resources,
    document: MedicalDocument,
    version: DocumentVersion,
    code: str,
    actor_user_id: uuid.UUID,
) -> ApiError:
    version.upload_status = "rejected"
    document.status = "failed"
    document.failure_code = code
    document.processing_stage = None
    vault.add_event(session, document, "upload_rejected", actor_user_id, reason=code)
    await resources.storage.delete_prefix(vault.storage_prefix(document.family_id, document.id))
    # The error response rolls the request back; the rejection itself must persist.
    await session.commit()
    return ApiError(status.HTTP_422_UNPROCESSABLE_CONTENT, code, vault.FAILURE_MESSAGES[code])


@router.post(
    "/{document_id}/upload/complete",
    response_model=DocumentDetail,
    responses={**_ERRORS, 409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
    summary="Finish an upload; processing starts in the background",
)
async def complete_upload(
    document_id: uuid.UUID,
    body: UploadComplete,
    access: CurrentFamily,
    session: DbSession,
    resources: Resources,
) -> DocumentDetail:
    await access.require(Permission.RECORDS_UPLOAD)
    document, version = await _uploading(session, access, document_id)
    if document.status != "uploading":
        # Already completed (e.g. a retried request): return the current state.
        return await _detail(session, access, document)
    storage = resources.storage
    if version.multipart_upload_id is not None:
        stored = {
            p.number: p
            for p in await storage.list_parts(version.storage_key, version.multipart_upload_id)
        }
        expected = math.ceil(version.size_bytes / (version.part_size or 1))
        if sorted(stored) != list(range(1, expected + 1)):
            missing = sorted(set(range(1, expected + 1)) - set(stored))
            raise ApiError(
                status.HTTP_409_CONFLICT,
                "upload_incomplete",
                "Some parts have not been uploaded yet.",
                [
                    ErrorDetail(
                        field="parts", message=",".join(map(str, missing[:50])), type="missing"
                    )
                ],
            )
        given = {p.number: p.etag.strip('"') for p in body.parts}
        parts = [
            UploadedPart(n, stored[n].etag, stored[n].size)
            for n in sorted(stored)
            if not given or given.get(n) == stored[n].etag.strip('"')
        ]
        if len(parts) != expected:
            raise ApiError(
                status.HTTP_409_CONFLICT, "part_mismatch", "Uploaded parts do not match."
            )
        await storage.complete_multipart(version.storage_key, version.multipart_upload_id, parts)
    try:
        size = await storage.head(version.storage_key)
    except ObjectNotFoundError:
        raise ApiError(
            status.HTTP_409_CONFLICT, "upload_incomplete", "The file has not been uploaded yet."
        ) from None
    if size != version.size_bytes:
        raise await _reject(session, resources, document, version, "size_mismatch", access.user_id)
    head = await storage.read_range(version.storage_key, 0, files.SIGNATURE_BYTES - 1)
    if not files.signature_matches(version.content_type, head):
        raise await _reject(
            session, resources, document, version, "unsupported_file", access.user_id
        )

    version.upload_status = "uploaded"
    version.uploaded_at = _now()
    document.status = "uploaded"
    document.processing_stage = "queued"
    vault.add_event(session, document, "uploaded", access.user_id, version=version.version_number)
    await _enqueue_processing(session, document, version, f"process:{version.id}")
    await audit.record(
        session,
        AuditAction.DOCUMENT_UPLOADED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="document",
        target_id=document.id,
        details={"member_id": str(document.member_id), "size_bytes": version.size_bytes},
    )
    await session.flush()
    return await _detail(session, access, document)


@router.delete(
    "/{document_id}/upload",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_ERRORS,
    summary="Cancel an unfinished upload",
)
async def cancel_upload(
    document_id: uuid.UUID, access: CurrentFamily, session: DbSession, resources: Resources
) -> Response:
    await access.require(Permission.RECORDS_UPLOAD)
    document, version = await _uploading(session, access, document_id)
    if document.status != "uploading":
        raise ApiError(status.HTTP_409_CONFLICT, "upload_finished", "This upload already finished.")
    if version.multipart_upload_id:
        await resources.storage.abort_multipart(version.storage_key, version.multipart_upload_id)
    await resources.storage.delete_prefix(vault.storage_prefix(document.family_id, document.id))
    version.upload_status = "aborted"
    document.status = "cancelled"
    document.processing_stage = None
    vault.add_event(session, document, "upload_cancelled", access.user_id)
    await audit.record(
        session,
        AuditAction.DOCUMENT_UPLOAD_CANCELLED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="document",
        target_id=document.id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- listing -----------------------------------------------------------------------------
Sort = Literal["newest", "oldest", "document_date", "title"]


def _encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode()


def _decode_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        return max(0, int(base64.urlsafe_b64decode(cursor.encode()).decode()))
    except ValueError:
        raise ApiError(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "invalid_cursor", "Bad cursor."
        ) from None


def _visible(access: FamilyAccess) -> Select[MedicalDocument]:
    return select(MedicalDocument).where(
        MedicalDocument.family_id == access.family_id,
        MedicalDocument.deleted_at.is_(None),
        MedicalDocument.status.not_in(_HIDDEN_STATUSES),
    )


@router.get("", response_model=DocumentList, responses=_ERRORS, summary="Documents in the vault")
async def list_documents(
    access: CurrentFamily,
    session: DbSession,
    member_id: uuid.UUID | None = None,
    category: str | None = None,
    tag: str | None = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    needs_attention: bool = False,
    q: Annotated[str | None, Query(max_length=100)] = None,
    date_from: date | None = None,
    date_to: date | None = None,
    sort: Sort = "newest",
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> DocumentList:
    await access.require(Permission.RECORDS_READ)
    query = _visible(access)
    if member_id:
        query = query.where(MedicalDocument.member_id == member_id)
    if category:
        query = query.where(MedicalDocument.category == category)
    if status_filter:
        query = query.where(MedicalDocument.status == status_filter)
    if needs_attention:
        query = query.where(MedicalDocument.status.in_(_ATTENTION_STATUSES))
    if tag:
        query = query.where(
            MedicalDocument.id.in_(
                select(DocumentTag.document_id).where(DocumentTag.tag == tag.lower())
            )
        )
    if date_from:
        query = query.where(MedicalDocument.document_date >= date_from)
    if date_to:
        query = query.where(MedicalDocument.document_date <= date_to)
    if q and q.strip():
        term = q.strip()
        like = "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.where(
            or_(
                MedicalDocument.title.ilike(like, escape="\\"),
                MedicalDocument.search_vector.op("@@")(func.websearch_to_tsquery("simple", term)),
                MedicalDocument.id.in_(
                    select(DocumentTag.document_id).where(DocumentTag.tag.ilike(like, escape="\\"))
                ),
            )
        )
    order: tuple[Any, ...] = {
        "newest": (MedicalDocument.created_at.desc(), MedicalDocument.id),
        "oldest": (MedicalDocument.created_at.asc(), MedicalDocument.id),
        "document_date": (
            MedicalDocument.document_date.desc().nulls_last(),
            MedicalDocument.created_at.desc(),
        ),
        "title": (func.lower(MedicalDocument.title), MedicalDocument.id),
    }[sort]
    offset = _decode_cursor(cursor)
    rows = list(
        (await session.execute(query.order_by(*order).offset(offset).limit(limit + 1))).scalars()
    )
    more = len(rows) > limit
    rows = rows[:limit]
    return DocumentList(
        items=await vault.summaries(session, rows),
        next_cursor=_encode_cursor(offset + limit) if more else None,
    )


@router.get(
    "/overview", response_model=VaultOverview, responses=_ERRORS, summary="Vault home summary"
)
async def overview(
    access: CurrentFamily, session: DbSession, member_id: uuid.UUID | None = None
) -> VaultOverview:
    await access.require(Permission.RECORDS_READ)
    base = _visible(access)
    if member_id:
        base = base.where(MedicalDocument.member_id == member_id)
    sub = base.subquery()
    by_category = {
        (category or "uncategorised"): int(count)
        for category, count in await session.execute(
            select(sub.c.category, func.count()).group_by(sub.c.category)
        )
    }
    by_status = {
        status_: int(count)
        for status_, count in await session.execute(
            select(sub.c.status, func.count()).group_by(sub.c.status)
        )
    }
    recent = list(
        (await session.execute(base.order_by(MedicalDocument.created_at.desc()).limit(8))).scalars()
    )
    attention = list(
        (
            await session.execute(
                base.where(MedicalDocument.status.in_(_ATTENTION_STATUSES))
                .order_by(MedicalDocument.updated_at.desc())
                .limit(8)
            )
        ).scalars()
    )
    return VaultOverview(
        total=sum(by_status.values()),
        by_category=by_category,
        needs_attention=sum(by_status.get(s, 0) for s in _ATTENTION_STATUSES),
        processing=sum(by_status.get(s, 0) for s in (*_PROCESSING_STATUSES, "uploading")),
        failed=by_status.get("failed", 0),
        recent=await vault.summaries(session, recent),
        attention=await vault.summaries(session, attention),
    )


@router.get(
    "/{document_id}", response_model=DocumentDetail, responses=_ERRORS, summary="A document"
)
async def get_document(
    document_id: uuid.UUID, access: CurrentFamily, session: DbSession
) -> DocumentDetail:
    await access.require(Permission.RECORDS_READ)
    document = await _load(session, access, document_id, include_deleted=True)
    if document.deleted_at is not None and not access.can(Permission.RECORDS_DELETE):
        raise _not_found()
    return await _detail(session, access, document)


# --- management ----------------------------------------------------------------------------
@router.patch(
    "/{document_id}",
    response_model=DocumentDetail,
    responses={**_ERRORS, 409: {"model": ErrorResponse}},
    summary="Edit title, category, date or the family member it belongs to",
)
async def update_document(
    document_id: uuid.UUID, body: DocumentUpdate, access: CurrentFamily, session: DbSession
) -> DocumentDetail:
    await access.require(Permission.RECORDS_EDIT)
    document = await _load(session, access, document_id, for_update=True)
    if document.version != body.version:
        raise ApiError(
            status.HTTP_409_CONFLICT,
            "version_conflict",
            "This document was changed by someone else. Reload and try again.",
        )
    changed: list[str] = []
    if body.title is not None and body.title != document.title:
        document.title = body.title
        changed.append("title")
    if body.category is not None and (
        body.category != document.category or document.category_source != "user"
    ):
        document.category = body.category
        document.category_source = "user"
        session.add(
            DocumentClassification(
                document_id=document.id,
                family_id=document.family_id,
                category=body.category,
                confidence=None,
                model_version="user",
                reasons=[],
                source="user",
                created_by_user_id=access.user_id,
            )
        )
        changed.append("category")
    if body.clear_document_date and document.document_date is not None:
        document.document_date = None
        changed.append("document_date")
    elif body.document_date is not None and body.document_date != document.document_date:
        document.document_date = body.document_date
        changed.append("document_date")
    if body.member_id is not None and body.member_id != document.member_id:
        await _require_member(session, access, body.member_id)
        previous = document.member_id
        document.member_id = body.member_id
        changed.append("member_id")
        vault.add_event(
            session,
            document,
            "member_changed",
            access.user_id,
            previous_member_id=str(previous),
            member_id=str(body.member_id),
        )
    if changed:
        document.version += 1
        vault.add_event(session, document, "updated", access.user_id, fields=changed)
        await audit.record(
            session,
            AuditAction.DOCUMENT_UPDATED,
            actor_user_id=access.user_id,
            family_id=access.family_id,
            target_type="document",
            target_id=document.id,
            details={"fields": changed},
        )
    await session.flush()
    return await _detail(session, access, document)


@router.put(
    "/{document_id}/tags", response_model=list[str], responses=_ERRORS, summary="Replace tags"
)
async def replace_tags(
    document_id: uuid.UUID, body: TagsUpdate, access: CurrentFamily, session: DbSession
) -> list[str]:
    await access.require(Permission.RECORDS_EDIT)
    document = await _load(session, access, document_id)
    tags = await _set_tags(session, document, body.tags)
    vault.add_event(session, document, "tags_changed", access.user_id, count=len(tags))
    return tags


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=_ERRORS,
    summary="Delete (restorable until the retention period ends, then purged)",
)
async def delete_document(
    document_id: uuid.UUID, access: CurrentFamily, session: DbSession, resources: Resources
) -> Response:
    await access.require(Permission.RECORDS_DELETE)
    document = await _load(session, access, document_id, for_update=True)
    now = _now()
    document.deleted_at = now
    document.purge_after = now + timedelta(days=resources.settings.vault_deleted_retention_days)
    document.version += 1
    vault.add_event(session, document, "deleted", access.user_id)
    await queue.enqueue(
        session,
        vault.PURGE_JOB,
        {"document_id": str(document.id), "family_id": str(document.family_id)},
        queue=vault.DOCUMENTS_QUEUE,
        idempotency_key=f"purge:{document.id}:{document.version}",
        run_at=document.purge_after,
    )
    await audit.record(
        session,
        AuditAction.DOCUMENT_DELETED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="document",
        target_id=document.id,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{document_id}/restore",
    response_model=DocumentDetail,
    responses=_ERRORS,
    summary="Restore a deleted document",
)
async def restore_document(
    document_id: uuid.UUID, access: CurrentFamily, session: DbSession
) -> DocumentDetail:
    await access.require(Permission.RECORDS_DELETE)
    document = await _load(session, access, document_id, include_deleted=True, for_update=True)
    if document.deleted_at is None:
        return await _detail(session, access, document)
    document.deleted_at = None
    document.purge_after = None
    document.version += 1
    vault.add_event(session, document, "restored", access.user_id)
    await audit.record(
        session,
        AuditAction.DOCUMENT_RESTORED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="document",
        target_id=document.id,
    )
    await session.flush()
    return await _detail(session, access, document)


@router.post(
    "/{document_id}/reprocess",
    response_model=DocumentDetail,
    responses={**_ERRORS, 409: {"model": ErrorResponse}},
    summary="Run processing again from the stored original (no re-upload)",
)
async def reprocess_document(
    document_id: uuid.UUID, access: CurrentFamily, session: DbSession
) -> DocumentDetail:
    await access.require(Permission.RECORDS_EDIT)
    document = await _load(session, access, document_id, for_update=True)
    version = await _current_version(session, document)
    if document.status not in _RETRYABLE_STATUSES or version.upload_status not in (
        "uploaded",
        "verified",
    ):
        raise ApiError(
            status.HTTP_409_CONFLICT, "not_retryable", "This document is still being processed."
        )
    document.status = "uploaded"
    document.processing_stage = "queued"
    document.failure_code = None
    vault.add_event(session, document, "reprocess_requested", access.user_id)
    await _enqueue_processing(session, document, version, f"reprocess:{uuid.uuid4()}")
    await audit.record(
        session,
        AuditAction.DOCUMENT_REPROCESSED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="document",
        target_id=document.id,
    )
    await session.flush()
    return await _detail(session, access, document)


# --- content access (audited) -----------------------------------------------------------------
@router.get(
    "/{document_id}/download",
    response_model=SignedUrl,
    responses=_ERRORS,
    summary="A short-lived signed URL for the original file",
)
async def download_document(
    document_id: uuid.UUID, access: CurrentFamily, session: DbSession, resources: Resources
) -> SignedUrl:
    await access.require(Permission.RECORDS_READ)
    document = await _load(session, access, document_id)
    version = await _current_version(session, document)
    if version.upload_status not in ("uploaded", "verified"):
        raise ApiError(status.HTTP_409_CONFLICT, "not_available", "This file is not available yet.")
    ttl = resources.settings.vault_download_url_ttl_seconds
    await audit.record(
        session,
        AuditAction.DOCUMENT_DOWNLOADED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="document",
        target_id=document.id,
    )
    return SignedUrl(
        url=resources.storage.presign_get(
            version.storage_key,
            ttl,
            filename=version.original_filename,
            content_type=version.content_type,
        ),
        expires_at=_now() + timedelta(seconds=ttl),
        content_type=version.content_type,
        filename=version.original_filename,
    )


@router.get(
    "/{document_id}/pages",
    response_model=PagesOut,
    responses=_ERRORS,
    summary="Page previews (short-lived signed image URLs)",
)
async def list_pages(
    document_id: uuid.UUID, access: CurrentFamily, session: DbSession, resources: Resources
) -> PagesOut:
    await access.require(Permission.RECORDS_READ)
    document = await _load(session, access, document_id)
    ttl = resources.settings.vault_download_url_ttl_seconds
    pages = (
        await session.execute(
            select(DocumentPage)
            .where(
                DocumentPage.document_id == document.id,
                DocumentPage.version_id == document.current_version_id,
            )
            .order_by(DocumentPage.page_number)
        )
    ).scalars()
    await audit.record(
        session,
        AuditAction.DOCUMENT_VIEWED,
        actor_user_id=access.user_id,
        family_id=access.family_id,
        target_type="document",
        target_id=document.id,
    )
    return PagesOut(
        pages=[
            PageOut(
                page_number=p.page_number,
                width=p.width,
                height=p.height,
                text_source=p.text_source,
                mean_confidence=float(p.mean_confidence) if p.mean_confidence is not None else None,
                preview_url=resources.storage.presign_get(
                    p.preview_key, ttl, content_type="image/jpeg"
                )
                if p.preview_key
                else None,
                quality=p.quality,
            )
            for p in pages
        ],
        expires_at=_now() + timedelta(seconds=ttl),
    )


@router.get(
    "/{document_id}/pages/{page_number}/text",
    response_model=PageTextOut,
    responses=_ERRORS,
    summary="Text read from a page (source layer, unverified)",
)
async def page_text(
    document_id: uuid.UUID, page_number: int, access: CurrentFamily, session: DbSession
) -> PageTextOut:
    await access.require(Permission.RECORDS_READ)
    document = await _load(session, access, document_id)
    page = await session.scalar(
        select(DocumentPage).where(
            DocumentPage.document_id == document.id,
            DocumentPage.version_id == document.current_version_id,
            DocumentPage.page_number == page_number,
        )
    )
    if page is None:
        raise ApiError(status.HTTP_404_NOT_FOUND, "page_not_found", "Page not found.")
    return PageTextOut(
        page_number=page.page_number,
        text=page.page_text,
        text_source=page.text_source,
        words=page.words,
    )


@router.get(
    "/{document_id}/history",
    response_model=HistoryOut,
    responses=_ERRORS,
    summary="File versions and the document's change history",
)
async def history(document_id: uuid.UUID, access: CurrentFamily, session: DbSession) -> HistoryOut:
    await access.require(Permission.RECORDS_READ)
    document = await _load(session, access, document_id, include_deleted=True)
    versions = (
        await session.execute(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document.id)
            .order_by(DocumentVersion.version_number.desc())
        )
    ).scalars()
    events = (
        await session.execute(
            select(DocumentEvent)
            .where(DocumentEvent.document_id == document.id)
            .order_by(DocumentEvent.created_at.desc(), DocumentEvent.id)
            .limit(200)
        )
    ).scalars()
    return HistoryOut(
        versions=[
            VersionOut(
                id=v.id,
                version_number=v.version_number,
                original_filename=v.original_filename,
                content_type=v.content_type,
                size_bytes=v.size_bytes,
                upload_status=v.upload_status,
                created_at=v.created_at,
            )
            for v in versions
        ],
        events=[
            HistoryEntry(
                at=e.created_at, event=e.event, actor_user_id=e.actor_user_id, details=e.details
            )
            for e in events
        ],
    )
