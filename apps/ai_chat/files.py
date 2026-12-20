"""Suhbatga fayl biriktirish: rasm yoki hujjat.

  * Rasm (PNG / JPEG / WEBP / GIF / BMP) — Pillow bilan ochiladi, katta tomoni `IMAGE_SIDE` gacha kichraytiriladi va
    JPEG qilib saqlanadi; modelga rasm sifatida boradi (model rasmni tushunmasa provayder xato qaytaradi).
  * Excel (.xlsx) — varaqlar matnga (tab bilan ajratilgan qatorlar); CSV / TXT / JSON / MD / LOG / XML / SQL — matn.
    Matn `MAX_TEXT` belgigacha olinadi (kattasi kesiladi va bu aytiladi) va foydalanuvchi xabariga qo'shib yuboriladi.
  * Boshqa turlar (PDF, Word, arxiv…) qabul qilinmaydi.

Fayl kompaniya bazasida (`ai_chat_files`), faqat yuklagan odamga ko'rinadi. Fayl mazmuni — ma'lumot, ko'rsatma emas
(system matnida aytilgan).
"""
from __future__ import annotations

import io
import os
import zipfile

MAX_BYTES = 10 * 1024 * 1024
MAX_TEXT = 40_000              # modelga boradigan matn (belgi)
MAX_PIXELS = 60_000_000
IMAGE_SIDE = 1568
MAX_FILES_PER_MESSAGE = 4
SHEET_ROWS = 2000

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
TEXT_EXT = {".csv", ".txt", ".json", ".md", ".log", ".xml", ".sql", ".yaml", ".yml", ".tsv", ".html", ".ini"}
ACCEPT = ",".join(sorted(IMAGE_EXT | TEXT_EXT | {".xlsx"}))


class FileRefused(ValueError):
    """Foydalanuvchiga ko'rsatiladigan sabab."""


def _clip(text: str) -> str:
    text = text.replace("\x00", "")
    if len(text) <= MAX_TEXT:
        return text
    return text[:MAX_TEXT] + f"\n… [fayl kesildi: jami {len(text)} belgi, birinchi {MAX_TEXT} tasi olindi]"


def _image(raw: bytes) -> bytes:
    from PIL import Image, ImageOps

    try:
        img = Image.open(io.BytesIO(raw))
        if img.width * img.height > MAX_PIXELS:
            raise FileRefused("Rasm juda katta (o'lchami)")
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            img = img.convert("RGBA")
            flat = Image.new("RGB", img.size, (255, 255, 255))
            flat.paste(img, mask=img.split()[-1])
            img = flat
        else:
            img = img.convert("RGB")
        img.thumbnail((IMAGE_SIDE, IMAGE_SIDE))
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=85, optimize=True)
        return out.getvalue()
    except FileRefused:
        raise
    except Exception as e:  # noqa: BLE001
        raise FileRefused("Rasm ochilmadi — fayl buzilgan yoki rasm emas") from e


def _xlsx(raw: bytes) -> str:
    import openpyxl

    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if sum(i.file_size for i in z.infolist()) > 200 * 1024 * 1024:
                raise FileRefused("Excel fayli juda katta")
        book = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except FileRefused:
        raise
    except Exception as e:  # noqa: BLE001
        raise FileRefused("Excel fayli ochilmadi (.xlsx bo'lishi kerak)") from e
    parts: list[str] = []
    size = 0
    try:
        for sheet in book.worksheets:
            parts.append(f"## Varaq: {sheet.title}")
            for n, row in enumerate(sheet.iter_rows(values_only=True)):
                if n >= SHEET_ROWS or size > MAX_TEXT:
                    parts.append("… [varaq kesildi]")
                    break
                cells = ["" if v is None else str(v) for v in row]
                while cells and not cells[-1]:
                    cells.pop()
                if not cells:
                    continue
                line = "\t".join(cells)
                size += len(line) + 1
                parts.append(line)
            if size > MAX_TEXT:
                break
    finally:
        book.close()
    return _clip("\n".join(parts))


def _text(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1251"):
        try:
            return _clip(raw.decode(encoding))
        except UnicodeDecodeError:
            continue
    return _clip(raw.decode("utf-8", "replace"))


def ingest(name: str, raw: bytes) -> dict:
    """Yuklangan fayl → saqlanadigan ko'rinish: {name, kind, mime, size, data | text}. Qabul qilinmasa `FileRefused`."""
    name = os.path.basename((name or "fayl").replace("\\", "/")).strip()[:200] or "fayl"
    if not raw:
        raise FileRefused("Fayl bo'sh")
    if len(raw) > MAX_BYTES:
        raise FileRefused(f"Fayl juda katta — ko'pi bilan {MAX_BYTES // (1024 * 1024)} MB")
    ext = os.path.splitext(name)[1].lower()
    if ext in IMAGE_EXT:
        data = _image(raw)
        return {"name": name, "kind": "IMAGE", "mime": "image/jpeg", "size": len(data), "data": data, "text": None}
    if ext == ".xlsx":
        text = _xlsx(raw)
    elif ext in TEXT_EXT:
        text = _text(raw)
    else:
        raise FileRefused("Bu fayl turi qo'llanmaydi. Mumkin: rasm (PNG, JPG, WEBP), Excel (.xlsx), CSV va matn fayllari")
    if not text.strip():
        raise FileRefused("Fayl ichida matn topilmadi")
    return {"name": name, "kind": "TEXT", "mime": "text/plain", "size": len(raw), "data": None, "text": text}
