"""API javob qobiqlari uchun yordamchi funksiyalar."""
from __future__ import annotations

from typing import Any, Optional


def success_response(data: Any = None, message: Optional[str] = None) -> dict[str, Any]:
    """Standart muvaffaqiyatli JSON javob shaklini tuzadi."""
    resp: dict[str, Any] = {"success": True}
    if data is not None:
        resp["data"] = data
    if message is not None:
        resp["message"] = message
    return resp
