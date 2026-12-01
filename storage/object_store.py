"""Store uploaded PDFs in Neon Object Storage (S3-compatible).

Configured with the variables Neon shows for a branch:

    AWS_ENDPOINT_URL_S3, AWS_REGION, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY

plus NEON_BUCKET, the name of the bucket created for this project.
"""

import asyncio
import os
from functools import lru_cache

import boto3
from botocore.config import Config


class StorageError(RuntimeError):
    """Raised when a file cannot be written to or read from object storage."""


def _bucket() -> str:
    bucket = os.environ.get("NEON_BUCKET")
    if not bucket:
        raise StorageError("NEON_BUCKET is not set. Add it to your .env file.")
    return bucket


@lru_cache(maxsize=1)
def _client():
    missing = [
        name for name in (
            "AWS_ENDPOINT_URL_S3",
            "AWS_REGION",
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
        )
        if not os.environ.get(name)
    ]
    if missing:
        raise StorageError(f"Missing storage settings: {', '.join(missing)}.")

    return boto3.client(
        "s3",
        region_name=os.environ["AWS_REGION"],
        endpoint_url=os.environ["AWS_ENDPOINT_URL_S3"],
        aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
        config=Config(s3={"addressing_style": "path"}),
    )


def _put(key: str, content: bytes) -> None:
    _client().put_object(
        Bucket=_bucket(),
        Key=key,
        Body=content,
        ContentType="application/pdf",
    )


def _get(key: str) -> bytes:
    response = _client().get_object(Bucket=_bucket(), Key=key)
    return response["Body"].read()


def _delete(key: str) -> None:
    _client().delete_object(Bucket=_bucket(), Key=key)


async def put_pdf(key: str, content: bytes) -> None:
    try:
        await asyncio.to_thread(_put, key, content)
    except StorageError:
        raise
    except Exception as exc:
        raise StorageError(f"Could not store file: {exc}") from exc


async def get_pdf(key: str) -> bytes:
    try:
        return await asyncio.to_thread(_get, key)
    except StorageError:
        raise
    except Exception as exc:
        raise StorageError(f"Could not read file: {exc}") from exc


async def delete_pdf(key: str) -> None:
    try:
        await asyncio.to_thread(_delete, key)
    except StorageError:
        raise
    except Exception as exc:
        raise StorageError(f"Could not delete file: {exc}") from exc
