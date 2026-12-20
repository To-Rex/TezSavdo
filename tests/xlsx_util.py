"""Testlar uchun: Excel (xlsx) javobini o'qish."""
import io

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def workbook(resp):
    """Javob haqiqiy xlsx ekanini tekshiradi va kitobni ochadi."""
    import openpyxl

    assert resp.media_type == XLSX_MEDIA_TYPE, resp.media_type
    assert resp.body[:2] == b"PK", resp.body[:20]
    disposition = resp.headers["content-disposition"]
    assert ".xlsx" in disposition and ".csv" not in disposition, disposition
    return openpyxl.load_workbook(io.BytesIO(resp.body))


def table(resp, sheet=0) -> list[list]:
    """Varaqning hamma qatori (birinchisi — sarlavha); bo'sh katak — ''."""
    wb = workbook(resp)
    ws = wb.worksheets[sheet] if isinstance(sheet, int) else wb[sheet]
    return [["" if v is None else v for v in row] for row in ws.iter_rows(values_only=True)]


def text(resp, sheet=0) -> str:
    """Varaq matn ko'rinishida: qatorlar — yangi satr, kataklar — tab (ichidan qidirish uchun)."""
    return "\n".join("\t".join(str(v) for v in row) for row in table(resp, sheet))
