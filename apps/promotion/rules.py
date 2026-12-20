"""Aksiya qoidalari — sof Python: tekshirish, normalizatsiya va odam o'qiydigan matn.

Modelga, API sxemalariga, 1C sinxroniga va admin panelga bir xil xizmat qiladi, shuning uchun
SQLAlchemy/Pydantic'siz. Turlar (kind):

  PRODUCT      ro'yxatdagi tovarlarga chegirma: PERCENT / AMOUNT / FIXED_PRICE (`value`);
               `min_qty` > 0 — qatorda kamida shuncha bo'lsa («3 ta olsang 10%»)
  BUY_X_GET_Y  «1+1», «2+1», «3 ta olsang 2 taga»: `buy_qty` ta olsa `get_qty` tasi `get_discount_percent`
               foizga arzon (100 = bepul); `mix_and_match` — ro'yxatdagi turli tovarlar birga sanaladi
               (eng arzoni bepul); `max_uses` — bir chekda necha marta (0 = cheksiz)
  CART         savat summasi ≥ `min_amount` bo'lsa: butun savatga PERCENT / AMOUNT (`value`, `max_discount`
               bilan chegaralab), yoki `gift_product_id` × `gift_qty` sovg'a (savatda bo'lsa bepul)
  BUNDLE       ro'yxatdagi tovarlar to'plami (har biridan kamida 1 ta) `value` narxda
  TIERED       pog'onali narx (`tiers`): har pog'ona — «shu miqdordan boshlab, bir donasi shu narxda».
               Misol: 1 kg → 12 000, 2 kg dan → 10 000, 3 kg dan → 8 000. Miqdor bo'yicha ENG KATTA mos
               pog'ona olinadi (pastdagi `tier_price`); raqamlar kassada bir xil hisoblanadi

Umumiy: `scope` (PRODUCTS — tovarlar ro'yxati, CATEGORIES — kategoriyalar, ALL — hamma tovar),
`priority` (kattasi avval), `stackable` (boshqa aksiya bilan qo'shilishi mumkin), `customer_only`
(faqat mijoz biriktirilgan sotuvda), `days_of_week` («1,2,5» — dushanba=1), `time_from`/`time_to`
(«HH:MM»), `receipt_text` (chekdagi matn; bo'sh — nomi)."""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

KINDS = ("PRODUCT", "BUY_X_GET_Y", "CART", "BUNDLE", "TIERED")
SCOPES = ("PRODUCTS", "CATEGORIES", "ALL")
DISCOUNT_TYPES = ("PERCENT", "AMOUNT", "FIXED_PRICE")

#: Bitta aksiyada eng ko'p pog'ona — cheksiz bo'lsa forma ham, kassa katalogi ham og'irlashadi.
MAX_TIERS = 100

KIND_LABELS = {
    "PRODUCT": "Tovarga chegirma",
    "BUY_X_GET_Y": "N+M (1+1, 2+1 …)",
    "CART": "Savat summasi bo'yicha",
    "BUNDLE": "To'plam narxi",
    "TIERED": "Pog'onali narx",
}
SCOPE_LABELS = {"PRODUCTS": "Tanlangan tovarlar", "CATEGORIES": "Kategoriyalar", "ALL": "Hamma tovar"}
DAY_NAMES = {1: "Du", 2: "Se", 3: "Cho", 4: "Pa", 5: "Ju", 6: "Sha", 7: "Ya"}

_TIME = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def dec(value, default: Decimal = Decimal("0")) -> Decimal:
    """Decimal from anything 1C or a form may send; `default` when empty or broken."""
    if value is None or value == "":
        return default
    try:
        return Decimal(str(value).replace(" ", "").replace(",", "."))
    except (InvalidOperation, ValueError):
        return default


def normalize_kind(value) -> str:
    v = str(value or "PRODUCT").strip().upper().replace("-", "_").replace(" ", "_")
    aliases = {"": "PRODUCT", "DISCOUNT": "PRODUCT", "BUYXGETY": "BUY_X_GET_Y", "NPLUSM": "BUY_X_GET_Y",
               "N+M": "BUY_X_GET_Y", "THRESHOLD": "CART", "CART_THRESHOLD": "CART", "SET": "BUNDLE",
               "TIER": "TIERED", "TIERED_PRICE": "TIERED", "TIERS": "TIERED", "QTY_PRICE": "TIERED",
               "STEP": "TIERED", "POGONA": "TIERED"}
    v = aliases.get(v, v)
    return v if v in KINDS else "PRODUCT"


def normalize_scope(value) -> str:
    v = str(value or "PRODUCTS").strip().upper()
    v = {"": "PRODUCTS", "PRODUCT": "PRODUCTS", "CATEGORY": "CATEGORIES", "ANY": "ALL", "*": "ALL"}.get(v, v)
    return v if v in SCOPES else "PRODUCTS"


def normalize_days(value) -> str:
    """'1,2,5' (dushanba = 1 … yakshanba = 7), tartiblangan va takrorsiz; bo'sh = har kuni.
    Ro'yxat, '1-5' oralig'i yoki '1 2 3' ham qabul qilinadi. Yetti kuni ham bo'lsa — bo'sh."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        parts = [str(v) for v in value]
    else:
        text = str(value).strip()
        if not text:
            return ""
        parts = re.split(r"[,\s;]+", text)
    days: set[int] = set()
    for part in parts:
        part = part.strip()
        if not part:
            continue
        m = re.match(r"^(\d)-(\d)$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            days.update(range(min(a, b), max(a, b) + 1))
            continue
        if part.isdigit():
            days.add(int(part))
    days = {d for d in days if 1 <= d <= 7}
    if not days or len(days) == 7:
        return ""
    return ",".join(str(d) for d in sorted(days))


def normalize_time(value) -> str:
    """'HH:MM' (soat ikki xonali) yoki bo'sh; noto'g'ri qiymat bo'sh bo'ladi."""
    text = str(value or "").strip()
    if not text:
        return ""
    m = _TIME.match(text[:5]) or _TIME.match(text)
    if not m:
        return ""
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def normalize_tiers(tiers) -> list[tuple[Decimal, Decimal]]:
    """Pog'onalar ro'yxatini tartibga keltiradi: `[(min_qty, price), …]` kichikdan katta, takrorlar olib
    tashlanadi (bir xil `min_qty` da OXIRGISI qoladi — forma tahririda odatdagi xatti-harakat).

    Qabul qiladi: `[(1, 12000), (2, 10000)]`, `[{"min_qty": 1, "price": 12000}]`, `"2:10000"` matn ham.
    """
    out: dict[Decimal, Decimal] = {}
    if not tiers:
        return []
    if isinstance(tiers, str):
        pairs = []
        for chunk in re.split(r"[;\n]+", tiers):
            if not chunk.strip():
                continue
            parts = re.split(r"[:=→\s]+", chunk.strip())
            if len(parts) >= 2:
                pairs.append((parts[0], parts[1]))
    else:
        pairs = []
        for item in tiers:
            if isinstance(item, dict):
                pairs.append((item.get("min_qty"), item.get("price")))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                pairs.append((item[0], item[1]))
            else:
                pairs.append((getattr(item, "min_qty", None), getattr(item, "price", None)))
    for min_qty, price in pairs:
        q, v = dec(min_qty, Decimal("-1")), dec(price, Decimal("-1"))
        if q < 0:
            continue
        out[q] = v
    return sorted(out.items(), key=lambda kv: kv[0])


def tier_price(tiers, quantity) -> Decimal | None:
    """Miqdorga mos pog'onaning bir dona narxi: `min_qty <= quantity` bo'lgan ENG KATTA pog'ona.

    `quantity` dan katta barcha pog'onalar e'tiborga olinmaydi; hech biri mos kelmasa — `None`
    (chaqiruvchi oddiy narxni qoldiradi). Miqdor 0 yoki manfiy — `None`.
    Kassa (`promotion_engine.dart`, `retail.js`) aynan shu qoidani takrorlaydi — birini o'zgartirsang
    IKKALASINI ham (testlar `tier_vectors.json` bilan solishtiradi).
    """
    qty = dec(quantity)
    if qty <= 0:
        return None
    best: tuple[Decimal, Decimal] | None = None
    for min_qty, price in normalize_tiers(tiers):
        if min_qty <= qty and (best is None or min_qty > best[0]):
            best = (min_qty, price)
    return best[1] if best else None


def tier_text(tiers) -> str:
    """Pog'onalarni bir qatorda: «1+ → 12 000 · 2+ → 10 000 · 3+ → 8 000 so'm»."""
    rows = normalize_tiers(tiers)
    if not rows:
        return "pog'onali narx"
    return " · ".join(f"{qty_text(q)}+ → {money(p)}" for q, p in rows) + " so'm"


def validate_rule(*, kind: str, discount_type: str, value, buy_qty=0, get_qty=0, get_discount_percent=100,
                  min_qty=0, min_amount=0, max_discount=0, max_uses=0, gift_product_id=None, gift_qty=0,
                  scope: str = "PRODUCTS", tiers=None) -> str | None:
    """Qoida to'liq va mantiqlimi — xato matni yoki None."""
    kind = normalize_kind(kind)
    discount_type = str(discount_type or "PERCENT").upper()
    value = dec(value)
    buy_qty, get_qty, gdp = dec(buy_qty), dec(get_qty), dec(get_discount_percent, Decimal("100"))
    min_qty, min_amount, max_discount, gift_qty = dec(min_qty), dec(min_amount), dec(max_discount), dec(gift_qty)
    if discount_type not in DISCOUNT_TYPES:
        return f"discount_type must be one of {', '.join(DISCOUNT_TYPES)}"
    if value < 0 or buy_qty < 0 or get_qty < 0 or min_qty < 0 or min_amount < 0 or max_discount < 0 or gift_qty < 0:
        return "quantities and amounts cannot be negative"
    try:
        if int(max_uses or 0) < 0:
            return "max_uses cannot be negative"
    except (TypeError, ValueError):
        return "max_uses must be a whole number"
    if kind == "PRODUCT":
        if discount_type == "PERCENT" and not (0 < value <= 100):
            return "PERCENT: value must be between 0 and 100"
        if discount_type == "AMOUNT" and value <= 0:
            return "AMOUNT: value (so'm off) must be > 0"
        if discount_type == "FIXED_PRICE" and value < 0:
            return "FIXED_PRICE: value (the new price) cannot be negative"
    elif kind == "BUY_X_GET_Y":
        if buy_qty <= 0 or get_qty <= 0:
            return "BUY_X_GET_Y: buy_qty and get_qty must be > 0 (e.g. 1+1 → buy_qty 1, get_qty 1)"
        if not (0 < gdp <= 100):
            return "BUY_X_GET_Y: get_discount_percent must be between 0 and 100 (100 = free)"
    elif kind == "CART":
        if min_amount <= 0:
            return "CART: min_amount (the cart total the discount starts from) must be > 0"
        has_gift = gift_product_id is not None and gift_qty > 0
        if discount_type == "FIXED_PRICE":
            return "CART: discount_type must be PERCENT or AMOUNT (FIXED_PRICE has no meaning for a cart)"
        if discount_type == "PERCENT" and value > 100:
            return "CART: PERCENT value must be ≤ 100"
        if value <= 0 and not has_gift:
            return "CART: give a value (PERCENT / AMOUNT off the cart) or a gift (gift_product_id + gift_qty)"
    elif kind == "BUNDLE":
        if value <= 0:
            return "BUNDLE: value must be the set's price (> 0)"
        if normalize_scope(scope) != "PRODUCTS":
            return "BUNDLE: scope must be PRODUCTS (the set is the listed goods)"
    elif kind == "TIERED":
        rows = normalize_tiers(tiers)
        if not rows:
            return "TIERED: at least one tier (min_qty + price) is required"
        if len(rows) > MAX_TIERS:
            return f"TIERED: at most {MAX_TIERS} tiers"
        previous = None
        for idx, (q, price) in enumerate(rows, start=1):
            if q <= 0:
                return f"TIERED: tier {idx} min_qty must be > 0"
            if price <= 0:
                return f"TIERED: tier {idx} price must be > 0"
            if previous is not None and price >= previous:
                return (f"TIERED: price must fall as the quantity grows "
                        f"(tier {idx} price {money(price)} is not below {money(previous)})")
            previous = price
        if rows[0][0] > 1:
            return "TIERED: the first tier must start at 1 (otherwise small quantities have no price)"
        if normalize_scope(scope) not in ("PRODUCTS", "CATEGORIES"):
            return "TIERED: scope must be PRODUCTS or CATEGORIES (a tiered price is per goods)"
    return None


def money(value) -> str:
    """12 500 / 12 500.5 — bo'shliq bilan mingliklar, keraksiz nollarsiz."""
    d = dec(value)
    whole = int(d)
    frac = abs(d - whole)
    text = f"{whole:,}".replace(",", " ")
    if frac:
        text += f"{frac:.2f}".lstrip("0").rstrip("0")
    return text


def qty_text(value) -> str:
    d = dec(value)
    return str(int(d)) if d == int(d) else f"{d.normalize():f}"


def rule_text(*, kind: str, discount_type: str, value, buy_qty=0, get_qty=0, get_discount_percent=100, min_qty=0,
              min_amount=0, max_discount=0, gift_product_id=None, gift_qty=0, gift_name: str = "",
              max_uses=0, tiers=None) -> str:
    """Bir qatorlik tavsif — admin ro'yxati, API (`rule_text`) va chek uchun."""
    kind = normalize_kind(kind)
    discount_type = str(discount_type or "PERCENT").upper()
    v = dec(value)
    if kind == "BUY_X_GET_Y":
        b, g, p = qty_text(buy_qty), qty_text(get_qty), dec(get_discount_percent, Decimal("100"))
        text = f"{b}+{g}" if p >= 100 else f"{b} ta olsang {g} tasi −{qty_text(p)}%"
        if int(max_uses or 0) > 0:
            text += f" (chekda {int(max_uses)} marta)"
        return text
    if kind == "CART":
        head = f"≥ {money(min_amount)} so'm → "
        parts = []
        if v > 0:
            parts.append(f"−{qty_text(v)}%" if discount_type == "PERCENT" else f"−{money(v)} so'm")
            if discount_type == "PERCENT" and dec(max_discount) > 0:
                parts[-1] += f" (maks {money(max_discount)})"
        if gift_product_id is not None and dec(gift_qty) > 0:
            parts.append(f"sovg'a: {gift_name or '#' + str(gift_product_id)} × {qty_text(gift_qty)}")
        return head + (", ".join(parts) if parts else "—")
    if kind == "BUNDLE":
        return f"to'plam {money(v)} so'm"
    if kind == "TIERED":
        return tier_text(tiers)
    # PRODUCT
    if discount_type == "PERCENT":
        text = f"−{qty_text(v)}%"
    elif discount_type == "AMOUNT":
        text = f"−{money(v)} so'm"
    else:
        text = f"{money(v)} so'm narxda"
    if dec(min_qty) > 0:
        text += f" (kamida {qty_text(min_qty)} ta)"
    return text


def schedule_text(days_of_week: str, time_from: str, time_to: str) -> str:
    """«Du, Se, Ju · 09:00–18:00» — jadval bo'lsa, bo'lmasa bo'sh."""
    parts = []
    days = normalize_days(days_of_week)
    if days:
        parts.append(", ".join(DAY_NAMES[int(d)] for d in days.split(",")))
    tf, tt = normalize_time(time_from), normalize_time(time_to)
    if tf or tt:
        parts.append(f"{tf or '00:00'}–{tt or '24:00'}")
    return " · ".join(parts)
