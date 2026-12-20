"""Admin panel ro'yxatlarining Excel (xlsx) eksporti — bitta varaq: sarlavha qatori va qatorlar.

Loyihada ma'lumot faqat Excel ko'rinishida eksport qilinadi (CSV yo'q). Boy, ko'p varaqli eksportlar o'z
modullarida (`product_export`, `sale_export`, `promotion_export`, `cart_removal_export`, `apps/low_stock/export`);
qolgan hamma ro'yxat shu yerdan: `routes._xlsx_response(fayl nomi, sarlavha, qatorlar)`.

Qiymatlar o'z turida yoziladi: son — son (Excel'da yig'indi, saralash ishlaydi), sana/vaqt — sana, matn — matn
(shtrix-kod, telefon, kodlar matn bo'lib qoladi — Excel ularni songa aylantirmaydi). «=» bilan boshlanadigan
matn formula emas, matn bo'lib yoziladi (formula in'eksiyasidan himoya).
"""
from __future__ import annotations

import io
import re
from datetime import date, datetime, time
from decimal import Decimal
from enum import Enum
from typing import Any, Iterable, Sequence
from urllib.parse import quote

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_CELL = 32767            # Excel katagining matn chegarasi
MIN_WIDTH, MAX_WIDTH = 6, 60
_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")   # xlsx (XML) qabul qilmaydigan boshqaruv belgilari
_SHEET_BAD = re.compile(r"[\[\]:*?/\\]")


def clean(value: Any) -> Any:
    """Qiymatni Excel katagi yoza oladigan ko'rinishga keltiradi (turi saqlanadi)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "ha" if value else "yo'q"
    if isinstance(value, Enum):
        value = value.value
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, Decimal):
        return value if value.is_finite() else str(value)
    if isinstance(value, datetime):
        return value.replace(tzinfo=None) if value.tzinfo is not None else value   # Excel vaqt mintaqasini bilmaydi
    if isinstance(value, (date, time)):
        return value
    text = _ILLEGAL.sub("", str(value))
    return text[:MAX_CELL]


def _text_width(value: Any) -> int:
    if isinstance(value, datetime):
        return 16
    if isinstance(value, date):
        return 10
    return max((len(line) for line in str(value).split("\n")), default=0)


def sheet_title(name: str) -> str:
    return (_SHEET_BAD.sub(" ", name or "").strip() or "Ma'lumot")[:31]


def build_workbook(header: Sequence[Any], rows: Iterable[Sequence[Any]], sheet: str = "Ma'lumot") -> bytes:
    """Bitta varaqli kitob: qalin, bo'yalgan va muzlatilgan sarlavha, avtofiltr, ustun kengligi mazmunga qarab."""
    import openpyxl  # noqa: WPS433 — faqat eksportda kerak
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    data = [[clean(v) for v in row] for row in rows]
    head = [clean(h) for h in header]
    ncols = max([len(head)] + [len(r) for r in data]) if (head or data) else 0
    widths = [_text_width(head[i]) + 2 if i < len(head) else MIN_WIDTH for i in range(ncols)]
    for row in data[:2000]:   # kenglik uchun birinchi qatorlar yetarli — katta eksportda vaqt ketmasin
        for i, v in enumerate(row):
            w = _text_width(v) + 2
            if w > widths[i]:
                widths[i] = w

    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet(sheet_title(sheet))
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = max(MIN_WIDTH, min(MAX_WIDTH, w))
    ws.freeze_panes = "A2"
    head_font, head_fill = Font(bold=True), PatternFill("solid", fgColor="DCF2E9")
    head_align = Alignment(vertical="center", wrap_text=True)

    def cell(value, *, header_cell: bool = False):
        c = WriteOnlyCell(ws, value=value)
        if isinstance(value, str) and value.startswith("="):
            c.data_type = "s"            # formula emas — matn
        if isinstance(value, datetime):
            c.number_format = "yyyy-mm-dd hh:mm" if (value.second == 0) else "yyyy-mm-dd hh:mm:ss"
        elif isinstance(value, date):
            c.number_format = "yyyy-mm-dd"
        if header_cell:
            c.font, c.fill, c.alignment = head_font, head_fill, head_align
        return c

    ws.append([cell(h, header_cell=True) for h in head])
    for row in data:
        ws.append([cell(v) for v in row])
    if ncols:
        ws.auto_filter.ref = f"A1:{get_column_letter(ncols)}{len(data) + 1}"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def xlsx_name(filename: str) -> str:
    """Fayl nomi `.xlsx` bilan tugaydi (eski `.csv` nomi berilsa ham)."""
    base = re.sub(r"\.(csv|xlsx)$", "", (filename or "export").strip(), flags=re.I) or "export"
    return re.sub(r'[\\/:*?"<>|\r\n]+', "_", base) + ".xlsx"


def content_disposition(filename: str) -> str:
    """`Content-Disposition`: ASCII zaxira nom + UTF-8 nom (ombor / filial nomi kirill yoki o'zbekcha bo'lishi mumkin)."""
    name = xlsx_name(filename)
    ascii_name = name.encode("ascii", "ignore").decode() or "export.xlsx"
    if ascii_name in (".xlsx", "_.xlsx"):
        ascii_name = "export.xlsx"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"
