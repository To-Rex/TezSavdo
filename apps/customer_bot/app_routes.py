"""Do'kon ilovasi (Telegram Mini App) sahifasi — `GET /tgapp/{bot_tid}?c={kompaniya}&p={sahifa}`.

Bitta HTML qobiq: Telegram skripti, `static/tgapp/shop.css` va `shop.js`. Kirish — sahifa ochilgach
`POST /api/v1/telegram/shop/{bot_tid}/session` (`initData`), keyin mobil ilova API'si. Sahifaning o'zida maxfiy narsa
yo'q, token xotirada (sahifa yopilsa yo'qoladi — har ochilishda `initData` bilan qayta olinadi).
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

router = APIRouter(prefix="/tgapp", tags=["Telegram Shop App"], include_in_schema=False)
templates = Jinja2Templates(directory="templates")
_STATIC = Path("static/tgapp")
_version: dict[str, str] = {}


def asset_version() -> str:
    """JS/CSS keshini yangilash uchun — fayllar mazmunidan (deploydan keyin o'zgaradi)."""
    if "v" not in _version:
        h = hashlib.sha256()
        for name in ("shop.js", "shop.css"):
            try:
                h.update((_STATIC / name).read_bytes())
            except OSError:
                pass
        _version["v"] = h.hexdigest()[:10]
    return _version["v"]


@router.get("/{bot_tid}", response_class=HTMLResponse)
async def shop_app(request: Request, bot_tid: int):
    resp = templates.TemplateResponse(request, "tgapp/shop.html", {"bot_tid": bot_tid, "v": asset_version()})
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp
