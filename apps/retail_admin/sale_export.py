"""Sotuvlarni Excel'ga (xlsx) to'liq eksport qilish — admin panelning Sotuvlar sahifasi.

Bitta kitob, yetti varaq:
- «Sotuvlar» — har chek bir qator, hamma narsasi bilan: vaqt (kassa va server), filial, ombor, sotuv nuqtasi,
  kassa qutisi, kassir, mijoz, holat, summa / chegirma / aksiya, naqd olingan va qaytim, to'lov turlari bo'yicha
  summalar (naqd, karta, o'tkazma, bonus, qarz, boshqa), satrlar va birliklar soni, qaytarishlar, fiskal chek
  (holat, raqam, terminal, belgi, vaqt, QR, modul javobi), markirovka kodlari soni, 1C, bekor qilish, tahrir;
- «Satrlar» — har chek satri (tovar, miqdor, narx, chegirma, aksiya, summa);
- «To'lovlar» — har to'lov qatori;
- «Qaytarishlar» va «Qaytarish satrlari» — qaytarish cheklari va satrlari;
- «Markirovka» — chekdagi markirovka (DataMatrix) kodlari;
- «Ma'lumot» — kompaniya, vaqt, soni, jami, filtrlar.

Raqamlar Excel'da raqam (yig'indi olinadi), kodlar matn. `write_only` rejim — yuz ming satrda ham xotira kam.
Hech narsa o'zgarmaydi — faqat o'qish."""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

PAYMENT_LABELS = {"CASH": "Naqd", "CARD": "Karta", "TRANSFER": "O'tkazma", "BONUS": "Bonus", "DEBT": "Qarz", "OTHER": "Boshqa"}
PAYMENT_ORDER = ["CASH", "CARD", "TRANSFER", "BONUS", "DEBT", "OTHER"]
STATUS_LABELS = {"COMPLETED": "Bajarilgan", "PARTIAL_RETURN": "Qisman qaytarilgan", "RETURNED": "Qaytarilgan", "CANCELLED": "Bekor qilingan"}
FISCAL_LABELS = {"NOT_REQUIRED": "Shart emas", "PENDING": "Kutilmoqda", "DONE": "Berilgan", "SUCCESS": "Berilgan", "FAILED": "Rad etilgan"}
# Sotuv manbasi (sales.origin): kassa dasturi yoki 1C tarixiy import
ORIGIN_LABELS = {"POS": "Kassa", "1C": "1C import"}


@dataclass
class ExportItem:
    product_id: int
    product_name: str = ""
    product_external_id: str = ""
    quantity: Decimal | None = None
    price: Decimal | None = None
    discount: Decimal | None = None
    promo_discount: Decimal | None = None
    promotion_name: str = ""
    amount: Decimal | None = None


@dataclass
class ExportPayment:
    type: str
    amount: Decimal | None = None
    status: str = ""
    cashbox: str = ""


@dataclass
class ExportFiscal:
    status: str = ""
    number: str = ""
    terminal: str = ""
    seq: str = ""
    sign: str = ""
    time: str = ""
    qr: str = ""
    response: str = ""
    attempts: int = 0


@dataclass
class ExportReturn:
    id: int
    external_id: str = ""
    returned_at: datetime | None = None
    cashier: str = ""
    total: Decimal | None = None
    discount: Decimal | None = None
    reason: str = ""
    fiscal_status: str = ""
    fiscal_number: str = ""
    synced_to_1c: bool = False
    onec_document_id: str = ""
    items: list[ExportItem] = field(default_factory=list)
    payments: list[ExportPayment] = field(default_factory=list)


@dataclass
class ExportMarking:
    code: str
    gtin: str = ""
    product_name: str = ""
    status: str = ""
    sold_at: datetime | None = None


@dataclass
class ExportSale:
    id: int
    external_id: str
    sold_at: datetime | None = None
    created_at: datetime | None = None
    branch: str = ""
    warehouse: str = ""
    station: str = ""
    cashbox: str = ""
    cashier: str = ""
    customer: str = ""
    customer_phone: str = ""
    status: str = ""
    fiscal_status: str = ""
    origin: str = ""
    total: Decimal | None = None
    discount: Decimal | None = None
    promo_discount: Decimal | None = None
    cash_received: Decimal | None = None
    change_amount: Decimal | None = None
    items: list[ExportItem] = field(default_factory=list)
    payments: list[ExportPayment] = field(default_factory=list)
    returns: list[ExportReturn] = field(default_factory=list)
    fiscal: ExportFiscal | None = None
    marking: list[ExportMarking] = field(default_factory=list)
    synced_to_1c: bool = False
    onec_document_id: str = ""
    cancelled_at: datetime | None = None
    cancelled_by: str = ""
    cancel_reason: str = ""
    removed_at: datetime | None = None
    removed_by: str = ""
    remove_reason: str = ""
    revision: int = 0
    edited_at: datetime | None = None
    edited_by: str = ""

    def paid(self, kind: str) -> Decimal | None:
        """Shu turdagi bajarilgan to'lovlar yig'indisi; yo'q — bo'sh."""
        total = None
        for p in self.payments:
            if p.type == kind and p.status in ("", "COMPLETED") and p.amount is not None:
                total = (total or Decimal(0)) + p.amount
        return total

    @property
    def payments_text(self) -> str:
        return "; ".join(f"{PAYMENT_LABELS.get(p.type, p.type)}: {_plain(p.amount)}" for p in self.payments
                         if p.status in ("", "COMPLETED"))

    @property
    def units(self) -> Decimal:
        return sum((i.quantity or Decimal(0) for i in self.items), Decimal(0))

    @property
    def returned_total(self) -> Decimal | None:
        return sum((r.total or Decimal(0) for r in self.returns), Decimal(0)) if self.returns else None


@dataclass
class ExportData:
    sales: list[ExportSale]
    company: str = ""
    exported_at: datetime | None = None
    filters: str = ""


def _num(value):
    if value is None:
        return None
    d = Decimal(str(value))
    return int(d) if d == d.to_integral_value() else float(d)


def _plain(value) -> str:
    n = _num(value)
    return "" if n is None else str(n)


def _yes(value: bool) -> str:
    return "ha" if value else "yo'q"


def _when(value: datetime | None):
    return value.replace(tzinfo=None, microsecond=0) if value else None


SALE_HEADERS = (
    ["ID", "POS raqami", "Vaqt (kassa)", "Yaratilgan (server)", "Filial", "Ombor", "Sotuv nuqtasi", "Kassa qutisi", "Kassir",
     "Mijoz", "Mijoz telefoni", "Holat", "Holat kodi", "Summa", "Chegirma", "shundan aksiya", "Naqd olingan", "Qaytim"]
    + [PAYMENT_LABELS[k] for k in PAYMENT_ORDER]
    + ["To'lovlar", "Satrlar", "Birliklar", "Qaytarishlar", "Qaytarilgan summa",
       "Fiskal holati", "Fiskal chek №", "Terminal", "Fiskal belgi", "Fiskal vaqt", "QR", "Fiskal javob", "Fiskal urinishlar",
       "Markirovka kodlari", "1C", "1C hujjat", "Bekor qilingan", "Kim bekor qildi", "Bekor sababi",
       "O'chirilgan", "Kim o'chirdi", "O'chirish sababi", "Tahrir №", "Tahrirlangan", "Kim tahrirladi", "Manba"]
)


def sale_row(s: ExportSale) -> list:
    f = s.fiscal or ExportFiscal()
    return (
        [s.id, s.external_id, _when(s.sold_at), _when(s.created_at), s.branch, s.warehouse, s.station, s.cashbox, s.cashier,
         s.customer, s.customer_phone, "O'chirilgan" if s.removed_at else STATUS_LABELS.get(s.status, s.status), s.status, _num(s.total), _num(s.discount),
         _num(s.promo_discount), _num(s.cash_received), _num(s.change_amount)]
        + [_num(s.paid(k)) for k in PAYMENT_ORDER]
        + [s.payments_text, len(s.items), _num(s.units), len(s.returns), _num(s.returned_total),
           FISCAL_LABELS.get(s.fiscal_status, s.fiscal_status), f.seq or f.number, f.terminal, f.sign, f.time, f.qr, f.response,
           f.attempts or None, len(s.marking), _yes(s.synced_to_1c), s.onec_document_id, _when(s.cancelled_at), s.cancelled_by,
           s.cancel_reason, _when(s.removed_at), s.removed_by, s.remove_reason,
           s.revision or None, _when(s.edited_at), s.edited_by,
           ORIGIN_LABELS.get(s.origin, s.origin)]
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
        return n

    widths = [8, 18, 18, 18, 16, 16, 16, 14, 18, 20, 16, 18, 16, 12, 10, 10, 12, 10] + [11] * len(PAYMENT_ORDER) \
        + [30, 8, 10, 10, 14, 14, 14, 16, 16, 16, 40, 40, 8, 10, 6, 16, 18, 16, 30, 18, 16, 30, 8, 18, 16, 10]
    sheet("Sotuvlar", SALE_HEADERS, widths, (sale_row(s) for s in data.sales))

    sheet("Satrlar",
          ["Sotuv ID", "POS raqami", "Vaqt (kassa)", "Tovar ID", "Tovar", "Tovar 1C kodi", "Miqdor", "Narx", "Chegirma", "shundan aksiya", "Aksiya", "Summa"],
          [8, 18, 18, 8, 42, 14, 10, 12, 10, 10, 20, 12],
          ([s.id, s.external_id, _when(s.sold_at), i.product_id, i.product_name, i.product_external_id, _num(i.quantity), _num(i.price),
            _num(i.discount), _num(i.promo_discount), i.promotion_name, _num(i.amount)] for s in data.sales for i in s.items))

    sheet("To'lovlar", ["Sotuv ID", "POS raqami", "Vaqt (kassa)", "Turi", "Turi kodi", "Summa", "Holat", "Kassa qutisi"],
          [8, 18, 18, 12, 10, 12, 12, 16],
          ([s.id, s.external_id, _when(s.sold_at), PAYMENT_LABELS.get(p.type, p.type), p.type, _num(p.amount), p.status, p.cashbox]
           for s in data.sales for p in s.payments))

    sheet("Qaytarishlar",
          ["Qaytarish ID", "POS raqami", "Sotuv ID", "Sotuv POS raqami", "Vaqt", "Kassir", "Summa", "Chegirma", "Sabab", "To'lovlar",
           "Fiskal holati", "Fiskal chek №", "1C", "1C hujjat"],
          [10, 18, 8, 18, 18, 18, 12, 10, 30, 24, 14, 14, 6, 16],
          ([r.id, r.external_id, s.id, s.external_id, _when(r.returned_at), r.cashier, _num(r.total), _num(r.discount), r.reason,
            "; ".join(f"{PAYMENT_LABELS.get(p.type, p.type)}: {_plain(p.amount)}" for p in r.payments),
            FISCAL_LABELS.get(r.fiscal_status, r.fiscal_status), r.fiscal_number, _yes(r.synced_to_1c), r.onec_document_id]
           for s in data.sales for r in s.returns))

    sheet("Qaytarish satrlari",
          ["Qaytarish ID", "POS raqami", "Sotuv ID", "Tovar ID", "Tovar", "Tovar 1C kodi", "Miqdor", "Narx", "Chegirma", "Summa"],
          [10, 18, 8, 8, 42, 14, 10, 12, 10, 12],
          ([r.id, r.external_id, s.id, i.product_id, i.product_name, i.product_external_id, _num(i.quantity), _num(i.price),
            _num(i.discount), _num(i.amount)] for s in data.sales for r in s.returns for i in r.items))

    sheet("Markirovka", ["Sotuv ID", "POS raqami", "Kod", "GTIN", "Tovar", "Holat", "Sotilgan vaqt"],
          [8, 18, 44, 16, 42, 12, 18],
          ([s.id, s.external_id, m.code, m.gtin, m.product_name, m.status, _when(m.sold_at)] for s in data.sales for m in s.marking))

    info = wb.create_sheet("Ma'lumot")
    info.column_dimensions["A"].width = 22
    info.column_dimensions["B"].width = 60
    active = [s for s in data.sales if s.status != "CANCELLED"]
    info.append(["Kompaniya", data.company])
    info.append(["Eksport vaqti", _when(data.exported_at)])
    info.append(["Sotuvlar", len(data.sales)])
    info.append(["Bekor qilinganlar", len(data.sales) - len(active)])
    info.append(["Jami summa (bekorsiz)", _num(sum((s.total or Decimal(0) for s in active), Decimal(0)))])
    info.append(["Qaytarilgan summa", _num(sum((s.returned_total or Decimal(0) for s in data.sales), Decimal(0)))])
    info.append(["Filtrlar", data.filters or "yo'q (hammasi)"])
    info.append(["Izoh", "Summalar — raqam (yig'indi olinadi); kodlar — matn. Hech narsa o'zgartirilmaydi — faqat o'qish."])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_filename(now: datetime | None = None) -> str:
    now = now or datetime.now()
    return f"sotuvlar_{now:%Y-%m-%d_%H%M}.xlsx"
