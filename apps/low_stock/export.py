"""«Tugayotgan» tovarlarni Excel'ga (xlsx): MXManager va API (`GET /low-stock/export.xlsx`).

«Tugayotganlar» varag'i (har tovar: holat, 1C kodi, shtrix-kod, nom, kategoriya, birlik, qoldiq, chegara va
qayerdan, chegaragacha yetishmagani, davrdagi sotuv, kunlik o'rtacha, necha kunga yetadi, oxirgi sotuv, narx,
qoldiq qiymati) va «Ma'lumot» (filial, omborlar, chegaralar, davr, filtrlar, sonlar). Raqamlar raqam."""
from __future__ import annotations

import io
from datetime import datetime

from apps.low_stock.service import LowStockResult

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
STATUS_LABELS = {"out": "Tugagan", "low": "Kam qoldi", "ok": "Yetarli"}
SCOPE_LABELS = {"low": "kam qolganlar (chegaragacha)", "out": "faqat tugaganlar", "all": "hamma tovarlar"}


def export_filename() -> str:
    return f"kam_qolgan_tovarlar_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"


def _when(v) -> str:
    return v.strftime("%Y-%m-%d %H:%M") if isinstance(v, datetime) else ""


def build_workbook(res: LowStockResult, company: str = "") -> bytes:
    import openpyxl  # noqa: WPS433 — faqat eksportda kerak
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook(write_only=True)
    ws = wb.create_sheet("Tugayotganlar")
    headers = ["№", "Holat", "1C kodi", "Shtrix-kod", "Tovar", "Kategoriya", "Birlik", "Qoldiq", "Chegara",
               "Chegara qayerdan", "Chegaragacha yetishmaydi", f"{res.days} kunda sotildi", "Kunlik o'rtacha",
               "Necha kunga yetadi", "Oxirgi sotuv", "Narx", "Qoldiq qiymati"]
    widths = [6, 11, 12, 16, 42, 20, 8, 10, 10, 14, 14, 14, 13, 13, 17, 12, 14]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    head_font = Font(bold=True)
    head_fill = PatternFill("solid", fgColor="DCF2E9")
    out_fill = PatternFill("solid", fgColor="FDECEA")
    low_fill = PatternFill("solid", fgColor="FDF3DD")
    head = []
    for h in headers:
        c = WriteOnlyCell(ws, value=h)
        c.font = head_font
        c.fill = head_fill
        c.alignment = Alignment(vertical="center", wrap_text=True)
        head.append(c)
    ws.append(head)
    for n, it in enumerate(res.items, start=1):
        short = max(0.0, round(it["threshold"] - it["quantity"], 3)) if it["status"] != "ok" else 0
        status = WriteOnlyCell(ws, value=STATUS_LABELS.get(it["status"], it["status"]))
        if it["status"] == "out":
            status.fill = out_fill
        elif it["status"] == "low":
            status.fill = low_fill
        ws.append([n, status, it["external_id"] or "", it["barcode"] or "", it["name"], it["category"] or "",
                   it["unit"], it["quantity"], it["threshold"],
                   "tovarning o'zi" if it["threshold_source"] == "product" else "umumiy",
                   short, it["sold"], it["avg_daily"], it["days_left"], _when(it["last_sold_at"]),
                   it["price"], it["value"]])
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(res.items) + 1}"

    info = wb.create_sheet("Ma'lumot")
    info.column_dimensions["A"].width = 30
    info.column_dimensions["B"].width = 60
    whs = {w["id"]: w["name"] for w in res.warehouses}
    rows = [
        ["Kompaniya", company],
        ["Filial", res.branch_name],
        ["Omborlar", ", ".join(whs.get(i, str(i)) for i in res.warehouse_ids) or "—"],
        ["Umumiy chegara — dona", res.thresholds.piece],
        ["Umumiy chegara — tarozi (kg)", res.thresholds.weight],
        ["Qoida", "qoldiq chegaraga teng yoki kam — «kam qoldi», 0 va undan kam — «tugagan»; "
                  "tovarning o'z minimal qoldig'i bo'lsa o'shanisi"],
        ["Ko'rinish", SCOPE_LABELS.get(res.scope, res.scope) + (" · faqat sotilayotganlar" if res.only_selling else "")],
        ["Sotuv davri", f"so'nggi {res.days} kun"],
        ["Ro'yxatda", len(res.items)],
        ["Kam qolgan (tugaganlar bilan)", res.counts.get("low", 0)],
        ["Tugagan", res.counts.get("out", 0)],
        ["Eksport vaqti", _when(res.generated_at)],
    ]
    for r in rows:
        info.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
