"""Tovar kodlari tekshiruvi — fiskal modul rad etgan cheklar va katalogning o'zidan: noto'g'ri IKPU (MXIK) va o'ram kodlari.

Nega kerak (bitta do'konning haqiqiy ma'lumotlaridan, 2026-11-27): modul chekni tovarning IKPU guruhiga qarab rad etadi —
kodi alkogol / tamaki guruhida bo'lsa naqd to'lovni taqiqlaydi, markirovkali guruhda bo'lsa markirovka kodini talab qiladi.
Tortma vafliga elektr asbobining, zaytunga tamakining kodi qo'yilgan bo'lsa — chek chiqmaydi va sababini kassadan topib
bo'lmaydi. Bu modul shunday tovarlarni topadi:

  * MODULNING O'Z SO'ZLARIDAN — rad etilgan cheklarning javob matni (`fiscal_receipts.response`, oxirgi N kun):
    «Поле маркировки не может быть пустым: [NOMI IKPU]», «Наличный расчёт запрещён…», «ИКПУ … не совпадает со штрих-кодом
    товара …», «Коды ИКПУ … не найдены в базе данных», «Неправильный код единицы измерения: [NOMI KOD]» va yangi kassaning
    «…markirovka kodi sotilgan … satrlar fiskal chekka kirmadi: …» yozuvi. Matndagi kod shu SOTUVNING tovarlari ichidan
    qidiriladi — tovar keyin tuzatilgan bo'lsa, u ro'yxatdan o'zi tushadi;
  * KATALOGDAN — o'ram kodi o'rniga shtrix-kod yozilgan tovarlar va tortma bo'la turib IKPU'si alkogol / tamaki / dori /
    texnika guruhida turgan tovarlar (tortma tovar bunday bo'lolmaydi);
  * KATALOGNI TEKSHIRISHDAN (`code_checks.py`, modul rad etishini kutmasdan — egasining talabi): kod Tasnif
    ma'lumotnomasida yo'q, shtrix-kod Tasnifda boshqa kodga biriktirilgan, tortma tovarning kodi donali; va ikkita
    SHUBHA — o'xshash nomli / o'z kategoriyasidagi tovarlardan farq qiladigan kod (`SUSPECT` — hukm emas, odam tasdiqlaydi).

Faqat o'qiydi. To'g'ri kodni odam tanlaydi — sahifa Tasnif ma'lumotnomasidan (`apps/mxik`) joriy kodning rasmiy nomini va
tovar nomi / shtrix-kodi bo'yicha takliflarni ko'rsatadi (`retail_admin/fiscal_code_pages.py`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Iterable

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.fiscal.models import FiscalReceipt
from apps.product.models import Product, ProductBarcode
from apps.sale.models import Sale, SaleItem

DAYS_CHOICES = (7, 30, 90)
DEFAULT_DAYS = 30
MAX_RECEIPTS = 8000          # bir ko'rishda o'qiladigan rad javoblari (eng yangilari)

# Muammo turlari (tartib — sahifadagi tartib)
ISSUES: dict[str, str] = {
    "UNMARKED": "Modul markirovka kodini talab qildi",
    "CASH": "Naqd sotish taqiqlangan guruh",
    "IKPU_MISMATCH": "IKPU shtrix-kodga mos emas",
    "IKPU_UNKNOWN": "IKPU tasnifda topilmadi",
    "WEIGHED_GROUP": "Tortma tovar — IKPU begona guruhda",
    "NOT_IN_TASNIF": "IKPU Tasnif ma'lumotnomasida yo'q",
    "BARCODE_OTHER": "Shtrix-kod Tasnifda boshqa IKPU'ga biriktirilgan",
    "UNIT_MISMATCH": "Tortma tovar — kod donali",
    "NAME_OUTLIER": "O'xshash nomli tovarlardan farq qiladi",
    "CATEGORY_OUTLIER": "Kategoriyasidagi tovarlardan farq qiladi",
    "PACKAGE_WRONG": "O'ram kodi noto'g'ri",
    "PACKAGE_BARCODE": "O'ram kodi o'rnida shtrix-kod",
    "SOLD": "Markirovka kodi sotilgan — chekka kirmagan",
}
ISSUE_HINTS: dict[str, str] = {
    "UNMARKED": "Modul shu IKPU uchun markirovka kodini talab qildi, chekda esa kod yo'q edi. IKPU boshqa tovarniki bo'lsa — "
                "to'g'risiga almashtiring; tovar haqiqatan markirovkali bo'lsa — «Kod to'g'ri — tovar markirovkali» tugmasi "
                "(kartasiga «Markirovkali» belgisi qo'yiladi, kassa sotishda kodini so'raydi).",
    "CASH": "Chekda shu tovar bor edi va modul naqd to'lovni taqiqladi (PQ-246: alkogol, tamaki va shu kabilar). Tovar "
            "haqiqatan shunday bo'lmasa — IKPU noto'g'ri.",
    "IKPU_MISMATCH": "Modul: bu IKPU tovarning shtrix-kodiga biriktirilgan koddan boshqa. Tasnifdagi shtrix-kod bo'yicha kodni qo'ying.",
    "IKPU_UNKNOWN": "Modul bu IKPU ni tasnif bazasidan topmadi — kod eskirgan yoki xato terilgan.",
    "WEIGHED_GROUP": "Tovar tortma (kg), IKPU'si esa alkogol, tamaki, dori yoki texnika guruhida — bunday bo'lishi mumkin emas. "
                     "Modul hali rad etmagan bo'lsa ham, markirovka yoki naqd taqiqiga uriladi.",
    "NOT_IN_TASNIF": "Tovarning kodi serverdagi Tasnif ma'lumotnomasida topilmadi: eskirgan, bekor qilingan yoki xato terilgan. "
                     "Ma'lumotnoma yangilanmagan bo'lsa yangi kod ham shunday ko'rinishi mumkin — tasnif.soliq.uz dan tekshiring.",
    "BARCODE_OTHER": "Tasnifda shu shtrix-kod boshqa IKPU'ga biriktirilgan. Fiskal modul ham shuni tekshiradi va chekni «ИКПУ … не "
                     "совпадает со штрих-кодом товара» bilan rad etadi — Tasnifdagi kodni qo'ying.",
    "UNIT_MISMATCH": "Tovar tortib sotiladi (kg), kodning Tasnifdagi biriktirilgan birligi esa donali — kod boshqa tovarniki bo'lishi mumkin.",
    "NAME_OUTLIER": "SHUBHA: nomi shu so'z bilan boshlanadigan boshqa tovarlar boshqa guruhdagi kodlarda, bu tovar esa yolg'iz. "
                    "Hukm emas — rasmiy nomga qarab tasdiqlang yoki o'zgartirmang.",
    "CATEGORY_OUTLIER": "SHUBHA: shu kategoriyadagi tovarlar boshqa guruhlardagi kodlarda, bu tovar esa yolg'iz. Kategoriyaga "
                        "adashib tushgan to'g'ri tovar ham shunday ko'rinadi — rasmiy nomga qarab tasdiqlang.",
    "PACKAGE_WRONG": "Modul o'ram kodini qabul qilmadi («неправильный код единицы измерения»). Kodni o'chirib qo'ysangiz, "
                     "kassa to'g'risini moduldan o'zi so'rab oladi.",
    "PACKAGE_BARCODE": "O'ram kodi maydoniga shtrix-kod yozilgan. Yangi kassa buni kod deb hisoblamaydi va to'g'risini moduldan "
                       "so'raydi; baribir tuzatib qo'ygan ma'qul (1C dan kelayotgan bo'lsa — 1C da).",
    "SOLD": "Bu tovarning markirovka kodi modulda «sotilgan» deb chiqqan, kassa uni fiskal chekdan chiqarib qolganini "
            "imzolagan. Kod do'konga kelguncha muomaladan chiqarilgan — yetkazib beruvchi bilan aniqlashtiring. Kod xatosi emas.",
}
# IKPU ni almashtirish kerak bo'lgan turlar (qolganlari — o'ram kodi yoki ma'lumot uchun)
IKPU_ISSUES = ("UNMARKED", "CASH", "IKPU_MISMATCH", "IKPU_UNKNOWN", "WEIGHED_GROUP", "NOT_IN_TASNIF", "BARCODE_OTHER",
               "UNIT_MISMATCH", "NAME_OUTLIER", "CATEGORY_OUTLIER")
PACKAGE_ISSUES = ("PACKAGE_WRONG", "PACKAGE_BARCODE")
# Shubha (hukm emas): faqat shular topilgan tovar «shubhali» — sahifada alohida belgilanadi va yashirib qo'yish mumkin
SUSPECT = ("NAME_OUTLIER", "CATEGORY_OUTLIER")
# Katalog tekshiruvidan (modul hali rad etmagan) chiqadigan turlar
CATALOG_ISSUES = ("NOT_IN_TASNIF", "BARCODE_OTHER", "UNIT_MISMATCH", "NAME_OUTLIER", "CATEGORY_OUTLIER", "WEIGHED_GROUP", "PACKAGE_BARCODE")

# IKPU guruhlari (kodning boshi; tasnifda guruh + sinf TN VED bo'limiga mos keladi)
CASH_GROUPS = ("02203", "02204", "02205", "02206", "02207", "02208", "02402", "02403")   # alkogol, tamaki
# Tortma tovar bo'lolmaydigan guruhlar: yuqoridagilar + dori (030) + mashina va elektr texnika (084, 085)
NOT_WEIGHED_GROUPS = CASH_GROUPS + ("03003", "03004", "084", "085")

_BRACKETS = re.compile(r"\[(.*)\]", re.S)
_IKPU_END = re.compile(r"(\d{17})(?=\s*(?:,\s|$))")
_NUM_END = re.compile(r"(?<!\d)(\d{1,16})(?=\s*(?:,\s|$))")
_MISMATCH = re.compile(r"ИКПУ\s+(\d{17})\s+не совпадает со штрих-?кодом товара\s+(\d+)", re.I)
_BARCODE_LONG = re.compile(r"^\d{12,}$")

# Javob matnidagi belgilar — SQL `ILIKE` uchun (tur → qidiriladigan bo'lak)
_SIGNS: dict[str, tuple[str, ...]] = {
    "UNMARKED": ("маркировки не может быть пустым",),
    "CASH": ("наличный расчёт запрещ", "наличный расчет запрещ"),
    "IKPU_MISMATCH": ("не совпадает со штрих",),
    "IKPU_UNKNOWN": ("не найдены в базе",),
    "PACKAGE_WRONG": ("код единицы измерения",),
    "SOLD": ("markirovka kodi sotilgan",),
}


@dataclass
class Verdict:
    """Bitta rad javobidan o'qilgan narsa."""
    issue: str
    codes: tuple[str, ...] = ()        # IKPU yoki o'ram kodlari (turiga qarab)
    barcode: str = ""                  # IKPU_MISMATCH: modul aytgan shtrix-kod
    names: str = ""                    # SOLD: chekka kirmagan satrlar nomlari (bitta matn)


def read_verdicts(text: str | None) -> list[Verdict]:
    """Modul (yoki kassa) javob matnidan tovar kodiga oid xulosalar. Tanimagan matn — bo'sh ro'yxat."""
    raw = text or ""
    low = raw.lower()
    inside = (_BRACKETS.search(raw).group(1) if _BRACKETS.search(raw) else "")
    out: list[Verdict] = []
    if _SIGNS["UNMARKED"][0] in low:
        codes = tuple(dict.fromkeys(_IKPU_END.findall(inside)))
        if codes:
            out.append(Verdict("UNMARKED", codes))
    if any(s in low for s in _SIGNS["CASH"]):
        out.append(Verdict("CASH"))
    for code, barcode in _MISMATCH.findall(raw):
        out.append(Verdict("IKPU_MISMATCH", (code,), barcode=barcode))
    if _SIGNS["IKPU_UNKNOWN"][0] in low:
        codes = tuple(dict.fromkeys(_IKPU_END.findall(inside)))
        if codes:
            out.append(Verdict("IKPU_UNKNOWN", codes))
    if _SIGNS["PACKAGE_WRONG"][0] in low:
        codes = tuple(dict.fromkeys(_NUM_END.findall(inside)))
        if codes:
            out.append(Verdict("PACKAGE_WRONG", codes))
    if _SIGNS["SOLD"][0] in low:
        # «OK; …; markirovka kodi sotilgan (…) satrlar fiskal chekka kirmadi: A, B» — nomlar oxirida
        at = low.rfind("markirovka kodi sotilgan")
        tail = raw[at:]
        names = tail.split(":", 1)[1].strip() if ":" in tail else ""
        if names:
            out.append(Verdict("SOLD", names=names))
    return out


def not_package_code(code: str | None, barcodes: Iterable[str] = ()) -> bool:
    """O'ram kodi maydonidagi qiymat o'ram kodi bo'lolmaydi: tovarning o'z shtrix-kodi yoki shtrix-kod uzunligidagi son
    (12 raqam va undan ko'p — tasnifning o'ram kodlari bir necha raqam). Kassadagi `FiscalService.notPackageCode` bilan bir xil."""
    c = (code or "").strip()
    if not c:
        return False
    return bool(_BARCODE_LONG.match(c)) or c in {(b or "").strip() for b in barcodes}


def in_group(code: str | None, groups: Iterable[str]) -> bool:
    c = (code or "").strip()
    return bool(c) and any(c.startswith(g) for g in groups)


@dataclass
class Finding:
    """Bitta tovar bo'yicha topilgan muammolar."""
    product: Product
    barcodes: list[str] = field(default_factory=list)
    issues: dict[str, int] = field(default_factory=dict)        # tur → shu sababli rad etilgan cheklar soni (0 — katalogdan)
    sales: set[int] = field(default_factory=set)
    last_at: datetime | None = None
    sample: str = ""
    details: dict[str, str] = field(default_factory=dict)       # tur → aynan shu tovar bo'yicha izoh (katalog tekshiruvidan)
    tips: list[tuple[str, str]] = field(default_factory=list)   # (taklif qilinadigan kod, asosi) — tekshiruvning o'zi topgan

    @property
    def receipts(self) -> int:
        return len(self.sales)

    @property
    def needs_ikpu(self) -> bool:
        return any(i in IKPU_ISSUES for i in self.issues)

    @property
    def needs_package(self) -> bool:
        return any(i in PACKAGE_ISSUES for i in self.issues)

    @property
    def suspect_only(self) -> bool:
        """Faqat shubha (qo'shnilaridan farq qiladi) — modul ham, Tasnif ham hali hech narsa demagan."""
        return bool(self.issues) and all(i in SUSPECT for i in self.issues)

    def ordered(self) -> list[str]:
        return [k for k in ISSUES if k in self.issues]


def _company(query, model, company_id: int | None):
    return query if company_id is None else query.where(model.company_id == company_id)


async def scan(session: AsyncSession, company_id: int | None, *, days: int = DEFAULT_DAYS,
               sale_scope=None, control: AsyncSession | None = None, report: list | None = None) -> list[Finding]:
    """Muammoli kodli tovarlar — rad etilgan cheki ko'pi oldin. `sale_scope` — foydalanuvchi ko'ra oladigan sotuvlar
    (id lar subquery'si); berilmasa kompaniya bo'yicha. `control` (markaziy baza sessiyasi) berilsa, butun katalog Tasnif
    ma'lumotnomasi bilan ham solishtiriladi (`code_checks.run`); uning hisoboti `report` ro'yxatiga qo'shiladi."""
    from apps.fiscal import code_checks

    since = datetime.now() - timedelta(days=max(1, days))
    found: dict[int, Finding] = {}

    # --- 1. modulning javoblaridan
    signs = [FiscalReceipt.response.ilike(f"%{s}%") for group in _SIGNS.values() for s in group]
    q = (select(FiscalReceipt.id, FiscalReceipt.sale_id, FiscalReceipt.response, Sale.sold_at)
         .join(Sale, Sale.id == FiscalReceipt.sale_id)
         .where(FiscalReceipt.deleted_at.is_(None), Sale.deleted_at.is_(None), Sale.sold_at >= since, or_(*signs))
         .order_by(FiscalReceipt.id.desc()).limit(MAX_RECEIPTS))
    if sale_scope is not None:
        q = q.where(FiscalReceipt.sale_id.in_(sale_scope))
    latest: dict[int, tuple[str, datetime]] = {}                  # sotuvning ENG YANGI javobi
    for _id, sale_id, response, sold_at in (await session.execute(q)).all():
        latest.setdefault(sale_id, (response or "", sold_at))
    verdicts = {sid: (read_verdicts(text), text, at) for sid, (text, at) in latest.items()}
    verdicts = {sid: v for sid, v in verdicts.items() if v[0]}

    items: dict[int, list[tuple[int, str]]] = {}
    products: dict[int, Product] = {}
    if verdicts:
        sale_ids = list(verdicts)
        for chunk in (sale_ids[i:i + 2000] for i in range(0, len(sale_ids), 2000)):
            rows = (await session.execute(select(SaleItem.sale_id, SaleItem.product_id, SaleItem.product_name)
                                          .where(SaleItem.sale_id.in_(chunk), SaleItem.deleted_at.is_(None)))).all()
            for sale_id, product_id, name in rows:
                items.setdefault(sale_id, []).append((product_id, name or ""))
        wanted = sorted({pid for rows in items.values() for pid, _ in rows if pid})
        for chunk in (wanted[i:i + 2000] for i in range(0, len(wanted), 2000)):
            pq = _company(select(Product).where(Product.id.in_(chunk), Product.deleted_at.is_(None)), Product, company_id)
            for p in (await session.execute(pq)).scalars().all():
                products[p.id] = p

    seen: set[tuple[int, int, str]] = set()                       # (tovar, sotuv, tur) — bir chek bir marta sanaladi

    def note(product: Product, issue: str, sale_id: int | None, at: datetime | None, text: str) -> None:
        f = found.get(product.id)
        if f is None:
            f = found[product.id] = Finding(product=product)
        if sale_id is None:                                       # katalogdan topilgan — chek sanalmaydi
            f.issues.setdefault(issue, 0)
            return
        if (product.id, sale_id, issue) not in seen:
            seen.add((product.id, sale_id, issue))
            f.issues[issue] = f.issues.get(issue, 0) + 1
        f.sales.add(sale_id)
        if at is not None and (f.last_at is None or at > f.last_at):
            f.last_at, f.sample = at, text[:400]

    for sale_id, (vs, text, at) in verdicts.items():
        sold = [(products[pid], name) for pid, name in items.get(sale_id, []) if pid in products]
        for v in vs:
            for product, line_name in sold:
                mxik, pkg = (product.mxik_code or "").strip(), (product.package_code or "").strip()
                if v.issue == "UNMARKED" and product.is_marked:
                    continue        # tovar markirovkali deb belgilangan — kodi to'g'ri, kassa endi markirovka kodini so'raydi
                if v.issue in ("UNMARKED", "IKPU_UNKNOWN", "IKPU_MISMATCH") and mxik and mxik in v.codes:
                    note(product, v.issue, sale_id, at, text)
                elif v.issue == "PACKAGE_WRONG" and pkg and pkg in v.codes:
                    note(product, v.issue, sale_id, at, text)
                elif v.issue == "CASH" and in_group(mxik, CASH_GROUPS):
                    note(product, v.issue, sale_id, at, text)
                elif v.issue == "SOLD" and line_name and line_name in v.names:
                    note(product, v.issue, sale_id, at, text)

    # --- 2. katalogning o'zidan
    weighed = _company(select(Product).where(
        Product.deleted_at.is_(None), Product.is_active.is_(True), Product.is_weighted.is_(True),
        or_(*[Product.mxik_code.like(f"{g}%") for g in NOT_WEIGHED_GROUPS])), Product, company_id).limit(2000)
    for p in (await session.execute(weighed)).scalars().all():
        note(p, "WEIGHED_GROUP", None, None, "")
    own_barcode = select(ProductBarcode.id).where(ProductBarcode.product_id == Product.id,
                                                  ProductBarcode.barcode == func.trim(Product.package_code)).exists()
    packaged = _company(select(Product).where(
        Product.deleted_at.is_(None), Product.is_active.is_(True), Product.package_code.isnot(None),
        or_(Product.package_code.op("~")(r"^\s*[0-9]{12,}\s*$"), own_barcode)), Product, company_id).limit(2000)
    for p in (await session.execute(packaged)).scalars().all():
        note(p, "PACKAGE_BARCODE", None, None, "")

    # --- 3. butun katalogni tekshirish: Tasnif ma'lumotnomasi va qo'shni tovarlar bilan
    checked = await code_checks.run(session, control, company_id)
    if report is not None:
        report.append(checked)
    if checked.flags:
        missing = sorted({f.product_id for f in checked.flags} - set(found) - set(products))
        loaded: dict[int, Product] = {**products, **{pid: f.product for pid, f in found.items()}}
        for chunk in (missing[i:i + 2000] for i in range(0, len(missing), 2000)):
            for p in (await session.execute(select(Product).where(Product.id.in_(chunk)))).scalars().all():
                loaded[p.id] = p
        for flag in checked.flags:
            product = loaded.get(flag.product_id)
            if product is None:
                continue
            note(product, flag.issue, None, None, "")
            finding = found[product.id]
            finding.details[flag.issue] = flag.detail
            for tip in flag.tips:
                if tip not in finding.tips:
                    finding.tips.append(tip)

    if found:
        ids = list(found)
        for chunk in (ids[i:i + 2000] for i in range(0, len(ids), 2000)):
            for pid, barcode in (await session.execute(select(ProductBarcode.product_id, ProductBarcode.barcode)
                                                       .where(ProductBarcode.product_id.in_(chunk))
                                                       .order_by(ProductBarcode.id))).all():
                found[pid].barcodes.append(barcode)
    return sorted(found.values(), key=lambda f: (-f.receipts, f.suspect_only, 0 if f.needs_ikpu else 1,
                                                 (f.product.name or "").lower(), f.product.id))


def counts(findings: list[Finding]) -> dict[str, int]:
    """Tur → nechta tovar (sahifadagi tugmalar uchun)."""
    out = {k: 0 for k in ISSUES}
    for f in findings:
        for k in f.issues:
            out[k] = out.get(k, 0) + 1
    return out


def check_package_code(code: str, barcodes: Iterable[str]) -> str | None:
    """Kiritilgan o'ram kodining xatosi (matn) yoki None."""
    c = code.strip()
    if not c:
        return None
    if not c.isdigit():
        return "O'ram kodi faqat raqamlardan iborat bo'ladi"
    if not_package_code(c, barcodes):
        return "Bu shtrix-kod, o'ram kodi emas — tasnifdagi o'ram kodini kiriting yoki bo'sh qoldiring (kassa moduldan o'zi so'raydi)"
    if len(c) > 10:
        return "O'ram kodi juda uzun"
    return None
