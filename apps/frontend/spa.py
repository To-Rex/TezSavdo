"""React (TanStack Start, SPA rejimi) frontendni backend bilan bitta domenda berish.

Build: `cd frontend && npm ci && npm run build` → frontend/dist/client/.
Build bo'lmasa backend avvalgidek faqat API va /retail-admin sifatida ishlaydi.

SPA fallback 404 handler orqali ishlaydi va mavjud `StarletteHTTPException`
handler'ini (masalan apps/base/errors.py dagi o'zbekcha xato formatini)
saqlab qoladi: backend yo'llari (/api, /retail-admin, /sqladmin, /appstore,
/proxy-1c, /static, /setup, /docs) o'z javobini o'zgarmasdan qaytaradi,
frontend yo'llari esa fayl yoki _shell.html ni oladi.
"""
import mimetypes
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response
from starlette.staticfiles import NotModifiedResponse
from starlette.types import Scope

from config.compression import accepted_encodings

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist" / "client"

NO_CACHE = "no-cache"
ASSETS_CACHE = "public, max-age=31536000, immutable"
PUBLIC_CACHE = "public, max-age=86400"
_PRECOMPRESSED = (("br", ".br"), ("gzip", ".gz"))

# Bu prefikslar backendniki — ular uchun hech qachon SPA shell qaytarilmaydi.
BACKEND_PREFIXES = (
    "/api",
    "/appstore",
    "/retail-admin",
    "/sqladmin",
    "/proxy-1c",
    "/static",
    "/setup",
    "/docs",
    "/redoc",
    "/openapi.json",
    "/assets",
)


def frontend_shell() -> Path | None:
    for name in ("_shell.html", "index.html"):
        shell = FRONTEND_DIST / name
        if shell.is_file():
            return shell
    return None


def shell_response(shell: Path) -> FileResponse:
    # Shell har deployda o'zgaradi — keshlanmasin (assets/ fayllari hash bilan).
    return FileResponse(shell, media_type="text/html", headers={"Cache-Control": NO_CACHE})


class PrecompressedStaticFiles(StaticFiles):
    """StaticFiles + oldindan siqilgan nusxa (.br/.gz) va Cache-Control."""

    def __init__(self, *, directory: Path, cache_control: str) -> None:
        super().__init__(directory=directory)
        self.cache_control = cache_control

    def file_response(
        self,
        full_path,
        stat_result: os.stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        request_headers = Headers(scope=scope)
        response = self._negotiated(str(full_path), stat_result, request_headers, status_code)
        if self.is_not_modified(response.headers, request_headers):
            return NotModifiedResponse(response.headers)
        return response

    def _negotiated(
        self,
        path: str,
        stat_result: os.stat_result,
        request_headers: Headers,
        status_code: int,
    ) -> FileResponse:
        media_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
        headers = {
            "Cache-Control": NO_CACHE if path.endswith(".html") else self.cache_control,
            "Vary": "Accept-Encoding",
        }
        if "range" not in request_headers:
            accepted = accepted_encodings(request_headers.get("accept-encoding", ""))
            for encoding, suffix in _PRECOMPRESSED:
                if encoding not in accepted:
                    continue
                try:
                    compressed_stat = os.stat(path + suffix)
                except OSError:
                    continue
                if compressed_stat.st_mtime < stat_result.st_mtime:
                    continue
                return FileResponse(
                    path + suffix,
                    status_code=status_code,
                    stat_result=compressed_stat,
                    media_type=media_type,
                    headers={**headers, "Content-Encoding": encoding},
                )
        return FileResponse(
            path,
            status_code=status_code,
            stat_result=stat_result,
            media_type=media_type,
            headers=headers,
        )


def _is_backend_path(path: str) -> bool:
    return any(path == p or path.startswith(p + "/") for p in BACKEND_PREFIXES)


def mount_frontend(app: FastAPI) -> bool:
    """Barcha router va mountlardan KEYIN chaqiriladi."""
    shell = frontend_shell()
    if shell is None:
        print(f"[!] Frontend build topilmadi ({FRONTEND_DIST}) — faqat API va /retail-admin ishlaydi")
        return False

    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.is_dir():
        app.mount(
            "/assets",
            PrecompressedStaticFiles(directory=assets_dir, cache_control=ASSETS_CACHE),
            name="frontend-assets",
        )

    public_files = PrecompressedStaticFiles(directory=FRONTEND_DIST, cache_control=PUBLIC_CACHE)
    prev_http_handler = app.exception_handlers.get(StarletteHTTPException, http_exception_handler)

    @app.exception_handler(StarletteHTTPException)
    async def spa_fallback(request: Request, exc: StarletteHTTPException):
        path = request.url.path
        if exc.status_code != 404 or request.method not in ("GET", "HEAD") or _is_backend_path(path):
            return await prev_http_handler(request, exc)

        # public/ fayllari (logo.png va h.k.) — dist ichidan, tashqariga chiqmasdan.
        candidate = (FRONTEND_DIST / path.lstrip("/")).resolve()
        if candidate.is_file() and candidate.is_relative_to(FRONTEND_DIST.resolve()):
            return public_files.file_response(candidate, candidate.stat(), request.scope)

        current_shell = frontend_shell()
        if current_shell is None:
            return await prev_http_handler(request, exc)
        return shell_response(current_shell)

    print(f"[+] Frontend served from {FRONTEND_DIST}")
    return True
