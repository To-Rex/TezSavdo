"""«Sotilgan kodlar» — fiskal modul «muomaladan chiqarilgan (sotilgan)» deb topgan markirovka kodlari ro'yxati.

Modul chekni «Ошибка проверки маркировки онлайн: Данный код маркировки выведен из оборота (продан)» bilan rad etadi:
tovar do'kon javonida turibdi, kodi esa milliy markirovka tizimida allaqachon sotilgan (odatda do'konga kelguncha
shunday belgilangan). Egasi buni admin panelda ko'rmoqchi: qaysi tovar, qaysi kod, qachon, qaysi kassada.

Ma'lumot yangi jadvalsiz — kassa yuborgan muammolardan (`fiscal_events`, `problems.py`) o'qiladi. Uch xil yozuv bor:

  * DROPPED — yangi kassa donani fiskal chekdan chiqarib, qolganini imzolatgan: `NOT_SENT` yozuvi, xatosi «Markirovka
    kodi sotilgan — dona fiskal chekdan chiqarildi: KOD», `request` da `{"sold": {marking, name, classCode, barcode}}`.
    Kod ANIQ;
  * SCAN — modulning onlayn tekshiruvi (`onlineLabelValidation`) kodni sotilgan dedi: `request` da `marking`. Sotuv
    raqami bo'lsa — chek imzolanayotganda, bo'lmasa — kassir skanerlagan paytda (kod savatga kirmagan). Kod ANIQ;
  * REFUSED — chek shu sabab bilan rad etilgan (`fastSale` / `refund`). Modul kodni aytgan bo'lsa yoki chekda bitta
    markirovkali satr bo'lsa — kod aniq; bir nechta bo'lsa — hammasi «taxminiy» (qaysi biri ekanini modul aytmagan).

Bitta sotuvning bitta kodi bir marta chiqadi (aniq yozuv ustun: DROPPED → SCAN → REFUSED); sotuvda aniq kod ma'lum
bo'lsa, shu sotuvning taxminiylari tashlanadi. Faqat o'qiydi.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.fiscal.models import FiscalEvent
from apps.marking.models import MarkingCode
from apps.product.models import Product, ProductBarcode

DEFAULT_DAYS = 7
MAX_EVENTS = 6000                    # bir ko'rishda o'qiladigan yozuvlar (eng yangilari)
SOLD_SIGN = "выведен из оборота"     # modulning so'zi
DROP_SIGN = "markirovka kodi sotilgan"   # kassaning yozuvi (`FiscalService.soldUnitMark`)

HOWS: dict[str, str] = {
    "DROPPED": "Chekdan chiqarildi — qolgani imzolandi",
    "REFUSED": "Chek rad etildi",
    "SCAN": "Skanerlashda aniqlandi",
}
HOW_HINTS: dict[str, str] = {
    "DROPPED": "Kassa shu donani fiskal chekdan chiqarib, sotuvning qolgan tovarlarini imzolatdi.",
    "REFUSED": "Modul butun chekni shu kod sababli rad etdi (eski kassa, yoki chekda boshqa tovar yo'q edi).",
    "SCAN": "Modulning onlayn tekshiruvi kodni sotilgan dedi — kassir skanerlaganda, kod savatga kirmadi.",
}
_PRIORITY = {"DROPPED": 0, "SCAN": 1, "REFUSED": 2}

_AI = re.compile(r"^01(\d{14})21(.+)$", re.S)
_TOBACCO = re.compile(r"^(\d{14})(\S{7})\S{8}$")
_TAIL = re.compile(r"^(.+?)93.{4}$", re.S)
_NAMED = re.compile(r"\s-\s+(\S{15,})\s*$")
_AFTER_COLON = re.compile(r":\s*(\S.*)$", re.S)
_LABELS = re.compile(r'"label"\s*:\s*"((?:[^"\\]|\\.)*)"')


def parse_code(raw: str | None) -> tuple[str, str] | None:
    """Markirovka kodidan (GTIN, seriya). Kripto-dum va uning ajratuvchisi (GS — serverda bo'sh joyga aylangan bo'lishi
    mumkin) tashlanadi. Tanib bo'lmasa — None."""
    text = (raw or "").strip()
    if not text:
        return None
    head = re.split(r"[\x1d\s]", text, maxsplit=1)[0]            # dum — ajratuvchidan keyin
    m = _AI.match(head)
    if m:
        gtin, serial = m.group(1), m.group(2)
        if head == text and len(serial) > 13:                    # ajratuvchisiz yopishgan dum: …seriya93XXXX
            cut = _TAIL.match(serial)
            if cut:
                serial = cut.group(1)
        return (gtin, serial) if serial else None
    m = _TOBACCO.match(text)
    return (m.group(1), m.group(2)) if m else None


def shown(gtin: str, serial: str) -> str:
    """Kodning odam o'qiydigan ko'rinishi (dumsiz) — modul rad javobida aytadigan shakl."""
    return f"01{gtin}21{serial}"


def barcodes_of(gtin: str) -> list[str]:
    """GTIN katalogdagi shtrix-kod sifatida qanday yozilgan bo'lishi mumkin (boshidagi nollar bilan / nollarsiz)."""
    trimmed = gtin.lstrip("0")
    return list(dict.fromkeys([gtin, trimmed, trimmed.zfill(13)]))


@dataclass
class SoldCode:
    """Ro'yxatning bitta qatori: bitta kod, bitta holat."""
    event_id: int
    at: datetime
    how: str                       # HOWS kaliti
    certain: bool                  # kod aniqmi (yo'q — chekdagi bir nechta koddan biri)
    gtin: str
    serial: str
    name: str = ""                 # kassa aytgan tovar nomi
    others: int = 0                # taxminiy bo'lsa — chekdagi kodlar soni
    external_id: str | None = None
    sale_id: int | None = None
    device_uuid: str = ""
    device_name: str | None = None
    username: str | None = None
    branch_id: int | None = None
    amount: float = 0
    product: Product | None = None

    @property
    def code(self) -> str:
        return shown(self.gtin, self.serial)

    @property
    def title(self) -> str:
        return (self.product.name if self.product is not None else self.name) or f"GTIN {self.gtin}"

    @property
    def key(self) -> tuple:
        """Bitta holat: sotuvning shu kodi; sotuvsiz (skaner) — shu kassada shu kuni shu kod (kassir bitta shishani
        uch marta skanerlasa ham bitta qator)."""
        where = self.external_id or f"@{self.device_uuid}:{self.at.date().isoformat()}"
        return (where, self.gtin, self.serial)


def _request(row: FiscalEvent) -> dict | None:
    try:
        data = json.loads(row.request) if row.request else None
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _marked_items(row: FiscalEvent) -> list[tuple[str, str]]:
    """Chek so'rovidagi markirovkali satrlar: (kod, nom). So'rov kesilgan (yaroqsiz JSON) bo'lsa — matndan kodlar, nomsiz."""
    data = _request(row)
    if data is not None:
        items = (data.get("params") or {}).get("items") if isinstance(data.get("params"), dict) else None
        out = []
        for item in items if isinstance(items, list) else []:
            if isinstance(item, dict) and str(item.get("label") or "").strip():
                out.append((str(item["label"]), str(item.get("name") or "")))
        return out
    found = []
    for raw in _LABELS.findall(row.request or ""):
        try:
            label = json.loads(f'"{raw}"')
        except ValueError:
            label = raw
        if label.strip():
            found.append((label, ""))
    return found


def read_event(row: FiscalEvent) -> list[SoldCode]:
    """Bitta kassa yozuvidan sotilgan kod(lar). Bu mavzuga oid bo'lmasa — bo'sh."""
    error = row.error or ""
    low = error.lower()

    def entry(how: str, certain: bool, code: tuple[str, str], name: str = "", others: int = 0) -> SoldCode:
        return SoldCode(event_id=row.id, at=row.occurred_at, how=how, certain=certain, gtin=code[0], serial=code[1], name=name,
                        others=others, external_id=row.external_id, sale_id=row.sale_id, device_uuid=row.device_uuid,
                        device_name=row.device_name, username=row.username, branch_id=row.branch_id, amount=float(row.amount or 0))

    if row.outcome == "NOT_SENT":
        if DROP_SIGN not in low:
            return []
        data = (_request(row) or {}).get("sold")
        data = data if isinstance(data, dict) else {}
        tail = _AFTER_COLON.search(error)
        code = parse_code(str(data.get("marking") or "")) or parse_code(tail.group(1) if tail else "")
        return [entry("DROPPED", True, code, str(data.get("name") or row.note or ""))] if code else []
    if row.outcome != "REFUSED" or SOLD_SIGN not in low:
        return []
    if row.method == "onlineLabelValidation":
        code = parse_code(str((_request(row) or {}).get("marking") or ""))
        return [entry("SCAN", True, code)] if code else []
    items = [(parse_code(label), name) for label, name in _marked_items(row)]
    items = [(code, name) for code, name in items if code]
    named = _NAMED.search(error)
    named_code = parse_code(named.group(1)) if named else None
    if named_code:
        name = next((n for c, n in items if c == named_code), "")
        return [entry("REFUSED", True, named_code, name)]
    if len(items) == 1:
        return [entry("REFUSED", True, items[0][0], items[0][1])]
    return [entry("REFUSED", False, code, name, others=len(items)) for code, name in items]


def collect(rows: Iterable[FiscalEvent]) -> list[SoldCode]:
    """Yozuvlardan ro'yxat: bitta sotuvning bitta kodi bir marta (aniq yozuv ustun), aniq kodi ma'lum sotuvning
    taxminiylari tashlanadi. Yangisi tepada."""
    best: dict[tuple, SoldCode] = {}
    for row in rows:
        for e in read_event(row):
            old = best.get(e.key)
            if old is None or (not old.certain, _PRIORITY[old.how]) > (not e.certain, _PRIORITY[e.how]):
                # holat almashsa ham birinchi marta ko'ringan vaqt qolsin emas — eng ishonchli yozuvniki olinadi
                best[e.key] = e
    exact_sales = {e.external_id for e in best.values() if e.certain and e.external_id}
    out = [e for e in best.values() if e.certain or e.external_id not in exact_sales]
    out.sort(key=lambda e: (e.at, e.event_id), reverse=True)
    return out


def events_query(company_id: int | None, *, device: str = "", branch_id: int | None = None, date_from=None, date_to=None):
    q = select(FiscalEvent).where(
        FiscalEvent.deleted_at.is_(None),
        or_(FiscalEvent.error.ilike(f"%{SOLD_SIGN}%"), FiscalEvent.error.ilike(f"%{DROP_SIGN}%")))
    if company_id is not None:
        q = q.where(FiscalEvent.company_id == company_id)
    if device:
        q = q.where(FiscalEvent.device_uuid == device)
    if branch_id:
        q = q.where(FiscalEvent.branch_id == branch_id)
    if date_from:
        q = q.where(FiscalEvent.occurred_at >= date_from)
    if date_to:
        q = q.where(FiscalEvent.occurred_at < date_to + timedelta(days=1))
    return q.order_by(FiscalEvent.occurred_at.desc(), FiscalEvent.id.desc()).limit(MAX_EVENTS)


async def load(session: AsyncSession, company_id: int | None, **filters) -> list[SoldCode]:
    """Davrdagi sotilgan kodlar, tovari topilgan holda (GTIN → katalogdagi shtrix-kod, shu kompaniya doirasida)."""
    rows = (await session.execute(events_query(company_id, **filters))).scalars().all()
    found = collect(rows)
    await attach_products(session, company_id, found)
    return found


async def attach_products(session: AsyncSession, company_id: int | None, found: list[SoldCode]) -> None:
    wanted = sorted({b for e in found for b in barcodes_of(e.gtin)})
    by_barcode: dict[str, Product] = {}
    for chunk in (wanted[i:i + 2000] for i in range(0, len(wanted), 2000)):
        q = (select(ProductBarcode.barcode, Product).join(Product, Product.id == ProductBarcode.product_id)
             .where(ProductBarcode.barcode.in_(chunk), Product.deleted_at.is_(None)))
        if company_id is not None:
            q = q.where(Product.company_id == company_id)
        for barcode, product in (await session.execute(q)).all():
            by_barcode.setdefault(barcode, product)
    for e in found:
        e.product = next((by_barcode[b] for b in barcodes_of(e.gtin) if b in by_barcode), None)


@dataclass
class ProductLine:
    """Bitta tovar (GTIN) bo'yicha yig'indi — yetkazib beruvchi bilan gaplashish uchun."""
    gtin: str
    title: str
    product: Product | None
    codes: int = 0                 # sotilgan deb topilgan kodlar (aniqlari)
    maybe: int = 0                 # taxminiylari
    last_at: datetime | None = None
    sold_units: int = 0            # shu davrda sotuvga kirgan donalar (markirovka kodi bilan)

    @property
    def share(self) -> int | None:
        """Sotuvga kirgan donalarning nechtasi «sotilgan» chiqdi, foizda (ma'lumot yetarli bo'lsa)."""
        total = max(self.sold_units, self.codes)
        return round(100 * self.codes / total) if total and self.codes else None


async def by_product(session: AsyncSession, found: list[SoldCode], *, since: datetime | None, sale_scope=None) -> list[ProductLine]:
    """Tovarlar kesimi: nechta kod sotilgan chiqdi, oxirgisi qachon, shu davrda shu tovardan nechta dona sotuvga kirgan."""
    lines: dict[str, ProductLine] = {}
    for e in found:
        line = lines.get(e.gtin)
        if line is None:
            line = lines[e.gtin] = ProductLine(gtin=e.gtin, title=e.title, product=e.product)
        if e.certain:
            line.codes += 1
        else:
            line.maybe += 1
        if line.last_at is None or e.at > line.last_at:
            line.last_at = e.at
    if lines:
        gtin = func.substr(MarkingCode.code, 3, 14)
        q = (select(gtin, func.count()).where(MarkingCode.deleted_at.is_(None), MarkingCode.sale_id.isnot(None),
                                              MarkingCode.code.like("01%"), gtin.in_(list(lines))).group_by(gtin))
        if since is not None:
            q = q.where(MarkingCode.created_at >= since)
        if sale_scope is not None:
            q = q.where(MarkingCode.sale_id.in_(sale_scope))
        for g, n in (await session.execute(q)).all():
            if g in lines:
                lines[g].sold_units = int(n)
    return sorted(lines.values(), key=lambda p: (-(p.codes + p.maybe), p.title.lower(), p.gtin))
