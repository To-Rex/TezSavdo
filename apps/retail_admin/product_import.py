"""Excel'dan ommaviy yuklash — BITTA fayl, uch varaq (egasining talabi 2026-12-08).

1C bo'lmagan kompaniya katalogni bir kunda kiritishi uchun. Yuklash **bitta** fayl bilan:

  * **Tovarlar** — nom, 1C kodi, shtrix-kod, SKU, kategoriya, brend, birlik, QQS, tannarx, minimal qoldiq,
                  IKPU, o'ram kodi, GTIN, belgilar (markirovka / tortma / faol);
  * **Qoldiq**   — 1C kodi (yoki shtrix-kod), ombor, miqdor, tannarx, yaroqlilik;
  * **Narxlar**  — 1C kodi (yoki shtrix-kod), filial (bo'sh — kompaniya), narx.

Qoidalar (yumshatma):
  * **BITTA FAYL, UCH VARAQ**: varaq nomidan tur aniqlanadi (`Tovarlar` / `Qoldiq` / `Narxlar`; inglizcha nomlar ham);
    nom tanilmasa — sarlavhalar bo'yicha. Eski bir varaqli fayl ham ishlaydi (`kind` parametri yoki sarlavha).
    Varaqlar HAR DOIM shu tartibda bajariladi: tovarlar → qoldiq → narxlar (qoldiq/narx tovarga bog'lanadi).
  * **QISMAN MUVAFFAQIYAT** (egasining talabi): muammoli qator TASHLAB KETILADI va hisobotga tushadi, qolgan
    qatorlar YOZILADI. Butun fayl bekor qilinmaydi — 3000 qatordan bittasi buzildi deb 2 soatlik ish yo'qolmasin.
  * **Kalit** — `1C kodi`, bo'lmasa `shtrix-kod` (ikkalasi ham bo'lmasa qator xato). Bor tovar — YANGILANADI
    (idempotent, 1C `from-1c` naqshi bilan bir xil), yo'q — yaratiladi. Takror yuklash dublikat qo'shmaydi.
  * **Har qator alohida savepoint'da** — bittasi yiqilsa qolganlari davom etadi; sabab qator bilan birga yoziladi.
  * **Xato hisoboti** — Excel: `Varaq | Qator | Amal | Tovar | Xato` (faqat muammoli va o'tkazilgan qatorlar).
  * **Qoldiq faqat 1C O'CHIQ kompaniyada** (`gate.is_enabled()`) — 1C qoldiqni butun raqam bilan yuboradi.
    1C yoqilgan bo'lsa qoldiq varaq'i o'tkazib yuboriladi (sabab hisobotda), tovar/narx ishlayveradi.
  * **Narx** `apps/currency/prices.py` (`apply`) orqali — so'mdagi narx, valyuta ustunlari tozalanadi.
  * **Kompaniya doirasi** — kategoriya / brend / ombor / filial faqat o'z kompaniyasiniki (begona kod — xato).
  * **Oqim (stream)**: `iter_import` har bosqichda hodisa beradi (varaq boshlandi / N qator / tugadi) — sahifa
    yangilanmaydi, foydalanuvchi jarayonni ko'radi (`text/event-stream`).
"""
from __future__ import annotations

import base64
import io
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import AsyncIterator, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.product.models import Brand, Category, Price, Product
from apps.warehouse.models import MovementType, Warehouse

# ------------------------------------------------------------------ turlar va ustunlar

from apps.product import specs as product_specs

KIND_PRODUCT, KIND_STOCK, KIND_PRICE = "product", "stock", "price"
KINDS: dict[str, str] = {
    KIND_PRODUCT: "Tovarlar (katalog)",
    KIND_STOCK: "Qoldiq (omborga kirim)",
    KIND_PRICE: "Narxlar",
}

#: Bajarish tartibi — qoldiq/narx tovarga bog'lanadi, shuning uchun tovar ALBATTA birinchi.
ORDER: tuple[str, ...] = (KIND_PRODUCT, KIND_STOCK, KIND_PRICE)

#: Excel varaq nomlari (faylda shu nomlar; o'zbekcha — asosiy, inglizcha — moslik uchun).
SHEET_TITLES: dict[str, str] = {
    KIND_PRODUCT: "Tovarlar",
    KIND_STOCK: "Qoldiq",
    KIND_PRICE: "Narxlar",
}

#: Varaq nomini turga aylantirish (registrga befarq).
_SHEET_ALIASES: dict[str, str] = {}
for _kind, _titles in (
    (KIND_PRODUCT, ("tovarlar", "tovar", "mahsulotlar", "katalog", "products", "product")),
    (KIND_STOCK, ("qoldiq", "ombor", "qoldiqlar", "stock", "stocks", "ostatka")),
    (KIND_PRICE, ("narxlar", "narx", "price", "prices", "narxlari")),
):
    for _alias in _titles:
        _SHEET_ALIASES[_alias] = _kind

#: Bitta varaqda qatorlar chegarasi — 20 MB Excel millionlab qator bo'lishi mumkin; import bitta tranzaksiyada,
#: shuning uchun ochiq chegara xotirani va vaqtni himoyasiz qoldirardi.
MAX_ROWS = 20_000

#: Har turning ustunlari: (kalit, sarlavha, kenglik, izoh). Sarlavha — shablon va import mos keladigan yagona manba.
COLUMNS: dict[str, list[tuple[str, str, int, str]]] = {
    KIND_PRODUCT: [
        ("name", "Nomi *", 40, "Tovar nomi (majburiy)"),
        ("external_id", "1C kodi", 16, "Mavjud tovarni yangilash uchun kalit; bo'sh — yangi tovar"),
        ("barcode", "Shtrix-kod", 18, "Asosiy shtrix-kod (kalit: 1C kodi bo'lmasa)"),
        ("sku", "SKU", 14, "Ichki artikul (ixtiyoriy)"),
        ("category", "Kategoriya", 22, "Kategoriya nomi yoki 1C kodi"),
        ("brand", "Brend", 18, "Brend nomi yoki 1C kodi"),
        ("unit", "Birlik", 10, "dona / kg / l (standart: dona)"),
        ("vat_rate", "QQS %", 8, "0 / 12 / 15"),
        ("cost_price", "Tannarx", 14, "Bir dona tannarxi (so'm)"),
        ("min_stock", "Min qoldiq", 12, "Kam qoldiq ogohlantirishi uchun"),
        ("mxik_code", "IKPU", 20, "17 raqamli IKPU (MXIK) kodi"),
        ("package_code", "Fiskal o'ram", 18, "O'ram kodi (ixtiyoriy)"),
        ("gtin", "GTIN", 16, "Markirovka uchun GTIN (ixtiyoriy)"),
        ("is_marked", "Markirovka", 12, "ha / yo'q — markirovkali tovar"),
        ("is_weighted", "Tortma", 10, "ha / yo'q — kg bilan sotiladi"),
        ("is_active", "Faol", 8, "ha / yo'q (standart: ha)"),
        # Tovar tavsiflari (apps/product/specs.py) — ixtiyoriy ustunlar, sarlavhasi shu yerdan
        *[(f.name, f.label + (f" ({f.unit})" if f.unit else ""), 16,
           ("ha / yo'q" if f.kind == "bool" else (f.hint or "ixtiyoriy"))) for f in product_specs.FIELDS],
    ],
    KIND_STOCK: [
        ("external_id", "1C kodi", 16, "«Tovarlar» varag'idagi 1C kodi (yoki shtrix-kod)"),
        ("barcode", "Shtrix-kod", 18, "1C kodi bo'lmasa — shtrix-kod"),
        ("warehouse", "Ombor", 22, "Ombor nomi yoki 1C kodi; bo'sh — asosiy ombor"),
        ("quantity", "Miqdor *", 12, "Kirim miqdori (musbat son)"),
        ("cost_price", "Tannarx", 14, "Bir dona tannarxi — partiya (FIFO) uchun"),
        ("expiry_date", "Yaroqlilik", 14, "YYYY-MM-DD yoki DD.MM.YYYY"),
        ("note", "Izoh", 26, "Ixtiyoriy"),
    ],
    KIND_PRICE: [
        ("external_id", "1C kodi", 16, "«Tovarlar» varag'idagi 1C kodi (yoki shtrix-kod)"),
        ("barcode", "Shtrix-kod", 18, "1C kodi bo'lmasa — shtrix-kod"),
        ("branch", "Filial", 22, "Bo'sh — kompaniya narxi (hamma filialga)"),
        ("price", "Narx *", 14, "Sotuv narxi (so'm)"),
    ],
}

#: Har turning izoh qatorlari — shablondagi 2-qator. Yuklashda o'tkazib yuboriladi (xato sanalmaydi).
_HINTS: dict[str, set[str]] = {
    kind: {hint for _, _, _, hint in cols} for kind, cols in COLUMNS.items()
}


@dataclass
class ImportRow:
    """Bitta qator natijasi — xato hisoboti shundan yasaladi."""
    line: int                     # Excel qator raqami (sarlavha 1 — birinchi ma'lumot 2)
    action: str = ""              # created | updated | skipped
    name: str = ""
    error: str = ""
    sheet: str = ""               # varaq nomi («Tovarlar» / «Qoldiq» / «Narxlar»)


@dataclass
class ImportResult:
    created: int = 0
    updated: int = 0
    skipped: int = 0
    failed: int = 0
    rows: list[ImportRow] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    #: O'qib bo'lmadi / butunlay to'xtadi — sahifaga ko'rsatiladigan sabab (qator xatosi emas).
    fatal: str = ""
    #: Varaq bo'yicha sanoqlar: {"Tovarlar": {"created": 3, "updated": 1, "failed": 0, "total": 4}, ...}
    sheets: dict[str, dict[str, int]] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.failed == 0

    @property
    def errors(self) -> list[ImportRow]:
        return [r for r in self.rows if r.error]

    @property
    def touched(self) -> int:
        return self.created + self.updated


@dataclass
class _Sheet:
    """O'qilgan varaq: turi, nomi, sarlavhalar va (qator raqami, qiymatlar) ro'yxati."""
    kind: str
    title: str
    header: list[str]
    rows: list[tuple[int, dict[str, object]]]


# ------------------------------------------------------------------ yordamchilar

def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def _dec(value) -> Optional[Decimal]:
    text = _text(value).replace(" ", "").replace("\u00a0", "").replace(",", ".")
    if not text:
        return None
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def _flag(value, default: bool = False) -> bool:
    text = _text(value).lower()
    if not text:
        return default
    return text in ("ha", "yes", "1", "true", "da", "faol", "+")


def _date(value) -> Optional[date]:
    if isinstance(value, (datetime, date)):
        return value.date() if isinstance(value, datetime) else value
    text = _text(value)
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%Y.%m.%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _norm_code(value) -> str:
    """Kodni solishtirish uchun: bo'sh joylar olib tashlanadi."""
    return _text(value).replace(" ", "")


def _norm_name(value: str) -> str:
    """Nomni solishtirish uchun: registr, bo'sh joy va qo'shimcha belgilarsiz («Narx lar» → «narxlar»)."""
    return "".join(_text(value).lower().replace("'", "").replace("`", "").split())


async def _owned_by_other(session: AsyncSession, company_id: Optional[int],
                          external_id: str, barcode: str) -> Optional[str]:
    """`external_id`/`barcode` GLOBAL unikal (kompaniya bo'yicha emas — baza shunday). Boshqa kompaniya
    egallagan kod bo'lsa aniq sabab qaytaradi — aks holda INSERT `IntegrityError` berib, butun import
    tushunarsiz xato bilan yiqilardi."""
    from apps.product.models import ProductBarcode

    if external_id:
        owner = (await session.execute(
            select(Product.company_id).where(Product.external_id == external_id,
                                             Product.deleted_at.is_(None))
        )).scalar_one_or_none()
        if owner is not None and owner != company_id:
            return f"«1C kodi» {external_id} boshqa kompaniya tovarida band"
    if barcode:
        holder = (await session.execute(
            select(Product.company_id).join(
                ProductBarcode, ProductBarcode.product_id == Product.id)
            .where(ProductBarcode.barcode == barcode))).scalar_one_or_none()
        if holder is not None and holder != company_id:
            return f"«Shtrix-kod» {barcode} boshqa kompaniya tovarida band"
    return None


# ------------------------------------------------------------------ shablon

def template_bytes(kind: Optional[str] = None) -> bytes:
    """Shablon. `kind` berilmasa — BITTA fayl, uch varaq (Tovarlar / Qoldiq / Narxlar).

    Har varaqda: sarlavha (qalin) 1-qator, izoh (kulrang) 2-qator, `NAMUNA` 3-qator — admin o'chirib tashlaydi.
    Namuna ataylab `NAMUNA` prefiksi bilan: yuklansa o'tkazib yuboriladi, xato bermaydi.
    """
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    kinds = [kind] if kind in KINDS else list(ORDER)
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="0D7490")
    for position, current in enumerate(kinds):
        ws = wb.active if position == 0 else wb.create_sheet()
        ws.title = SHEET_TITLES[current] if len(kinds) > 1 else KINDS[current][:31]
        cols = COLUMNS[current]
        for i, (_, title, width, hint) in enumerate(cols, start=1):
            cell = ws.cell(row=1, column=i, value=title)
            cell.font = head_font
            cell.fill = head_fill
            cell.alignment = Alignment(vertical="center", horizontal="center", wrap_text=True)
            ws.column_dimensions[get_column_letter(i)].width = max(10, width)
            note = ws.cell(row=2, column=i, value=hint)
            note.font = Font(italic=True, size=9, color="6B7780")
            note.alignment = Alignment(wrap_text=True, vertical="top")
        ws.row_dimensions[2].height = 26
        ws.freeze_panes = "A3"
        sample = _sample_row(current)
        if sample:
            for i, value in enumerate(sample, start=1):
                ws.cell(row=3, column=i, value=value)
        ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}1"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _sample_row(kind: str) -> list:
    if kind == KIND_PRODUCT:
        row = ["NAMUNA — o'chirib tashlang", "NAM-001", "4780000000001", "SKU-1", "Ichimliklar", "",
               "dona", 12, 9000, 5, "", "", "", "yo'q", "yo'q", "ha"]
        # tavsif ustunlari bo'sh (namuna qatori baribir o'tkazib yuboriladi)
        return row + [""] * (len(COLUMNS[KIND_PRODUCT]) - len(row))
    if kind == KIND_STOCK:
        return ["NAMUNA-001", "", "Asosiy ombor", 10, 9000, "", "namuna — o'chirib tashlang"]
    return ["NAMUNA-001", "", "", 12000]


# ------------------------------------------------------------------ o'qish

def detect_kind(title: str, header: list[str], fallback: Optional[str] = None) -> Optional[str]:
    """Varaqning turi: avval NOMIDAN, keyin sarlavhalardan (nom tanilmagan fayl ham ishlasin)."""
    by_name = _SHEET_ALIASES.get(_norm_name(title))
    if by_name:
        return by_name
    if fallback in KINDS:
        return fallback
    best, score = None, 0
    for kind, cols in COLUMNS.items():
        titles = {t for _, t, _, _ in cols}
        hit = len(titles & set(header))
        if hit > score:
            best, score = kind, hit
    return best if score >= 2 else None


def _is_hint_row(kind: str, row: tuple) -> bool:
    """Shablondagi izoh qatori (2-qator) — yuklashda o'tkaziladi, xato sanalmaydi.

    Izohlar ro'yxati shu varaqning o'z izohlaridan; qator TO'LIQ izohlardan iborat bo'lsa — izoh qatori.
    Kamida 2 ta ustun mos kelsin (bitta so'z tasodifan mos kelishi mumkin — masalan sarlavha).
    """
    hints = _HINTS[kind]
    values = [_text(v) for v in row if v not in (None, "")]
    if not values:
        return False
    hits = sum(1 for v in values if v in hints)
    return hits >= 2 and hits == len(values)


def read_workbook(data: bytes) -> list[_Sheet]:
    """Excel baytlarini varaqlarga ajratadi. Har varaq: turi, sarlavhalar va (qator, qiymatlar) ro'yxati.

    Izoh qatori (`_is_hint_row`) va bo'sh qatorlar o'tkaziladi; `MAX_ROWS` — varaq boshiga chegara.
    """
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    try:
        sheets: list[_Sheet] = []
        for ws in wb.worksheets:
            title = _text(ws.title)
            header: list[str] = []
            raw_rows: list[tuple[int, tuple]] = []
            for index, row in enumerate(ws.iter_rows(values_only=True), start=1):
                if index == 1:
                    header = [_text(v) for v in row]
                    continue
                if not any(v not in (None, "") for v in row):
                    continue                              # bo'sh qator — o'tkaziladi
                raw_rows.append((index, row))
            kind = detect_kind(title, header)
            if kind is None:
                continue                                  # tanilmagan varaq — o'tkaziladi
            # Izoh qatori — faqat 2-qator bo'lsa (shablondan) va mazmuni izohlarga mos bo'lsa
            if raw_rows and raw_rows[0][0] == 2 and _is_hint_row(kind, raw_rows[0][1]):
                raw_rows = raw_rows[1:]
            if len(raw_rows) > MAX_ROWS:
                raise ValueError(f"«{title}» varag'ida {MAX_ROWS} qatordan ko'p — bo'lib yuklang")
            rows: list[tuple[int, dict[str, object]]] = []
            for line, row in raw_rows:
                values: dict[str, object] = {}
                for col, value in zip(header, row):
                    values[col] = value
                rows.append((line, values))
            sheets.append(_Sheet(kind=kind, title=title, header=header, rows=rows))
        if not sheets:
            raise ValueError(
                "Faylda tanilgan varaq yo'q — shablonni yuklab oling "
                "(varaqlar: " + ", ".join(SHEET_TITLES[k] for k in ORDER) + ")")
        # Takror varaq (masalan ikki marta «Qoldiq») — qo'shiladi, tartib bilan bajariladi
        return sheets
    finally:
        wb.close()                                        # xato bo'lsa ham fayl tutqichi bo'shatiladi


def read_rows(data: bytes) -> tuple[list[tuple[int, dict[str, object]]], list[str]]:
    """Bitta varaqning qatorlari (eski API — bir varaqli fayl uchun). Qaytadi: (qatorlar, sarlavhalar)."""
    sheets = read_workbook(data)
    first = sheets[0]
    return first.rows, first.header


def map_row(kind: str, values: dict[str, object]) -> dict[str, object]:
    """Sarlavha nomlarini kalitlarga aylantiradi (`Nomi *` → `name`)."""
    lookup = {title: key for key, title, _, _ in COLUMNS[kind]}
    out = {}
    for title, value in values.items():
        key = lookup.get(_text(title))
        if key:
            out[key] = value
    return out


# ------------------------------------------------------------------ tovar / qoldiq / narx

async def _resolve_category(session: AsyncSession, company_id: Optional[int], value: str) -> Optional[int]:
    if not value:
        return None
    q = select(Category.id).where(Category.deleted_at.is_(None))
    if company_id is not None:
        q = q.where(Category.company_id == company_id)
    both = q.where((Category.name == value) | (Category.external_id == value) | (Category.code == value))
    return (await session.execute(both.limit(1))).scalar_one_or_none()


async def _resolve_brand(session: AsyncSession, company_id: Optional[int], value: str) -> Optional[int]:
    if not value:
        return None
    q = select(Brand.id).where(Brand.deleted_at.is_(None))
    if company_id is not None:
        q = q.where(Brand.company_id == company_id)
    both = q.where((Brand.name == value) | (Brand.external_id == value))
    return (await session.execute(both.limit(1))).scalar_one_or_none()


async def _find_product(session: AsyncSession, company_id: Optional[int], external_id: str,
                        barcode: str) -> Optional[Product]:
    """Kalit: 1C kodi → shtrix-kod. Faqat shu kompaniyaniki."""
    base = select(Product).where(Product.deleted_at.is_(None))
    if company_id is not None:
        base = base.where(Product.company_id == company_id)
    if external_id:
        found = (await session.execute(base.where(Product.external_id == external_id))).scalars().first()
        if found is not None:
            return found
    if barcode:
        from apps.product.models import ProductBarcode
        ids = select(ProductBarcode.product_id).where(ProductBarcode.barcode == barcode)
        found = (await session.execute(base.where(Product.id.in_(ids)))).scalars().first()
        if found is not None:
            return found
    return None


async def _apply_product(session: AsyncSession, company_id: Optional[int], row: dict[str, object]
                         ) -> tuple[str, str]:
    """Bitta tovar qatori: bor bo'lsa yangilaydi, yo'q bo'lsa yaratadi. Qaytadi (action, name)."""
    from apps.product.models import ProductBarcode

    name = _text(row.get("name"))
    ext = _norm_code(row.get("external_id"))
    barcode = _norm_code(row.get("barcode"))
    if not name and not ext and not barcode:
        raise ValueError("«Nomi» yoki «1C kodi» yoki «Shtrix-kod» kerak")
    product = await _find_product(session, company_id, ext, barcode)
    action = "updated" if product is not None else "created"
    if product is None:
        blocked = await _owned_by_other(session, company_id, ext, barcode)
        if blocked:
            raise ValueError(blocked)
        if not name:
            raise ValueError("Yangi tovar uchun «Nomi» majburiy")
        product = Product(name=name[:255], company_id=company_id, unit="dona")
        session.add(product)
        await session.flush()
    elif name:
        product.name = name[:255]
    if ext:
        product.external_id = ext[:100]
    if _text(row.get("sku")):
        product.sku = _text(row.get("sku"))[:100]
    if _text(row.get("unit")):
        product.unit = _text(row.get("unit"))[:20]
    if _dec(row.get("vat_rate")) is not None:
        product.vat_rate = _dec(row.get("vat_rate"))
    if _dec(row.get("cost_price")) is not None:
        product.cost_price = _dec(row.get("cost_price"))
    if _dec(row.get("min_stock")) is not None:
        product.min_stock = _dec(row.get("min_stock"))
    if _text(row.get("mxik_code")):
        product.mxik_code = _text(row.get("mxik_code"))[:30]
    if _text(row.get("package_code")):
        product.package_code = _text(row.get("package_code"))[:30]
    if _text(row.get("gtin")):
        product.gtin = _text(row.get("gtin"))[:30]
    for key in ("is_marked", "is_weighted"):
        if _text(row.get(key)):
            setattr(product, key, _flag(row.get(key)))
    if _text(row.get("is_active")):
        product.is_active = _flag(row.get("is_active"), default=True)
    # Tavsiflar (o'lcham, material, kafolat …): faqat to'ldirilganlari; yaroqsizi jimgina tashlanadi
    spec_raw = {name: row.get(name) for name in product_specs.BY_NAME
                if row.get(name) not in (None, "")}
    if spec_raw:
        product_specs.apply(product, product_specs.normalize(spec_raw, strict=False))
    if _text(row.get("category")):
        cid = await _resolve_category(session, company_id, _text(row.get("category")))
        if cid is None:
            raise ValueError(f"Kategoriya topilmadi: {_text(row.get('category'))}")
        product.category_id = cid
    if _text(row.get("brand")):
        bid = await _resolve_brand(session, company_id, _text(row.get("brand")))
        if bid is None:
            raise ValueError(f"Brend topilmadi: {_text(row.get('brand'))}")
        product.brand_id = bid
    if barcode:
        holder = (await session.execute(
            select(ProductBarcode.product_id).where(ProductBarcode.barcode == barcode)
        )).scalar_one_or_none()
        if holder is None:
            session.add(ProductBarcode(product_id=product.id, barcode=barcode))
        elif holder != product.id:
            raise ValueError(f"«Shtrix-kod» {barcode} allaqachon boshqa tovarga biriktirilgan")
    return action, product.name


async def _apply_stock(session: AsyncSession, company_id: Optional[int], row: dict[str, object],
                       *, username: str) -> tuple[str, str]:
    """Bitta qoldiq qatori: `apply_stock_change(INCOME)`. Faqat 1C o'chiq kompaniyada."""
    from apps.sync import gate
    from apps.warehouse import lots as lot_svc
    from apps.warehouse.services import apply_stock_change

    if await gate.is_enabled(session, company_id):
        raise ValueError("1C yoqilgan — qoldiq 1C dan keladi, bu varaq o'tkazib yuborildi")
    ext = _norm_code(row.get("external_id"))
    barcode = _norm_code(row.get("barcode"))
    product = await _find_product(session, company_id, ext, barcode)
    if product is None:
        raise ValueError("Tovar topilmadi — avval «Tovarlar» varag'ida shu kalit bilan qator bo'lsin")
    qty = _dec(row.get("quantity"))
    if qty is None or qty <= 0:
        raise ValueError("«Miqdor» musbat son bo'lishi kerak")
    wh_value = _text(row.get("warehouse"))
    wq = select(Warehouse).where(Warehouse.deleted_at.is_(None))
    if company_id is not None:
        wq = wq.where(Warehouse.company_id == company_id)
    if wh_value:
        wh = (await session.execute(
            wq.where((Warehouse.name == wh_value) | (Warehouse.external_id == wh_value)).limit(1)
        )).scalars().first()
        if wh is None:
            raise ValueError(f"Ombor topilmadi: {wh_value}")
    else:
        wh = (await session.execute(wq.order_by(Warehouse.is_main.desc(), Warehouse.id))).scalars().first()
        if wh is None:
            raise ValueError("Ombor yo'q — avval ombor yarating")
    lot_svc.forget_enabled(session)
    await apply_stock_change(
        session, product_id=product.id, warehouse_id=wh.id, delta=qty,
        movement_type=MovementType.INCOME, document_type="IMPORT",
        note=_text(row.get("note")) or f"Excel import: {username}",
        lot_cost=_dec(row.get("cost_price")), lot_expiry=_date(row.get("expiry_date")),
    )
    return "created", f"{product.name} · +{qty:g} ({wh.name})"


async def _apply_price(session: AsyncSession, company_id: Optional[int], row: dict[str, object],
                       branches: dict[str, int]) -> tuple[str, str]:
    """Bitta narx qatori: `apps.currency.prices.apply` (so'mdagi narx, valyuta ustunlari tozalanadi)."""
    from sqlalchemy import and_

    from apps.currency import prices as price_svc

    ext = _norm_code(row.get("external_id"))
    barcode = _norm_code(row.get("barcode"))
    product = await _find_product(session, company_id, ext, barcode)
    if product is None:
        raise ValueError("Tovar topilmadi — avval «Tovarlar» varag'ida shu kalit bilan qator bo'lsin")
    value = _dec(row.get("price"))
    if value is None or value < 0:
        raise ValueError("«Narx» musbat son bo'lishi kerak")
    branch_value = _text(row.get("branch"))
    branch_id = None
    if branch_value:
        branch_id = branches.get(branch_value)
        if branch_id is None:
            raise ValueError(f"Filial topilmadi: {branch_value}")
    # Qator kaliti: (tovar, filial, kompaniya). FILIAL NARXIDA HAM `company_id` yoziladi (model izohi:
    # «filial narxida ham filial kompaniyasi yoziladi») — admin formasidagi yo'l bilan bir xil.
    cond = [Price.product_id == product.id,
            Price.branch_id == branch_id if branch_id is not None else Price.branch_id.is_(None),
            Price.company_id.is_(None) if company_id is None else Price.company_id == company_id]
    row_obj = (await session.execute(select(Price).where(and_(*cond)))).scalars().first()
    action = "updated" if row_obj is not None else "created"
    if row_obj is None:
        row_obj = Price(product_id=product.id, branch_id=branch_id,
                        company_id=company_id, price=value)
        session.add(row_obj)
    price_svc.apply(row_obj, None, price=value)
    label = "kompaniya" if branch_id is None else branch_value
    return action, f"{product.name} · {value:g} ({label})"


async def _branches(session: AsyncSession, company_id: Optional[int]) -> dict[str, int]:
    """Filiallar xaritasi (nom yoki 1C kodi bo'yicha) — narx varag'i uchun."""
    from apps.branch.models import Branch

    bq = select(Branch.id, Branch.name, Branch.external_id).where(Branch.deleted_at.is_(None))
    if company_id is not None:
        bq = bq.where(Branch.company_id == company_id)
    out: dict[str, int] = {}
    for bid, bname, bext in (await session.execute(bq)).all():
        if bname:
            out[str(bname)] = bid
        if bext:
            out[str(bext)] = bid
    return out


# ------------------------------------------------------------------ bajarish (oqim)

#: Necha qatorda bir marta progress hodisasi yuboriladi.
PROGRESS_STEP = 25


async def iter_import(session: AsyncSession, data: bytes, *, company_id: Optional[int],
                      username: str = "", only_kind: Optional[str] = None,
                      commit: bool = False) -> AsyncIterator[dict]:
    """Faylni o'qiydi va varaq-varaq qo'llaydi — har bosqichda hodisa beradi (`text/event-stream` uchun).

    Hodisalar:
      * `{"type": "start", "sheets": [{"kind","title","rows"}]}` — nima topildi;
      * `{"type": "sheet", "kind","title","total"}` — varaq boshlandi;
      * `{"type": "progress", "kind","done","total","created","updated","failed"}`;
      * `{"type": "sheet_done", "kind","title","created","updated","failed","skipped"}`;
      * `{"type": "done", "result": ImportResult, "report_b64": str|None}` — yakuniy.

    **Qisman muvaffaqiyat**: muammoli qator tashlab ketiladi, qolganlari yoziladi. Faqat kutilmagan (baza)
    xato butun ishni qaytaradi. `commit=True` — oxirida o'zi commit qiladi (oqim yo'li).
    """
    result = ImportResult()
    try:
        all_sheets = read_workbook(data)
    except ValueError as e:
        yield {"type": "done", "result": result, "fatal": str(e)}
        return
    except Exception as e:  # noqa: BLE001 — buzilgan Excel (zip/xml xatosi) — tushunarli xabar
        yield {"type": "done", "result": result,
               "fatal": f"Faylni o'qib bo'lmadi: {str(e)[:160]}. Excel (.xlsx) faylini yuklang."}
        return

    if only_kind in KINDS:
        all_sheets = [_replace_kind(sheet, only_kind) for sheet in all_sheets]

    # Varaqlar tartibi: tovarlar → qoldiq → narxlar (qoldiq/narx tovarga bog'lanadi)
    all_sheets.sort(key=lambda s: ORDER.index(s.kind))
    if not any(sheet.rows for sheet in all_sheets):
        yield {"type": "done", "result": result, "fatal": "Faylda ma'lumot qatori yo'q"}
        return

    yield {"type": "start",
           "sheets": [{"kind": s.kind, "title": s.title, "rows": len(s.rows)} for s in all_sheets]}

    branches = await _branches(session, company_id) if any(
        s.kind == KIND_PRICE for s in all_sheets) else {}
    # 1C darvozasi — bir marta o'qiladi (qoldiq varaq'i bor bo'lsa)
    stock_allowed = True
    if any(s.kind == KIND_STOCK and s.rows for s in all_sheets):
        from apps.sync import gate
        stock_allowed = not await gate.is_enabled(session, company_id)
        if not stock_allowed:
            result.warnings.append(
                "1C yoqilgan — «Qoldiq» varag'i o'tkazib yuborildi (qoldiq 1C dan keladi)")

    seen_ext: dict[str, int] = {}
    seen_bar: dict[str, int] = {}

    try:
        for sheet in all_sheets:
            if not sheet.rows:
                continue
            result.sheets[sheet.title] = {"created": 0, "updated": 0, "failed": 0,
                                          "skipped": 0, "total": len(sheet.rows)}
            stats = result.sheets[sheet.title]
            yield {"type": "sheet", "kind": sheet.kind, "title": sheet.title,
                   "total": len(sheet.rows)}
            if sheet.kind == KIND_STOCK and not stock_allowed:
                for line, raw in sheet.rows:
                    mapped = map_row(sheet.kind, raw)
                    name = _text(mapped.get("name") or mapped.get("external_id") or "")
                    if _is_sample(name):
                        result.skipped += 1
                        stats["skipped"] += 1
                        result.rows.append(ImportRow(line=line, action="skipped", name=name,
                                                     sheet=sheet.title))
                        continue
                    result.rows.append(ImportRow(
                        line=line, name=name, sheet=sheet.title,
                        error="1C yoqilgan — qoldiq 1C dan keladi, bu qator o'tkazildi"))
                    result.failed += 1
                    stats["failed"] += 1
                yield {"type": "sheet_done", "kind": sheet.kind, "title": sheet.title,
                       **{k: stats[k] for k in ("created", "updated", "failed", "skipped")}}
                continue

            for position, (line, raw) in enumerate(sheet.rows, start=1):
                mapped = map_row(sheet.kind, raw)
                name_hint = _text(mapped.get("name") or mapped.get("external_id") or "")
                if _is_sample(name_hint):
                    result.skipped += 1
                    stats["skipped"] += 1
                    result.rows.append(ImportRow(line=line, action="skipped", name=name_hint,
                                                 sheet=sheet.title))
                    continue
                entry = ImportRow(line=line, name=_text(mapped.get("name")) or name_hint,
                                  sheet=sheet.title)
                ext_key = _norm_code(mapped.get("external_id"))
                bar_key = _norm_code(mapped.get("barcode"))
                if sheet.kind == KIND_PRODUCT:
                    if ext_key and ext_key in seen_ext:
                        entry.error = f"«1C kodi» {ext_key} faylda {seen_ext[ext_key]}-qatorda ham bor"
                    elif bar_key and bar_key in seen_bar:
                        entry.error = f"«Shtrix-kod» {bar_key} faylda {seen_bar[bar_key]}-qatorda ham bor"
                if entry.error:
                    result.failed += 1
                    stats["failed"] += 1
                    result.rows.append(entry)
                    continue
                if sheet.kind == KIND_PRODUCT:
                    if ext_key:
                        seen_ext.setdefault(ext_key, line)
                    if bar_key:
                        seen_bar.setdefault(bar_key, line)
                try:
                    async with session.begin_nested():
                        if sheet.kind == KIND_STOCK:
                            action, label = await _apply_stock(session, company_id, mapped,
                                                               username=username)
                        elif sheet.kind == KIND_PRICE:
                            action, label = await _apply_price(session, company_id, mapped, branches)
                        else:
                            action, label = await _apply_product(session, company_id, mapped)
                    entry.action, entry.name = action, label
                    if action == "created":
                        result.created += 1
                        stats["created"] += 1
                    else:
                        result.updated += 1
                        stats["updated"] += 1
                except ValueError as e:
                    entry.error = str(e)
                    result.failed += 1
                    stats["failed"] += 1
                except Exception as e:  # noqa: BLE001 — bitta qator butun importni to'xtatmasin
                    entry.error = f"{type(e).__name__}: {str(e)[:160]}"
                    result.failed += 1
                    stats["failed"] += 1
                result.rows.append(entry)
                if position % PROGRESS_STEP == 0:
                    yield {"type": "progress", "kind": sheet.kind, "title": sheet.title,
                           "done": position, "total": len(sheet.rows),
                           "created": stats["created"], "updated": stats["updated"],
                           "failed": stats["failed"]}
            yield {"type": "sheet_done", "kind": sheet.kind, "title": sheet.title,
                   **{k: stats[k] for k in ("created", "updated", "failed", "skipped")}}
    except Exception as e:  # noqa: BLE001 — kutilmagan (baza) xatosi: hech narsa yarim qolmasin
        await session.rollback()
        yield {"type": "done", "result": result,
               "fatal": f"Import to'xtatildi: {type(e).__name__}: {str(e)[:160]}"}
        return

    if commit:
        try:
            await session.commit()
        except Exception as e:  # noqa: BLE001
            await session.rollback()
            yield {"type": "done", "result": result,
                   "fatal": f"Saqlanmadi: {type(e).__name__}: {str(e)[:160]}"}
            return
    report = None
    if result.errors or result.failed:
        report = base64.b64encode(report_bytes(result)).decode("ascii")
    yield {"type": "done", "result": result, "report_b64": report}


def _replace_kind(sheet: _Sheet, kind: str) -> _Sheet:
    """Eski xatti-harakat (`kind` parametri): bir varaqli faylni shu tur sifatida o'qish."""
    return _Sheet(kind=kind, title=sheet.title, header=sheet.header, rows=sheet.rows)


def _is_sample(name: str) -> bool:
    return name.upper().startswith("NAMUNA")


async def import_file(session: AsyncSession, data: bytes, *, kind: str, company_id: Optional[int],
                      username: str = "") -> ImportResult:
    """Bitta turni qo'llaydi (eski API; commit qilmaydi — chaqiruvchi qaror qiladi)."""
    result = ImportResult()
    async for event in iter_import(session, data, company_id=company_id, username=username,
                                   only_kind=kind, commit=False):
        if event.get("type") == "done":
            if event.get("fatal"):
                result = event.get("result") or result
                result.fatal = event["fatal"]
                result.warnings.append(event["fatal"])
            else:
                result = event.get("result") or result
    return result


async def import_workbook(session: AsyncSession, data: bytes, *, company_id: Optional[int],
                          username: str = "", commit: bool = True) -> ImportResult:
    """Butun faylni (uch varaq) qo'llaydi. `commit=True` — oxirida o'zi commit qiladi."""
    result = ImportResult()
    async for event in iter_import(session, data, company_id=company_id, username=username,
                                   commit=commit):
        if event.get("type") == "done":
            if event.get("fatal"):
                result = event.get("result") or result
                result.fatal = event["fatal"]
                result.warnings.append(event["fatal"])
            else:
                result = event.get("result") or result
    return result


def report_bytes(result: ImportResult) -> bytes:
    """Xato hisoboti: `Varaq | Qator | Amal | Tovar | Xato` — faqat muammoli va o'tkazilgan qatorlar."""
    from apps.retail_admin.table_export import build_workbook

    header = ["Varaq", "Qator", "Amal", "Tovar", "Xato"]
    labels = {"created": "qo'shildi", "updated": "yangilandi", "skipped": "o'tkazildi", "": "xato"}
    rows = []
    for row in result.rows:
        if row.error or row.action == "skipped":
            rows.append([row.sheet, row.line, labels.get(row.action, row.action), row.name,
                         row.error])
    if not rows:
        rows.append(["—", "—", "—", "—", "Muammoli qator yo'q"])
    return build_workbook(header, rows, sheet="Xatolar")
