"""Request and response bodies for the Medical Vault API."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

Category = Literal[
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
]
ContentType = Literal["application/pdf", "image/jpeg", "image/png", "image/heic", "image/heif"]

TagStr = Annotated[
    str,
    BeforeValidator(lambda v: v.strip().lower() if isinstance(v, str) else v),
    StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^[a-z0-9][a-z0-9 _-]{0,29}$"),
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --- upload ------------------------------------------------------------------------------
class UploadCreate(_Strict):
    member_id: uuid.UUID
    filename: str = Field(min_length=1, max_length=255)
    content_type: ContentType
    size_bytes: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    # Chosen by the client per file; retrying with the same key returns the same upload.
    idempotency_key: str = Field(min_length=8, max_length=100, pattern=r"^[A-Za-z0-9_.:-]+$")
    title: str | None = Field(default=None, min_length=1, max_length=120)
    category: Category | None = None
    document_date: date | None = None
    tags: list[TagStr] = Field(default_factory=list, max_length=10)
    # Upload even if the same file is already in this family's vault.
    allow_duplicate: bool = False


class PartUrl(BaseModel):
    number: int
    url: str


class UploadSession(BaseModel):
    document_id: uuid.UUID
    version_id: uuid.UUID
    status: str
    method: Literal["single", "multipart"]
    # single: PUT the whole file to url with Content-Type.
    url: str | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    # multipart: PUT each part (part_size bytes, last one smaller) and keep its ETag.
    part_size: int | None = None
    part_count: int | None = None
    parts: list[PartUrl] = Field(default_factory=list)
    uploaded_parts: list[int] = Field(default_factory=list)
    expires_at: datetime


class PartUrlsRequest(_Strict):
    part_numbers: list[int] = Field(min_length=1, max_length=100)


class CompletedPart(_Strict):
    number: int = Field(ge=1, le=10_000)
    etag: str = Field(min_length=1, max_length=200)


class UploadComplete(_Strict):
    parts: list[CompletedPart] = Field(default_factory=list, max_length=10_000)


# --- documents ---------------------------------------------------------------------------
class DocumentSummary(BaseModel):
    id: uuid.UUID
    member_id: uuid.UUID
    title: str
    category: Category | None
    category_source: Literal["model", "user"] | None
    document_date: date | None
    status: str
    processing_stage: str | None
    searchable: bool
    content_type: str
    size_bytes: int
    page_count: int | None
    tags: list[str]
    needs_review: int
    created_at: datetime
    updated_at: datetime
    version: int


class ClassificationOut(BaseModel):
    category: Category
    confidence: float | None
    model_version: str
    source: Literal["model", "user"]
    reasons: list[dict[str, Any]]
    created_at: datetime


class DocumentDetail(DocumentSummary):
    original_filename: str
    uploaded_by_user_id: uuid.UUID
    failure_code: str | None
    failure_message: str | None
    classification: ClassificationOut | None
    review_counts: dict[str, int]
    deleted_at: datetime | None
    can_edit: bool
    can_delete: bool


class DocumentList(BaseModel):
    items: list[DocumentSummary]
    next_cursor: str | None


class VaultOverview(BaseModel):
    total: int
    by_category: dict[str, int]
    needs_attention: int
    processing: int
    failed: int
    recent: list[DocumentSummary]
    attention: list[DocumentSummary]


class DocumentUpdate(_Strict):
    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=120)
    category: Category | None = None
    document_date: date | None = None
    clear_document_date: bool = False
    member_id: uuid.UUID | None = None


class TagsUpdate(_Strict):
    tags: list[TagStr] = Field(max_length=10)


class SignedUrl(BaseModel):
    url: str
    expires_at: datetime
    content_type: str
    filename: str


class PageOut(BaseModel):
    page_number: int
    width: int
    height: int
    text_source: str
    mean_confidence: float | None
    preview_url: str | None
    quality: dict[str, Any]


class PagesOut(BaseModel):
    pages: list[PageOut]
    expires_at: datetime


class PageTextOut(BaseModel):
    page_number: int
    text: str
    text_source: str
    # Words with boxes [x, y, w, h] in page pixels, for highlighting evidence.
    words: list[dict[str, Any]]
    verified: Literal[False] = False


class HistoryEntry(BaseModel):
    at: datetime
    event: str
    actor_user_id: uuid.UUID | None
    details: dict[str, Any]


class VersionOut(BaseModel):
    id: uuid.UUID
    version_number: int
    original_filename: str
    content_type: str
    size_bytes: int
    upload_status: str
    created_at: datetime


class HistoryOut(BaseModel):
    versions: list[VersionOut]
    events: list[HistoryEntry]
