"""Sinov rejimi (dry-run): 1C so'rovi to'liq tekshiriladi va bajariladi, lekin HECH NARSA SAQLANMAYDI.

`POST / PATCH / DELETE /api/v1/sync/from-1c` so'rovi odatdagidek ishlaydi — elementlar tekshiriladi, mavjud tovar /
ombor / hujjatlar shu kompaniyaning haqiqiy ma'lumotidan qidiriladi, javob o'sha ko'rinishda qaytadi (`created`,
`updated`, `errors[]`, `problems[]`, `warnings[]`) — oxirida tranzaksiya qaytariladi (rollback). Javobda `dry_run: true`.
Yangi dasturchi so'rovini haqiqiy bazaga zarar yetkazmasdan sinaydi; ishlab turgan integratsiya uchun hech narsa
o'zgarmaydi (belgi berilmasa so'rov avvalgidek saqlanadi).

Qanday yoqiladi (bittasi yetarli):
  * so'rov manzilida `?dry_run=1`;
  * sarlavha `X-Dry-Run: 1`;
  * tanada `"dry_run": true`;
  * sinov API kaliti (`mx1c_test_…`) yoki INTEGRATOR roli — DOIM sinov rejimi (ular umuman yoza olmaydi).

Qo'llanadigan turlar (`SUPPORTED`): ishlovi faqat shu so'rovning baza tranzaksiyasida bo'lganlar. Markaziy bazaga
yozadigan (CUSTOMER, BRANCH), sotuv hujjatlariga tegadigan (SALE, SALE_CANCEL, SALE_DELETE, RETURN_CANCEL, SALE_UPDATE — keshbek,
1C navbati kabi alohida tranzaksiyalar) va navbatga yozadigan (NO_BARCODE) turlar sinov rejimida RAD ETILADI — ularning
ta'sirini qaytarib bo'lmaydi. Yangi tur qo'shilganda: ishlovchisi faqat berilgan `session` ga yozsa — ro'yxatga qo'shing.

Mexanizm: `session.commit` shu so'rov uchun «tekshir va qaytar» ga almashtiriladi (`flush` — cheklov xatolari haqiqiy
saqlashdagi kabi chiqadi — keyin `rollback`). Commit bo'lmagani uchun commit'dan keyingi hodisalar (jonli xabarlar)
ham yuborilmaydi. Kesh tozalash (shtrix-kod keshi) bajarilishi mumkin — zararsiz.
"""
from __future__ import annotations

from fastapi import HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from apps.user.models import UserType

SUPPORTED = frozenset({
    "CATEGORY", "BRAND", "WAREHOUSE", "PRODUCT", "PRICE", "SHELF_LIFE", "STOCK", "STOCK_TRANSFER", "WRITE_OFF",
    "SUPPLIER_RETURN", "INVENTORY_AUDIT", "PROMOTION", "CASHBOX", "CURRENCY_RATE", "BUNDLE_BREAK",
    "PRODUCT_TAG", "SUPPLIER_PAYMENT",
})
_TRUE = ("1", "true", "yes", "on")
NOTE = "Sinov rejimi: so'rov tekshirildi, hech narsa saqlanmadi."


def requested(request: Request, data) -> bool:
    """So'rovda sinov rejimi so'ralganmi (manzil, sarlavha yoki tana)."""
    if str(request.query_params.get("dry_run") or "").strip().lower() in _TRUE:
        return True
    if str(request.headers.get("x-dry-run") or "").strip().lower() in _TRUE:
        return True
    return bool(getattr(data, "dry_run", False))


def begin(request: Request, data, user, session: AsyncSession, write_roles) -> bool:
    """Ruxsat va rejim. Qaytaradi: sinov rejimimi. Yozish huquqi yo'q foydalanuvchi — 403 (avvalgidek); INTEGRATOR
    (1C dasturchisi, sinov kaliti) — doim sinov rejimi. Sinov rejimida `session.commit` zararsizlantiriladi."""
    integrator = getattr(user, "user_type", None) == UserType.INTEGRATOR
    if user.user_type not in write_roles and not integrator:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    dry = integrator or requested(request, data)
    if not dry:
        return False
    entity = str(getattr(data, "entity_type", "") or "").upper()
    if entity not in SUPPORTED:
        raise HTTPException(status_code=400, detail=(
            f"«{entity}» turi sinov rejimida qo'llanmaydi (uning ta'sirini qaytarib bo'lmaydi). "
            f"Sinov rejimida mumkin: {', '.join(sorted(SUPPORTED))}."))
    arm(session)
    return True


def arm(session: AsyncSession) -> None:
    """Shu sessiyada `commit` — «tekshir va qaytar»: o'zgarishlar bazaga yuboriladi (cheklovlar tekshiriladi) va
    tranzaksiya bekor qilinadi."""
    async def check_and_roll_back() -> None:
        try:
            await session.flush()
        finally:
            await session.rollback()

    session.commit = check_and_roll_back        # type: ignore[method-assign]
