"""An in-memory ObjectStorage for tests that do not need a real S3 endpoint."""

from __future__ import annotations

import time
import uuid
from collections.abc import Iterator

from app.core.storage import ObjectNotFoundError, UploadedPart


class MemoryStorage:
    def __init__(self, bucket: str = "mealth-test") -> None:
        self.bucket = bucket
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.multipart: dict[str, dict[int, bytes]] = {}

    async def check(self) -> None:
        return None

    def presign_put(self, key: str, content_type: str, ttl_seconds: int) -> str:
        return f"memory://{self.bucket}/{key}?op=put&exp={int(time.time()) + ttl_seconds}"

    def presign_part(self, key: str, upload_id: str, part_number: int, ttl_seconds: int) -> str:
        return f"memory://{self.bucket}/{key}?op=part&upload={upload_id}&n={part_number}"

    def presign_get(
        self, key: str, ttl_seconds: int, *, filename: str | None = None, content_type: str
    ) -> str:
        return f"memory://{self.bucket}/{key}?op=get&exp={int(time.time()) + ttl_seconds}"

    async def create_multipart(self, key: str, content_type: str) -> str:
        upload_id = uuid.uuid4().hex
        self.multipart[upload_id] = {}
        return upload_id

    def put_part(self, upload_id: str, number: int, data: bytes) -> str:
        self.multipart[upload_id][number] = data
        return f'"etag-{number}"'

    async def list_parts(self, key: str, upload_id: str) -> list[UploadedPart]:
        parts = self.multipart.get(upload_id, {})
        return [UploadedPart(n, f'"etag-{n}"', len(d)) for n, d in sorted(parts.items())]

    async def complete_multipart(self, key: str, upload_id: str, parts: list[UploadedPart]) -> None:
        stored = self.multipart.pop(upload_id)
        self.objects[key] = (b"".join(stored[p.number] for p in parts), "application/octet-stream")

    async def abort_multipart(self, key: str, upload_id: str) -> None:
        self.multipart.pop(upload_id, None)

    async def head(self, key: str) -> int:
        if key not in self.objects:
            raise ObjectNotFoundError(key)
        return len(self.objects[key][0])

    async def read_range(self, key: str, start: int, end: int) -> bytes:
        return self.objects[key][0][start : end + 1]

    async def read(self, key: str) -> bytes:
        if key not in self.objects:
            raise ObjectNotFoundError(key)
        return self.objects[key][0]

    def iter_chunks(self, key: str, chunk_size: int = 1024 * 1024) -> Iterator[bytes]:
        data = self.objects[key][0]
        for i in range(0, len(data), chunk_size):
            yield data[i : i + chunk_size]

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        self.objects[key] = (data, content_type)

    async def delete_prefix(self, prefix: str) -> int:
        keys = [k for k in self.objects if k.startswith(prefix)]
        for k in keys:
            del self.objects[k]
        return len(keys)
