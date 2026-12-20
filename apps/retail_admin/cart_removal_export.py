"""Savatdan o'chirilganlarni Excel'ga (xlsx) eksport qilish — admin panelning «Savatdan o'chirilganlar» sahifasi.

Bitta kitob: «O'chirilganlar» (har yozuv: vaqt, turi, tovar, shtrix-kod, miqdor, narx, summa, kassir, sotuv
nuqtasi, filial, chek, bekor qilingani), «Kassirlar bo'yicha», «Tovarlar bo'yicha», «Ma'lumot» (filtrlar, jami).
Raqamlar raqam (yig'indi olinadi). `write_only` — katta hajmda ham xotira kam. Faqat o'qish."""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

KIND_LABELS = {
    "REMOVE": "O'chirildi",
    "DECREASE": "Kamaytirildi",
    "CLEAR": "Savat tozalandi",
    "TAB_CLOSE": "Tab yopildi",
    "RESET": "Tiklash / chiqish",
}


@dataclass
class ExportRow:
    id: int
    happened_at: datetime | None
    kind: str
    product_id: int | None
    product_name: str
    barcode: str
    quantity: Decimal
    price: Decimal
    amount: Decimal
    cashier: str
    station: str
    branch: str
    sale_id: int | None
    sale_external_id: str
    cart_id: str
    undone: bool


@dataclass
class ExportData:
    company: str
    rows: list[ExportRow] = field(default_factory=list)
    filters: str = ""
    exported_at: datetime = field(default_factory=datetime.now)


def _num(v):
    if v is None:
        return None
    return float(v) if isinstance(v, Decimal) else v


def _when(v):
    return v.strftime("%Y-%m-%d %H:%M:%S") if isinstance(v, datetime) else ""


def export_filename() -> str:
    return f"savatdan_ochirilganlar_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"


def build_workbook(data: ExportData) -> bytes:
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

    sheet("O'chirilganlar",
          ["ID", "Vaqt (kassa)", "Turi", "Tovar ID", "Tovar", "Shtrix-kod", "Miqdor", "Narx", "Summa", "Kassir",
           "Sotuv nuqtasi", "Filial", "Chek ID", "Chek POS raqami", "Savat", "Bekor qilingan"],
          [8, 19, 16, 9, 40, 16, 10, 12, 12, 20, 16, 16, 9, 26, 26, 10],
          ([r.id, _when(r.happened_at), KIND_LABELS.get(r.kind, r.kind), r.product_id, r.product_name, r.barcode,
            _num(r.quantity), _num(r.price), _num(r.amount), r.cashier, r.station, r.branch, r.sale_id,
            r.sale_external_id, r.cart_id, "ha" if r.undone else ""] for r in data.rows))

    live = [r for r in data.rows if not r.undone]
    by_cashier: dict[str, list] = {}
    for r in live:
        acc = by_cashier.setdefault(r.cashier, [0, Decimal(0), 0])
        acc[0] += 1
        acc[1] += r.amount or Decimal(0)
        acc[2] += 1 if r.sale_external_id else 0
    sheet("Kassirlar bo'yicha", ["Kassir", "O'chirilgan qatorlar", "Summa", "shundan sotilgan cheklardan"], [24, 18, 14, 22],
          ([name, v[0], _num(v[1]), v[2]] for name, v in sorted(by_cashier.items(), key=lambda kv: -kv[1][1])))

    by_product: dict[tuple, list] = {}
    for r in live:
        acc = by_product.setdefault((r.product_id, r.product_name, r.barcode), [0, Decimal(0), Decimal(0)])
        acc[0] += 1
        acc[1] += r.quantity or Decimal(0)
        acc[2] += r.amount or Decimal(0)
    sheet("Tovarlar bo'yicha", ["Tovar ID", "Tovar", "Shtrix-kod", "Necha marta", "Miqdor", "Summa"], [9, 40, 16, 12, 10, 14],
          ([k[0], k[1], k[2], v[0], _num(v[1]), _num(v[2])] for k, v in sorted(by_product.items(), key=lambda kv: -kv[1][2])))

    info = wb.create_sheet("Ma'lumot")
    info.column_dimensions["A"].width = 26
    info.column_dimensions["B"].width = 60
    info.append(["Kompaniya", data.company])
    info.append(["Eksport vaqti", _when(data.exported_at)])
    info.append(["Yozuvlar", len(data.rows)])
    info.append(["Bekor qilinganlar", len(data.rows) - len(live)])
    info.append(["Summa (bekorsiz)", _num(sum((r.amount or Decimal(0) for r in live), Decimal(0)))])
    info.append(["Filtrlar", data.filters or "yo'q (hammasi)"])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
