"""Veb-kassani o'rnatiladigan ilova (PWA) qilish — `manifest` va ikonkalar (egasining talabi 2026-12-08).

Egasining talabi: veb-kassani **to'liq ekran** (fullscreen) qilish; ikkala yo'l ham birga ishlasin —
**PWA** (o'rnatilgan ilova, chromesiz oyna) va **Fullscreen API** (sahifadagi tugma). Kassir sozlamada
tanlaydi (`auto` / `qo'lda` / `o'chiq`).

Bu modul PWA tomonini beradi:

  * `GET /retail-admin/kassa.webmanifest` — o'rnatish manifesti: nom = kompaniya nomi, `display: standalone`
    (o'rnatilganda manzil satri/tablar yo'q), `start_url` — kassa sahifasi, ikonkalar;
  * `GET /retail-admin/kassa-icon-{size}.png` — ikonkalar: kompaniya **logotipi** bo'lsa undan (oshkora
    kvadrat, `contain`, oq fon), bo'lmasa — **standart** (yashil kvadrat, «MX» yozuvi). Pillow bilan
    yasaladi, keshlanadi (`ETag` — logotip o'zgarsa yangilanadi);
  * `GET /retail-admin/kassa-sw.js` — SERVICE WORKER, `scope` FAQAT kassa sahifasi (`/retail-admin/kassa`):
    qobiq (JS, CSS, shrift) keshlanadi — ilova internetsiz ham ochiladi; API/POST/GET so'rovlari
    **keshdan berilmaydi** (sotuv, katalog, mijoz — hammasi avvalgidek serverga boradi; oflayn navbat
    kassaning o'zida, `localStorage`/IndexedDB da). Service worker faqat shu tor doirada ishlaydi —
    boshqa admin sahifalariga **tegmaydi** (scope tor), shu qoidani kengaytirma.

Xavfsizlik: manifest/ikonka/worker manzillari ommaviy (token talab qilmaydi) — o'rnatish uchun brauzer
ularni sessiyasiz ham so'raydi. Boshqa kompaniya ma'lumotiga kirish yo'q: faqat nom, rang va logotip.
"""
from __future__ import annotations

import io
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response

router = APIRouter(prefix="/retail-admin", tags=["Veb-kassa"], include_in_schema=False)

#: Standart ikonka rangi (panel urg'usi — magazin) va matni
BRAND_BG = (13, 116, 144)          # #0d7490
BRAND_INK = (255, 255, 255)
ICON_SIZES = (192, 512)

#: Qobiq keshi versiyasi — qobiq ro'yxati o'zgarsa ko'tarilsin
SW_VERSION = "1"

#: Keshdagi qobiq fayllari. API EMAS — ular har doim serverga boradi.
SHELL = (
    "/static/webpos/webpos.js",
    "/static/webpos/webpos.css",
    "/static/webpos/tprints.js",
    "/static/webpos/fonts/manrope-600.woff2",
    "/static/webpos/fonts/spacemono-700.woff2",
)


def _tenant(request: Request):
    """Joriy kompaniya (markaziy keshlangan `Tenant`); yo'q — `None`."""
    try:
        from config import tenancy

        tid = tenancy.current_tenant_id()
        return tenancy.cached_tenants().get(tid) if tid else None
    except Exception:  # noqa: BLE001 — kesh/tanilmagan tur: standart nom bilan
        return None


# ---------------------------------------------------------------------------------- ikonkalar

def _render_icon(logo: Optional[bytes], size: int) -> bytes:
    """Ikonka PNG baytlari: logotip bo'lsa oq fonda `contain`; bo'lmasa standart kvadrat + «MX»."""
    from PIL import Image, ImageDraw, ImageFont

    canvas = Image.new("RGBA", (size, size), (255, 255, 255, 255))
    drawn = False
    if logo:
        try:
            img = Image.open(io.BytesIO(logo))
            img.load()
            img = img.convert("RGBA")
            bg = Image.new("RGBA", img.size, (255, 255, 255, 255))   # shaffof fon oq bo'lsin
            img = Image.alpha_composite(bg, img).convert("RGB")
            pad = max(8, int(size * 0.10))
            box = size - pad * 2
            w, h = img.size
            scale = min(box / w, box / h)
            nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
            img = img.resize((nw, nh), Image.LANCZOS)
            canvas.paste(img, ((size - nw) // 2, (size - nh) // 2))
            drawn = True
        except Exception:  # noqa: BLE001 — buzuq rasm: standart ikonka
            drawn = False
    if not drawn:
        canvas = Image.new("RGB", (size, size), BRAND_BG)
        draw = ImageDraw.Draw(canvas)
        font = None
        for candidate in ("/System/Library/Fonts/Helvetica.ttc",
                          "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
            try:
                font = ImageFont.truetype(candidate, int(size * 0.38))
                break
            except OSError:
                continue
        if font is None:
            font = ImageFont.load_default()
        text = "MX"
        box = draw.textbbox((0, 0), text, font=font)
        draw.text(((size - (box[2] - box[0])) / 2 - box[0], (size - (box[3] - box[1])) / 2 - box[1]),
                  text, font=font, fill=BRAND_INK)
        canvas = canvas.convert("RGBA")
    out = io.BytesIO()
    canvas.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()


# ---------------------------------------------------------------------------------- manzillar

@router.get("/kassa.webmanifest")
async def till_manifest(request: Request):
    """O'rnatish manifesti — kompaniya nomi va logotipi bilan, `display: standalone`."""
    tenant = _tenant(request)
    name = getattr(tenant, "name", "") or "TezSavdo Kassa"
    icons = [{"src": f"/retail-admin/kassa-icon-{size}.png", "sizes": f"{size}x{size}",
              "type": "image/png", "purpose": "any"} for size in ICON_SIZES]
    icons.append({"src": "/retail-admin/kassa-icon-512.png", "sizes": "512x512",
                  "type": "image/png", "purpose": "maskable"})
    manifest = {
        "name": f"{name} · Kassa",
        "short_name": "Kassa",
        "description": f"{name} — savdo kassasi",
        "lang": "uz",
        "dir": "ltr",
        "scope": "/retail-admin/kassa",
        "start_url": "/retail-admin/kassa",
        "id": "/retail-admin/kassa",
        # O'RNATILGANDA chromesiz oyna; kassir xohlasa ichkarida «To'liq ekran» bilan haqiqiy
        # fullscreen'ga o'tadi (sozlama kassada — `webpos.js` `fullscreen`)
        "display": "standalone",
        "display_override": ["standalone", "minimal-ui"],
        "orientation": "landscape",
        "background_color": "#ffffff",
        "theme_color": "#0d7490",
        "icons": icons,
        "categories": ["business", "productivity"],
        "prefer_related_applications": False,
    }
    resp = JSONResponse(manifest, media_type="application/manifest+json")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@router.get("/kassa-icon-{size}.png")
async def till_icon(size: str, request: Request):
    """Ikonka: kompaniya logotipi bo'lsa undan, bo'lmasa standart. Xato — standart (404 bermaydi)."""
    try:
        px = int(size)
    except (TypeError, ValueError):
        px = 512
    if px not in ICON_SIZES:
        px = 512
    tenant = _tenant(request)
    tid = getattr(tenant, "id", None)
    logo_bytes = None
    etag = f'W/"icon{px}-std-{SW_VERSION}"'
    if tid:
        try:
            from apps.company import logo as logo_mod
            from config import tenancy

            control = tenancy.control_session()
            async with control as cs:
                row = await logo_mod.get_logo(cs, tid)
            if row is not None and row.content:
                logo_bytes = row.content
                etag = f'W/"icon{px}-{row.sha256[:16]}"'
        except Exception:  # noqa: BLE001 — logo olinmasa standart
            logo_bytes = None
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    png = _render_icon(logo_bytes, px)
    resp = Response(content=png, media_type="image/png")
    resp.headers["ETag"] = etag
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


@router.get("/kassa-sw.js")
async def till_service_worker(request: Request):
    """SERVICE WORKER — `scope` faqat kassa sahifasi. Qobiqni keshlaydi, API'ga tegilmaydi."""
    shell = ",\n  ".join(f'"{p}"' for p in SHELL)
    js = _SW_TEMPLATE.replace("__VERSION__", SW_VERSION).replace("__SHELL__", shell)
    resp = Response(content=js, media_type="application/javascript")
    # Brauzer worker'ni faqat AYNAN shu scope'da ishlatadi — boshqa admin sahifalariga tegmaydi
    resp.headers["Service-Worker-Allowed"] = "/retail-admin/kassa"
    resp.headers["Cache-Control"] = "no-cache"
    return resp


_SW_TEMPLATE = """/* TezSavdo veb-kassa service worker — yasalgan (apps/retail_admin/pwa.py). Qo'lda tahrirlanmaydi.
 * Scope: /retail-admin/kassa — boshqa admin sahifalariga TEGMAYDI.
 * Qobiq (JS, CSS, shrift) keshlanadi — ilova internetsiz ham ochiladi.
 * API va POST so'rovlari keshdan BERILMAYDI — sotuv/katalog/mijoz serverga boradi.
 */
const VERSION = "__VERSION__";
const SHELL = [
  __SHELL__
];
const CACHE = "mxkassa-shell-" + VERSION;

self.addEventListener("install", function (ev) {
  ev.waitUntil(
    caches.open(CACHE).then(function (c) {
      // bitta fayl yiqilsa ham o'rnatish to'xtamasin
      return Promise.all(SHELL.map(function (u) { return c.add(u).catch(function () {}); }));
    }).then(function () { return self.skipWaiting(); })
  );
});

self.addEventListener("activate", function (ev) {
  ev.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(keys.map(function (k) {
        return (k.indexOf("mxkassa-shell-") === 0 && k !== CACHE) ? caches.delete(k) : null;
      }));
    }).then(function () { return self.clients.claim(); })
  );
});

self.addEventListener("fetch", function (ev) {
  const req = ev.request;
  if (req.method !== "GET") return;                       // POST (sotuv, qarz) — serverga
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;        // boshqa origin (TPrints) — tegmaymiz
  if (url.pathname.indexOf("/api/") === 0) return;        // API — har doim tarmoqdan
  const isShell = SHELL.some(function (p) { return url.pathname === p; });
  if (!isShell) return;
  // qobiq: avval kesh (tez), fonda yangilash (stale-while-revalidate)
  ev.respondWith(
    caches.open(CACHE).then(function (c) {
      return c.match(req).then(function (hit) {
        const net = fetch(req).then(function (res) {
          if (res && res.ok) c.put(req, res.clone()).catch(function () {});
          return res;
        }).catch(function () { return hit; });
        return hit || net;
      });
    })
  );
});
"""
