"""AI chat YOZADIGAN amallari: admin panelning o'z amallari va (faqat SUPERADMIN) to'g'ridan-to'g'ri SQL yozuv.

Admin amali — panel sahifalaridagi tugmalar ortidagi `POST /retail-admin/...` yo'llari. Yordamchi ularni
foydalanuvchi NOMIDAN chaqiradi: so'rov ilovaning o'ziga, foydalanuvchining sessiya cookie'si bilan boradi —
ya'ni `get_admin_user` va har yo'ldagi `can_write` xuddi brauzerdan kelgandek ishlaydi. Yordamchi shu sababli
foydalanuvchi panelda qila olmaydigan ishni qila olmaydi, biznes qoidalari ham (ombor harakati, 1C navbati,
tekshiruvlar) chetlab o'tilmaydi.

Katalog (`catalog()`) ilova yo'llaridan o'zi yig'iladi: manzil, vazifasi (funksiya izohi), forma maydonlari —
panelga yangi amal qo'shilsa, yordamchi uni o'zi ko'radi. Chiqarib tashlanganlar (`EXCLUDED`): kirish/chiqish,
kompaniya almashtirish, filial/kompaniyani tozalash (qaytarib bo'lmaydigan ommaviy o'chirish), maxfiy kalit
yaratadigan va fayl yuklaydigan amallar, foydalanuvchi ruxsati va parolini o'zgartirish, AI sozlamalarining o'zi.
Maxfiy maydonlar (parol, token, API kalit) yordamchi orqali to'ldirilmaydi: ular model provayderiga (tashqi
xizmatga) va suhbat tarixiga tushib qolardi. Bunday maydon majburiy bo'lgan amal (masalan, foydalanuvchi
yaratish) katalogga kirmaydi; ixtiyoriy bo'lsa — bo'sh qoldiriladi, to'ldirilgan forma rad etiladi.

SQL yozuv (`sql_write_*`) — faqat SUPERADMIN: bitta INSERT / UPDATE / DELETE. Tasdiqdan oldin tranzaksiya ichida
bajarilib, QAYTARILADI (rollback) — foydalanuvchi nechta qator o'zgarishini ko'rib tasdiqlaydi. Sxema buyruqlari
(DROP / ALTER / TRUNCATE / CREATE…) rad etiladi: sxema migratsiyalar bilan boshqariladi.
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from apps.ai_chat.scope import Scope
from apps.ai_chat import undo
from apps.retail_admin import ai_assistant as base
from apps.retail_admin.di import SECTIONS, section_of

PREFIX = "/retail-admin"
MAX_FORM_FIELDS = 80
MAX_VALUE_LEN = 8000

# Yordamchi orqali chaqirilmaydigan yo'llar (regex, PREFIX dan keyingi qism bo'yicha)
EXCLUDED = tuple(re.compile(p) for p in (
    r"^/login$", r"^/logout$",
    r"^/tenants/", r"^/companies/[^/]+/(switch|delete|reset)", r"^/branches/[^/]+/reset",
    r"/reset(/|$)",                      # filial / kompaniyani tozalash — faqat panelning o'zidan, nomini yozib
    r"^/ai(/|$)", r"^/api-docs/ai/",     # AI sozlamalari va suhbatning o'zi
    r"^/api-keys", r"^/security-keys", r"/security-key$", r"^/superadmins",
    r"^/users/[^/]+/(admin-access|reset-password)$",   # ruxsat va parolni odamning o'zi panelda o'zgartiradi
    r"^/passkey(/|$)", r"^/profile(/|$)",  # passkey — kirish kaliti: faqat egasi o'zi, brauzerda (docs/PASSKEY.md)
    r"^/api-logs/clear$",
    r"^/database", r"/import", r"/upload", r"/restore",
    r"^/products/[^/]+/gallery",         # rasm fayllari: o'chirilgan / almashgan rasm orqaga qaytmaydi, yordamchi rasmni ko'rmaydi
    r"^/customer-app/code$",             # ilova kalitini almashtirish: chiqarilgan ilovalar ishlamay qoladi, orqaga qaytmaydi
    # Yuz terminali (docs/FITNESS_FACE_TERMINAL.md, B45): ko'prik kalitlari va terminal paroli
    # yordamchi orqali o'tmaydi — parol suhbat tarixiga va modelga tushib qolardi
    r"^/fitness/terminals/pending", r"^/fitness/terminals/serials",
    r"^/fitness/terminals/[^/]+/configure", r"^/fitness/terminals/[^/]+/capture",
    r"^/fitness/terminals/bridges/[^/]+/unlink", r"^/fitness/members/[^/]+/face",
))


@dataclass(frozen=True)
class AdminAction:
    path: str                    # shablon: /retail-admin/products/{product_id}/edit
    section: str
    title: str                   # funksiya izohining birinchi jumlasi
    fields: tuple[tuple[str, bool, str], ...]   # (nomi, majburiymi, standart qiymat matni)
    path_params: tuple[str, ...]
    regex: Any


def _doc_title(fn) -> str:
    doc = (getattr(fn, "__doc__", "") or "").strip()
    first = re.split(r"(?<=[.!?])\s|\n\n", doc, maxsplit=1)[0] if doc else ""
    first = re.sub(r"\s+", " ", first).strip()
    return first[:220] or fn.__name__.replace("_", " ")


@lru_cache(maxsize=1)
def catalog() -> tuple[AdminAction, ...]:
    """Admin panelning hamma POST amallari (fayl yuklamaydiganlari), ilova yo'llaridan."""
    from fastapi.routing import APIRoute

    from app import app

    out: list[AdminAction] = []
    for route in app.routes:
        if not isinstance(route, APIRoute) or "POST" not in (route.methods or ()):
            continue
        if not route.path.startswith(PREFIX + "/"):
            continue
        tail = route.path[len(PREFIX):]
        if any(p.search(tail) for p in EXCLUDED):
            continue
        fields: list[tuple[str, bool, str]] = []
        has_file = False
        for param in route.dependant.body_params:
            info = param.field_info
            if type(info).__name__ == "File" or "UploadFile" in str(getattr(info, "annotation", "")):
                has_file = True
                break
            required = bool(info.is_required())
            default = "" if required or info.default is None else str(info.default)
            fields.append((param.alias or param.name, required, default[:60]))
        if has_file or any(req and base.SENSITIVE.search(name) for name, req, _d in fields):
            continue
        section = section_of(route.path)
        if section not in SECTIONS:
            continue
        out.append(AdminAction(
            path=route.path, section=section, title=_doc_title(route.endpoint), fields=tuple(fields),
            path_params=tuple(p.name for p in route.dependant.path_params), regex=route.path_regex))
    out.sort(key=lambda a: (a.section, a.path))
    return tuple(out)


def find(path: str) -> AdminAction | None:
    """Aniq manzil (masalan /retail-admin/products/12/edit) katalogdagi qaysi amalga to'g'ri kelishi."""
    path = (path or "").split("?", 1)[0].strip()
    if not path.startswith(PREFIX):
        path = PREFIX + ("" if path.startswith("/") else "/") + path
    for action in catalog():
        if action.regex.match(path):
            return action
    return None


def listing(scope: Scope, section: str = "", query: str = "", limit: int = 60) -> dict:
    """Foydalanuvchi BAJARA OLADIGAN amallar (o'zgartirish huquqi bor bo'limlar), qidiruv bilan."""
    words = [w for w in re.split(r"[^\w/{}\-]+", (query or "").lower()) if len(w) > 1]
    rows = []
    for a in catalog():
        if not scope.can_write(a.section):
            continue
        if section and a.section != section:
            continue
        hay = f"{a.path} {a.title} {' '.join(f[0] for f in a.fields)} {SECTIONS.get(a.section, '')}".lower()
        if words and not all(w in hay for w in words):
            continue
        rows.append({"path": a.path, "section": a.section, "what": a.title,
                     "form": [{"name": n, "required": req, **({"default": d} if d else {})} for n, req, d in a.fields]})
    sections = sorted({a.section for a in catalog() if scope.can_write(a.section)})
    return {"actions": rows[:limit], "total": len(rows), "truncated": len(rows) > limit,
            "writable_sections": [{"section": s, "title": SECTIONS.get(s, s)} for s in sections],
            "hint": "admin_action(path, form) — manzildagi {…} o'rniga aniq id yoziladi; har amal foydalanuvchi tasdig'ini kutadi."}


def clean_form(form: Any) -> dict[str, str]:
    """Model bergan forma → satrlar (bool → '1' / bo'sh; ro'yxat — birinchi element emas, vergulsiz takror kalit yo'q)."""
    out: dict[str, str] = {}
    if not isinstance(form, dict):
        return out
    for key, value in list(form.items())[:MAX_FORM_FIELDS]:
        if value is None:
            continue
        if isinstance(value, bool):
            if value:
                out[str(key)] = "1"
            continue
        if isinstance(value, (list, tuple)):
            value = ",".join(str(v) for v in value)
        out[str(key)] = str(value)[:MAX_VALUE_LEN]
    return out


def check_admin_action(scope: Scope, path: str, form: Any) -> tuple[AdminAction | None, str, dict[str, str], str]:
    """(amal, to'liq manzil, forma, xato). Xato bo'sh bo'lsa — tasdiqqa qo'yish mumkin."""
    full = (path or "").split("?", 1)[0].strip()
    if not full.startswith(PREFIX):
        full = PREFIX + ("" if full.startswith("/") else "/") + full
    if "{" in full or "}" in full:
        return None, full, {}, "Manzilda {…} qolgan — o'rniga aniq id yozing (masalan /retail-admin/products/12/edit)"
    if not scope.can_act:
        return None, full, {}, "Yordamchi sizning hisobingizda faqat o'qiydi — o'zgartirish huquqi yo'q"
    action = find(full)
    if action is None:
        return None, full, {}, f"{full} — bunday amal yo'q yoki yordamchi orqali bajarilmaydi. list_admin_actions bilan qidiring"
    if not scope.can_write(action.section):
        title = SECTIONS.get(action.section, action.section)
        return None, full, {}, f"Sizning rolingiz («{scope.role_label}») «{title}» bo'limini o'zgartira olmaydi"
    data = clean_form(form)
    secret = sorted(k for k, v in data.items() if v and base.SENSITIVE.search(k))
    if secret:
        return None, full, {}, ("Maxfiy maydonlarni (%s) yordamchi orqali to'ldirib bo'lmaydi — ular tashqi AI xizmatiga tushib qoladi. "
                               "Bu qiymatni panelning o'zida kiriting" % ", ".join(secret))
    missing = [n for n, req, _d in action.fields if req and not data.get(n)]
    if missing:
        return None, full, data, "Majburiy maydonlar berilmagan: " + ", ".join(missing)
    return action, full, data, ""


_FLASH = re.compile(r'class="flash (ok|err)[^"]*"[^>]*>(.*?)</div>', re.S)


def _outcome(resp: httpx.Response) -> dict:
    """Panel javobi → natija. Panel amallari odatda `?msg=` yoki `?err=` bilan qayta yo'naltiradi."""
    if resp.status_code in (301, 302, 303, 307, 308):
        loc = resp.headers.get("location", "")
        q = parse_qs(urlsplit(loc).query)
        err, msg = (q.get("err") or [""])[0], (q.get("msg") or [""])[0]
        path = urlsplit(loc).path
        if path.endswith("/login"):
            return {"ok": False, "error": "Sessiya tugagan — panelga qayta kiring"}
        if err:
            return {"ok": False, "error": err, "page": path}
        return {"ok": True, "message": msg or "Bajarildi", "page": path}
    ctype = resp.headers.get("content-type", "")
    if "application/json" in ctype:
        try:
            body = resp.json()
        except ValueError:
            body = resp.text[:1500]
        ok = resp.status_code < 400 and not (isinstance(body, dict) and (body.get("error") or body.get("ok") is False))
        return {"ok": ok, "status": resp.status_code, "result": body if len(str(body)) < 3000 else str(body)[:3000] + "…"}
    flashes = [(kind, re.sub(r"<[^>]+>", " ", text).strip()) for kind, text in _FLASH.findall(resp.text or "")]
    errors = [t for k, t in flashes if k == "err" and t]
    if resp.status_code >= 400 or errors:
        return {"ok": False, "status": resp.status_code, "error": "; ".join(errors) or f"Panel {resp.status_code} qaytardi"}
    return {"ok": True, "status": resp.status_code, "message": "; ".join(t for _k, t in flashes if t) or "Bajarildi"}


async def run_admin_action(cookies: dict[str, str], host: str, path: str, form: dict[str, str]) -> dict:
    """Amalni foydalanuvchi nomidan bajaradi: ilovaning o'ziga ichki so'rov (tarmoqqa chiqmaydi).
    Alohida vazifada — ichki so'rov o'zgartirgan kontekst (joriy bo'lim, kompaniya) tashqi so'rovga sizmaydi.
    Shu vazifa ichida o'zgarishlar jurnali yoqiladi (`undo`): amal nimani o'zgartirgani yozib olinadi — natijada
    `_journal` (saqlash — `agent._settle`), keyin amalni orqaga qaytarish mumkin bo'ladi."""
    from app import app

    undo.install()
    box: dict = {}

    async def call() -> httpx.Response:
        box["journal"], token = undo.start()          # faqat shu vazifa kontekstida — boshqa so'rovlarga ta'siri yo'q
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://" + (host or "internal"), cookies=cookies,
                                         follow_redirects=False, timeout=120) as client:
                return await client.post(path, data=form, headers={"x-ai-chat": "1"})
        finally:
            undo.stop(token)

    started = time.perf_counter()
    try:
        resp = await asyncio.create_task(call())
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"Amal bajarilmadi: {str(e)[:300] or type(e).__name__}"}
    out = _outcome(resp)
    out["elapsed_ms"] = int((time.perf_counter() - started) * 1000)
    if out.get("ok"):
        out["_journal"] = box.get("journal")
    return out


# --------------------------------------------------------------------------- SQL yozuv (faqat SUPERADMIN)

_WRITE_START = re.compile(r"^\s*(INSERT|UPDATE|DELETE)\b", re.I)
_WRITE_FORBIDDEN = re.compile(
    r"\b(DROP|ALTER|TRUNCATE|CREATE|REPLACE|MERGE|GRANT|REVOKE|COPY|CALL|DO|EXEC|EXECUTE|LOCK|REFRESH|VACUUM|CLUSTER|"
    r"REINDEX|SET\s+(?:SESSION|LOCAL|ROLE|TRANSACTION)|RESET|BEGIN|START|COMMIT|ROLLBACK|SAVEPOINT|RELEASE|PREPARE|"
    r"DEALLOCATE|LISTEN|NOTIFY|UNLISTEN|DISCARD|LOAD|SECURITY|IMPORT|ATTACH|COMMENT|OWNER|PUBLICATION|SUBSCRIPTION)\b", re.I)
SQL_WRITE_TIMEOUT_MS = 20000


def guard_write(sql: str) -> str:
    """Bitta INSERT / UPDATE / DELETE, yoki SqlRefused."""
    if not isinstance(sql, str) or not sql.strip():
        raise base.SqlRefused("SQL bo'sh")
    if len(sql) > base.MAX_SQL_LEN:
        raise base.SqlRefused(f"SQL juda uzun (> {base.MAX_SQL_LEN} belgi)")
    cleaned = base._LINE_COMMENT.sub(" ", base._BLOCK_COMMENT.sub(" ", sql)).strip()
    while cleaned.endswith(";"):
        cleaned = cleaned[:-1].rstrip()
    scan = base._QUOTED_IDENT.sub('""', base._STRING.sub("''", cleaned))
    if ";" in scan:
        raise base.SqlRefused("Bitta buyruq: bir nechta buyruq (;) rad etildi")
    if not _WRITE_START.match(scan):
        raise base.SqlRefused("Faqat INSERT / UPDATE / DELETE. O'qish uchun run_sql; sxema o'zgarishi migratsiya bilan qilinadi")
    m = _WRITE_FORBIDDEN.search(scan)
    if m:
        raise base.SqlRefused(f"«{m.group(1).upper()}» buyrug'i taqiqlangan — sxema va tizim buyruqlari yordamchi orqali bajarilmaydi")
    m = base._DANGEROUS_FUNCS.search(scan)
    if m and not m.group(1).lower().startswith(("nextval", "setval", "lastval")):
        raise base.SqlRefused(f"Taqiqlangan funksiya: {m.group(1)}()")
    if re.match(r"^\s*(UPDATE|DELETE)\b", scan, re.I) and not re.search(r"\bWHERE\b", scan, re.I):
        raise base.SqlRefused("WHERE shartisiz UPDATE / DELETE rad etildi — butun jadvalni o'zgartiradi")
    return cleaned


async def _execute_write(session: AsyncSession, checked: str, *, commit: bool) -> dict:
    """`commit=False` — sinov (bajarib qaytariladi); `commit=True` — haqiqiy bajarish, o'zgarishlar jurnali bilan
    (`undo.run_sql`: qaysi qatorlar o'zgargani va oldingi holati — natijada `_journal`)."""
    started = time.perf_counter()
    await session.rollback()
    journal = None
    try:
        if commit:
            affected, journal = await undo.run_sql(session, checked, SQL_WRITE_TIMEOUT_MS)
            await session.commit()
        else:
            conn = await session.connection()
            await conn.exec_driver_sql(f"SET LOCAL statement_timeout = {SQL_WRITE_TIMEOUT_MS}")
            res = await conn.exec_driver_sql(checked)
            affected = res.rowcount
            await session.rollback()
    except Exception as e:  # noqa: BLE001
        await session.rollback()
        return {"ok": False, "error": base._pg_error(e)}
    out = {"ok": True, "rows_affected": int(affected) if affected is not None and affected >= 0 else None,
           "elapsed_ms": int((time.perf_counter() - started) * 1000)}
    if journal is not None:
        out["_journal"] = journal
    return out


async def sql_write_preview(session: AsyncSession, scope: Scope, sql: str) -> tuple[str, dict, str]:
    """(tekshirilgan SQL, sinov natijasi, xato). Sinov: bajariladi va QAYTARILADI — hech narsa saqlanmaydi."""
    if not scope.superadmin:
        return "", {}, "Bazaga to'g'ridan-to'g'ri yozish faqat SUPERADMIN uchun. Admin panel amalidan foydalaning (list_admin_actions)"
    if not scope.sql_write_allowed:
        return "", {}, ("Bazaga to'g'ridan-to'g'ri yozish asosiy superadmin tomonidan o'chirilgan. Admin panel amalidan "
                        "foydalaning (list_admin_actions)")
    if not scope.can_act:
        return "", {}, "Yordamchi sizning hisobingizda faqat o'qiydi"
    try:
        checked = guard_write(sql)
    except base.SqlRefused as e:
        return "", {}, str(e)
    preview = await _execute_write(session, checked, commit=False)
    if not preview.get("ok"):
        return checked, preview, "SQL xato: " + str(preview.get("error"))
    return checked, preview, ""


async def sql_write_run(session: AsyncSession, scope: Scope, sql: str) -> dict:
    if not scope.superadmin or not scope.can_act:
        return {"ok": False, "error": "Bazaga to'g'ridan-to'g'ri yozish faqat SUPERADMIN uchun"}
    if not scope.sql_write_allowed:
        return {"ok": False, "error": "Bazaga to'g'ridan-to'g'ri yozish asosiy superadmin tomonidan o'chirilgan"}
    try:
        checked = guard_write(sql)
    except base.SqlRefused as e:
        return {"ok": False, "error": str(e)}
    return await _execute_write(session, checked, commit=True)
