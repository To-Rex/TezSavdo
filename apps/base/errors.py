"""Yagona xato formati: har bir xato javobi nima bo'lganini o'zbekcha aytadi.

Har qanday xato (HTTPException, validatsiya, bazaviy cheklov, kutilmagan
istisno) bitta ko'rinishda qaytadi:

    {
      "detail":  "Kassa 7 (Naqd pul) 1 (Асосий филиал) filialiga tegishli, ...",
      "message": "...xuddi shu matn...",
      "error": {
        "status": 400,
        "code": "CASHBOX_BRANCH_MISMATCH",
        "message": "...o'zbekcha izoh...",
        "detail": "cashbox 7 (Naqd pul) belongs to branch ...",   ← asl (inglizcha) matn
        "path": "/api/v1/sales/", "method": "POST",
        "request_id": "3f9c1a7b2d4e", "time": "2026-09-08T18:30:00"
      }
    }

`detail` avvalgidek mavjud (kassa dasturi va 1C uni ko'rsatadi), faqat endi
tushunarli o'zbekcha matn. Asl inglizcha matn `error.detail` da saqlanadi.
Validatsiya xatolarida `errors[]` (maydon, muammo, kelgan qiymat) ham qoladi.
`request_id` server logida ham bor — muammoni topishga yordam beradi.
"""
import logging
import os
import re
import traceback
import uuid
from datetime import datetime
from typing import Any, Callable

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("mxsell.errors")

DEBUG = os.getenv("DEBUG", "false").strip().lower() in ("1", "true", "yes")

# HTTP holat → umumiy o'zbekcha sarlavha
STATUS_UZ = {
    400: "So'rov noto'g'ri",
    401: "Avtorizatsiya talab qilinadi",
    403: "Ruxsat yo'q",
    404: "Topilmadi",
    405: "Bu metod ruxsat etilmagan",
    408: "So'rov kutish vaqti tugadi",
    409: "Ziddiyat",
    413: "So'rov juda katta",
    415: "Fayl turi qo'llab-quvvatlanmaydi",
    422: "So'rov ma'lumotlari xato",
    429: "Juda ko'p so'rov",
    500: "Serverda ichki xato",
    502: "Tashqi xizmat javob bermadi",
    503: "Xizmat vaqtincha mavjud emas",
    504: "Kutish vaqti tugadi",
}

STATUS_CODE = {
    400: "BAD_REQUEST", 401: "NOT_AUTHENTICATED", 403: "FORBIDDEN", 404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED", 409: "CONFLICT", 413: "TOO_LARGE", 415: "UNSUPPORTED_MEDIA",
    422: "VALIDATION", 429: "RATE_LIMITED", 500: "INTERNAL_ERROR", 502: "UPSTREAM_ERROR",
    503: "UNAVAILABLE", 504: "TIMEOUT",
}

# "<Nima> not found" — nima ekanini o'zbekcha aytish uchun
ENTITY_UZ = {
    "user": "Foydalanuvchi", "target user": "Foydalanuvchi", "product": "Tovar",
    "company": "Kompaniya", "customer": "Mijoz", "branch": "Filial", "warehouse": "Ombor",
    "sale": "Sotuv", "return": "Qaytarish", "cashbox": "Kassa", "category": "Kategoriya",
    "brand": "Brend", "promotion": "Aksiya", "device": "Qurilma", "notification": "Bildirishnoma",
    "location": "Joylashuv", "app": "Ilova", "version": "Versiya", "security key": "Xavfsizlik kaliti",
    "marking code": "Markirovka kodi", "fiscal receipt": "Fiskal chek", "queue item": "Navbat yozuvi",
    "working session": "Ish sessiyasi", "alembic version": "Alembic versiyasi", "stock": "Qoldiq",
    "price": "Narx", "payment": "To'lov", "token": "Token",
}

DOC_UZ = {"sale": "sotuv", "return": "qaytarish"}


def _entity(name: str) -> str:
    return ENTITY_UZ.get(name.strip().lower(), name.strip())


# (regex, kod, o'zbekcha matn yasovchi) — birinchi mos kelgani ishlatiladi
RULES: list[tuple[re.Pattern, str, Callable[[re.Match], str]]] = [
    (re.compile(r"^(Not authenticated|Unauthorized)$"), "NOT_AUTHENTICATED",
     lambda m: "Avtorizatsiya yo'q: 'Authorization: Bearer <token>' sarlavhasi yuborilmagan, token noto'g'ri yoki eskirgan. Qayta login qiling (POST /api/v1/authentication/login)."),
    (re.compile(r"^Invalid or expired refresh token$"), "TOKEN_EXPIRED",
     lambda m: "Refresh token noto'g'ri yoki eskirgan. Qayta login qiling."),
    (re.compile(r"^Incorrect username or password$"), "BAD_CREDENTIALS",
     lambda m: "Login yoki parol noto'g'ri."),
    (re.compile(r"^Account is not active$"), "ACCOUNT_INACTIVE",
     lambda m: "Bu hisob faol emas. Administrator hisobni faollashtirishi kerak."),
    (re.compile(r"^Too many login attempts"), "RATE_LIMITED",
     lambda m: "Juda ko'p muvaffaqiyatsiz urinish. Bir necha daqiqadan keyin qayta urinib ko'ring."),
    (re.compile(r"^Not enough permissions$"), "FORBIDDEN",
     lambda m: "Ruxsat yo'q: sizning rolingiz bu amalni bajara olmaydi."),
    (re.compile(r"^Insufficient permissions"), "FORBIDDEN",
     lambda m: "Ruxsat yo'q: bu amal uchun ADMIN yoki MANAGER roli kerak."),
    (re.compile(r"^Only superadmin can (.+?)\.?$"), "FORBIDDEN",
     lambda m: f"Ruxsat yo'q: bu amalni ({m.group(1)}) faqat SUPERADMIN bajara oladi."),
    (re.compile(r"^Only (admins|field agents) can (.+?)\.?$"), "FORBIDDEN",
     lambda m: f"Ruxsat yo'q: bu amalni ({m.group(2)}) faqat {'admin' if m.group(1) == 'admins' else 'dala agenti'} bajara oladi."),
    (re.compile(r"^Only SELECT queries are allowed$"), "FORBIDDEN",
     lambda m: "Faqat SELECT so'rovlariga ruxsat berilgan."),
    (re.compile(r"^Cannot assign records to another company$"), "COMPANY_MISMATCH",
     lambda m: "Yozuvni boshqa kompaniyaga biriktirib bo'lmaydi — faqat o'z kompaniyangiz."),
    (re.compile(r"^(Company|App) ID mismatch$"), "ID_MISMATCH",
     lambda m: f"{'Kompaniya' if m.group(1) == 'Company' else 'Ilova'} ID si mos kelmaydi: URL dagi va tanadagi id bir xil bo'lishi kerak."),
    (re.compile(r"^Invalid company_id$"), "COMPANY_NOT_FOUND",
     lambda m: "company_id noto'g'ri: bunday kompaniya yo'q."),
    (re.compile(r"^Products not found: (.+)$"), "PRODUCT_NOT_FOUND",
     lambda m: f"Tovarlar topilmadi: {m.group(1)}. items[].product_id bazadagi mavjud tovarga ishora qilishi kerak."),
    (re.compile(r"^Cashboxes not found: (.+)$"), "CASHBOX_NOT_FOUND",
     lambda m: f"Kassalar topilmadi: {m.group(1)}. cashbox_id (sotuvda yoki to'lovda) mavjud kassaga ishora qilishi kerak."),
    (re.compile(r"^Branch with external_id '(.+?)' not found$"), "BRANCH_NOT_FOUND",
     lambda m: f"'{m.group(1)}' kodli filial topilmadi."),
    (re.compile(r"^Branch external_id '(.+?)' already exists$"), "ALREADY_EXISTS",
     lambda m: f"'{m.group(1)}' kodli filial allaqachon bor."),
    (re.compile(r"^cashbox (\d+) \((.+?)\) belongs to branch (.+?), but the (sale|return) is for branch (.+?)\."), "CASHBOX_BRANCH_MISMATCH",
     lambda m: (f"Kassa {m.group(1)} ({m.group(2)}) {m.group(3)} filialiga tegishli, {DOC_UZ[m.group(4)]} esa "
                f"{m.group(5)} filialiniki. {DOC_UZ[m.group(4)].capitalize()}ni faqat o'z filialingiz kassasi bilan yuboring "
                f"(kassa dasturida kassani qayta tanlang yoki 1C dan shu filialga kassa yuboring).")),
    (re.compile(r"^total_amount does not match"), "TOTAL_MISMATCH",
     lambda m: "total_amount tovarlar summasidan chegirmani ayirganiga teng emas. items[].amount, discount_amount va total_amount ni tekshiring."),
    (re.compile(r"^Duplicate (sale|return) conflict$"), "DUPLICATE",
     lambda m: f"Bu external_id bilan {DOC_UZ[m.group(1)]} allaqachon qabul qilingan (parallel so'rov). Qayta yuborish shart emas."),
    (re.compile(r"^Product (\d+) is not in the original sale$"), "RETURN_PRODUCT_MISMATCH",
     lambda m: f"{m.group(1)} tovar asl sotuvda yo'q — faqat shu sotuvda sotilgan tovarni qaytarish mumkin."),
    (re.compile(r"^Unknown entity_type '(.+?)'\. Supported: (.+)$"), "UNKNOWN_ENTITY_TYPE",
     lambda m: f"Noma'lum entity_type '{m.group(1)}'. Mumkin bo'lganlari: {m.group(2)}."),
    (re.compile(r"^PATCH supports only (.+?), got '(.+?)'$"), "UNSUPPORTED_ENTITY",
     lambda m: f"PATCH faqat {m.group(1)} uchun ishlaydi; kelgan: '{m.group(2)}'. Boshqa turlar uchun POST ishlating."),
    (re.compile(r"^Integrity error while (?:saving|correcting) (.+?): (.+)$", re.S), "INTEGRITY_ERROR",
     lambda m: f"{m.group(1)} saqlashda bazaviy cheklov buzildi: {translate_pg_detail(m.group(2))}"),
    (re.compile(r"^(Username or email|Username) already exists$"), "ALREADY_EXISTS",
     lambda m: "Bunday login yoki email allaqachon ro'yxatdan o'tgan."),
    (re.compile(r"^(Barcode|One of barcodes) already exists$"), "ALREADY_EXISTS",
     lambda m: "Bu shtrix-kod allaqachon boshqa tovarga biriktirilgan."),
    (re.compile(r"^Device with this UUID already exists$"), "ALREADY_EXISTS",
     lambda m: "Bu UUID bilan qurilma allaqachon ro'yxatda."),
    (re.compile(r"^(.+?) already exists\.?( Please rename your file\.)?$"), "ALREADY_EXISTS",
     lambda m: f"Allaqachon mavjud: {m.group(1)}."),
    (re.compile(r"^(\w[\w ]*?) not found$", re.I), "NOT_FOUND",
     lambda m: f"{_entity(m.group(1))} topilmadi: so'ralgan id yoki kod bazada yo'q (yoki sizning kompaniyangizga tegishli emas)."),
    (re.compile(r"^Not Found$"), "NOT_FOUND",
     lambda m: "Bunday manzil (endpoint) yo'q. URL va HTTP metodini tekshiring."),
    (re.compile(r"^Method Not Allowed$"), "METHOD_NOT_ALLOWED",
     lambda m: "Bu manzil uchun bunday HTTP metod yo'q (masalan GET o'rniga POST kerak)."),
    (re.compile(r"^Internal Server Error$"), "INTERNAL_ERROR",
     lambda m: "Serverda ichki xato. request_id bilan administratorga murojaat qiling."),
    (re.compile(r"^Invalid password$"), "BAD_PASSWORD", lambda m: "Parol noto'g'ri."),
    (re.compile(r"^Invalid security key$|^Security key mismatch for company$"), "BAD_SECURITY_KEY",
     lambda m: "Xavfsizlik kaliti noto'g'ri yoki bu kompaniyaga tegishli emas."),
    (re.compile(r"^File must have \.dump extension$"), "BAD_FILE",
     lambda m: "Fayl .dump kengaytmali (pg_dump -Fc) bo'lishi kerak."),
    (re.compile(r"^File is not a valid ZIP archive$"), "BAD_FILE", lambda m: "Fayl yaroqli ZIP arxiv emas."),
    (re.compile(r"^Invalid JSON file$"), "BAD_FILE", lambda m: "Fayl yaroqli JSON emas."),
    (re.compile(r"^Only app binaries .* are allowed$"), "BAD_FILE",
     lambda m: "Faqat ilova fayllari (.apk, .ipa, .exe) yuklanadi."),
    (re.compile(r"^'(pg_dump|pg_restore)' is being installed in the background"), "TOOLS_INSTALLING",
     lambda m: f"{m.group(1)} hozir fonda o'rnatilmoqda. Bir necha daqiqadan keyin qayta urinib ko'ring."),
    (re.compile(r"^'(pg_dump|pg_restore)' not found"), "TOOLS_MISSING",
     lambda m: f"Serverda {m.group(1)} o'rnatilmagan — bazani export/import qilish hozircha ishlamaydi (docs/DEPLOY.md)."),
    (re.compile(r"^Database (export|import) failed: (.+)$", re.S), "DB_TOOL_FAILED",
     lambda m: f"Bazani {'eksport' if m.group(1) == 'export' else 'import'} qilib bo'lmadi: {m.group(2)}"),
    (re.compile(r"^Database import timed out"), "TIMEOUT",
     lambda m: "Bazani import qilish 10 daqiqada tugamadi va to'xtatildi."),
    (re.compile(r"^Database error: (.+)$", re.S), "DB_ERROR", lambda m: f"Baza xatosi: {m.group(1)}"),
    (re.compile(r"^Query error: (.+)$", re.S), "QUERY_ERROR", lambda m: f"So'rov xatosi: {m.group(1)}"),
    (re.compile(r"^Missing required field: (.+)$"), "VALIDATION",
     lambda m: f"Majburiy maydon yo'q: {m.group(1)}."),
    (re.compile(r"^codes is empty$"), "VALIDATION", lambda m: "codes ro'yxati bo'sh — kamida bitta kod kerak."),
    (re.compile(r"^version is required$"), "VALIDATION", lambda m: "version maydoni majburiy."),
    (re.compile(r"^No (?:1C )?base_url configured|^1C credentials not configured"), "ONEC_NOT_CONFIGURED",
     lambda m: "Bu kompaniya/foydalanuvchi uchun 1C manzili yoki login-paroli sozlanmagan."),
    (re.compile(r"^No working session found"), "NOT_FOUND",
     lambda m: "Bugun yoki kecha uchun ish sessiyasi topilmadi."),
    (re.compile(r"^No (?:app )?version (?:found|published)"), "NOT_FOUND",
     lambda m: "Bu ilova uchun hali versiya chiqarilmagan."),
    (re.compile(r"^Build file not found in storage$|^Object '(.+?)' not found in MinIO"), "NOT_FOUND",
     lambda m: "Fayl saqlash xizmatida (MinIO) topilmadi."),
    (re.compile(r"^MinIO (unavailable|upload failed): (.+)$", re.S), "STORAGE_ERROR",
     lambda m: f"Fayl saqlash xizmati (MinIO) {'ishlamayapti' if m.group(1) == 'unavailable' else 'faylni qabul qilmadi'}: {m.group(2)}"),
    (re.compile(r"^Could not save file: (.+)$", re.S), "STORAGE_ERROR", lambda m: f"Faylni saqlab bo'lmadi: {m.group(1)}"),
    (re.compile(r"^GROQ_API_KEY not configured"), "NOT_CONFIGURED", lambda m: "AI xizmati sozlanmagan (GROQ_API_KEY yo'q)."),
    (re.compile(r"^AI service error: (.+)$", re.S), "UPSTREAM_ERROR", lambda m: f"AI xizmati xato qaytardi: {m.group(1)}"),
    (re.compile(r"^Cannot delete your own account"), "FORBIDDEN", lambda m: "O'z hisobingizni bu yo'l bilan o'chira olmaysiz."),
]

_PG_KEY = re.compile(r"Key \((.+?)\)=\((.+?)\) (already exists|is not present in table \"(.+?)\")")


def translate_pg_detail(text: str) -> str:
    """PostgreSQL DETAIL matnini o'zbekchaga: Key (a)=(b) already exists → ..."""
    m = _PG_KEY.search(text or "")
    if not m:
        return text
    col, val = m.group(1), m.group(2)
    if m.group(3) == "already exists":
        return f"'{col}' = '{val}' qiymati allaqachon mavjud (noyoblik cheklovi)"
    return f"'{col}' = '{val}' ga mos yozuv '{m.group(4)}' jadvalida yo'q (bog'lanish cheklovi)"


def _looks_uzbek(text: str) -> bool:
    """Matn allaqachon o'zbekcha/kirillcha bo'lsa — tegilmaydi."""
    if re.search(r"[Ѐ-ӿ]", text):
        return True
    return bool(re.search(r"\b(yo'q|topilmadi|kerak|emas|bo'lmaydi|qilib|filial|sotuv|kassa|ruxsat|xato|allaqachon|uchun|bilan|so'rov)\b", text, re.I))




# ---------- from-1c / pos errors[] qatorlari ----------
SYNC_ENTITY_UZ = {
    "branch": "filial", "brand": "brend", "cashbox": "kassa", "category": "kategoriya",
    "customer": "mijoz", "price": "narx", "product": "tovar", "promotion": "aksiya",
    "stock": "qoldiq", "transfer": "ko'chirish", "warehouse": "ombor",
    "sale_cancel": "sotuvni bekor qilish", "barcode": "shtrix-kod", "scale_plu": "tarozi sloti",
}
_SYNC_HEAD = re.compile(
    r"^(?P<entity>branch|brand|cashbox|category|customer|price|product|promotion|stock|transfer|warehouse|sale_cancel)"
    r"(?:\s+\((?P<pitem>product [^)]+)\)|\s+(?P<item>[^:]+?))?:\s*(?P<reason>.*)$", re.S)
_SYNC_BARCODE = re.compile(r"^barcode (\S+) belongs to another product \(id=(\d+)\)$")
_SYNC_PLU = re.compile(r"^scale_plu (\d+) is already used by product (\d+) in this company$")
_SYNC_SALE = re.compile(r"^(?P<item>[A-Za-z0-9_\-./]+|sale_id=\S+):\s*(?P<reason>.+)$", re.S)

# sabab → (kod, o'zbekcha). Tartib muhim: aniqroq qoidalar oldinda.
SYNC_REASON_RULES: list[tuple[re.Pattern, str, Callable[[re.Match], str]]] = [
    (re.compile(r"^external_id/name/value required(?:: (.*))?$", re.S), "REQUIRED_FIELDS",
     lambda m: "external_id, name va value maydonlari majburiy" + (f" (kelgan: {m.group(1)})" if m.group(1) else "")),
    (re.compile(r"^external_id/name required(?:: (.*))?$", re.S), "REQUIRED_FIELDS",
     lambda m: "external_id va name maydonlari majburiy" + (f" (kelgan: {m.group(1)})" if m.group(1) else "")),
    (re.compile(r"^product and price \(or scale_plu\) required(?:: (.*))?$", re.S), "REQUIRED_FIELDS",
     lambda m: "product_external_id (yoki product_id) va price (yoki scale_plu) majburiy" + (f" (kelgan: {m.group(1)})" if m.group(1) else "")),
    (re.compile(r"^product, warehouse, quantity required(?:: (.*))?$", re.S), "REQUIRED_FIELDS",
     lambda m: "product_external_id, warehouse_external_id va quantity majburiy" + (f" (kelgan: {m.group(1)})" if m.group(1) else "")),
    (re.compile(r"^document_id required for correction(?:: (.*))?$", re.S), "REQUIRED_FIELDS",
     lambda m: "tuzatish (PATCH) uchun document_id majburiy — qaysi hujjat tuzatilayotganini ko'rsating"),
    (re.compile(r"^document_id required$"), "REQUIRED_FIELDS", lambda m: "document_id (hujjat raqami) majburiy"),
    (re.compile(r"^items required$"), "REQUIRED_FIELDS", lambda m: "items ro'yxati bo'sh bo'lmasligi kerak"),
    (re.compile(r"^invalid (balance|vat_rate|price|quantity): (.*)$", re.S), "INVALID_VALUE",
     lambda m: f"{ {'balance': 'balans', 'vat_rate': 'QQS stavkasi (vat_rate)', 'price': 'narx', 'quantity': 'miqdor'}[m.group(1)] } noto'g'ri: {m.group(2)} — son kutiladi"),
    (re.compile(r"^invalid amount for '(.+?)': (.*)$", re.S), "INVALID_VALUE",
     lambda m: f"'{m.group(1)}' valyutasi uchun summa noto'g'ri: {m.group(2)}"),
    (re.compile(r"^invalid currency code '(.*?)'$"), "INVALID_VALUE", lambda m: f"valyuta kodi noto'g'ri: '{m.group(1)}' (masalan UZS, USD)"),
    (re.compile(r"^invalid (item|document): (.*)$", re.S), "INVALID_ITEM",
     lambda m: f"{'element' if m.group(1) == 'item' else 'hujjat'} noto'g'ri (JSON obyekt kutiladi): {m.group(2)}"),
    (re.compile(r"^branch_external_id (\S+) and branch_id (\S+)\s+point to different branches(?:: (.*))?$", re.S), "BRANCH_MISMATCH",
     lambda m: f"branch_external_id {m.group(1)} va branch_id {m.group(2)} har xil filialga ishora qiladi — bittasini yuboring"),
    (re.compile(r"^branch_external_id (\S+) not found in this company(?:: (.*))?$", re.S), "BRANCH_NOT_FOUND",
     lambda m: f"'{m.group(1)}' kodli filial sizning kompaniyangizda yo'q — BRANCH yuboring yoki kodni tekshiring"),
    (re.compile(r"^branch_id (\S+) belongs to another company$"), "COMPANY_MISMATCH",
     lambda m: f"branch_id {m.group(1)} boshqa kompaniyaniki"),
    (re.compile(r"^branch_id (\S+) not found in branches$"), "BRANCH_NOT_FOUND",
     lambda m: f"branch_id {m.group(1)} filial topilmadi"),
    (re.compile(r"^belongs to another company$"), "COMPANY_MISMATCH", lambda m: "boshqa kompaniyaniki — faqat o'z kompaniyangiz yozuvlarini yuborish mumkin"),
    (re.compile(r"^product belongs to another company$"), "COMPANY_MISMATCH", lambda m: "tovar boshqa kompaniyaniki"),
    (re.compile(r"^warehouse belongs to another company(?:: (.*))?$", re.S), "COMPANY_MISMATCH", lambda m: "ombor boshqa kompaniyaniki"),
    (re.compile(r"^company_id (\S+) not found in companies$"), "COMPANY_NOT_FOUND", lambda m: f"company_id {m.group(1)} kompaniya topilmadi"),
    (re.compile(r"^scale_plu requires a company$"), "SCALE_PLU_NO_COMPANY",
     lambda m: "tarozi sloti (scale_plu) kompaniyaga bog'lanadi — kompaniyasiz (SUPERADMIN) token bilan slot berib bo'lmaydi"),
    (re.compile(r"^scale_plu must be 1\.\.(\d+): (.*)$", re.S), "SCALE_PLU_RANGE",
     lambda m: f"scale_plu 1 dan {m.group(1)} gacha butun son bo'lishi kerak, kelgan: {m.group(2)}"),
    (re.compile(r"^warehouse (\S+) does not belong\s+to branch (\S+) — nothing written(?:: (.*))?$", re.S), "BRANCH_MISMATCH",
     lambda m: f"{m.group(1)} ombori {m.group(2)} filialiga tegishli emas — hech narsa yozilmadi (ombor filialini WAREHOUSE bilan tuzating yoki to'g'ri filialni yuboring)"),
    (re.compile(r"^document_id (\S+) not found for this product/warehouse(?:: (.*))?$", re.S), "DOCUMENT_NOT_FOUND",
     lambda m: f"{m.group(1)} hujjati bu tovar/ombor uchun topilmadi — avval POST bilan yuborilgan bo'lishi kerak"),
    (re.compile(r"^document (\S+) already exists for other warehouses$"), "DOCUMENT_CONFLICT",
     lambda m: f"{m.group(1)} hujjati boshqa omborlar bilan allaqachon bor — boshqa raqam bering"),
    (re.compile(r"^not enough stock for product (\S+) in warehouse\s+(\S+): have (\S+), need (\S+)$", re.S), "INSUFFICIENT_STOCK",
     lambda m: f"{m.group(1)} tovari uchun {m.group(2)} omborda qoldiq yetarli emas: bor {m.group(3)}, kerak {m.group(4)}"),
    (re.compile(r"^from and to warehouses? (?:are|is) the same$"), "SAME_WAREHOUSE", lambda m: "manba va qabul qiluvchi ombor bir xil"),
    (re.compile(r"^warehouse (\S+) not found$"), "WAREHOUSE_NOT_FOUND", lambda m: f"{m.group(1)} ombori topilmadi"),
    (re.compile(r"^product_id (\S+) not found$"), "PRODUCT_NOT_FOUND", lambda m: f"product_id {m.group(1)} tovar topilmadi"),
    (re.compile(r"^product not found: (.*)$", re.S), "PRODUCT_NOT_FOUND", lambda m: f"tovar topilmadi: {m.group(1)}"),
    (re.compile(r"^quantity must be > 0(?:: (.*))?$", re.S), "INVALID_VALUE",
     lambda m: "miqdor 0 dan katta bo'lishi kerak" + (f": {m.group(1)}" if m.group(1) else "")),
    (re.compile(r"^not found$"), "NOT_FOUND", lambda m: "topilmadi"),
]


def _sync_reason(reason: str) -> tuple[str, str]:
    text = reason.strip()
    for rx, code, fn in SYNC_REASON_RULES:
        m = rx.match(text)
        if m:
            try:
                return code, fn(m)
            except Exception:  # noqa: BLE001
                break
    if _looks_uzbek(text):
        return "REJECTED", text
    return "REJECTED", text


def explain_sync_error(raw: str) -> dict:
    """from-1c/pos `errors[]` qatori → {entity, item, code, message, raw}.

    "price (product 1732): branch_external_id 9 not found in this company"
      → {"entity": "narx", "item": "product 1732", "code": "BRANCH_NOT_FOUND",
         "message": "narx (product 1732): '9' kodli filial ...", "raw": "..."}
    O'zbekcha kelgan qator (SALE_CANCEL) o'zgarishsiz qoladi.
    """
    text = (raw or "").strip()
    m = _SYNC_BARCODE.match(text)
    if m:
        return {"entity": "shtrix-kod", "item": m.group(1), "code": "BARCODE_TAKEN",
                "message": f"shtrix-kod {m.group(1)} boshqa tovarga (id={m.group(2)}) biriktirilgan — bir kod bitta tovarda bo'ladi", "raw": text}
    m = _SYNC_PLU.match(text)
    if m:
        return {"entity": "tarozi sloti", "item": m.group(1), "code": "SCALE_PLU_TAKEN",
                "message": f"tarozi sloti {m.group(1)} bu kompaniyada allaqachon {m.group(2)} tovarga berilgan — bo'sh slot tanlang", "raw": text}
    m = _SYNC_HEAD.match(text)
    if m:
        entity = SYNC_ENTITY_UZ.get(m.group("entity"), m.group("entity"))
        item = (m.group("pitem") or m.group("item") or "").strip() or None
        code, msg = _sync_reason(m.group("reason"))
        if m.group("entity") == "sale_cancel":
            return {"entity": entity, "item": item, "code": code, "message": text, "raw": text}
        label = entity + (f" ({item})" if item else "")
        return {"entity": entity, "item": item, "code": code, "message": f"{label}: {msg}", "raw": text}
    if _looks_uzbek(text):
        m = _SYNC_SALE.match(text)
        item = m.group("item") if m else None
        code = "REJECTED"
        if m:
            r = m.group("reason")
            code = ("SALE_NOT_FOUND" if r.startswith("topilmadi") else "SALE_HAS_RETURN" if "qaytarish hujjati" in r
                    else "BRANCH_MISMATCH" if "filialniki" in r else "COMPANY_MISMATCH" if "kompaniyaniki" in r
                    else "INVALID_VALUE" if "format" in r else "REQUIRED_FIELDS" if "kerak" in r else "REJECTED")
        return {"entity": None, "item": item, "code": code, "message": text, "raw": text}
    code, msg = _sync_reason(text)
    return {"entity": None, "item": None, "code": code, "message": msg, "raw": text}


def translate_fragment(text: str) -> str:
    """errors[] qatori → o'zbekcha matn (tuzilma kerak bo'lmasa)."""
    return explain_sync_error(text)["message"]


def explain(detail: Any, status: int) -> tuple[str, str]:
    """(o'zbekcha matn, kod). `detail` string, dict yoki list bo'lishi mumkin."""
    fallback_code = STATUS_CODE.get(status, "ERROR")
    head = STATUS_UZ.get(status, "Xato")
    if isinstance(detail, str):
        text = detail.strip()
        for rx, code, fn in RULES:
            m = rx.match(text)
            if m:
                try:
                    return fn(m), code
                except Exception:  # noqa: BLE001 — tarjima yiqilsa asl matn qoladi
                    break
        if not text:
            return head, fallback_code
        if _looks_uzbek(text):
            return text, fallback_code
        return f"{head}: {text}", fallback_code
    if isinstance(detail, dict):
        errs = detail.get("errors")
        if isinstance(errs, list) and errs:
            doc = detail.get("document_id")
            parts = "; ".join(translate_fragment(str(e)) for e in errs[:10])
            return (f"Hujjat{(' ' + str(doc)) if doc else ''} qabul qilinmadi — {parts}"
                    + (f" (+{len(errs) - 10} ta)" if len(errs) > 10 else "")), "DOCUMENT_REJECTED"
        return head, fallback_code
    if isinstance(detail, list):
        return f"{head}: {len(detail)} ta muammo", fallback_code
    return head, fallback_code


def _request_id(request: Request) -> str:
    rid = getattr(request.state, "request_id", None)
    if not rid:
        rid = uuid.uuid4().hex[:12]
        try:
            request.state.request_id = rid
        except Exception:  # noqa: BLE001
            pass
    return rid


def _envelope(request: Request, status: int, code: str, message: str, original: Any,
              extra: dict | None = None) -> dict:
    body = {
        "status": status,
        "code": code,
        "message": message,
        "detail": original,
        "path": request.url.path,
        "method": request.method,
        "request_id": _request_id(request),
        "time": datetime.now().replace(microsecond=0).isoformat(),
    }
    if extra:
        body.update(extra)
    return body


def _response(request: Request, status: int, code: str, message: str, original: Any,
              headers: dict | None = None, top: dict | None = None, extra: dict | None = None) -> JSONResponse:
    content = {"detail": message if isinstance(original, str) or original is None else original,
               "message": message}
    if top:
        content.update(top)
    content["error"] = _envelope(request, status, code, message, original, extra)
    hdrs = dict(headers or {})
    hdrs["X-Request-ID"] = content["error"]["request_id"]
    return JSONResponse(status_code=status, content=jsonable_encoder(content), headers=hdrs)


# ---------- HTTPException ----------
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    status = exc.status_code
    detail = exc.detail if exc.detail is not None else STATUS_UZ.get(status, "Xato")
    message, code = explain(detail, status)
    if status >= 500:
        logger.warning("HTTP %s %s %s → %s", status, request.method, request.url.path, detail)
    return _response(request, status, code, message, detail, headers=getattr(exc, "headers", None))


# ---------- Validatsiya (422 → 400, har maydon izohi bilan) ----------
def friendly_validation_message(err: dict) -> str:
    etype = err.get("type", "")
    ctx = err.get("ctx", {}) or {}
    if etype == "missing":
        return "majburiy maydon yuborilmagan"
    if etype == "json_invalid":
        return "JSON sintaksisi xato — qavs, vergul yoki qo'shtirnoqlarni tekshiring"
    if etype == "too_short":
        if ctx.get("field_type") == "List":
            return f"ro'yxat bo'sh yoki juda qisqa — kamida {ctx.get('min_length', 1)} ta element bo'lishi kerak"
        return f"qiymat juda qisqa — kamida {ctx.get('min_length', 1)} belgi bo'lishi kerak"
    if etype == "string_too_short":
        return f"matn juda qisqa — kamida {ctx.get('min_length', 1)} belgi kerak"
    if etype == "string_too_long":
        return f"matn juda uzun — ko'pi bilan {ctx.get('max_length')} belgi"
    if etype in ("int_parsing", "int_type", "int_from_float"):
        return "butun son kutilgan (masalan 5)"
    if etype in ("float_parsing", "float_type", "decimal_parsing", "decimal_type"):
        return "son kutilgan (masalan 15000 yoki \"15000.50\")"
    if etype in ("bool_parsing", "bool_type"):
        return "true yoki false kutilgan"
    if etype == "enum":
        return f"qiymat quyidagilardan biri bo'lishi kerak: {ctx.get('expected', '')}"
    if etype in ("datetime_parsing", "datetime_type", "date_parsing"):
        return "sana formati xato — YYYY-MM-DD yoki YYYY-MM-DDTHH:MM:SS kutilgan"
    if etype in ("string_type",):
        return "matn (string) kutilgan"
    if etype in ("list_type",):
        return "ro'yxat (JSON array: [...]) kutilgan"
    if etype in ("dict_type", "model_type", "model_attributes_type"):
        return "obyekt (JSON object: {...}) kutilgan"
    if etype == "greater_than":
        return f"qiymat {ctx.get('gt')} dan katta bo'lishi kerak"
    if etype == "greater_than_equal":
        return f"qiymat {ctx.get('ge')} dan kichik bo'lmasligi kerak"
    if etype == "less_than":
        return f"qiymat {ctx.get('lt')} dan kichik bo'lishi kerak"
    if etype == "less_than_equal":
        return f"qiymat {ctx.get('le')} dan katta bo'lmasligi kerak"
    if etype == "extra_forbidden":
        return "bu maydon kutilmagan (ortiqcha)"
    if etype == "value_error":
        return str(ctx.get("error") or err.get("msg", "qiymat noto'g'ri")).replace("Value error, ", "")
    return err.get("msg", "qiymat noto'g'ri")


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = []
    for err in exc.errors():
        loc = [str(part) for part in err.get("loc", []) if part not in ("body", "query", "path")]
        try:
            value = jsonable_encoder(err.get("input"))
            if isinstance(value, str) and len(value) > 200:
                value = value[:200] + "…"
        except Exception:  # noqa: BLE001
            value = str(err.get("input"))[:200]
        errors.append({
            "field": ".".join(loc) or "body",
            "problem": friendly_validation_message(err),
            "value": value,
        })
    summary = "; ".join(f"'{e['field']}': {e['problem']}" for e in errors[:5])
    if len(errors) > 5:
        summary += f" (+{len(errors) - 5} ta)"
    message = f"So'rov ma'lumotlari xato — {summary}"
    return _response(request, 400, "VALIDATION", message, message,
                     top={"errors": errors}, extra={"fields": errors})


# ---------- Bazaviy cheklov (IntegrityError) ----------
def _pg_error(exc: IntegrityError):
    orig = getattr(exc, "orig", None)
    pg = getattr(orig, "__cause__", None) or orig
    return pg


async def integrity_error_handler(request: Request, exc: IntegrityError) -> JSONResponse:
    pg = _pg_error(exc)
    sqlstate = getattr(pg, "sqlstate", None) or getattr(pg, "pgcode", None) or ""
    pg_detail = getattr(pg, "detail", None) or ""
    constraint = getattr(pg, "constraint_name", None) or ""
    table = getattr(pg, "table_name", None) or ""
    column = getattr(pg, "column_name", None) or ""
    raw = str(pg or exc)
    if sqlstate == "23505":
        status, code = 409, "ALREADY_EXISTS"
        message = "Bunday yozuv allaqachon bor: " + (translate_pg_detail(pg_detail) if pg_detail else f"noyoblik cheklovi {constraint}")
    elif sqlstate == "23503":
        status, code = 400, "REFERENCE_NOT_FOUND"
        message = "Bog'langan yozuv topilmadi: " + (translate_pg_detail(pg_detail) if pg_detail else f"bog'lanish cheklovi {constraint}")
    elif sqlstate == "23502":
        status, code = 400, "REQUIRED_FIELD"
        message = f"'{column or '?'}' maydoni bo'sh bo'lishi mumkin emas" + (f" ({table} jadvali)" if table else "")
    elif sqlstate == "23514":
        status, code = 400, "CHECK_FAILED"
        message = f"Qiymat cheklovga mos emas: {constraint or raw[:200]}"
    else:
        status, code = 400, "INTEGRITY_ERROR"
        message = f"Bazaviy cheklov buzildi: {raw[:300]}"
    logger.warning("IntegrityError %s %s: %s", request.method, request.url.path, raw[:300])
    return _response(request, status, code, message, raw[:500],
                     extra={"sqlstate": sqlstate or None, "constraint": constraint or None,
                            "table": table or None, "column": column or None})


# ---------- Kutilmagan istisno (500) ----------
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    rid = _request_id(request)
    exc_type = type(exc).__name__
    exc_text = str(exc)[:500]
    logger.exception("Unhandled %s [%s] %s %s: %s", exc_type, rid, request.method, request.url.path, exc_text)
    message = (f"Serverda kutilmagan xato: {exc_type}" + (f": {exc_text}" if exc_text else "")
               + f". request_id={rid} — shu raqam bilan administratorga murojaat qiling.")
    extra: dict = {"type": exc_type, "exception": exc_text}
    if DEBUG:
        extra["traceback"] = traceback.format_exception(type(exc), exc, exc.__traceback__)[-12:]
    return _response(request, 500, "INTERNAL_ERROR", message, f"{exc_type}: {exc_text}", extra=extra)


def install_error_handlers(app: FastAPI) -> None:
    """Hamma xato turlari uchun yagona o'zbekcha format."""
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(IntegrityError, integrity_error_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
