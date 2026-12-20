"""Kitchen v2 xato formati (spec §2.2):

    {"error": {"code": "VERSION_CONFLICT", "message": "…", "details": {...}, "retryable": false},
     "request_id": "req-…"}

400 — biznes validatsiya; 401 — token; 403 — ruxsat; 404 — yo'q / boshqa filial yoki tenant;
409 — versiya, bron, stok, claim yoki workflow konflikti; 422 — sxema; 503 — storage/print yo'q.
Boshqa filial/tenant ma'lumoti xatoda chiqarilmaydi. Retail xato formati o'zgarmaydi —
bu handler faqat `V2Error` uchun.
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse


class V2Error(Exception):
    def __init__(self, status: int, code: str, message: str, details: Optional[dict] = None,
                 retryable: bool = False, headers: Optional[dict] = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}
        self.retryable = retryable
        self.headers = headers or {}

    def body(self, request_id: str = "") -> dict[str, Any]:
        return {"error": {"code": self.code, "message": self.message, "details": self.details,
                          "retryable": self.retryable}, "request_id": request_id}


def not_found(message: str = "Topilmadi", code: str = "NOT_FOUND") -> V2Error:
    return V2Error(404, code, message)


def forbidden(code: str, message: str) -> V2Error:
    return V2Error(403, code, message)


def conflict(code: str, message: str, details: Optional[dict] = None, retryable: bool = False,
             headers: Optional[dict] = None) -> V2Error:
    return V2Error(409, code, message, details, retryable, headers)


def bad(code: str, message: str, details: Optional[dict] = None) -> V2Error:
    return V2Error(400, code, message, details)


def unavailable(code: str, message: str) -> V2Error:
    return V2Error(503, code, message, retryable=True)


def from_http(exc: HTTPException) -> V2Error:
    """Retail xizmatlaridan (sotuv, qaytarish) kelgan HTTPException → v2 format: kod `explain` dan."""
    from apps.base.errors import explain

    detail = exc.detail
    if isinstance(detail, dict) and "error" in detail:
        err = detail["error"]
        return V2Error(exc.status_code, str(err.get("code") or "ERROR"), str(err.get("message") or ""), err.get("details") or {})
    message, code = explain(detail, exc.status_code)
    return V2Error(exc.status_code, code or "ERROR", message or str(detail), {"detail": str(detail)[:300]})


async def v2_error_handler(request: Request, exc: V2Error) -> JSONResponse:
    from apps.base.errors import _request_id

    rid = _request_id(request)
    headers = {"X-Request-ID": rid, **exc.headers}
    return JSONResponse(status_code=exc.status, content=exc.body(rid), headers=headers)


def install(app: FastAPI) -> None:
    app.add_exception_handler(V2Error, v2_error_handler)
