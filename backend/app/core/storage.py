"""Private S3-compatible object storage.

The application depends on the small ``ObjectStorage`` protocol, not on a vendor SDK,
so the provider (SeaweedFS locally; AWS S3, Cloudflare R2, GCS interop, Ceph, MinIO… in
production) can be swapped through configuration alone.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

import boto3
from botocore.config import Config
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


class ObjectStorage(Protocol):
    bucket: str

    async def check(self) -> None:
        """Raise if the configured bucket is not reachable with the configured credentials."""


class S3ObjectStorage:
    def __init__(self, client: S3Client, bucket: str) -> None:
        self._client = client
        self.bucket = bucket

    @classmethod
    def from_settings(cls, settings: Settings) -> S3ObjectStorage:
        client = boto3.client(
            "s3",
            endpoint_url=(
                str(settings.object_storage_endpoint_url)
                if settings.object_storage_endpoint_url
                else None
            ),
            region_name=settings.object_storage_region,
            aws_access_key_id=settings.object_storage_access_key_id.get_secret_value(),
            aws_secret_access_key=settings.object_storage_secret_access_key.get_secret_value(),
            config=Config(
                signature_version="s3v4",
                s3={
                    "addressing_style": "path"
                    if settings.object_storage_force_path_style
                    else "auto"
                },
                connect_timeout=settings.readiness_timeout_seconds,
                read_timeout=settings.readiness_timeout_seconds,
                retries={"max_attempts": 1, "mode": "standard"},
            ),
        )
        return cls(client, settings.object_storage_bucket)

    async def check(self) -> None:
        await run_in_threadpool(self._client.head_bucket, Bucket=self.bucket)
