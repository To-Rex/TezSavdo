"""Tovar modellari va tavsiflari (egasining talabi 2026-12-12).

Bitta tovarning bir nechta modeli bo'lishi mumkin (masalan telefonning 128 GB / 256 GB,
kiyimning S/M/L variantlari). Model — tovar ichidagi **qo'shimcha** qatlam:

* `products.models` — JSONB ro'yxat. Har model: `code`, `name`, `barcode`, `stock`,
  `colors[]`, `image_ids[]` (ixtiyoriy; bo'sh bo'lsa ranglar bo'yicha filtrlanadi),
  `description`, `description_html`, `specs` (tovar tavsiflarining ustidan yozadigan
  qiymatlar — bo'sh maydon tovardan meros olinadi).
* `products.description` / `products.description_html` — tovar darajasidagi qisqa va
  to'liq (HTML) tavsif; modelda o'ziniki bo'lmasa shu ishlatiladi.
* Modellar tovar qoldig'i/narxini O'ZGARTIRMAYDI: `stock` — ko'rsatish uchun (agar
  model alohida SKU bo'lsa, uni alohida tovar qilib yuritish kerak). Kassa, 1C va
  ombor kontraktlariga ta'sir qilmaydi.

HTML tavsif **serverda tozalanadi** (faqat xavfsiz teglar) — mini ilova uni
`innerHTML` bilan chiqaradi. Ruxsat etilganlar: p, br, strong/b, em/i, u, s,
ul/ol/li, h2–h4, blockquote, a (faqat http/https), code, pre.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal
from html import escape
from html.parser import HTMLParser
from typing import Any, Iterable, Mapping

from apps.product import specs as product_specs

MAX_MODELS = 50
MAX_DESCRIPTION = 2000
MAX_HTML = 20000
MAX_COLORS = 30
MAX_IMAGE_IDS = 30

_ALLOWED_TAGS = {
    "p", "br", "strong", "b", "em", "i", "u", "s", "ul", "ol", "li",
    "h2", "h3", "h4", "blockquote", "a", "code", "pre",
}
_VOID_TAGS = {"br"}
_SAFE_HREF = re.compile(r"^https?://", re.I)


class _Sanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.out: list[str] = []
        self.stack: list[str] = []

    def _emit(self, text: str) -> None:
        if sum(len(x) for x in self.out) < MAX_HTML:
            self.out.append(text)

    def handle_starttag(self, tag: str, attrs) -> None:  # noqa: ANN001
        tag = tag.lower()
        if tag not in _ALLOWED_TAGS:
            return
        if tag == "a":
            href = ""
            title = ""
            for key, value in attrs:
                if key.lower() == "href" and value:
                    href = str(value).strip()
                elif key.lower() == "title" and value:
                    title = str(value).strip()[:200]
            if not _SAFE_HREF.match(href):
                return
            extra = ' href="' + escape(href, quote=True) + '" target="_blank" rel="noopener noreferrer"'
            if title:
                extra += ' title="' + escape(title, quote=True) + '"'
            self._emit("<a" + extra + ">")
        else:
            self._emit("<" + tag + ">")
        if tag not in _VOID_TAGS:
            self.stack.append(tag)

    def handle_startendtag(self, tag: str, attrs) -> None:  # noqa: ANN001
        tag = tag.lower()
        if tag in _VOID_TAGS:
            self._emit("<" + tag + ">")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag not in _ALLOWED_TAGS or tag in _VOID_TAGS:
            return
        if tag not in self.stack:
            return
        while self.stack:
            top = self.stack.pop()
            self._emit("</" + top + ">")
            if top == tag:
                break

    def handle_data(self, data: str) -> None:
        self._emit(escape(data))

    def handle_entityref(self, name: str) -> None:
        self._emit("&" + name + ";")

    def handle_charref(self, name: str) -> None:
        self._emit("&#" + name + ";")

    def close(self) -> None:
        super().close()
        while self.stack:
            self._emit("</" + self.stack.pop() + ">")


def sanitize_html(raw: Any) -> str:
    """Xavfsiz HTML (faqat ruxsat etilgan teglar/atributlar). Matn — escape qilinadi."""
    text = str(raw or "").strip()
    if not text:
        return ""
    text = text[:MAX_HTML * 2]          # parser xotirasi uchun oldindan cheklov
    parser = _Sanitizer()
    try:
        parser.feed(text)
        parser.close()
    except Exception:  # noqa: BLE001 — buzuq HTML tavsifni yiqitmasin
        return escape(text[:MAX_DESCRIPTION])
    return "".join(parser.out)[:MAX_HTML]


def clean_text(raw: Any, limit: int = MAX_DESCRIPTION) -> str:
    return str(raw or "").strip()[:limit]


def _clean_colors(raw: Any) -> list[str]:
    if isinstance(raw, str):
        items = re.split(r"[,;]", raw)
    elif isinstance(raw, (list, tuple)):
        items = list(raw)
    else:
        items = []
    out: list[str] = []
    for item in items:
        name = str(item or "").strip()
        if name and name not in out:
            out.append(name[:80])
        if len(out) >= MAX_COLORS:
            break
    return out


_NEW_TOKEN = re.compile(r"^new:([A-Za-z0-9_-]{1,24})$")


def _clean_image_ids(raw: Any, allow_tokens: bool = False) -> list[int | str]:
    """Model rasm bog'lanishi: galereya id'lari (`0` — asosiy) yoki vaqtinchalik `new:<token>`.

    `allow_tokens` faqat ADMIN formasida: yangi tovarda rasmlar hali bazada yo'q — foydalanuvchi
    hozir yuklayotgan fayllarni modelga bog'laydi. Saqlashdan oldin tokenlar haqiqiy id'ga
    almashtiriladi (`resolve_image_tokens`); 1C/API yo'llarida token qabul qilinmaydi.
    """
    if isinstance(raw, str):
        items: Iterable[Any] = re.split(r"[,;\s]+", raw)
    elif isinstance(raw, (list, tuple)):
        items = raw
    else:
        items = []
    out: list[int | str] = []
    for item in items:
        text = str(item).strip()
        if allow_tokens and _NEW_TOKEN.match(text):
            if text not in out:
                out.append(text)
            if len(out) >= MAX_IMAGE_IDS:
                break
            continue
        try:
            val = int(text)
        except (TypeError, ValueError):
            continue
        if val >= 0 and val not in out:
            out.append(val)
        if len(out) >= MAX_IMAGE_IDS:
            break
    return out


def _clean_color_images(raw: Any, colors: list[str],
                        allow_tokens: bool = False) -> tuple[list[str], dict[str, list[int | str]]]:
    """Model ranglariga biriktirilgan rasmlar: `{"Qora": [0, 7], "Oq": ["new:0"]}`.

    Rang nomi modelning `colors` ro'yxatidagi kanonik yozilishga keltiriladi; agar `color_images` da
    bor rang `colors` ga kiritilmagan bo'lsa — avtomatik qo'shiladi. Bo'sh ro'yxatlar saqlanmaydi.
    """
    merged_colors = list(colors)
    if not isinstance(raw, Mapping) or not raw:
        return merged_colors, {}
    palette_canon = {name.lower(): name for name in product_specs.palette_names()}
    by_low = {c.lower(): c for c in merged_colors}
    out: dict[str, list[int | str]] = {}
    for raw_name, raw_ids in raw.items():
        cname = str(raw_name or "").strip()[:80]
        if not cname:
            continue
        low = cname.lower()
        if low in by_low:
            canon = by_low[low]
        else:
            if len(merged_colors) >= MAX_COLORS:
                continue
            canon = palette_canon.get(low, cname)
            merged_colors.append(canon)
            by_low[low] = canon
        ids = _clean_image_ids(raw_ids, allow_tokens)
        if not ids:
            continue
        bucket = out.setdefault(canon, [])
        for item in ids:
            if item not in bucket and len(bucket) < MAX_IMAGE_IDS:
                bucket.append(item)
    return merged_colors, out


def all_colors(product: Any) -> list[str]:
    """Tovar va uning barcha modellaridagi ranglar — o'zi yaratilgan HEX ranglar (`color_swatches`)
    faqat model ichida ishlatilganda ham yo'qolib ketmasligi uchun."""
    out: list[str] = list(getattr(product, "colors", None) or [])
    seen = {str(c).strip().lower() for c in out if str(c).strip()}
    for model in getattr(product, "models", None) or []:
        if not isinstance(model, Mapping):
            continue
        for c in model.get("colors") or []:
            name = str(c or "").strip()
            if name and name.lower() not in seen:
                seen.add(name.lower())
                out.append(name)
    return out
def _clean_stock(raw: Any) -> int | float | None:
    if raw in (None, ""):
        return None
    try:
        val = float(str(raw).replace(" ", "").replace(",", "."))
    except (TypeError, ValueError):
        return None
    if val < 0:
        return None
    return int(val) if val.is_integer() else round(val, 3)


def _slug(raw: Any, index: int) -> str:
    text = re.sub(r"[^a-z0-9_-]+", "-", str(raw or "").lower(), flags=re.I).strip("-")
    return (text or "model-" + str(index + 1))[:60]


def _json_value(value: Any) -> Any:
    """JSONB uchun xavfsiz qiymat: Decimal → int/float, ro'yxat/lug'at ichida ham."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, Mapping):
        return {str(k): _json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def normalize_models(raw: Any, allow_tokens: bool = False) -> list[dict]:
    """`products.models` ni tekshiradi/tozalaydi. Xato — ValueError (o'zbekcha).

    `allow_tokens=True` — faqat admin forma yo'li: `image_ids` da `new:<token>` vaqtinchalik
    bog'lanish bo'lishi mumkin (rasm saqlangach haqiqiy id'ga almashtiriladi)."""
    if raw in (None, "", []):
        return []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            raise ValueError("Modellar ro'yxati noto'g'ri (JSON kutilgan)")
    if isinstance(raw, Mapping):
        raw = [raw]
    if not isinstance(raw, (list, tuple)):
        raise ValueError("Modellar ro'yxati bo'lishi kerak")
    if len(raw) > MAX_MODELS:
        raise ValueError(f"Ko'pi bilan {MAX_MODELS} ta model qo'shiladi")
    out: list[dict] = []
    used: set[str] = set()
    for idx, item in enumerate(raw):
        if not isinstance(item, Mapping):
            continue
        name = clean_text(item.get("name"), 200)
        if not name:
            continue
        code = _slug(item.get("code") or name, idx)
        base = code
        n = 2
        while code in used:
            code = f"{base}-{n}"
            n += 1
        used.add(code)
        colors, color_images = _clean_color_images(
            item.get("color_images"), _clean_colors(item.get("colors")), allow_tokens,
        )
        model = {
            "code": code,
            "name": name,
            "barcode": clean_text(item.get("barcode"), 50) or None,
            "stock": _clean_stock(item.get("stock")),
            "colors": colors,
            "image_ids": _clean_image_ids(item.get("image_ids"), allow_tokens),
            "color_images": color_images,
            "description": clean_text(item.get("description")),
            "description_html": sanitize_html(item.get("description_html")),
            "specs": {},
        }
        specs_raw = item.get("specs")
        if isinstance(specs_raw, Mapping) and specs_raw:
            try:
                cleaned_specs = product_specs.normalize(
                    {str(k): v for k, v in specs_raw.items() if str(k) in product_specs.BY_NAME},
                    strict=False,
                )
                model["specs"] = {str(k): _json_value(v) for k, v in cleaned_specs.items()}
            except ValueError:
                model["specs"] = {}
        out.append(model)
    return out


def reconcile_image_ids(models: Any, valid_ids: Iterable[Any]) -> list[dict]:
    """Model `image_ids` va `color_images` ni mavjud rasmlar bilan cheklaydi (0 — asosiy rasm).

    Rasm o'chirilganda/reorderda eski id qolib ketmasin: rasm id'lari JSONB ichida, referens yo'q —
    shu funksiya galereya o'zgarganda chaqiriladi (galereya `remove` / `remove_main` / `reorder`,
    admin saqlash). Bo'sh ro'yxat — model rangi bo'yicha filtrlaydi (avvalgi xatti-harakat)."""
    valid = {int(i) for i in (valid_ids or []) if i is not None}

    def _filter(seq: Any) -> list[int]:
        ids: list[int] = []
        for raw in seq or []:
            try:
                val = int(raw)
            except (TypeError, ValueError):
                continue
            if val in valid and val not in ids:
                ids.append(val)
        return ids

    out: list[dict] = []
    for item in models or []:
        if not isinstance(item, Mapping):
            continue
        row = dict(item)
        row["image_ids"] = _filter(row.get("image_ids"))
        if "color_images" in row and isinstance(row.get("color_images"), Mapping):
            cimgs: dict[str, list[int]] = {}
            for cname, seq in row["color_images"].items():
                kept = _filter(seq)
                if kept and str(cname).strip():
                    cimgs[str(cname).strip()] = kept
            row["color_images"] = cimgs
        out.append(row)
    return out


def resolve_image_tokens(models: Any, new_ids: Mapping[str, Any], *,
                         new_index: Mapping[str, Any] | None = None) -> list[dict]:
    """Vaqtinchalik `new:<token>` bog'lanishlarni haqiqiy galereya id'lariga almashtiradi.

    `new_ids` — token → id (yoki, `new_index` berilsa, token → yuklash tartibi; undan keyin
    `new_ids` dan id olinadi). Topilmagan token (fayl yuklanmadi) jimgina tushib qoladi.
    `image_ids` va `color_images` ichidagi tokenlar bir xil qoida bilan yechiladi.
    """
    resolved: dict[str, int] = {}
    for token, value in (new_ids or {}).items():
        try:
            resolved[str(token)] = int(value)
        except (TypeError, ValueError):
            continue

    def _resolve_seq(seq: Any) -> list[int]:
        ids: list[int] = []
        for raw in seq or []:
            if isinstance(raw, str) and raw.startswith("new:"):
                token = raw[4:]
                if new_index is not None:
                    try:
                        token = str(new_index.get(token))
                    except Exception:  # noqa: BLE001
                        continue
                val = resolved.get(token)
                if val is None:
                    continue
            else:
                try:
                    val = int(raw)
                except (TypeError, ValueError):
                    continue
            if val not in ids:
                ids.append(val)
        return ids

    out: list[dict] = []
    for item in models or []:
        if not isinstance(item, Mapping):
            continue
        row = dict(item)
        row["image_ids"] = _resolve_seq(row.get("image_ids"))
        if "color_images" in row and isinstance(row.get("color_images"), Mapping):
            cimgs: dict[str, list[int]] = {}
            for cname, seq in row["color_images"].items():
                kept = _resolve_seq(seq)
                if kept and str(cname).strip():
                    cimgs[str(cname).strip()] = kept
            row["color_images"] = cimgs
        out.append(row)
    return out


def remap_main(models: Any, promoted_id: int, demoted_id: int | None) -> list[dict]:
    """Asosiy rasm almashganda model id'larini ko'chiradi: `promoted_id` → 0, 0 → `demoted_id` (bo'lsa)."""
    def _remap_seq(seq: Any) -> list[int]:
        ids: list[int] = []
        for raw in seq or []:
            try:
                val = int(raw)
            except (TypeError, ValueError):
                continue
            if val == promoted_id:
                val = 0
            elif val == 0 and demoted_id is not None:
                val = int(demoted_id)
            elif val == 0:
                continue
            if val not in ids:
                ids.append(val)
        return ids

    out: list[dict] = []
    for item in models or []:
        if not isinstance(item, Mapping):
            continue
        row = dict(item)
        row["image_ids"] = _remap_seq(row.get("image_ids"))
        if "color_images" in row and isinstance(row.get("color_images"), Mapping):
            cimgs: dict[str, list[int]] = {}
            for cname, seq in row["color_images"].items():
                kept = _remap_seq(seq)
                if kept and str(cname).strip():
                    cimgs[str(cname).strip()] = kept
            row["color_images"] = cimgs
        out.append(row)
    return out


async def reconcile_product(session: Any, product: Any, *, remap: tuple[int, int | None] | None = None) -> None:
    """Tovar modellaridagi `image_ids` ni joriy galereyaga moslaydi (commit — chaqiruvchida)."""
    if not getattr(product, "models", None):
        return
    from apps.product import gallery

    rows = await gallery.rows(session, product.id)
    valid = {row.id for row in rows}
    if getattr(product, "image_updated_at", None) is not None:
        valid.add(0)
    base = remap_main(product.models, *remap) if remap else product.models
    cleaned = reconcile_image_ids(base, valid)
    product.models = cleaned or None


def model_specs(product: Any, model: Mapping[str, Any]) -> dict[str, Any]:
    """Model tavsiflari — tovar tavsiflarining ustidan yozilgan (bo'sh — meros)."""
    from types import SimpleNamespace

    overrides = dict(model.get("specs") or {})
    values: dict[str, Any] = {}
    for spec in product_specs.FIELDS:
        values[spec.name] = overrides.get(spec.name, getattr(product, spec.name, None))
    proxy = SimpleNamespace(**values)
    return proxy
