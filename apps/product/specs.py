"""Tovar xususiyatlari — o'lcham, material, kafolat va boshqalar (egasining talabi 2026-12-10).

Kiyim do'koni, supermarket, zargarlik, elektronika — bir xil `products` jadvalida ishlaydi, shuning
uchun tavsif maydonlari **ixtiyoriy** qo'shildi: mavjud tovarlar, kassa, 1C va MXManager 100% avvalgidek
ishlaydi (maydon bo'sh bo'lsa javoblarga ham kirmaydi).

**Bitta joyda ro'yxat** (`FIELDS`): admin forma, 1C `PRODUCT`, Excel import va API shu yerdan
o'qiydi — yangi maydon qo'shilsa faqat shu fayl (va model/migratsiya) o'zgaradi.

Guruhlar: `dimensions` (o'lcham/vazn), `appearance` (ko'rinish/material), `warranty` (kafolat),
`extra` (model, ishlab chiqaruvchi, sertifikat, qadoq, saqlash, jinsi, mavsum, qo'shimcha maydonlar).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping, Optional

MAX_TEXT = 200
MAX_LONG = 4000
MAX_LIST = 50
MAX_DICT = 100


@dataclass(frozen=True)
class Spec:
    name: str
    label: str
    kind: str                     # num | int | bool | text | long | list | dict
    group: str
    unit: str = ""
    max_len: int = MAX_TEXT
    choices: tuple[str, ...] = ()
    hint: str = ""

    @property
    def sql_type(self) -> str:
        return {
            "num": "NUMERIC(12,2)",
            "int": "INTEGER",
            "bool": "BOOLEAN NOT NULL DEFAULT FALSE",
            "text": f"VARCHAR({self.max_len})",
            "long": "TEXT",
            "list": "JSONB",
            "dict": "JSONB",
        }[self.kind]


# Admin formasida chizilmaydigan maydonlar. «Rangi» (bitta rang) o'rniga «Ranglar» (bir nechta) ishlatiladi
# (egasining talabi 2026-12-10) — lekin ustunlar va 1C/Excel/API kontrakti QOLADI: 1C `color` yuborsa
# saqlanadi va tovar kartasida ko'rinadi, faqat admin formasida tahrirlanmaydi (o'chirib yubormaydi).
FORM_HIDDEN: tuple[str, ...] = ("color", "color_code")

GROUPS: dict[str, str] = {
    "dimensions": "O'lcham va vazn",
    "appearance": "Ko'rinish va material",
    "warranty": "Kafolat",
    "extra": "Qo'shimcha ma'lumot",
}

FIELDS: tuple[Spec, ...] = (
    # ---- o'lcham / vazn ----
    Spec("height_mm", "Bo'yi", "num", "dimensions", "mm"),
    Spec("width_mm", "Eni", "num", "dimensions", "mm"),
    Spec("depth_mm", "Chuqurligi", "num", "dimensions", "mm"),
    Spec("diameter_mm", "Diametri", "num", "dimensions", "mm"),
    Spec("weight_g", "Og'irligi", "num", "dimensions", "g"),
    Spec("volume_ml", "Hajmi", "num", "dimensions", "ml"),
    # ---- ko'rinish / material ----
    Spec("color", "Rangi", "text", "appearance", max_len=120),
    Spec("color_code", "Rang kodi (HEX)", "text", "appearance", max_len=9, hint="#RRGGBB"),
    Spec("colors", "Ranglar", "list", "appearance", hint="bir nechta rang — vergul bilan"),
    Spec("material", "Materiali", "text", "appearance", max_len=120),
    Spec("metal", "Metali", "text", "appearance", max_len=60),
    Spec("metal_purity", "Metall probasi", "text", "appearance", max_len=20, hint="585 / 750 / 925"),
    Spec("metal_weight_g", "Metall og'irligi", "num", "appearance", "g"),
    Spec("composition", "Tarkibi", "long", "appearance"),
    Spec("size_grid", "O'lchamlar", "text", "appearance", max_len=200, hint="S/M/L yoki 36–46"),
    # ---- kafolat ----
    Spec("has_warranty", "Kafolat bor", "bool", "warranty"),
    Spec("warranty_months", "Kafolat muddati", "int", "warranty", "oy"),
    Spec("service_life_months", "Xizmat muddati", "int", "warranty", "oy"),
    Spec("warranty_terms", "Kafolat shartlari", "long", "warranty"),
    # ---- qo'shimcha ----
    Spec("model", "Modeli", "text", "extra", max_len=120),
    Spec("manufacturer", "Ishlab chiqaruvchi", "text", "extra", max_len=120),
    Spec("country_of_origin", "Ishlab chiqarilgan davlat", "text", "extra", max_len=80),
    Spec("serial_required", "Seriya raqami talab qilinadi", "bool", "extra"),
    Spec("certificate", "Sertifikat", "text", "extra", max_len=120),
    Spec("hs_code", "HS / TNVED kodi", "text", "extra", max_len=40),
    Spec("packaging", "Qadoq", "text", "extra", max_len=120),
    Spec("pieces_per_pack", "Qadoqda", "int", "extra", "dona"),
    Spec("storage_conditions", "Saqlash sharti", "text", "extra", max_len=200),
    Spec("storage_life_days", "Saqlash muddati", "int", "extra", "kun"),
    Spec("gender", "Jinsi", "text", "extra", max_len=20, choices=("erkak", "ayol", "unisex")),
    Spec("age_group", "Yosh guruhi", "text", "extra", max_len=20,
         choices=("bolalar", "o'smirlar", "kattalar")),
    Spec("season", "Mavsum", "text", "extra", max_len=40, hint="yoz / qish / barcha mavsum"),
    Spec("care_instructions", "Parvarish", "long", "extra"),
    Spec("warning", "Ogohlantirish", "long", "extra"),
    Spec("attributes", "Qo'shimcha maydonlar", "dict", "extra", hint="kalit → qiymat"),
    Spec("documents", "Hujjatlar", "list", "extra", hint="nom va havola"),
)

BY_NAME: dict[str, Spec] = {f.name: f for f in FIELDS}
COLUMNS: dict[str, str] = {f.name: f.sql_type for f in FIELDS}

# Tayyor rang palitrasi — admin forma (rang tanlash) va rasmni rangga bog'lash bitta ro'yxatdan
# o'qiydi (`spec_palette` konteksti), shuning uchun nomlar/hekslar ikki joyda ayrilib ketmaydi.
PALETTE: tuple[tuple[str, str], ...] = (
    ("Oq", "#FFFFFF"), ("Sut", "#F4F1EA"), ("Kulrang", "#9CA3AF"), ("Qora", "#111827"),
    ("Qizil", "#EF4444"), ("To‘q qizil", "#B91C1C"), ("Pushti", "#EC4899"), ("To‘q sariq", "#F97316"),
    ("Sariq", "#EAB308"), ("Limon", "#84CC16"), ("Yashil", "#22C55E"), ("To‘q yashil", "#15803D"),
    ("Moviy", "#0EA5E9"), ("Ko‘k", "#2563EB"), ("To‘q ko‘k", "#1E3A8A"), ("Binafsha", "#8B5CF6"),
    ("Jigarrang", "#92400E"), ("Bej", "#E7D3B3"), ("Tilla", "#D4AF37"), ("Kumush", "#C0C0C0"),
)
PALETTE_HEX: dict[str, str] = {name: hex_ for name, hex_ in PALETTE}
_PALETTE_LOW: dict[str, str] = {name.lower(): hex_ for name, hex_ in PALETTE}

# O'zi yaratilgan rang: nom + HEX (rang tanlagichdan). `products.color_swatches` da saqlanadi.
_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def palette_names() -> list[str]:
    """Palitradagi rang nomlari (rasm ↔ rang bog'lanishini tekshirish uchun)."""
    return [name for name, _ in PALETTE]


def read_swatches(form: Mapping[str, Any]) -> Optional[dict[str, str]]:
    """Formadagi `spec_color_swatches` (JSON). Maydon bo'lmasa — None (eski forma, tegilmaydi)."""
    if "spec_color_swatches" not in form:
        return None
    raw = form.get("spec_color_swatches")
    if isinstance(raw, Mapping):
        return {str(k): str(v) for k, v in raw.items()}
    import json

    try:
        data = json.loads(str(raw or "{}"))
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, Mapping):
        return {}
    return {str(k): str(v) for k, v in data.items()}


def clean_swatches(swatches: Mapping[str, Any] | None, colors: Iterable[Any] | None) -> dict[str, str]:
    """Faqat tovarda BOR ranglar va to'g'ri HEX; nom `colors` dagi yozilishga keltiriladi."""
    canonical = {str(c).strip().lower(): str(c).strip() for c in (colors or []) if str(c).strip()}
    out: dict[str, str] = {}
    for name, hex_ in (swatches or {}).items():
        key = canonical.get(str(name).strip().lower())
        value = str(hex_ or "").strip().upper()
        if key and _HEX_RE.match(value):
            out[key] = value
    return out


def color_hex(colors: Iterable[Any] | None, custom: Mapping[str, Any] | None = None) -> dict[str, str]:
    """Nom → HEX (palitradan, bo'lmasa o'zi yaratilganlardan). Chiplar va rasm palitrasi shundan."""
    out: dict[str, str] = {}
    for raw in colors or []:
        name = str(raw).strip()
        if not name:
            continue
        out[name] = PALETTE_HEX.get(name) or _PALETTE_LOW.get(name.lower()) \
            or str((custom or {}).get(name) or "") or ""
    return out

_TRUE = {"1", "true", "yes", "y", "ha", "да", "da", "on"}
_FALSE = {"0", "false", "no", "n", "yo'q", "yo‘q", "нет", "off"}


def _num(value: Any) -> Decimal:
    if isinstance(value, bool):
        raise ValueError("son kutiladi")
    text = str(value).strip().replace(" ", "").replace(",", ".")
    if not text:
        raise ValueError("bo'sh")
    try:
        val = Decimal(text)
    except (InvalidOperation, ValueError):
        raise ValueError(f"son emas: {value!r}")
    if val < 0:
        raise ValueError("manfiy bo'lmasin")
    if val > Decimal("1000000000"):
        raise ValueError("juda katta")
    return val.quantize(Decimal("0.01"))


def _int(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("butun son kutiladi")
    text = str(value).strip().replace(" ", "").replace(",", ".")
    try:
        val = int(Decimal(text))
    except (InvalidOperation, ValueError):
        raise ValueError(f"butun son emas: {value!r}")
    if val < 0:
        raise ValueError("manfiy bo'lmasin")
    if val > 100000:
        raise ValueError("juda katta")
    return val


def _bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in _TRUE:
        return True
    if text in _FALSE or text == "":
        return False
    raise ValueError(f"ha/yo'q kutiladi: {value!r}")


def _text(value: Any, spec: Spec) -> str:
    text = re.sub(r"\s+", " ", str(value).strip())
    if len(text) > spec.max_len:
        text = text[: spec.max_len].rstrip()
    return text


def _long(value: Any) -> str:
    text = str(value).strip()
    return text[:MAX_LONG]


def _list(value: Any) -> list[str]:
    """Ro'yxat: haqiqiy list yoki vergul/yangi qator bilan ajratilgan matn."""
    if isinstance(value, (list, tuple)):
        items: Iterable[Any] = value
    else:
        items = re.split(r"[,;\n]", str(value))
    out: list[str] = []
    for item in items:
        if isinstance(item, Mapping):
            item = item.get("name") or item.get("url") or ""
        text = str(item).strip()[:120]
        if text and text not in out:
            out.append(text)
        if len(out) >= MAX_LIST:
            break
    return out


def _dict(value: Any) -> dict[str, str]:
    """Qo'shimcha maydonlar: obyekt yoki `kalit=qiymat` qatorlari."""
    out: dict[str, str] = {}
    if isinstance(value, Mapping):
        pairs = value.items()
    else:
        pairs = []
        for line in re.split(r"[;\n]", str(value)):
            if "=" in line:
                pairs.append(tuple(line.split("=", 1)))  # type: ignore[arg-type]
    for key, val in pairs:
        k = str(key).strip()[:60]
        if not k:
            continue
        out[k] = str(val).strip()[:200]
        if len(out) >= MAX_DICT:
            break
    return out


def normalize(values: Mapping[str, Any], *, strict: bool = True) -> dict[str, Any]:
    """Kelgan qiymatlarni tekshirib, faqat BOR kalitlarni qaytaradi (yo'qlari tegilmaydi).

    `strict=False` — yaroqsiz qiymat tashlab yuboriladi (Excel importda qatorni yiqitmasin).
    """
    out: dict[str, Any] = {}
    for name, raw in (values or {}).items():
        spec = BY_NAME.get(str(name))
        if spec is None or raw is None:
            continue
        if isinstance(raw, str) and not raw.strip() and spec.kind not in ("bool", "list", "dict"):
            continue
        try:
            if spec.kind == "num":
                out[name] = _num(raw)
            elif spec.kind == "int":
                out[name] = _int(raw)
            elif spec.kind == "bool":
                out[name] = _bool(raw)
            elif spec.kind == "text":
                text = _text(raw, spec)
                if spec.choices and text and text.lower() not in spec.choices:
                    raise ValueError(f"qiymat {', '.join(spec.choices)} dan biri bo'lsin")
                out[name] = text
            elif spec.kind == "long":
                out[name] = _long(raw)
            elif spec.kind == "list":
                out[name] = _list(raw)
            elif spec.kind == "dict":
                out[name] = _dict(raw)
        except ValueError as exc:
            if strict:
                raise ValueError(f"{spec.label}: {exc}") from None
            continue
    return out


def flatten(payload: Mapping[str, Any]) -> dict[str, Any]:
    """1C/Excel tanasi: `specs` ichidagi va yonma-yon (`height_mm`) kalitlarni birga oladi."""
    out: dict[str, Any] = {}
    nested = payload.get("specs") if isinstance(payload, Mapping) else None
    if isinstance(nested, Mapping):
        out.update({k: v for k, v in nested.items() if k in BY_NAME})
    for name in BY_NAME:
        if name in payload:
            out[name] = payload[name]
    return out


def has_any(payload: Mapping[str, Any]) -> bool:
    return any(k in payload for k in BY_NAME) or "specs" in payload


def apply(product: Any, values: Mapping[str, Any]) -> None:
    """Tovar obyektiga normalangan qiymatlarni yozadi. Chaqiruvchi commit qiladi."""
    for name, value in values.items():
        if name in BY_NAME:
            setattr(product, name, value)


def as_dict(product: Any) -> dict[str, Any]:
    """Tovardagi BO'SH BO'LMAGAN xususiyatlar (javob/Excel uchun)."""
    out: dict[str, Any] = {}
    for spec in FIELDS:
        value = getattr(product, spec.name, None)
        if value in (None, "", [], {}):
            continue
        if spec.kind == "num" and isinstance(value, Decimal):
            out[spec.name] = float(value)
        elif isinstance(value, Decimal):
            out[spec.name] = float(value)
        else:
            out[spec.name] = value
    return out


def _to_decimal(value: Any) -> Optional[Decimal]:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _short(value: Any, max_decimals: int = 2) -> str:
    """Sonni qisqa ko'rinishda: 30.00 → 30, 12.50 → 12,5."""
    num = _to_decimal(value)
    if num is None:
        return str(value)
    text = f"{num:.{max_decimals}f}".rstrip("0").rstrip(".")
    if text in ("", "-0"):
        text = "0"
    return text.replace(".", ",")


def _length_scale(mm: Decimal) -> tuple[Decimal, str]:
    """Uzunlik (mm bazasida) uchun eng qulay birlik: mm / sm / m / km."""
    mag = abs(mm)
    if mag < Decimal("10"):
        return Decimal("1"), "mm"
    if mag < Decimal("1000"):
        return Decimal("10"), "sm"
    if mag < Decimal("1000000"):
        return Decimal("1000"), "m"
    return Decimal("1000000"), "km"


def format_length_mm(value: Any) -> str:
    """Uzunlik (mm): 8 → «8 mm», 147 → «14,7 sm», 10000 → «10 m», 1500000 → «1,5 km»."""
    num = _to_decimal(value)
    if num is None:
        return f"{value} mm".strip()
    if num == 0:
        return "0 mm"
    div, unit = _length_scale(num)
    return f"{_short(num / div)} {unit}"


def format_dimensions_mm(values: Iterable[Any]) -> str:
    """O'lchamlar (bo'yi × eni × chuqurligi, mm): bitta umumiy qulay birlik tanlanadi.
    Masalan: 10000×5000 → «10×5 m», 300×200 → «30×20 sm», 8×4 → «8×4 mm», 2000000×1000000 → «2×1 km».
    Nisbat juda katta bo'lsa (masalan 10000 mm × 5 mm — kichigi 0 ga aylanib qolmasligi uchun) har biri
    o'z qulay birligida chiqariladi: «10 m × 5 mm»."""
    nums = [n for n in (_to_decimal(v) for v in values) if n is not None and n > 0]
    if not nums:
        return ""
    if len(nums) == 1:
        return format_length_mm(nums[0])
    div, unit = _length_scale(max(nums))
    if min(nums) / div < Decimal("0.01"):
        return " × ".join(format_length_mm(n) for n in nums)
    return "×".join(_short(n / div) for n in nums) + f" {unit}"


def format_weight_g(value: Any, *, allow_mg: bool = True) -> str:
    """Og'irlik (g bazasida): 0.5 → «500 mg», 500 → «500 g», 2500 → «2,5 kg», 1500000 → «1,5 t»."""
    num = _to_decimal(value)
    if num is None:
        return f"{value} g".strip()
    if num == 0:
        return "0 g"
    mag = abs(num)
    if allow_mg and mag < Decimal("1"):
        return f"{_short(num * Decimal('1000'))} mg"
    if mag < Decimal("1000"):
        return f"{_short(num)} g"
    if mag < Decimal("1000000"):
        return f"{_short(num / Decimal('1000'))} kg"
    return f"{_short(num / Decimal('1000000'))} t"


def format_volume_ml(value: Any) -> str:
    """Hajm (ml bazasida): 330 → «330 ml», 1500 → «1,5 l», 2500000 → «2,5 m³»."""
    num = _to_decimal(value)
    if num is None:
        return f"{value} ml".strip()
    if num == 0:
        return "0 ml"
    mag = abs(num)
    if mag < Decimal("1000"):
        return f"{_short(num)} ml"
    if mag < Decimal("1000000"):
        return f"{_short(num / Decimal('1000'))} l"
    return f"{_short(num / Decimal('1000000'))} m³"


def format_months(value: Any) -> str:
    """Muddat (oy bazasida): 6 → «6 oy», 12 → «12 oy», 18 → «1 yil 6 oy», 24 → «2 yil»."""
    try:
        months = int(value)
    except (ValueError, TypeError):
        return f"{value} oy".strip()
    if months <= 12:
        return f"{months} oy"
    years, rem = divmod(months, 12)
    return f"{years} yil {rem} oy" if rem else f"{years} yil"


def format_days(value: Any) -> str:
    """Saqlash muddati (kun bazasida): 14 → «14 kun», 90 → «3 oy», 365 → «1 yil», 545 → «1 yil 6 oy»."""
    try:
        days = int(value)
    except (ValueError, TypeError):
        return f"{value} kun".strip()
    if days <= 0 or days < 30:
        return f"{days} kun"
    if days >= 365:
        years, rem = divmod(days, 365)
        if rem == 0:
            return f"{years} yil"
        if rem % 30 == 0 and rem < 360:
            return f"{years} yil {rem // 30} oy"
        return f"{days} kun"
    if days % 30 == 0:
        return f"{days // 30} oy"
    return f"{days} kun"


def label_value(spec: Spec, value: Any) -> str:
    """Ko'rsatish uchun matn: aqlli o'lchov birligi (mm/sm/m/km, mg/g/kg/t, ml/l/m³, oy/yil, kun), ha/yo'q, ro'yxat."""
    if value in (None, "", [], {}):
        return ""
    if spec.kind == "bool":
        return "Ha" if value else "Yo'q"
    if spec.kind == "num":
        if spec.unit == "mm":
            return format_length_mm(value)
        if spec.unit == "g":
            return format_weight_g(value, allow_mg=(spec.name != "metal_weight_g"))
        if spec.unit == "ml":
            return format_volume_ml(value)
        num = _short(value)
        return f"{num} {spec.unit}".strip()
    if spec.kind == "list":
        return ", ".join(str(x) for x in value)
    if spec.kind == "dict":
        return ", ".join(f"{k}: {v}" for k, v in dict(value).items())
    if spec.kind == "int":
        if spec.unit == "oy":
            return format_months(value)
        if spec.unit == "kun":
            return format_days(value)
        return f"{value} {spec.unit}".strip()
    return str(value)


def _missing(spec: Spec, value: Any, product: Any) -> bool:
    """Qiymat yo'qmi — sahifada ko'rsatilmaydi. `0` ham yo'q (1C/forma «0 oy»/«0 mm» yuborsa
    «Kafolat muddati: 0 oy» degan ma'nosiz qator chiqmasin)."""
    if value in (None, "", [], {}):
        return True
    if spec.kind in ("num", "int") and not value:
        return True
    return False


def summary(product: Any) -> list[tuple[str, str]]:
    """[(label, ko'rinadigan qiymat)] — faqat to'ldirilganlari (karta/chek uchun)."""
    rows: list[tuple[str, str]] = []
    for spec in FIELDS:
        value = getattr(product, spec.name, None)
        if _missing(spec, value, product):
            continue
        text = label_value(spec, value)
        if text:
            rows.append((spec.label, text))
    return rows


# Do'kon ilovasi (Mini App) uchun: katalog kartasi va tovar sahifasi. `attributes` (erkin lug'at) va
# `documents` katalogda ko'rsatilmaydi — qolgan to'ldirilganlari yorliq + tayyor matn bilan beriladi.
SHOP_SKIP: tuple[str, ...] = ("attributes", "documents")


def for_display(product: Any) -> list[dict]:
    """Tovar sahifasi uchun TAYYOR qatorlar: [{"key", "label", "value", "group"}] — faqat to'ldirilganlari.
    `value` — ko'rsatish matni (aqlli birlik bilan, «Ha/Yo'q», ro'yxat) — `label_value` bilan bir xil qoida."""
    out: list[dict] = []
    for spec in FIELDS:
        if spec.name in SHOP_SKIP:
            continue
        value = getattr(product, spec.name, None)
        if spec.kind == "bool" and not value:      # «Yo'q» qatorini ko'rsatma — faqat haqiqiy ma'lumot
            continue
        if _missing(spec, value, product):
            continue
        text = label_value(spec, value)
        if not text:
            continue
        out.append({"key": spec.name, "label": spec.label, "value": text,
                    "group": GROUPS.get(spec.group, GROUPS["extra"])})
    return out


def highlights(product: Any, limit: int = 3) -> list[str]:
    """Katalog kartasidagi qisqa faktlar (eng foydali 2–3 tasi): kafolat, o'lcham (mm/sm/m/km), davlat,
    og'irlik (mg/g/kg/t), hajm (ml/l/m³), material. Faqat to'ldirilganlari; bo'sh ro'yxat — karta faqat
    nom/narx bilan chiziladi."""
    out: list[str] = []
    if getattr(product, "has_warranty", False):
        months = getattr(product, "warranty_months", None)
        out.append(f"{format_months(months)} kafolat" if months else "Kafolat bor")
    sizes = [getattr(product, name, None) for name in ("height_mm", "width_mm", "depth_mm")]
    sizes = [value for value in sizes if value]
    if sizes:
        dim_text = format_dimensions_mm(sizes[:3])
        if dim_text:
            out.append(dim_text)
    else:
        diameter = getattr(product, "diameter_mm", None)
        if diameter:
            out.append(f"Ø {format_length_mm(diameter)}")
    country = str(getattr(product, "country_of_origin", "") or "").strip()
    if country:
        out.append(country)
    weight = getattr(product, "weight_g", None)
    if weight:
        out.append(format_weight_g(weight))
    volume = getattr(product, "volume_ml", None)
    if volume:
        out.append(format_volume_ml(volume))
    material = str(getattr(product, "material", "") or "").strip()
    if material:
        out.append(material)
    return out[:limit]


def form_fields() -> list[dict]:
    """Admin formasi uchun guruhlangan tavsif (shablon chizadi). `FORM_HIDDEN` dagilari chiqmaydi."""
    out: list[dict] = []
    for key, title in GROUPS.items():
        out.append({"key": key, "title": title,
                    "fields": [{"name": f.name, "label": f.label, "kind": f.kind, "unit": f.unit,
                                "hint": f.hint, "choices": list(f.choices),
                                "max_len": f.max_len} for f in FIELDS
                               if f.group == key and f.name not in FORM_HIDDEN]})
    return out


def read_json(raw: Any) -> Optional[dict[str, Any]]:
    """`specs` — JSON matn yoki obyekt (panel formalari `spec_*` maydonlarini bilmaydigan chaqiruvchilar uchun:
    MX Agent amali, integratsiya). Xato — ValueError (o'zbekcha matn). `None` — maydon yo'q."""
    if raw is None:
        return None
    if isinstance(raw, Mapping):
        return {str(k): v for k, v in raw.items()}
    import json

    try:
        data = json.loads(str(raw or "{}"))
    except (TypeError, ValueError):
        raise ValueError("JSON xato — obyekt kutiladi") from None
    if not isinstance(data, Mapping):
        raise ValueError("obyekt kutiladi")
    return {str(k): v for k, v in data.items()}


def read_form(form: Mapping[str, Any], prefix: str = "spec_") -> Optional[dict[str, Any]]:
    """Admin forma: `spec_<nom>` maydonlari. Forma maydonlarni bilmasa (eski forma) — `None`
    (hech narsa o'zgarmaydi)."""
    if str(form.get("specs_present") or "") != "1":
        return None
    raw: dict[str, Any] = {}
    for spec in FIELDS:
        key = prefix + spec.name
        if key not in form:
            continue
        value = form.get(key)
        if spec.kind == "bool":
            raw[spec.name] = value          # checkbox: "1" yoki yo'q
        else:
            raw[spec.name] = value
    return raw
