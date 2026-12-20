"""Do'kon ilovasi (Mini App) ko'rinishi — sozlamalar registri va o'qish/yozish qoidalari.

**Bitta joyda ro'yxat:** admin forma, mini ilova javobi (`catalog`, `products`, `recommendations`) va
testlar shu fayldan o'qiydi. Yangi ko'rsatiladigan qism qo'shilsa — shu yerga kalit qo'shiladi va
`shop.js` da `showIn(...)` bilan o'raladi.

Qoida: **standart — hamma narsa ko'rinadi**. Qator bo'lmasa yoki kalit yozilmagan bo'lsa `True`
(mavjud ilova va mijozlar uchun 100% avvalgi xatti-harakat). Faqat admin ataylab o'chirgan qism
yashiriladi. Filial sozlamasi kompaniya sozlamasi ustiga qo'yiladi (filialda yozilgan kalit ustun).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer_bot.models import CustomerShopView

# Katalog kartasi (ro'yxatdagi tovar plitkasi). Tovar nomi, sevimlilar va savat tugmasi HAR DOIM
# ko'rinadi — ular o'chirilmaydi (funksionallik buzilmasin). Surat va narxni ham yashirish mumkin.
CARD_FIELDS: tuple[dict[str, str], ...] = (
    {"key": "image", "label": "Tovar surati",
     "hint": "Katalogdagi rasm. O'chirilsa karta matnli ko'rinadi — nom, narx va savat tugmasi qoladi."},
    {"key": "brand", "label": "Brend",
     "hint": "Tovar ishlab chiqaruvchisi nomi (masalan, «Lola»)."},
    {"key": "price", "label": "Narx",
     "hint": "Joriy narx. O'chirilsa katalogda ko'rinmaydi; savat va buyurtmada narx baribir hisoblanadi."},
    {"key": "old_price", "label": "Eski narx va chegirma",
     "hint": "Chegirma bo'lsa eski narx chizilgan holda va «−15%» belgisi."},
    {"key": "labels", "label": "Yorliqlar",
     "hint": "«Yangi», «TOP», «Aksiya» kabi qo'shimcha belgilar."},
    {"key": "highlights", "label": "Qisqa faktlar",
     "hint": "Kafolat, o'lcham yoki ishlab chiqarilgan davlat — nom ostidagi qisqa yozuv."},
    {"key": "unit", "label": "O'lchov birligi",
     "hint": "Narx yonidagi «/kg» — vazn bilan sotiladigan tovarlarda."},
)

# Tovar sahifasi (PDP). Nom, «Savatga qo'shish» va sevimlilar tugmasi HAR DOIM ko'rinadi.
# Surat va narxni ham yashirish mumkin (savat va buyurtma narxni baribir hisoblaydi).
PDP_FIELDS: tuple[dict[str, str], ...] = (
    {"key": "image", "label": "Asosiy surat",
     "hint": "Tovar sahifasidagi surat. O'chirilsa surat umuman ko'rinmaydi."},
    {"key": "gallery", "label": "Qo'shimcha suratlar",
     "hint": "Bir nechta rasmni varaqlash. «Asosiy surat» o'chirilgan bo'lsa bu sozlama amal qilmaydi."},
    {"key": "brand", "label": "Brend",
     "hint": "Tovar ishlab chiqaruvchisi nomi."},
    {"key": "price", "label": "Narx",
     "hint": "Joriy narx. O'chirilsa tovar sahifasida ko'rinmaydi; savat va buyurtmada narx baribir hisoblanadi."},
    {"key": "old_price", "label": "Eski narx va chegirma",
     "hint": "Eski narx va chegirma foizi."},
    {"key": "labels", "label": "Yorliqlar",
     "hint": "«Yangi», «TOP», «Aksiya» kabi belgilar."},
    {"key": "highlights", "label": "Qisqa faktlar",
     "hint": "Kafolat, o'lcham, davlat — nom ostidagi qisqa yozuvlar."},
    {"key": "specs", "label": "Batafsil ma'lumotlar",
     "hint": "O'lcham, material, kafolat va boshqa tavsiflar (guruhlangan jadval)."},
    {"key": "note", "label": "Pastdagi eslatma",
     "hint": "«Narx va mavjudlik tanlangan do'kon bo'yicha…» yozuvi."},
    {"key": "unit", "label": "O'lchov birligi",
     "hint": "Narx yonidagi «/ kg» — vazn bilan sotiladigan tovarlarda."},
)

CARD_KEYS: tuple[str, ...] = tuple(f["key"] for f in CARD_FIELDS)
PDP_KEYS: tuple[str, ...] = tuple(f["key"] for f in PDP_FIELDS)
PARTS = {"card": CARD_KEYS, "pdp": PDP_KEYS}

#: Admin panelda ko'rsatiladigan eslatma (o'chirilmaydigan qismlar)
ALWAYS_CARD = "Tovar nomi, sevimlilar va savatga qo'shish tugmasi har doim ko'rinadi."
ALWAYS_PDP = "Tovar nomi, sevimlilar va «Savatga qo'shish» har doim ko'rinadi."


def _as_bool(value: Any, default: bool = True) -> bool:
    """Formadan «on»/yo'q, API dan `true/false` — ikkalasi ham qabul qilinadi."""
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() not in ("", "0", "false", "off", "no")
    return bool(value)


def normalize(part: Any, keys: Iterable[str]) -> dict[str, bool]:
    """Noma'lum kalitlar tashlanadi; yozilmagan kalit — `True` (ko'rinadi)."""
    src = part if isinstance(part, dict) else {}
    return {key: _as_bool(src.get(key), True) for key in keys}


def payload(card: Any = None, pdp: Any = None) -> dict[str, dict[str, bool]]:
    return {"card": normalize(card, CARD_KEYS), "pdp": normalize(pdp, PDP_KEYS)}


def _merge(base: dict[str, dict[str, bool]], row: CustomerShopView) -> dict[str, dict[str, bool]]:
    out = {"card": dict(base["card"]), "pdp": dict(base["pdp"])}
    for part in ("card", "pdp"):
        raw = getattr(row, part, None) or {}
        if not isinstance(raw, dict):
            continue
        for key in PARTS[part]:
            if key in raw:
                out[part][key] = _as_bool(raw[key], True)
    return out


def _query(company_id: int):
    return select(CustomerShopView).where(CustomerShopView.company_id == company_id)


async def _rows(session: AsyncSession, company_id: int) -> dict[int, CustomerShopView]:
    rows = (await session.execute(_query(company_id))).scalars().all()
    return {row.branch_id: row for row in rows}


async def effective(session: AsyncSession, company_id: Optional[int], branch_id: Optional[int] = 0) -> dict[str, dict[str, bool]]:
    """Amaldagi ko'rinish: standart → kompaniya → filial (yozilgan kalitlar ustun)."""
    out = payload()
    if company_id is None:
        return out
    rows = await _rows(session, company_id)
    company = rows.get(0)
    if company is not None and company.deleted_at is None:
        out = _merge(out, company)
    branch = rows.get(int(branch_id or 0))
    if branch is not None and branch.deleted_at is None:
        out = _merge(out, branch)
    return out


async def saved_scopes(session: AsyncSession, company_id: Optional[int]) -> set[int]:
    """O'z sozlamasi bor qamrovlar (0 — kompaniya, filial id lari) — admin nishonlari uchun."""
    if company_id is None:
        return set()
    rows = await _rows(session, company_id)
    return {bid for bid, row in rows.items() if row.deleted_at is None}


async def get_row(session: AsyncSession, company_id: int, branch_id: int) -> Optional[CustomerShopView]:
    return (await session.execute(
        _query(company_id).where(CustomerShopView.branch_id == branch_id))).scalar_one_or_none()


async def save(session: AsyncSession, company_id: int, branch_id: int, card: Any, pdp: Any, *,
               user_id: Optional[int] = None, user_name: Optional[str] = None) -> CustomerShopView:
    """Qatorni yozadi (o'chirilgan bo'lsa tiklaydi). Commit — chaqiruvchida."""
    row = await get_row(session, company_id, branch_id)
    if row is None:
        row = CustomerShopView(company_id=company_id, branch_id=branch_id)
        session.add(row)
    row.card = normalize(card, CARD_KEYS)
    row.pdp = normalize(pdp, PDP_KEYS)
    row.updated_by = user_id
    row.updated_by_name = (user_name or "")[:150] or None
    row.deleted_at = None
    await session.flush()
    return row


async def reset(session: AsyncSession, company_id: int, branch_id: int) -> bool:
    """Qamrov sozlamasini o'chiradi — yana yuqoridagi (kompaniya / standart) qiymatlar ishlaydi.

    Yozuv soft-delete qilinadi (repo qoidasi); keyingi saqlashda shu qator tiklanadi.
    """
    row = await get_row(session, company_id, branch_id)
    if row is None or row.deleted_at is not None:
        return False
    row.deleted_at = datetime.now()
    row.card, row.pdp = {}, {}
    await session.flush()
    return True
