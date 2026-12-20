"""MinIO obyektlar ombori sozlamalari (tovar rasmlari, desktop relizlar, baza nusxalari)."""
from __future__ import annotations

import os
from pathlib import Path

_ROOT_DIR = Path(__file__).resolve().parent.parent


def _read_env(key: str, default: str) -> str:
    val = os.getenv(key)
    if val:
        return val
    env_file = _ROOT_DIR / ".env"
    if env_file.is_file():
        with open(env_file, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                if k.strip() == key:
                    return v.strip().strip("\"'")
    return default


MINIO_ENDPOINT = _read_env("MINIO_ENDPOINT", "localhost:9000")
MINIO_ACCESS_KEY = _read_env("MINIO_ACCESS_KEY", "minioadmin")
MINIO_SECRET_KEY = _read_env("MINIO_SECRET_KEY", "minioadmin")
MINIO_BUCKET = _read_env("MINIO_BUCKET", "appstore")
MINIO_SECURE = _read_env("MINIO_SECURE", "false").lower() == "true"
