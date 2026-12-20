"""Kompaniya tovarlarining BO'SH yoki NOTO'G'RI FORMATDAGI `mxik_code`ini markaziy Tasnif
ma'lumotnomasidan shtrix-kod bo'yicha to'ldirish — avval reja (preview), keyin qo'llash.

Noto'g'ri format — maydon bo'sh emas, lekin 17 ta raqam emas: masalan, MXIK katagiga
markirovka (DataMatrix, `01…21…`) kodi skan qilib qo'yilgan. Kassa uni fiskal modulga
`classCode` sifatida yuboradi va modul markirovkani/chekni rad etadi — shuning uchun bunday
qiymat bo'sh MXIK kabi rejaga kiradi va Tasnif'dan bir ma'noli moslik chiqsa almashtiriladi.

Xavfsizlik qoidalari (aralashib ketmasin):
- faqat haqiqiy GS1 kodlar (EAN-8/UPC/EAN-13/GTIN-14, nazorat raqami to'g'ri) —
  do'kon ichki diapazoni (EAN-13 2xx…, GTIN-14 02…) va tarozi kodlari hisobga olinmaydi;
- tovarning barcha kodlari Tasnif'da AYNAN BITTA MXIK'ga ishora qilsagina to'ldiriladi;
  ikki xil MXIK chiqsa — «noaniq», qo'lda tanlashga qoladi;
- to'g'ri (17 raqamli) MXIK hech qachon o'zgarmaydi, hech narsa o'chirilmaydi;
  almashtirilgan noto'g'ri qiymat jurnalda (eski → yangi) saqlanib qoladi;
- qo'llash jurnalga (`sync_logs`, MXIK_FILL) yoziladi."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from apps.mxik.models import MxikCode
from apps.product.models import Product
from apps.sync.models import SyncDirection, SyncLog

MXIK_RE = re.compile(r"^[0-9]{17}$")
# Markirovka (DataMatrix) kodi: ixtiyoriy prefiks, 01 + GTIN-14 + 21 + seriya
_MARKING_RE = re.compile(r"^\]?(?:d2|Q3|C1|e0)?01[0-9]{14}21")


def is_real_gtin(code: str | None) -> bool:
    """Haqiqiy GS1 kodi: 8/12/13/14 raqam, nazorat raqami to'g'ri, ichki diapazon emas."""
    s = (code or "").strip()
    if not s.isdigit() or len(s) not in (8, 12, 13, 14):
        return False
    if (len(s) in (8, 13) and s.startswith("2")) or (len(s) == 14 and s.startswith("02")):
        return False  # 20–29 / 02… — do'kon ichki va tarozi kodlari
    digits = [int(c) for c in s]
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(digits[:-1])))
    return (10 - total % 10) % 10 == digits[-1]


def is_valid_mxik(code: str | None) -> bool:
    """To'g'ri MXIK (IKPU) kodi: aynan 17 ta raqam (atrofidagi bo'shliq hisobga olinmaydi)."""
    return bool(MXIK_RE.fullmatch((code or "").strip()))


def is_bad_mxik(code: str | None) -> bool:
    """Maydon bo'sh emas, lekin MXIK emas — masalan, markirovka kodi skan qilib qo'yilgan.
    Kassa bunday qiymatni fiskal modulga `classCode` sifatida yuboradi va modul rad etadi."""
    s = (code or "").strip()
    return bool(s) and not MXIK_RE.fullmatch(s)


def bad_mxik_reason(code: str | None) -> str:
    """Noto'g'ri qiymat nima ekanini odamga tushunarli qilib aytadi."""
    s = (code or "").strip()
    if _MARKING_RE.match(s):
        return "markirovka (DataMatrix) kodi skan qilingan"
    if s.isdigit():
        return f"{len(s)} ta raqam (17 bo'lishi kerak)"
    return "17 ta raqam emas"


def _key(barcode: str) -> str:
    return barcode.strip().lstrip("0") or "0"


@dataclass
class FillMatch:
    product_id: int
    product_name: str
    barcode: str
    code: str
    mxik_name: str
    old_code: str = ""   # almashtirilayotgan noto'g'ri formatdagi qiymat; bo'sh — MXIK bo'sh edi


@dataclass
class FillCandidate:
    barcode: str
    code: str
    name: str


@dataclass
class FillAmbiguous:
    product_id: int
    product_name: str
    candidates: list[FillCandidate] = field(default_factory=list)


@dataclass
class FillBad:
    """Noto'g'ri formatdagi MXIK'li tovar va reja unga nima qiladi:
    matched — Tasnif'dan almashtiriladi; ambiguous — ikki xil MXIK, qo'lda tanlanadi;
    unmatched — shtrix-kodi Tasnif'da yo'q; no_gtin — haqiqiy GS1 kodi yo'q (qo'lda tanlanadi)."""
    product_id: int
    product_name: str
    old_code: str
    reason: str
    status: str
    new_code: str = ""
    mxik_name: str = ""
    barcode: str = ""
    candidates: list[FillCandidate] = field(default_factory=list)


@dataclass
class FillPlan:
    matched: list[FillMatch] = field(default_factory=list)
    ambiguous: list[FillAmbiguous] = field(default_factory=list)
    unmatched: int = 0   # haqiqiy shtrix-kodi bor, lekin Tasnif'da yo'q
    no_gtin: int = 0     # haqiqiy GS1 kodi yo'q (ichki kod / kodsiz)
    bad: list[FillBad] = field(default_factory=list)   # noto'g'ri formatdagi MXIK'lar (holati bilan)
    applied: int = 0
    fixed: int = 0       # yozilganlardan nechtasi noto'g'ri qiymat o'rniga tushdi

    @property
    def bad_fixable(self) -> int:
        """Noto'g'ri formatdagilardan nechtasi Tasnif'dan bir ma'noli almashtiriladi."""
        return sum(1 for b in self.bad if b.status == "matched")


def _fillable_products(company_id: int | None, product_ids: list[int] | None = None):
    """MXIK'i bo'sh YOKI 17 ta raqam bo'lmagan faol tovarlar; to'g'ri kodlilar so'rovga tushmaydi.
    `product_ids` berilsa — faqat shular (avto-to'ldirish: hozirgina yozilgan tovarlar)."""
    mx = func.trim(func.coalesce(Product.mxik_code, ""))
    q = (select(Product).options(selectinload(Product.barcodes))
         .where(Product.deleted_at.is_(None), Product.is_active == True,  # noqa: E712
                (mx == "") | ~mx.regexp_match("^[0-9]{17}$")))
    if company_id is not None:
        q = q.where((Product.company_id == company_id) | (Product.company_id.is_(None)))
    if product_ids is not None:
        q = q.where(Product.id.in_(list(product_ids)))
    return q.order_by(Product.id)


async def plan_fill(tenant: AsyncSession, control: AsyncSession, company_id: int | None,
                    product_ids: list[int] | None = None) -> FillPlan:
    """Reja: qaysi tovarga qaysi MXIK tushadi (bir ma'noli), qaysilari noaniq, qaysilari topilmadi;
    noto'g'ri formatdagi MXIK'lar `bad`da holati bilan alohida ko'rsatiladi."""
    plan = FillPlan()
    if product_ids is not None and not product_ids:
        return plan
    products = (await tenant.execute(_fillable_products(company_id, product_ids))).scalars().all()
    real_codes: dict[int, list[str]] = {}
    keys: set[str] = set()
    for p in products:
        codes = {b.barcode for b in p.barcodes} | ({p.gtin} if p.gtin else set())
        real = sorted({c.strip() for c in codes if is_real_gtin(c)})
        real_codes[p.id] = real
        keys.update(_key(c) for c in real)
    by_key: dict[str, list[tuple[str, str, str]]] = {}
    key_list = sorted(keys)
    for i in range(0, len(key_list), 2000):
        chunk = key_list[i:i + 2000]
        rows = (await control.execute(
            select(MxikCode.code, MxikCode.name, MxikCode.barcode)
            .where(MxikCode.barcode.isnot(None), func.ltrim(MxikCode.barcode, "0").in_(chunk))
        )).all()
        for code, name, barcode in rows:
            by_key.setdefault(_key(barcode), []).append((code, name or "", barcode))
    for p in products:
        real = real_codes[p.id]
        old = (p.mxik_code or "").strip()
        bad = is_bad_mxik(old)
        reason = bad_mxik_reason(old) if bad else ""
        if not real:
            plan.no_gtin += 1
            if bad:
                plan.bad.append(FillBad(p.id, p.name, old, reason, "no_gtin"))
            continue
        candidates: dict[str, tuple[str, str]] = {}
        for c in real:
            for code, name, _ in by_key.get(_key(c), []):
                candidates.setdefault(code, (name, c))
        if not candidates:
            plan.unmatched += 1
            if bad:
                plan.bad.append(FillBad(p.id, p.name, old, reason, "unmatched", barcode=", ".join(real)))
        elif len(candidates) == 1:
            code, (name, bc) = next(iter(candidates.items()))
            plan.matched.append(FillMatch(p.id, p.name, bc, code, name, old if bad else ""))
            if bad:
                plan.bad.append(FillBad(p.id, p.name, old, reason, "matched", new_code=code, mxik_name=name, barcode=bc))
        else:
            cands = [FillCandidate(bc, code, name) for code, (name, bc) in sorted(candidates.items())]
            plan.ambiguous.append(FillAmbiguous(p.id, p.name, cands))
            if bad:
                plan.bad.append(FillBad(p.id, p.name, old, reason, "ambiguous", candidates=cands))
    return plan


async def apply_fill(tenant: AsyncSession, plan: FillPlan, username: str, company_id: int | None,
                     *, commit: bool = True, entity_type: str = "MXIK_FILL", source: str | None = None) -> int:
    """Rejadagi bir ma'noli mosliklarni yozadi — MXIK hali ham bo'sh yoki noto'g'ri formatda bo'lsa
    (orada kimdir to'g'ri 17 raqamli kod kiritgan bo'lsa, tegilmaydi) — va jurnalga qo'yadi;
    almashtirilgan noto'g'ri qiymatlar jurnal xabarida eski → yangi ko'rinishida saqlanadi.
    `commit=False` — chaqiruvchining tranzaksiyasida qoladi (1C yuki ichida avto-to'ldirish);
    `entity_type` / `source` — avto-to'ldirish jurnali (MXIK_AUTOFILL, manbasi bilan)."""
    now = datetime.now()
    applied = fixed = 0
    replaced: list[str] = []
    written: list[str] = []
    for m in plan.matched:
        product = await tenant.get(Product, m.product_id)
        if product is None:
            continue
        current = (product.mxik_code or "").strip()
        if is_valid_mxik(current):
            continue  # bor to'g'ri kod o'zgarmaydi
        if current:
            fixed += 1
            replaced.append(f"#{product.id} {current} → {m.code}")
        product.mxik_code = m.code
        product.updated_at = now
        applied += 1
        written.append(f"#{product.id} {m.product_name} → {m.code}")
    plan.applied = applied
    plan.fixed = fixed
    if applied == 0 and entity_type != "MXIK_FILL":
        return 0  # avto: yozilgan narsa yo'q — jurnal ham yo'q
    message = (f"{username} Tasnif'dan shtrix-kod bo'yicha {applied} tovarga MXIK yozdi; "
               f"noaniq {len(plan.ambiguous)}, Tasnif'da topilmagan {plan.unmatched}, GS1 kodsiz {plan.no_gtin}")
    if source:
        message = f"[{source}] " + message
    if entity_type != "MXIK_FILL" and written:
        shown = written[:50]
        rest = len(written) - len(shown)
        message += " (" + "; ".join(shown) + (f"; … yana {rest}" if rest else "") + ")"
    if fixed:
        shown = replaced[:50]
        rest = len(replaced) - len(shown)
        message += (f"; noto'g'ri formatdagi MXIK almashtirildi: {fixed} (" + "; ".join(shown)
                    + (f"; … yana {rest}" if rest else "") + ")")
    tenant.add(SyncLog(
        entity_type=entity_type, entity_id=str(applied), direction=SyncDirection.FROM_1C, status="DONE",
        message=message, company_id=company_id,
    ))
    if commit:
        await tenant.commit()
    return applied
