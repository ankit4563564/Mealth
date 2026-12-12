"""Private S3-compatible object storage.

The application depends on the small ``ObjectStorage`` protocol, not on a vendor SDK,
so the provider (SeaweedFS locally; AWS S3, Cloudflare R2, GCS interop, Ceph, MinIO… in
production) can be swapped through configuration alone.

The bucket is private. Clients never get credentials: they get signed URLs that are
valid for one object, one operation and a few minutes, issued only after an
authorization check.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client
    from mypy_boto3_s3.type_defs import ObjectIdentifierTypeDef


class ObjectNotFoundError(LookupError):
    pass


@dataclass(frozen=True, slots=True)
class UploadedPart:
    number: int
    etag: str
    size: int


class ObjectStorage(Protocol):
    bucket: str

    async def check(self) -> None:
        """Raise if the configured bucket is not reachable with the configured credentials."""

    def presign_put(self, key: str, content_type: str, ttl_seconds: int) -> str: ...

    def presign_part(self, key: str, upload_id: str, part_number: int, ttl_seconds: int) -> str: ...

    def presign_get(
        self, key: str, ttl_seconds: int, *, filename: str | None = None, content_type: str
    ) -> str: ...

    async def create_multipart(self, key: str, content_type: str) -> str: ...

    async def list_parts(self, key: str, upload_id: str) -> list[UploadedPart]: ...

    async def complete_multipart(
        self, key: str, upload_id: str, parts: list[UploadedPart]
    ) -> None: ...

    async def abort_multipart(self, key: str, upload_id: str) -> None: ...

    async def head(self, key: str) -> int:
        """Size in bytes; raises ObjectNotFoundError."""

    async def read_range(self, key: str, start: int, end: int) -> bytes: ...

    async def read(self, key: str) -> bytes: ...

    def iter_chunks(self, key: str, chunk_size: int = 1024 * 1024) -> Iterator[bytes]:
        """Blocking streaming read; call from a worker thread."""

    async def put(self, key: str, data: bytes, content_type: str) -> None: ...

    async def delete_prefix(self, prefix: str) -> int: ...


def _client(settings: Settings, endpoint: str | None) -> S3Client:
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name=settings.object_storage_region,
        aws_access_key_id=settings.object_storage_access_key_id.get_secret_value(),
        aws_secret_access_key=settings.object_storage_secret_access_key.get_secret_value(),
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path" if settings.object_storage_force_path_style else "auto"},
            connect_timeout=settings.readiness_timeout_seconds,
            read_timeout=30,
            retries={"max_attempts": 3, "mode": "standard"},
        ),
    )


def _is_missing(error: ClientError) -> bool:
    code = str(error.response.get("Error", {}).get("Code", ""))
    return code in {"404", "NoSuchKey", "NotFound", "NoSuchUpload"}


class S3ObjectStorage:
    def __init__(self, client: S3Client, bucket: str, signer: S3Client | None = None) -> None:
        self._client = client
        # Signing happens locally (no request); a separate client lets signed URLs use the
        # host devices can reach while the API talks to an internal endpoint.
        self._signer = signer or client
        self.bucket = bucket

    @classmethod
    def from_settings(cls, settings: Settings, bucket: str | None = None) -> S3ObjectStorage:
        endpoint = (
            str(settings.object_storage_endpoint_url).rstrip("/")
            if settings.object_storage_endpoint_url
            else None
        )
        public = (
            str(settings.object_storage_public_endpoint_url).rstrip("/")
            if settings.object_storage_public_endpoint_url
            else None
        )
        client = _client(settings, endpoint)
        signer = _client(settings, public) if public and public != endpoint else client
        return cls(client, bucket or settings.object_storage_bucket, signer)

    async def check(self) -> None:
        await run_in_threadpool(self._client.head_bucket, Bucket=self.bucket)

    # --- signed URLs (no network) -------------------------------------------------------
    def presign_put(self, key: str, content_type: str, ttl_seconds: int) -> str:
        return self._signer.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": key, "ContentType": content_type},
            ExpiresIn=ttl_seconds,
        )

    def presign_part(self, key: str, upload_id: str, part_number: int, ttl_seconds: int) -> str:
        return self._signer.generate_presigned_url(
            "upload_part",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "UploadId": upload_id,
                "PartNumber": part_number,
            },
            ExpiresIn=ttl_seconds,
        )

    def presign_get(
        self, key: str, ttl_seconds: int, *, filename: str | None = None, content_type: str
    ) -> str:
        params: dict[str, Any] = {
            "Bucket": self.bucket,
            "Key": key,
            "ResponseContentType": content_type,
            "ResponseCacheControl": "private, no-store",
        }
        if filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
        return self._signer.generate_presigned_url(
            "get_object", Params=params, ExpiresIn=ttl_seconds
        )

    # --- multipart ----------------------------------------------------------------------
    async def create_multipart(self, key: str, content_type: str) -> str:
        response = await run_in_threadpool(
            self._client.create_multipart_upload,
            Bucket=self.bucket,
            Key=key,
            ContentType=content_type,
        )
        return response["UploadId"]

    async def list_parts(self, key: str, upload_id: str) -> list[UploadedPart]:
        parts: list[UploadedPart] = []
        marker = 0
        while True:
            response = await run_in_threadpool(
                self._client.list_parts,
                Bucket=self.bucket,
                Key=key,
                UploadId=upload_id,
                PartNumberMarker=marker,
            )
            parts += [
                UploadedPart(p["PartNumber"], p["ETag"], p["Size"])
                for p in response.get("Parts", [])
            ]
            if not response.get("IsTruncated"):
                return parts
            marker = int(response.get("NextPartNumberMarker", 0))

    async def complete_multipart(self, key: str, upload_id: str, parts: list[UploadedPart]) -> None:
        await run_in_threadpool(
            self._client.complete_multipart_upload,
            Bucket=self.bucket,
            Key=key,
            UploadId=upload_id,
            MultipartUpload={"Parts": [{"PartNumber": p.number, "ETag": p.etag} for p in parts]},
        )

    async def abort_multipart(self, key: str, upload_id: str) -> None:
        try:
            await run_in_threadpool(
                self._client.abort_multipart_upload, Bucket=self.bucket, Key=key, UploadId=upload_id
            )
        except ClientError as error:
            if not _is_missing(error):
                raise

    # --- objects ------------------------------------------------------------------------
    async def head(self, key: str) -> int:
        try:
            response = await run_in_threadpool(
                self._client.head_object, Bucket=self.bucket, Key=key
            )
        except ClientError as error:
            if _is_missing(error):
                raise ObjectNotFoundError(key) from None
            raise
        return int(response["ContentLength"])

    async def read_range(self, key: str, start: int, end: int) -> bytes:
        response = await run_in_threadpool(
            self._client.get_object, Bucket=self.bucket, Key=key, Range=f"bytes={start}-{end}"
        )
        return await run_in_threadpool(response["Body"].read)

    async def read(self, key: str) -> bytes:
        try:
            response = await run_in_threadpool(self._client.get_object, Bucket=self.bucket, Key=key)
        except ClientError as error:
            if _is_missing(error):
                raise ObjectNotFoundError(key) from None
            raise
        return await run_in_threadpool(response["Body"].read)

    def iter_chunks(self, key: str, chunk_size: int = 1024 * 1024) -> Iterator[bytes]:
        response = self._client.get_object(Bucket=self.bucket, Key=key)
        yield from response["Body"].iter_chunks(chunk_size)

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        await run_in_threadpool(
            self._client.put_object,
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )

    async def delete_prefix(self, prefix: str) -> int:
        """Delete every object under ``prefix`` (secure deletion of a document)."""

        def _delete() -> int:
            deleted = 0
            paginator = self._client.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=self.bucket, Prefix=prefix):
                keys: list[ObjectIdentifierTypeDef] = [
                    {"Key": obj["Key"]} for obj in page.get("Contents", [])
                ]
                if keys:
                    self._client.delete_objects(Bucket=self.bucket, Delete={"Objects": keys})
                    deleted += len(keys)
            return deleted

        return await run_in_threadpool(_delete)
