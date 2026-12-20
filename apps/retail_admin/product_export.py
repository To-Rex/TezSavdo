"""Tovarlarni Excel'ga (xlsx) to'liq eksport qilish — admin panelning Tovarlar sahifasi.

Bitta kitob, to'rt varaq:
- «Tovarlar» — har tovar bir qator, hamma maydoni bilan: kodlar (1C, SKU, GTIN, shtrix-kodlar), kategoriya,
  brend, o'lchov, QQS, tannarx, narxlar (umumiy + har filial o'z ustunida), IKPU (MXIK) va holati, o'ram kodi,
  belgilar, tarozi PLU, qoldiqlar (jami + har ombor o'z ustunida), yaratilgan / yangilangan vaqti;
- «Shtrix-kodlar» — har kod bir qator;
- «Narxlar» — har narx qatori (daraja: umumiy / filial);
- «Qoldiqlar» — har ombor-tovar juftligi.

Raqamlar Excel'da raqam bo'lib tushadi (yig'indi olinadi), kodlar (shtrix-kod, IKPU, 1C kodi) matn —
bosh nollar va 17 raqamli IKPU buzilmaydi. `write_only` rejim: 50 ming qatorda ham xotira kam.
Hech narsa o'zgarmaydi — faqat o'qish."""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from apps.mxik.fill import bad_mxik_reason, is_bad_mxik

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@dataclass
class ExportProduct:
    """Bir tovar, eksport uchun yig'ilgan hamma narsasi bilan."""
    id: int
    name: str
    external_id: str = ""
    sku: str = ""
    category: str = ""
    category_code: str = ""
    brand: str = ""
    unit: str = ""
    vat_rate: Decimal | None = None
    cost_price: Decimal | None = None
    company_price: Decimal | None = None
    branch_prices: dict[int, Decimal] = field(default_factory=dict)   # filial id → narx
    barcodes: list[str] = field(default_factory=list)
    gtin: str = ""
    mxik_code: str = ""
    package_code: str = ""
    is_marked: bool = False
    is_weighted: bool = False
    is_active: bool = True
    allow_negative: bool = False
    scale_plu: int | None = None
    stocks: dict[int, Decimal] = field(default_factory=dict)          # ombor id → qoldiq
    expiry_end: date | None = None                                   # eng yaqin yaroqlilik tugash sanasi
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def stock_total(self) -> Decimal | None:
        return sum(self.stocks.values(), Decimal(0)) if self.stocks else None


@dataclass
class ExportData:
    products: list[ExportProduct]
    branches: list[tuple[int, str]]                 # narx ustunlari: (id, nom), tartibda
    warehouses: list[tuple[int, str, str]]          # qoldiq ustunlari: (id, nom, 1C kodi), tartibda
    company: str = ""
    exported_at: datetime | None = None
    filters: str = ""                               # qo'llangan filtrlar (odam o'qiydigan)


def mxik_status(code: str) -> str:
    s = (code or "").strip()
    if not s:
        return "yo'q"
    if is_bad_mxik(s):
        return f"noto'g'ri: {bad_mxik_reason(s)}"
    return "to'g'ri"


def _num(value):
    """Decimal → Excel raqami: butun bo'lsa int, aks holda float; None — bo'sh."""
    if value is None:
        return None
    d = Decimal(str(value))
    return int(d) if d == d.to_integral_value() else float(d)


def _yes(value: bool) -> str:
    return "ha" if value else "yo'q"


def _when(value: datetime | None):
    return value.replace(tzinfo=None, microsecond=0) if value else None


def product_headers(data: ExportData) -> list[str]:
    return (
        ["ID", "Nomi", "1C kodi", "SKU", "Kategoriya", "Kategoriya kodi", "Brend", "O'lchov", "QQS %", "Tannarx",
         "Narx (umumiy)"]
        + [f"Narx: {name}" for _, name in data.branches]
        + ["Shtrix-kodlar", "Asosiy shtrix-kod", "Shtrix-kodlar soni", "GTIN", "IKPU (MXIK)", "IKPU holati", "O'ram kodi",
           "Markirovkali", "Tortiladigan", "Faol", "Qoldiqsiz sotish", "Tarozi PLU", "Qoldiq (jami)"]
        + [f"Qoldiq: {name}" for _, name, _ in data.warehouses]
        + ["Yaroqlilik tugashi", "Yaratilgan", "Yangilangan"]
    )


def product_row(p: ExportProduct, data: ExportData) -> list:
    return (
        [p.id, p.name, p.external_id, p.sku, p.category, p.category_code, p.brand, p.unit, _num(p.vat_rate),
         _num(p.cost_price), _num(p.company_price)]
        + [_num(p.branch_prices.get(bid)) for bid, _ in data.branches]
        + [", ".join(p.barcodes), p.barcodes[0] if p.barcodes else "", len(p.barcodes), p.gtin, p.mxik_code,
           mxik_status(p.mxik_code), p.package_code, _yes(p.is_marked), _yes(p.is_weighted), _yes(p.is_active),
           _yes(p.allow_negative), p.scale_plu, _num(p.stock_total)]
        + [_num(p.stocks.get(wid)) for wid, _, _ in data.warehouses]
        + [p.expiry_end.strftime("%Y-%m-%d") if p.expiry_end else "", _when(p.created_at), _when(p.updated_at)]
    )


def build_workbook(data: ExportData) -> bytes:
    """Kitobni xotirada quradi va baytlarini qaytaradi (openpyxl, write_only)."""
    import openpyxl  # noqa: WPS433 — faqat eksportda kerak
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook(write_only=True)
    head_font = Font(bold=True)
    head_fill = PatternFill("solid", fgColor="DCF2E9")

    def sheet(title: str, headers: list[str], widths: list[int], rows):
        ws = wb.create_sheet(title)
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = "A2"
        head = []
        for h in headers:
            c = WriteOnlyCell(ws, value=h)
            c.font = head_font
            c.fill = head_fill
            c.alignment = Alignment(vertical="center")
            head.append(c)
        ws.append(head)
        n = 0
        for row in rows:
            ws.append(row)
            n += 1
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{n + 1}"
        return ws

    headers = product_headers(data)
    widths = [8, 42, 14, 14, 22, 12, 18, 10, 8, 12, 14] + [14] * len(data.branches) \
        + [30, 16, 8, 16, 20, 22, 12, 12, 12, 12, 8, 10, 12] + [14] * len(data.warehouses) + [16, 18, 18]
    sheet("Tovarlar", headers, widths, (product_row(p, data) for p in data.products))

    sheet("Shtrix-kodlar", ["ID", "Nomi", "Shtrix-kod"], [8, 42, 20],
          ([p.id, p.name, b] for p in data.products for b in p.barcodes))

    names = dict(data.branches)
    def price_rows():
        for p in data.products:
            if p.company_price is not None:
                yield [p.id, p.name, "Umumiy", "", _num(p.company_price)]
            for bid, price in sorted(p.branch_prices.items()):
                yield [p.id, p.name, "Filial", names.get(bid, f"#{bid}"), _num(price)]
    sheet("Narxlar", ["ID", "Nomi", "Daraja", "Filial", "Narx"], [8, 42, 10, 22, 14], price_rows())

    wh = {wid: (name, ext) for wid, name, ext in data.warehouses}
    def stock_rows():
        for p in data.products:
            for wid, qty in sorted(p.stocks.items()):
                name, ext = wh.get(wid, (f"#{wid}", ""))
                yield [p.id, p.name, name, ext, _num(qty)]
    sheet("Qoldiqlar", ["ID", "Nomi", "Ombor", "Ombor 1C kodi", "Qoldiq"], [8, 42, 24, 14, 12], stock_rows())

    info = wb.create_sheet("Ma'lumot")
    info.column_dimensions["A"].width = 22
    info.column_dimensions["B"].width = 60
    info.append(["Kompaniya", data.company])
    info.append(["Eksport vaqti", _when(data.exported_at)])
    info.append(["Tovarlar", len(data.products)])
    info.append(["Filtrlar", data.filters or "yo'q (hammasi)"])
    info.append(["Izoh", "Kodlar (shtrix-kod, IKPU, 1C kodi) matn sifatida; narx va qoldiq — raqam. "
                         "Hech narsa o'zgartirilmaydi — faqat o'qish."])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_filename(now: datetime | None = None) -> str:
    now = now or datetime.now()
    return f"tovarlar_{now:%Y-%m-%d_%H%M}.xlsx"
