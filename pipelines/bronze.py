from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config as BotoConfig

from pipelines.config import Settings


def _utc_ts() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def stable_hash(obj: Any) -> str:
    b = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(b).hexdigest()


@dataclass(frozen=True)
class BronzeWriteResult:
    local_path: Path
    s3_key: str | None


def write_bronze_json(
    *,
    settings: Settings,
    source: str,
    endpoint: str,
    request_params: dict[str, Any],
    payload: Any,
) -> BronzeWriteResult:
    """
    Store raw payload as received for replay/debugging.
    Writes to local disk always; optionally mirrors to MinIO (S3-compatible).
    """
    ts = _utc_ts()
    req_hash = stable_hash({"endpoint": endpoint, "params": request_params})

    root = settings.bronze_root / source / endpoint.strip("/").replace("/", "_")
    root.mkdir(parents=True, exist_ok=True)

    local_path = root / f"{ts}__{req_hash}.json"
    local_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    s3_key = None
    if settings.minio_enabled:
        s3_key = f"{source}/{endpoint.strip('/')}/{ts}__{req_hash}.json"
        s3 = boto3.client(
            "s3",
            endpoint_url=settings.minio_endpoint,
            aws_access_key_id=settings.minio_access_key,
            aws_secret_access_key=settings.minio_secret_key,
            region_name=settings.minio_region,
            config=BotoConfig(signature_version="s3v4"),
        )
        # create bucket if missing
        existing = {b["Name"] for b in s3.list_buckets().get("Buckets", [])}
        if settings.minio_bucket not in existing:
            s3.create_bucket(Bucket=settings.minio_bucket)
        s3.put_object(
            Bucket=settings.minio_bucket,
            Key=s3_key,
            Body=local_path.read_bytes(),
            ContentType="application/json",
        )

    return BronzeWriteResult(local_path=local_path, s3_key=s3_key)


