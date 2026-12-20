"""Retail admin — «Valyuta kurslari»: valyutada savdo (docs/MULTI_CURRENCY.md).

Sahifada: amaldagi kurslar (1C dan kelgani va qo'lda kiritilgani), kurs kiritish, qaysi filialda valyutada savdo
yoqilgani (kurs yuklanmaguncha yoqib bo'lmaydi), valyuta kassalari va kurslar tarixi. Mantiq `apps/currency/`.

    GET  /retail-admin/currency
    POST /retail-admin/currency/rates                    kurs kiritish (qo'lda)
    POST /retail-admin/currency/rates/{id}/delete        xato kursni olib tashlash (tarixda qoladi)
    POST /retail-admin/currency/branches/{id}            filialda valyutada savdoni yoqish / o'chirish
    POST /retail-admin/currency/cashboxes/{id}           kassa valyutasini belgilash
    POST /retail-admin/currency/cbu/load                 Markaziy bank kursini HOZIR yuklash (tanlangan valyutalar)
    POST /retail-admin/currency/cbu/auto                 Markaziy bank kursini har kuni o'zi yuklash (yoqish / o'chirish)
    POST /retail-admin/currency/prices/round             valyutadagi narxni so'mga o'girishda yaxlitlash qadami
    POST /retail-admin/currency/prices/reprice           valyutadagi narxlarni amaldagi kurs bilan qayta hisoblash
    POST /retail-admin/branches/{id}/currency-sale       «Filiallar» sahifasidagi tugma (bo'lim `branches`)
    POST /retail-admin/currency/branches                 KOMPANIYA darajasi: hamma filialda yoqish / o'chirish
    POST /retail-admin/branches/currency-sale            o'sha amal «Filiallar» sahifasidan (bo'lim `branches`)
    POST /retail-admin/companies/{id}/currency-sale      o'sha amal «Kompaniyalar» qator menyusidan (faqat SUPERADMIN)

Kassa valyutasi ATAYLAB shu yerda, alohida yo'lda: «Kassalar» formasiga (`/cashboxes/{id}/update`) qo'shilmagan —
o'sha formani to'liq bo'lmagan maydonlar bilan yuborish kassa valyutasini tasodifan o'chirib yubormaydi.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.company.models import Company
from apps.currency import cbu, money, service
from apps.currency import prices as price_currency
from apps.currency.models import CurrencyRate
from apps.retail_admin.di import can_write, get_admin_user
from apps.retail_admin.routes import (READONLY_ERR, SCOPE_ERR, _branches_for, _cashboxes_in_scope, _cid, _company_ok,
                                      _redirect, _render)
from apps.sale.models import Cashbox
from apps.user.models import User
from config.database import get_async_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)
SECTION = "currency"
PAGE = "/currency"
HISTORY_LIMIT = 100


def _flag(v: str) -> bool:
    return (v or "").strip().lower() in ("on", "1", "true", "yes")


def _guard(user: User):
    return None if can_write(user, SECTION) else _redirect(PAGE, err=READONLY_ERR)


async def _company_for(session: AsyncSession, user: User) -> Optional[Company]:
    """Sozlamasi o'zgartiriladigan kompaniya: xodim — o'ziniki; SUPERADMIN — hozir ichida turgan kompaniya."""
    cid = _cid(user)
    if cid is None:
        from config import tenancy
        cid = tenancy.current_tenant_id()
    return await session.get(Company, cid) if cid is not None else None


async def _cbu_state(session: AsyncSession, company: Optional[Company], company_rates) -> Optional[dict]:
    """«Markaziy bank kursi» bloki uchun: avtomatik ro'yxat, belgilangan valyutalar, oxirgi yuklangan kurs."""
    if company is None:
        return None
    try:
        auto = cbu.codes_of(company.cbu_auto_currencies)
    except money.CurrencyError:
        auto = []
    picked = auto or [r.currency for r in company_rates if cbu.listed(r.currency)] or ["USD"]
    last = (await session.execute(
        select(CurrencyRate).where(CurrencyRate.source == cbu.SOURCE, CurrencyRate.company_id == company.id,
                                   CurrencyRate.deleted_at.is_(None))
        .order_by(CurrencyRate.valid_from.desc(), CurrencyRate.id.desc()).limit(1))).scalar_one_or_none()
    return {"auto": auto, "picked": picked, "common": cbu.COMMON, "last": last,
            "more": ", ".join(code for code in picked if code not in cbu.COMMON)}


def _parse_when(value: str) -> Optional[datetime]:
    """`datetime-local` qiymati (`2026-11-21T09:30`) yoki sana; bo'sh — None (hozirdan)."""
    text = (value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        raise money.CurrencyError("sana noto'g'ri — taqvimdan tanlang")


@router.get("/currency", response_class=HTMLResponse)
async def currency_page(request: Request, session: AsyncSession = Depends(get_async_session),
                        user: User = Depends(get_admin_user)):
    cid = _cid(user)
    branches = await _branches_for(session, user)
    company_rates = await service.current_rates(session, None, company_id=cid)
    by_code = {r.currency: r for r in company_rates}
    rows = []
    for branch in branches:
        own = await service.current_rates(session, branch.id, company_id=branch.company_id)
        # Filialda kompaniyanikidan boshqacha amal qilayotgan kurslar (filialning o'z kursi)
        differs = [r for r in own if r.branch_id is not None and (r.currency not in by_code or by_code[r.currency].rate != r.rate)]
        rows.append({"branch": branch, "rates": own, "own": differs, "enabled": bool(branch.currency_sale_enabled),
                     "ready": bool(own), "live": bool(branch.currency_sale_enabled) and bool(own)})
    cashboxes = (await session.execute(_cashboxes_in_scope(user).order_by(Cashbox.sort_order, Cashbox.id))).scalars().all()
    codes = sorted({r.currency for r in company_rates} | {r.currency for row in rows for r in row["rates"]})
    history = await service.history(session, company_id=cid, limit=HISTORY_LIMIT)
    # Valyutadagi narxlar (docs/MULTI_CURRENCY.md 11): har valyuta bo'yicha holat va yaxlitlash qadami
    company = await session.get(Company, cid) if cid is not None else None
    cbu_company = company or await _company_for(session, user)
    return _render(request, "currency.html", user,
                   cbu=await _cbu_state(session, cbu_company, company_rates), world=sorted(money.WORLD.items()),
                   company_rates=company_rates, rows=rows, cashboxes=cashboxes, history=history, codes=codes,
                   branch_names={b.id: b.name for b in branches}, known=money.KNOWN, base=money.BASE,
                   symbol_of=money.symbol_of, name_of=money.name_of,
                   live_count=sum(1 for r in rows if r["live"]), now=datetime.now(), limit=HISTORY_LIMIT,
                   price_rows=await price_currency.summary(session, cid), company=company,
                   price_round=price_currency.round_step(company.price_round if company is not None else None),
                   round_steps=price_currency.ROUND_STEPS)


@router.post("/currency/rates")
async def currency_rate_add(currency: str = Form(""), custom: str = Form(""), rate: str = Form(""), valid_from: str = Form(""),
                            branch_id: str = Form(""), session: AsyncSession = Depends(get_async_session),
                            user: User = Depends(get_admin_user)):
    """Valyuta kursini qo'lda kiritish: `currency` (USD, EUR … yoki `custom` da boshqa kod), `rate` — 1 birlik valyuta
    necha so'm, `valid_from` — qachondan (bo'sh — hozirdan), `branch_id` — faqat shu filial uchun (bo'sh — hamma filial)."""
    if (denied := _guard(user)) is not None:
        return denied
    branch = None
    if branch_id.strip().isdigit():
        branch = (await session.execute(select(Branch).where(Branch.id == int(branch_id), Branch.deleted_at.is_(None)))).scalar_one_or_none()
        if branch is None:
            return _redirect(PAGE, err="Filial topilmadi")
        if not _company_ok(user, branch.company_id):
            return _redirect(PAGE, err=SCOPE_ERR)
    try:
        row, _ = await service.set_rate(
            session, company_id=branch.company_id if branch is not None else _cid(user),
            branch_id=branch.id if branch is not None else None, currency=(custom or "").strip() or currency, rate=rate,
            valid_from=_parse_when(valid_from), source="ADMIN", created_by=user.id)
    except money.CurrencyError as e:
        await session.rollback()
        return _redirect(PAGE + "#kurs", err=str(e))
    moved = await price_currency.reprice(session, company_id=row.company_id)   # valyutadagi narxlar — yangi kurs bilan
    await session.commit()
    where = f" («{branch.name}» filiali)" if branch is not None else ""
    tail = f"; {moved} ta valyutadagi narx qayta hisoblandi" if moved else ""
    return _redirect(PAGE + "#kurslar", msg=f"Kurs saqlandi: 1 {row.currency} = {money.trim(row.rate)} so'm{where}{tail}")


def _cbu_codes(codes, more) -> list[str]:
    picked = [c for c in codes if isinstance(c, str)] if isinstance(codes, (list, tuple)) else []
    return cbu.codes_of(",".join([*picked, more if isinstance(more, str) else ""]))


@router.post("/currency/cbu/load")
async def currency_cbu_load(codes: list[str] = Form([]), more: str = Form(""),
                            session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Markaziy bank (cbu.uz) rasmiy kursini HOZIR yuklash: `codes` — belgilangan valyutalar, `more` — boshqa kodlar
    («JPY, CHF»). Kurs kompaniyaning hamma filialiga, hozirdan amal qiladi; valyutadagi narxlar qayta hisoblanadi."""
    if (denied := _guard(user)) is not None:
        return denied
    company = await _company_for(session, user)
    if company is None:
        return _redirect(PAGE + "#cbu", err="Kompaniya aniqlanmadi — avval kompaniyaga kiring")
    try:
        wanted = _cbu_codes(codes, more)
        if not wanted:
            return _redirect(PAGE + "#cbu", err="Kamida bitta valyutani tanlang")
        result = await cbu.load(session, company.id, wanted, force=True, created_by=user.id)
    except money.CurrencyError as e:
        await session.rollback()
        return _redirect(PAGE + "#cbu", err=str(e))
    if not result["loaded"]:
        await session.rollback()
        return _redirect(PAGE + "#cbu", err=cbu.loaded_text(result) or "Kurs yuklanmadi")
    await session.commit()
    return _redirect(PAGE + "#kurslar", msg=f"Markaziy bank kursi yuklandi: {cbu.loaded_text(result)}")


@router.post("/currency/cbu/auto")
async def currency_cbu_auto(codes: list[str] = Form([]), more: str = Form(""), off: str = Form(""),
                            session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Markaziy bank kursini har kuni O'ZI yuklash: belgilangan valyutalar (`codes`, `more`) saqlanadi va kursi darhol
    yuklanadi; `off=1` — avtomatik yuklash o'chadi (yuklangan kurslar qoladi). Standart — o'chiq."""
    if (denied := _guard(user)) is not None:
        return denied
    company = await _company_for(session, user)
    if company is None:
        return _redirect(PAGE + "#cbu", err="Kompaniya aniqlanmadi — avval kompaniyaga kiring")
    if _flag(off):
        company.cbu_auto_currencies = ""
        await session.commit()
        return _redirect(PAGE + "#cbu", msg="Avtomatik yuklash o'chirildi — kurs faqat qo'lda (yoki 1C dan) kiritiladi")
    try:
        wanted = _cbu_codes(codes, more)
    except money.CurrencyError as e:
        return _redirect(PAGE + "#cbu", err=str(e))
    if not wanted:
        return _redirect(PAGE + "#cbu", err="Kamida bitta valyutani tanlang")
    unknown = [code for code in wanted if not cbu.listed(code)]
    if unknown:
        return _redirect(PAGE + "#cbu", err=f"Markaziy bank bu valyutaga kurs e'lon qilmaydi: {', '.join(unknown)}")
    company.cbu_auto_currencies = ",".join(wanted)
    await session.commit()                                   # sozlama saytga bog'liq emas — avval saqlanadi
    done = f"Har kuni o'zi yuklanadi: {', '.join(wanted)}"
    try:
        result = await cbu.load(session, company.id, wanted, force=False, created_by=user.id)
        await session.commit()
    except money.CurrencyError as e:
        await session.rollback()
        return _redirect(PAGE + "#cbu", msg=f"{done}. Hozir yuklab bo'lmadi ({e}) — keyinroq o'zi yuklanadi")
    return _redirect(PAGE + "#cbu", msg=f"{done}. Yuklandi: {cbu.loaded_text(result)}" if result["loaded"] else done)


@router.post("/currency/rates/{rate_id}/delete")
async def currency_rate_delete(rate_id: int, session: AsyncSession = Depends(get_async_session),
                               user: User = Depends(get_admin_user)):
    """Xato kiritilgan valyuta kursini olib tashlash (yozuv tarixda qoladi, hisobga kirmaydi; o'tgan sotuvlarga ta'sir qilmaydi)."""
    if (denied := _guard(user)) is not None:
        return denied
    row = await service.delete_rate(session, rate_id, company_id=_cid(user))
    if row is None:
        return _redirect(PAGE + "#tarix", err="Kurs topilmadi")
    # Valyutadagi narxlar avvalgi amaldagi kursga qaytadi; boshqa kurs qolmasa — oxirgi so'mdagi qiymatida turadi
    moved = await price_currency.reprice(session, company_id=row.company_id)
    await session.commit()
    tail = f"; {moved} ta valyutadagi narx qayta hisoblandi" if moved else ""
    return _redirect(PAGE + "#tarix", msg=f"Kurs olib tashlandi: {row.currency} {money.trim(row.rate)}{tail}")


async def _toggle(session: AsyncSession, user: User, branch_id: int, on: str, page: str, anchor: str = ""):
    branch = (await session.execute(select(Branch).where(Branch.id == branch_id, Branch.deleted_at.is_(None)))).scalar_one_or_none()
    if branch is None:
        return _redirect(page, err="Filial topilmadi")
    if not _company_ok(user, branch.company_id):
        return _redirect(page, err=SCOPE_ERR)
    enable = _flag(on)
    try:
        await service.set_branch_flag(session, branch, enable)
    except money.CurrencyError as e:
        await session.rollback()
        return _redirect(page + anchor, err=str(e))
    await session.commit()
    return _redirect(page + anchor, msg=(f"«{branch.name}»: valyutada savdo yoqildi — kassalar keyingi yangilanishda oladi" if enable
                                         else f"«{branch.name}»: valyutada savdo o'chirildi — kassa faqat so'mda ishlaydi"))


async def _toggle_all(session: AsyncSession, user: User, on: str, page: str, anchor: str = ""):
    """Kompaniya darajasi: foydalanuvchi ko'radigan hamma filial (o'z kompaniyasi; SUPERADMIN — tanlangan kompaniya)."""
    branches = [b for b in await _branches_for(session, user) if b.deleted_at is None]
    if not branches:
        return _redirect(page + anchor, err="Filiallar yo'q — avval filial qo'shing")
    enable = _flag(on)
    # Kompaniya tanlovi ham saqlanadi — yangi filial shu holatda tug'iladi (`service.set_company_choice`)
    changed, skipped, _stored = await service.set_company_choice(
        session, {b.company_id for b in branches}, branches, enable)
    if enable and len(skipped) == len(branches):          # hech bir filialda kurs yo'q — hech narsa o'zgarmadi
        await session.rollback()
        return _redirect(page + anchor, err=service.NO_RATE)
    await session.commit()
    if not enable:
        return _redirect(page + anchor, msg="Valyutada savdo hamma filialda o'chirildi — kassalar faqat so'mda ishlaydi"
                         if changed else "Valyutada savdo hamma filialda allaqachon o'chiq")
    done = len(branches) - len(skipped)
    if skipped:
        return _redirect(page + anchor, msg=f"Valyutada savdo {done} ta filialda yoqildi. Kursi yuklanmagan filial "
                                            f"yoqilmadi: {', '.join(skipped)}")
    return _redirect(page + anchor, msg=f"Valyutada savdo hamma filialda yoqildi ({done} ta) — kassalar keyingi yangilanishda oladi"
                     if changed else "Valyutada savdo hamma filialda allaqachon yoqilgan")


@router.post("/currency/branches")
async def currency_company_toggle(on: str = Form(""), session: AsyncSession = Depends(get_async_session),
                                  user: User = Depends(get_admin_user)):
    """Kompaniya darajasi: valyutada savdoni HAMMA filialda yoqish (`on=1`) yoki o'chirish (`on` bo'sh). Kursi yuklanmagan
    filial yoqilmaydi (qolganlari yoqiladi). Alohida filial keyin o'z tugmasi bilan o'zgartiriladi."""
    if (denied := _guard(user)) is not None:
        return denied
    return await _toggle_all(session, user, on, PAGE, "#filiallar")


@router.post("/companies/{company_id}/currency-sale")
async def company_row_currency_sale(company_id: int, on: str = Form(""), user: User = Depends(get_admin_user)):
    """«Kompaniyalar» sahifasi qator menyusi (egasining talabi 2026-12-19): valyutada savdo shu kompaniyaning hamma
    filialida yoqiladi / o'chiriladi va kompaniya tanlovi saqlanadi (yangi filial shu holatda tug'iladi). Superadmin
    o'sha kompaniyaga «kirmagan» bo'lsa ham ishlaydi — amal kompaniyaning o'z bazasida bajariladi."""
    from apps.base.scoping import is_superadmin
    from config import tenancy

    if not is_superadmin(user):
        return _redirect("/", err="Faqat SUPERADMIN")
    if await tenancy.get_tenant(company_id) is None:
        return _redirect("/companies", err="Kompaniya topilmadi")
    async with tenancy.tenant_session(company_id) as ts:
        if await ts.get(Company, company_id) is None:
            return _redirect("/companies", err="Kompaniya topilmadi")
        ok, text = await service.switch_company(ts, company_id, _flag(on))
        if not ok:
            await ts.rollback()
            return _redirect("/companies", err=text)
        await ts.commit()
    return _redirect("/companies", msg=text)


@router.post("/branches/currency-sale")
async def company_currency_sale(on: str = Form(""), session: AsyncSession = Depends(get_async_session),
                                user: User = Depends(get_admin_user)):
    """«Filiallar» sahifasidan, kompaniya darajasi: valyutada savdoni HAMMA filialda yoqish (`on=1`) yoki o'chirish
    (`on` bo'sh). Kursi yuklanmagan filial yoqilmaydi (qolganlari yoqiladi)."""
    if not can_write(user, "branches"):
        return _redirect("/branches", err=READONLY_ERR)
    return await _toggle_all(session, user, on, "/branches")


@router.post("/currency/branches/{branch_id}")
async def currency_branch_toggle(branch_id: int, on: str = Form(""), session: AsyncSession = Depends(get_async_session),
                                 user: User = Depends(get_admin_user)):
    """Filialda valyutada savdoni yoqish (`on=1`) yoki o'chirish (`on` bo'sh). Kurs yuklanmagan filialda yoqib bo'lmaydi."""
    if (denied := _guard(user)) is not None:
        return denied
    return await _toggle(session, user, branch_id, on, PAGE, "#filiallar")


@router.post("/branches/{branch_id}/currency-sale")
async def branch_currency_sale(branch_id: int, on: str = Form(""), session: AsyncSession = Depends(get_async_session),
                               user: User = Depends(get_admin_user)):
    """«Filiallar» sahifasidan: filialda valyutada savdoni yoqish (`on=1`) yoki o'chirish (`on` bo'sh). Kurs yuklanmagan
    filialda yoqib bo'lmaydi."""
    if not can_write(user, "branches"):
        return _redirect("/branches", err=READONLY_ERR)
    return await _toggle(session, user, branch_id, on, "/branches")


@router.post("/currency/cashboxes/{cashbox_id}")
async def currency_cashbox(cashbox_id: int, currency: str = Form(""), session: AsyncSession = Depends(get_async_session),
                           user: User = Depends(get_admin_user)):
    """Kassa valyutasini belgilash: `currency` — USD, EUR …; bo'sh — belgilanmagan (so'm, avvalgidek)."""
    if (denied := _guard(user)) is not None:
        return denied
    cashbox = (await session.execute(_cashboxes_in_scope(user).where(Cashbox.id == cashbox_id))).scalar_one_or_none()
    if cashbox is None:
        return _redirect(PAGE + "#kassalar", err="Kassa topilmadi")
    try:
        code = money.normalize(currency)
    except money.CurrencyError as e:
        return _redirect(PAGE + "#kassalar", err=str(e))
    cashbox.currency = None if code == money.BASE else code
    await session.commit()
    return _redirect(PAGE + "#kassalar", msg=f"«{cashbox.name}»: " + (f"valyuta kassasi — {code}" if cashbox.currency else "so'm kassasi"))


@router.post("/currency/prices/round")
async def currency_price_round(step: str = Form(""), session: AsyncSession = Depends(get_async_session),
                               user: User = Depends(get_admin_user)):
    """Valyutadagi narxni so'mga o'girishda yaxlitlash qadami (1, 10, 50, 100, 500, 1000 so'm). Saqlansa valyutadagi
    hamma narx shu qadam bilan qayta hisoblanadi."""
    if (denied := _guard(user)) is not None:
        return denied
    cid = _cid(user)
    company = await session.get(Company, cid) if cid is not None else None
    if company is None:
        return _redirect(PAGE + "#narxlar", err="Yaxlitlash kompaniya sozlamasi — kompaniya tanlang")
    try:
        changed = await price_currency.set_round_step(session, company, step)
    except money.CurrencyError as e:
        await session.rollback()
        return _redirect(PAGE + "#narxlar", err=str(e))
    await session.commit()
    return _redirect(PAGE + "#narxlar", msg=(f"Yaxlitlash: {company.price_round} so'mgacha — valyutadagi narxlar qayta hisoblandi"
                                             if changed else "Yaxlitlash o'zgarmadi"))


@router.post("/currency/prices/reprice")
async def currency_price_reprice(session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    """Valyutadagi narxlarni amaldagi kurs bilan hozir qayta hisoblash (odatda o'zi bo'ladi: kurs yozilganda va
    kelajak sanali kurs kuchga kirganda)."""
    if (denied := _guard(user)) is not None:
        return denied
    moved = await price_currency.reprice(session, company_id=_cid(user))
    await session.commit()
    return _redirect(PAGE + "#narxlar", msg=(f"{moved} ta narx yangi kurs bilan qayta hisoblandi — kassalar keyingi "
                                             f"yangilanishda oladi" if moved else "Hamma narx amaldagi kurs bilan — o'zgarish yo'q"))
