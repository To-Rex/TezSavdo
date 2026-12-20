"""Aksiyalarni Excel'ga (xlsx) to'liq eksport qilish — admin panelning «Aksiyalar» sahifasi.

Bitta kitob, besh varaq:
- «Aksiyalar» — har aksiya bir qator, hamma sozlamasi bilan: turi va qoidasi, chegirma turi/qiymati, N+M, savat
  shartlari, sovg'a tovar, ustuvorlik va belgilar, hafta kunlari/vaqt jadvali, chek matni, muddat va uning holati
  (boshlanmagan / amalda / tugagan, qolgan kun), filial, holat va «hozir ishlaydimi» (sababi bilan), tovar va
  kategoriyalar ro'yxati, foydalanish statistikasi (cheklar, miqdor, sotuv summasi, aksiya chegirmasi, birinchi /
  oxirgi qo'llanish), yaratilgan / yangilangan vaqt;
- «Tovarlar» — aksiya × tovar: kodlar, kategoriya, narx va (tovar chegirmasida) aksiya narxi;
- «Kategoriyalar» — aksiya × kategoriya: kodlar va kategoriyadagi tovarlar soni;
- «Foydalanish» — aksiya × filial: cheklar, miqdor, sotuv summasi, aksiya chegirmasi;
- «Ma'lumot» — kompaniya, eksport vaqti, sonlar, filtrlar, izohlar.

Raqamlar Excel'da raqam (yig'indi olinadi), kodlar (1C kodi, shtrix-kod) matn. Hech narsa o'zgarmaydi — faqat o'qish.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from apps.promotion import rules

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DISCOUNT_LABELS = {"PERCENT": "Foiz (%)", "AMOUNT": "Summa (so'm)", "FIXED_PRICE": "Belgilangan narx"}


@dataclass
class Usage:
    receipts: int = 0
    quantity: Decimal = Decimal(0)
    amount: Decimal = Decimal(0)
    discount: Decimal = Decimal(0)
    first: datetime | None = None
    last: datetime | None = None


@dataclass
class PromoProduct:
    id: int
    name: str
    external_id: str = ""
    barcode: str = ""
    category: str = ""
    price: Decimal | None = None


@dataclass
class PromoCategory:
    id: int
    name: str
    external_id: str = ""
    code: str = ""
    product_count: int = 0


@dataclass
class ExportPromotion:
    id: int
    name: str
    external_id: str = ""
    kind: str = "PRODUCT"
    scope: str = "PRODUCTS"
    discount_type: str = "PERCENT"
    value: Decimal = Decimal(0)
    buy_qty: Decimal = Decimal(0)
    get_qty: Decimal = Decimal(0)
    get_discount_percent: Decimal = Decimal(100)
    min_qty: Decimal = Decimal(0)
    min_amount: Decimal = Decimal(0)
    max_discount: Decimal = Decimal(0)
    max_uses: int = 0
    gift_product: PromoProduct | None = None
    gift_qty: Decimal = Decimal(0)
    priority: int = 0
    stackable: bool = False
    mix_and_match: bool = False
    customer_only: bool = False
    days_of_week: str = ""
    time_from: str = ""
    time_to: str = ""
    receipt_text: str = ""
    start_date: datetime | None = None
    end_date: datetime | None = None
    is_active: bool = True
    branch: str = ""
    rule_text: str = ""
    schedule_text: str = ""
    products: list[PromoProduct] = field(default_factory=list)
    categories: list[PromoCategory] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    usage_by_branch: dict[str, Usage] = field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class ExportData:
    promotions: list[ExportPromotion]
    company: str = ""
    exported_at: datetime | None = None
    filters: str = ""


# ---------- yordamchilar ----------
def _num(value):
    if value is None:
        return None
    d = Decimal(str(value))
    return int(d) if d == d.to_integral_value() else float(d)


def _yes(value: bool) -> str:
    return "ha" if value else "yo'q"


def _when(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None, microsecond=0)
    return value


def _day(value: datetime | None):
    return value.date() if isinstance(value, datetime) else value


def days_text(days: str) -> str:
    norm = rules.normalize_days(days)
    return ", ".join(rules.DAY_NAMES[int(d)] for d in norm.split(",")) if norm else "har kuni"


def period_status(p: ExportPromotion, today: date) -> tuple[str, int | None]:
    """(holat, tugashigacha qolgan kun). Muddat kunlar bo'yicha: tugash kuni ham kiradi."""
    start, end = _day(p.start_date), _day(p.end_date)
    if start and start > today:
        return "hali boshlanmagan", (end - today).days if end else None
    if end and end < today:
        return "tugagan", 0
    if not start and not end:
        return "muddatsiz", None
    return "amalda", (end - today).days if end else None


def works_now(p: ExportPromotion, now: datetime) -> tuple[bool, str]:
    """Hozir kassada qo'llanadimi — va bo'lmasa nima uchun."""
    if not p.is_active:
        return False, "o'chirilgan"
    status, _ = period_status(p, now.date())
    if status == "hali boshlanmagan":
        return False, "hali boshlanmagan"
    if status == "tugagan":
        return False, "muddati tugagan"
    days = rules.normalize_days(p.days_of_week)
    if days and str(now.isoweekday()) not in days.split(","):
        return False, "bugun jadvalda yo'q"
    tf, tt = rules.normalize_time(p.time_from), rules.normalize_time(p.time_to)
    hm = now.strftime("%H:%M")
    if (tf and hm < tf) or (tt and hm >= tt):
        return False, f"vaqti emas ({tf or '00:00'}–{tt or '24:00'})"
    return True, ""


def promo_price(p: ExportPromotion, price: Decimal | None) -> Decimal | None:
    """Tovar chegirmasida (PRODUCT) bir dona aksiya narxi; boshqa turlarda — savat/miqdorga bog'liq, hisoblanmaydi."""
    if price is None or p.kind != "PRODUCT":
        return None
    price, v = Decimal(str(price)), Decimal(str(p.value or 0))
    if p.discount_type == "PERCENT":
        out = price * (Decimal(100) - v) / Decimal(100)
    elif p.discount_type == "AMOUNT":
        out = price - v
    else:
        out = v
    return max(Decimal(0), out).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


# ---------- varaqlar ----------
PROMO_HEADERS = [
    "ID", "Nomi", "1C kodi", "Aksiya turi", "Tur kodi", "Qoida", "Qamrov", "Chegirma turi", "Qiymat",
    "N (sotib olish)", "M (bepul/chegirmali)", "M chegirmasi %", "Kamida miqdor", "Kamida summa", "Maks chegirma",
    "Chekda maks marta", "Sovg'a tovar", "Sovg'a 1C kodi", "Sovg'a miqdori", "Ustuvorlik", "Boshqa aksiya bilan birga",
    "Aralash (mix & match)", "Faqat mijozga", "Hafta kunlari", "Vaqtdan", "Vaqtgacha", "Jadval", "Chek matni",
    "Boshlanish", "Tugash", "Muddat holati", "Tugashiga (kun)", "Filial", "Holat", "Hozir ishlaydi", "Ishlamasligi sababi",
    "Tovarlar soni", "Kategoriyalar soni", "Tovarlar", "Kategoriyalar",
    "Cheklar soni", "Sotilgan miqdor", "Sotuv summasi", "Aksiya chegirmasi", "Birinchi qo'llanish", "Oxirgi qo'llanish",
    "Yaratilgan", "Yangilangan",
]
PROMO_WIDTHS = [7, 34, 14, 22, 13, 30, 18, 17, 11, 9, 11, 10, 10, 13, 12, 10, 26, 14, 9, 9, 12, 12, 10, 22, 9, 9, 22, 26,
                12, 12, 17, 10, 20, 10, 10, 22, 9, 9, 50, 34, 10, 12, 15, 15, 18, 18, 18, 18]


def promo_row(p: ExportPromotion, now: datetime) -> list:
    status, left = period_status(p, now.date())
    ok, why = works_now(p, now)
    gift = p.gift_product
    return [
        p.id, p.name, p.external_id, rules.KIND_LABELS.get(p.kind, p.kind), p.kind, p.rule_text,
        rules.SCOPE_LABELS.get(p.scope, p.scope), DISCOUNT_LABELS.get(p.discount_type, p.discount_type), _num(p.value),
        _num(p.buy_qty) or None, _num(p.get_qty) or None, _num(p.get_discount_percent) if p.kind == "BUY_X_GET_Y" else None,
        _num(p.min_qty) or None, _num(p.min_amount) or None, _num(p.max_discount) or None, p.max_uses or None,
        gift.name if gift else "", gift.external_id if gift else "", _num(p.gift_qty) or None, p.priority,
        _yes(p.stackable), _yes(p.mix_and_match), _yes(p.customer_only), days_text(p.days_of_week),
        rules.normalize_time(p.time_from), rules.normalize_time(p.time_to), p.schedule_text, p.receipt_text,
        _when(_day(p.start_date)), _when(_day(p.end_date)), status, left, p.branch or "Hamma filial",
        "aktiv" if p.is_active else "noaktiv", _yes(ok), why,
        len(p.products), len(p.categories),
        ", ".join(x.name for x in p.products), ", ".join(x.name for x in p.categories),
        p.usage.receipts, _num(p.usage.quantity), _num(p.usage.amount), _num(p.usage.discount),
        _when(p.usage.first), _when(p.usage.last), _when(p.created_at), _when(p.updated_at),
    ]


def build_workbook(data: ExportData) -> bytes:
    """Kitobni xotirada quradi va baytlarini qaytaradi (openpyxl, write_only)."""
    import openpyxl  # noqa: WPS433 — faqat eksportda kerak
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    now = data.exported_at or datetime.now()
    wb = openpyxl.Workbook(write_only=True)
    head_font = Font(bold=True)
    head_fill = PatternFill("solid", fgColor="DCF2E9")

    def sheet(title: str, headers: list[str], widths: list[int], rows):
        ws = wb.create_sheet(title)
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = "C2" if title == "Aksiyalar" else "A2"
        head = []
        for h in headers:
            c = WriteOnlyCell(ws, value=h)
            c.font = head_font
            c.fill = head_fill
            c.alignment = Alignment(vertical="center", wrap_text=True)
            head.append(c)
        ws.append(head)
        n = 0
        for row in rows:
            ws.append(row)
            n += 1
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{n + 1}"

    sheet("Aksiyalar", PROMO_HEADERS, PROMO_WIDTHS, (promo_row(p, now) for p in data.promotions))

    def product_rows():
        for p in data.promotions:
            for x in p.products:
                pp = promo_price(p, x.price)
                off = (Decimal(str(x.price)) - pp) if (pp is not None and x.price is not None) else None
                pct = (off / Decimal(str(x.price)) * 100).quantize(Decimal("0.01")) if (off is not None and x.price) else None
                yield [p.id, p.name, rules.KIND_LABELS.get(p.kind, p.kind), "aktiv" if p.is_active else "noaktiv",
                       x.id, x.name, x.external_id, x.barcode, x.category, _num(x.price), _num(pp), _num(off), _num(pct)]
    sheet("Tovarlar", ["Aksiya ID", "Aksiya", "Aksiya turi", "Holat", "Tovar ID", "Tovar", "1C kodi", "Shtrix-kod", "Kategoriya",
                       "Narx", "Aksiya narxi", "Chegirma (so'm)", "Chegirma %"],
          [9, 30, 20, 9, 9, 38, 14, 16, 20, 12, 12, 13, 10], product_rows())

    sheet("Kategoriyalar", ["Aksiya ID", "Aksiya", "Kategoriya ID", "Kategoriya", "1C kodi", "Kod", "Tovarlar soni"],
          [9, 30, 12, 30, 14, 12, 12],
          ([p.id, p.name, c.id, c.name, c.external_id, c.code, c.product_count] for p in data.promotions for c in p.categories))

    sheet("Foydalanish", ["Aksiya ID", "Aksiya", "Filial", "Cheklar soni", "Sotilgan miqdor", "Sotuv summasi", "Aksiya chegirmasi",
                          "Birinchi qo'llanish", "Oxirgi qo'llanish"],
          [9, 30, 22, 11, 13, 15, 15, 18, 18],
          ([p.id, p.name, branch, u.receipts, _num(u.quantity), _num(u.amount), _num(u.discount), _when(u.first), _when(u.last)]
           for p in data.promotions for branch, u in sorted(p.usage_by_branch.items())))

    active = sum(1 for p in data.promotions if p.is_active)
    running = sum(1 for p in data.promotions if works_now(p, now)[0])
    info = wb.create_sheet("Ma'lumot")
    info.column_dimensions["A"].width = 26
    info.column_dimensions["B"].width = 90
    for row in (
        ["Kompaniya", data.company],
        ["Eksport vaqti", _when(now)],
        ["Aksiyalar", len(data.promotions)],
        ["Aktiv / noaktiv", f"{active} / {len(data.promotions) - active}"],
        ["Hozir ishlayotgan", running],
        ["Jami aksiya chegirmasi", _num(sum((p.usage.discount for p in data.promotions), Decimal(0)))],
        ["Filtrlar", data.filters or "yo'q (hammasi)"],
        ["Statistika", "Aksiya qo'llangan sotuv qatorlaridan (bekor qilingan cheklar hisobga olinmaydi, qaytarishlar "
                       "ayirilmagan). «Aksiya chegirmasi» — qatordagi chegirmaning aksiyadan kelgan qismi."],
        ["Aksiya narxi", "Faqat «Tovarga chegirma» turida bir dona uchun hisoblanadi; N+M, savat va to'plam aksiyalarida "
                         "narx savat tarkibiga bog'liq."],
        ["Muddat", "Tugash kuni ham amalda; «Hozir ishlaydi» — holat, muddat, hafta kuni va vaqt oralig'i bo'yicha."],
    ):
        info.append(row)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_filename(now: datetime | None = None) -> str:
    now = now or datetime.now()
    return f"aksiyalar_{now:%Y-%m-%d_%H%M}.xlsx"
