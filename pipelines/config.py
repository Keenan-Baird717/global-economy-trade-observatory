from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


def _repo_root() -> Path:
    # pipelines/ is at repo_root/pipelines/
    return Path(__file__).resolve().parents[1]


def load_env() -> None:
    """
    Load config/env.local if present, otherwise rely on process env vars.
    (We avoid .env files because some environments block dot-env filenames.)
    """
    candidate = _repo_root() / "config" / "env.local"
    if candidate.exists():
        load_dotenv(candidate)


@dataclass(frozen=True)
class Settings:
    postgres_host: str
    postgres_port: int
    postgres_db: str
    postgres_user: str
    postgres_password: str

    bronze_root: Path

    minio_enabled: bool
    minio_endpoint: str
    minio_access_key: str
    minio_secret_key: str
    minio_bucket: str
    minio_region: str

    comtrade_api_key: str | None
    comtrade_base_url: str

    @property
    def sqlalchemy_url(self) -> str:
        # psycopg2 driver
        return (
            f"postgresql+psycopg2://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


def _get_bool(name: str, default: bool = False) -> bool:
    v = os.getenv(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "y", "on"}


def get_settings() -> Settings:
    load_env()

    bronze_root = Path(os.getenv("BRONZE_ROOT", "data/bronze"))
    if not bronze_root.is_absolute():
        bronze_root = (_repo_root() / bronze_root).resolve()

    return Settings(
        postgres_host=os.getenv("POSTGRES_HOST", "localhost"),
        postgres_port=int(os.getenv("POSTGRES_PORT", "5432")),
        postgres_db=os.getenv("POSTGRES_DB", "warehouse"),
        postgres_user=os.getenv("POSTGRES_USER", "warehouse"),
        postgres_password=os.getenv("POSTGRES_PASSWORD", "warehouse"),
        bronze_root=bronze_root,
        minio_enabled=_get_bool("MINIO_ENABLED", False),
        minio_endpoint=os.getenv("MINIO_ENDPOINT", "http://localhost:9000"),
        minio_access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
        minio_secret_key=os.getenv("MINIO_SECRET_KEY", "minioadmin"),
        minio_bucket=os.getenv("MINIO_BUCKET", "bronze"),
        minio_region=os.getenv("MINIO_REGION", "us-east-1"),
        comtrade_api_key=os.getenv("COMTRADE_API_KEY") or None,
        # UN Comtrade endpoint (override if the API changes or you need a different host)
        comtrade_base_url=os.getenv("COMTRADE_BASE_URL", "https://comtradeapi.un.org/data/v1/get"),
    )


