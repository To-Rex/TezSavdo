"""Admin panel — «Fiskal cheklar → Tovar kodlari»: fiskal modul rad etgan cheklar va katalogdan topilgan noto'g'ri IKPU
(MXIK) va o'ram kodli tovarlar, har biri yonida Tasnif ma'lumotnomasidan joriy kodning rasmiy nomi va to'g'ri kodga
takliflar; kodni shu yerdan almashtirish (`/retail-admin/fiscal/codes`).

Topish — `apps/fiscal/codes.py` (faqat o'qiydi). Ko'rish — «Fiskal cheklar» bo'limini ko'radigan har rol; yozish — tovarning
IKPU'sini yozadiganlar (`can_edit_mxik`: tovarlar bo'limida yozuvchilar va omborchi). Yozuv tovar jurnaliga tushadi
(«Tovar yo'li»), tovar `updated_at` i yangilanadi — kassalar keyingi katalog sinxronida oladi.

Eslatma (sahifada ham yozilgan): tovar 1C dan kelsa, 1C keyingi yuklashda o'z IKPU va o'ram kodini qayta yozadi
(`sync.services.upsert_products`) — kodni 1C da ham tuzatish kerak.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from types import SimpleNamespace

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.fiscal import codes as C
from apps.mxik import learn as mxik_learn
from apps.mxik import service as mxik_service
from apps.mxik import suggest as mxik_suggest
from apps.mxik.models import MxikCode
from apps.retail_admin.di import can_edit_mxik, can_write, get_admin_user
from apps.retail_admin.routes import (PER_PAGE, READONLY_ERR, _cid, _export_requested, _log_product_action, _page, _qs,
                                      _redirect, _render, _scoped_product, _scoped_sale_ids_subq, _xlsx_response,
                                      barcode_cache_key, cache_delete)
from apps.user.models import User
from config.database import get_async_session, get_control_session

router = APIRouter(prefix="/retail-admin", include_in_schema=False)

SUGGESTIONS = 3
EXPORT_LIMIT = 3000
EXPORT_SUGGEST = 300          # Excelda shuncha tovarga taklif ham hisoblanadi
HOME = "/fiscal/codes"


def _days(raw: str | None) -> int:
    try:
        days = int(raw or C.DEFAULT_DAYS)
    except ValueError:
        return C.DEFAULT_DAYS
    return days if days in C.DAYS_CHOICES else C.DEFAULT_DAYS


async def _tasnif_names(control: AsyncSession, codes: set[str]) -> dict[str, SimpleNamespace]:
    """Joriy kodlarning Tasnifdagi yozuvi (rasmiy nomi, birligi) — oddiy obyektlar: sessiya keyin rollback qilinsa ham
    shablon ularni o'qiy oladi. Ma'lumotnoma yuklanmagan bo'lsa — bo'sh."""
    wanted = sorted(c for c in codes if re.fullmatch(r"\d{17}", c or ""))
    if not wanted:
        return {}
    try:
        rows = (await control.execute(
            select(MxikCode.code, MxikCode.name, MxikCode.strict_unit, MxikCode.recommended_unit).where(MxikCode.code.in_(wanted)))).all()
    except Exception:  # noqa: BLE001 — markaziy jadval hali yo'q bo'lsa ham sahifa ochiladi
        await control.rollback()
        return {}
    return {code: SimpleNamespace(code=code, name=name, strict_unit=unit, recommended_unit=rec) for code, name, unit, rec in rows}


async def _suggest(control: AsyncSession, finding: C.Finding, names: dict | None = None) -> list:
    """Tovarga to'g'ri kod takliflari: avval tekshiruvning o'zi topganlari (shtrix-kod Tasnifda shu kodga biriktirilgan,
    o'xshash nomli tovarlarda shu kod), keyin Tasnifdan nom / shtrix-kod bo'yicha. Joriy (noto'g'ri) kod va tortma tovar
    bo'lolmaydigan guruhlar chiqarib tashlanadi."""
    product = finding.product
    current = (product.mxik_code or "").strip()

    def fits(code: str) -> bool:
        if code == current:
            return False
        if product.is_weighted and C.in_group(code, C.NOT_WEIGHED_GROUPS):
            return False
        return not ("CASH" in finding.issues and C.in_group(code, C.CASH_GROUPS))

    out, seen = [], set()
    for code, why in finding.tips:                                   # tekshiruv topgan — baho yo'q, asosi yozilgan
        if fits(code) and code not in seen:
            ref = (names or {}).get(code)
            out.append(SimpleNamespace(code=code, name=ref.name if ref else "", score=None, why=why,
                                       unit=(ref.strict_unit or ref.recommended_unit) if ref else None))
            seen.add(code)
    try:
        found = await mxik_suggest.suggest(control, product.name or "", finding.barcodes[:5], SUGGESTIONS + 3)
    except Exception:  # noqa: BLE001
        await control.rollback()
        found = []
    for s in found:
        if fits(s.code) and s.code not in seen:
            out.append(s)
            seen.add(s.code)
    return out[:SUGGESTIONS]


def _codes_of(findings) -> set[str]:
    """Sahifada nomi kerak bo'ladigan kodlar: tovarlarning joriy kodi va tekshiruv taklif qilganlari."""
    return {(f.product.mxik_code or "").strip() for f in findings} | {code for f in findings for code, _ in f.tips}


def _matches(finding: C.Finding, q: str) -> bool:
    p = finding.product
    hay = " ".join([p.name or "", p.mxik_code or "", p.package_code or "", p.external_id or "", *finding.barcodes]).lower()
    return all(word in hay for word in q.lower().split())


@router.get("/fiscal/codes", response_class=HTMLResponse)
async def fiscal_codes_page(request: Request, session: AsyncSession = Depends(get_async_session),
                            control: AsyncSession = Depends(get_control_session),
                            user: User = Depends(get_admin_user)):
    """Noto'g'ri IKPU / o'ram kodli tovarlar: modul nima degani, Tasnifda joriy kod nima va qaysi kod to'g'ri bo'lishi mumkin."""
    qp, page, cid = request.query_params, _page(request), _cid(user)
    issue = qp.get("issue", "") if qp.get("issue", "") in C.ISSUES else ""
    q, days = qp.get("q", "").strip()[:100], _days(qp.get("days"))
    sure = qp.get("sure", "") == "1"                                  # shubhalilarni yashirish
    reports: list = []
    findings = await C.scan(session, cid, days=days, sale_scope=_scoped_sale_ids_subq(user) if cid is not None else None,
                            control=control, report=reports)
    checked = reports[0] if reports else None
    counts = C.counts(findings)
    suspects = sum(1 for f in findings if f.suspect_only)
    rows = [f for f in findings if (not issue or issue in f.issues) and (not q or _matches(f, q)) and not (sure and f.suspect_only)]

    if _export_requested(qp):
        rows = rows[:EXPORT_LIMIT]
        names = await _tasnif_names(control, _codes_of(rows))
        table = []
        for n, f in enumerate(rows):
            p = f.product
            tips = await _suggest(control, f, names) if (n < EXPORT_SUGGEST and f.needs_ikpu) else []
            ref = names.get((p.mxik_code or "").strip())
            table.append([
                p.name, ", ".join(f.barcodes[:3]), p.unit or "", "ha" if p.is_weighted else "", p.mxik_code or "",
                (ref.name if ref else ("Tasnifda yo'q" if p.mxik_code else "")), p.package_code or "",
                "; ".join(C.ISSUES[k] for k in f.ordered()), f.receipts, f.last_at,
                tips[0].code if tips else "", tips[0].name if tips else "", (tips[0].why if tips else ""),
                p.external_id or "", "shubha" if f.suspect_only else "aniq", " | ".join(f.details[k] for k in f.ordered() if k in f.details)])
        return await _xlsx_response(
            "tovar-kodlari.xlsx",
            ["Tovar", "Shtrix-kod", "Birlik", "Tortma", "Hozirgi IKPU", "Tasnifdagi nomi", "O'ram kodi", "Muammo",
             f"Rad etilgan cheklar ({days} kun)", "Oxirgi rad", "Taklif: IKPU", "Taklif: nomi", "Taklif asosi", "1C kodi",
             "Ishonch", "Tafsilot"],
            table)

    total = len(rows)
    shown = rows[(page - 1) * PER_PAGE: page * PER_PAGE]
    names = await _tasnif_names(control, _codes_of(shown))
    try:        # ma'lumotnoma yuklanmagan bo'lsa «Tasnifda bunday kod yo'q» deyilmaydi
        tasnif_total = len(names) or await mxik_service.count_codes(control)
    except Exception:  # noqa: BLE001
        await control.rollback()
        tasnif_total = 0
    view = [{"f": f, "p": f.product, "ref": names.get((f.product.mxik_code or "").strip()),
             "tips": await _suggest(control, f, names) if f.needs_ikpu else [],
             "issues": [(k, C.ISSUES[k], f.issues[k]) for k in f.ordered()],
             "details": [f.details[k] for k in f.ordered() if k in f.details]} for f in shown]
    return _render(
        request, "fiscal_codes.html", user, ftab="codes", rows=view, total=total, page=page,
        has_next=page * PER_PAGE < total, counts=counts, issues=C.ISSUES, hints=C.ISSUE_HINTS, issue=issue, q=q, days=days,
        day_choices=C.DAYS_CHOICES, products=len(findings), receipts=sum(f.receipts for f in findings),
        from_1c=sum(1 for f in findings if f.product.external_id), tasnif_total=tasnif_total, qs=_qs(request),
        products_writable=can_write(user, "products"), sure=sure, suspects=suspects, suspect=C.SUSPECT, checked=checked, sold_since=(datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d"),
        back=str(request.url.path) + (("?" + str(request.url.query)) if request.url.query else ""))


def _back(next_url: str) -> str:
    """Formadan qaytish manzili — faqat shu sahifa (filtrlari bilan), eski xabarlarsiz."""
    raw = (next_url or "").strip()
    prefix = "/retail-admin" + HOME
    if not raw.startswith(prefix) or raw.startswith("//") or (len(raw) > len(prefix) and raw[len(prefix)] not in "?"):
        return HOME
    query = raw[len(prefix):].lstrip("?")
    keep = [kv for kv in query.split("&") if kv and kv.split("=", 1)[0] not in ("msg", "err")]
    return HOME + ("?" + "&".join(keep) if keep else "")


@router.post("/fiscal/codes/{product_id}")
async def fiscal_codes_save(
    product_id: int,
    mxik_code: str = Form(""),
    package_code: str = Form(""),
    package_set: str = Form(""),
    mark: str = Form(""),
    next: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Tovarning IKPU (MXIK) va / yoki fiskal o'ram kodini tuzatish. IKPU — 17 raqam (bo'sh qoldirilsa tegilmaydi);
    `package_set=1` bo'lsa o'ram kodi ham yoziladi (bo'sh — tozalanadi: kassa to'g'risini fiskal moduldan o'zi so'raydi).
    IKPU almashsa va o'ram kodi berilmagan bo'lsa, eski o'ram kodi tozalanadi — u eski IKPU niki edi.
    `mark=1` — kod to'g'ri, tovar haqiqatan markirovkali: «Markirovkali» belgisi qo'yiladi (tovarlar bo'limida yozish huquqi)."""
    back = _back(next)
    if not can_edit_mxik(user):
        return _redirect(back, err=READONLY_ERR)
    product = await _scoped_product(session, user, product_id)
    if not product:
        return _redirect(back, err="Tovar topilmadi")
    code, old_code = mxik_code.strip(), (product.mxik_code or "").strip()
    old_pkg = (product.package_code or "").strip()
    if code and not re.fullmatch(r"\d{17}", code):
        return _redirect(back, err=f"«{product.name}»: IKPU (MXIK) kodi 17 ta raqam bo'lishi kerak")
    changes: list[str] = []
    new_code = bool(code) and code != old_code
    if new_code:
        product.mxik_code = code
        changes.append(f"IKPU (MXIK) {old_code or '—'} → {code}")
    if package_set == "1":
        pkg = package_code.strip()
        problem = C.check_package_code(pkg, [b.barcode for b in product.barcodes])
        if problem:
            return _redirect(back, err=f"«{product.name}»: {problem}")
        if pkg != old_pkg:
            product.package_code = pkg or None
            changes.append(f"o'ram kodi {old_pkg or '—'} → {pkg or 'bo‘sh (kassa moduldan so‘raydi)'}")
    elif new_code and old_pkg:
        product.package_code = None
        changes.append(f"o'ram kodi {old_pkg} tozalandi (eski IKPU niki edi)")
    if mark == "1":
        if not can_write(user, "products"):
            return _redirect(back, err=READONLY_ERR)
        if not product.is_marked:
            product.is_marked = True
            changes.append("«Markirovkali» belgisi qo'yildi (kassa sotishda markirovka kodini so'raydi)")
    if not changes:
        return _redirect(back, msg=f"«{product.name}»: o'zgarish yo'q")
    product.updated_at = datetime.now()
    _log_product_action(session, user, product, "tovar kodlari: " + "; ".join(changes))
    await session.commit()
    for bc in product.barcodes:
        await cache_delete(barcode_cache_key(bc.barcode))
    if new_code:
        await mxik_learn.remember([(product.name, code)])
    tail = " Tovar 1C dan keladi — kodni 1C da ham tuzating, aks holda keyingi yuklashda eski kod qaytadi." if product.external_id else ""
    return _redirect(back, msg=f"«{product.name}»: " + "; ".join(changes) + "." + tail)
