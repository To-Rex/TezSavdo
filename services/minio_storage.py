"""MinIO obyektlar ombori bilan ishlash (yuklash, o'qish, oqimli uzatish, ko'chirish)."""
from __future__ import annotations

from datetime import timedelta
from io import BytesIO
import os
from typing import Any, Optional

import certifi
import urllib3
from minio import Minio
from minio.commonconfig import CopySource
from minio.error import S3Error

from config.minio import (
    MINIO_ACCESS_KEY,
    MINIO_BUCKET,
    MINIO_ENDPOINT,
    MINIO_SECRET_KEY,
    MINIO_SECURE,
)

_client: Optional[Minio] = None


def _env_num(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, "") or default)
    except ValueError:
        return default


def _http_client(secure: bool) -> urllib3.PoolManager:
    """Chegaralangan HTTP mijoz: MinIO javob bermasa so'rovlar uzoq osilib qolmasin."""
    retries = int(_env_num("MINIO_RETRIES", 1))
    kwargs: dict[str, Any] = {
        "timeout": urllib3.Timeout(
            connect=_env_num("MINIO_CONNECT_TIMEOUT_S", 5),
            read=_env_num("MINIO_READ_TIMEOUT_S", 120),
        ),
        "maxsize": 10,
        "retries": urllib3.Retry(
            total=max(0, retries),
            backoff_factor=0.2,
            status_forcelist=[500, 502, 503, 504],
        ),
    }
    if secure:
        kwargs.update(cert_reqs="CERT_REQUIRED", ca_certs=certifi.where())
    return urllib3.PoolManager(**kwargs)


def _get_client() -> Minio:
    """Yagona MinIO mijozini yaratadi/qaytaradi va bucket mavjudligini ta'minlaydi."""
    global _client
    if _client is None:
        client = Minio(
            endpoint=MINIO_ENDPOINT,
            access_key=MINIO_ACCESS_KEY,
            secret_key=MINIO_SECRET_KEY,
            secure=MINIO_SECURE,
            http_client=_http_client(MINIO_SECURE),
        )
        try:
            if not client.bucket_exists(MINIO_BUCKET):
                client.make_bucket(MINIO_BUCKET)
        except Exception as e:
            raise ConnectionError(
                f"MinIO ulanishda xato ({MINIO_ENDPOINT}): {e}"
            ) from e
        _client = client
    return _client


def upload_bytes(object_key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
    """Baytlarni MinIO'ga yuklaydi va obyekt kalitini qaytaradi."""
    client = _get_client()
    client.put_object(
        bucket_name=MINIO_BUCKET,
        object_name=object_key,
        data=BytesIO(data),
        length=len(data),
        content_type=content_type,
    )
    return object_key


def delete_file(object_key: str) -> bool:
    """MinIO'dan obyektni o'chiradi."""
    client = _get_client()
    try:
        client.remove_object(MINIO_BUCKET, object_key)
        return True
    except S3Error:
        return False


def get_object(object_key: str) -> Optional[BytesIO]:
    """Obyektni to'liq o'qib BytesIO ko'rinishida qaytaradi; topilmasa None."""
    client = _get_client()
    try:
        response = client.get_object(MINIO_BUCKET, object_key)
        try:
            return BytesIO(response.read())
        finally:
            response.close()
            response.release_conn()
    except S3Error:
        return None


def stream_object(object_key: str, chunk_size: int = 1024 * 1024):
    """Obyektni bo'laklab o'qish (sinxron generator). Event loop band bo'lmasligi uchun thread'da ishlatiladi."""
    client = _get_client()
    response = client.get_object(MINIO_BUCKET, object_key)
    try:
        for chunk in response.stream(chunk_size):
            yield chunk
    finally:
        response.close()
        response.release_conn()


def get_object_stat(object_key: str) -> Optional[dict[str, Any]]:
    """Obyekt metama'lumotlarini (hajm, etag, content_type) qaytaradi; yo'q bo'lsa None."""
    client = _get_client()
    try:
        stat = client.stat_object(MINIO_BUCKET, object_key)
        return {
            "size": stat.size,
            "etag": stat.etag,
            "content_type": stat.content_type,
        }
    except S3Error:
        return None


def file_exists(object_key: str) -> bool:
    """Obyekt MinIO'da mavjudligini tekshiradi."""
    return get_object_stat(object_key) is not None


def move_object(src_key: str, dst_key: str) -> bool:
    """Obyektni bucket ichida ko'chiradi (copy + remove). Manba topilmasa False."""
    client = _get_client()
    try:
        client.stat_object(MINIO_BUCKET, src_key)
    except S3Error:
        return False
    client.copy_object(MINIO_BUCKET, dst_key, CopySource(MINIO_BUCKET, src_key))
    client.remove_object(MINIO_BUCKET, src_key)
    return True


def presigned_get_url(
    object_key: str,
    expires_seconds: int = 3600,
    response_headers: Optional[dict[str, Any]] = None,
    public_endpoint: Optional[str] = None,
) -> str:
    """Obyekt uchun vaqtinchalik imzolangan yuklab olish URL'ini yaratadi."""
    if public_endpoint:
        secure = public_endpoint.startswith("https://")
        host = public_endpoint.split("://", 1)[-1].rstrip("/")
        client = Minio(
            endpoint=host,
            access_key=MINIO_ACCESS_KEY,
            secret_key=MINIO_SECRET_KEY,
            secure=secure,
            http_client=_http_client(secure),
        )
    else:
        client = _get_client()
    return client.presigned_get_object(
        MINIO_BUCKET,
        object_key,
        expires=timedelta(seconds=expires_seconds),
        response_headers=response_headers,
    )


def list_keys(prefix: str) -> list[str]:
    """Berilgan prefiks ostidagi obyekt kalitlari ro'yxatini qaytaradi."""
    client = _get_client()
    try:
        objects = client.list_objects(MINIO_BUCKET, prefix=prefix, recursive=True)
        return [obj.object_name for obj in objects]
    except S3Error:
        return []
