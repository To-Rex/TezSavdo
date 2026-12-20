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

logger = logging.getLogger("tezsavdo.errors")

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
    "price": "Narx", "payment": "To'lov", "token": "Token", "transaction": "Tranzaksiya",
}

DOC_UZ = {"sale": "sotuv", "return": "qaytarish", "payment": "to'lov"}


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
    (re.compile(r"^Warehouse with external_id '(.+?)' not found$"), "WAREHOUSE_NOT_FOUND",
     lambda m: f"'{m.group(1)}' kodli ombor topilmadi (yoki arxivlangan / boshqa kompaniyaniki)."),
    (re.compile(r"^Warehouse (.+?) is archived$"), "WAREHOUSE_ARCHIVED",
     lambda m: f"Ombor {m.group(1)} arxivlangan — unga qoldiq yozib bo'lmaydi."),
    (re.compile(r"^(product_id or product_external_id|warehouse_id or warehouse_external_id|quantity or absolute_quantity) required$"), "REQUIRED_FIELDS",
     lambda m: {"product_id or product_external_id": "Tovar ko'rsatilmagan: product_id yoki product_external_id yuboring.",
                "warehouse_id or warehouse_external_id": "Ombor ko'rsatilmagan: warehouse_id yoki warehouse_external_id yuboring.",
                "quantity or absolute_quantity": "Miqdor ko'rsatilmagan: quantity (farq) yoki absolute_quantity (tenglash) yuboring."}[m.group(1)]),
    (re.compile(r"^Product with external_id '(.+?)' not found$"), "PRODUCT_NOT_FOUND",
     lambda m: f"'{m.group(1)}' kodli tovar topilmadi (yoki boshqa kompaniyaniki)."),
    (re.compile(r"^(Category|Brand) with external_id '(.+?)' not found$"), "REF_NOT_FOUND",
     lambda m: f"'{m.group(2)}' kodli {'kategoriya' if m.group(1) == 'Category' else 'brend'} topilmadi."),
    (re.compile(r"^(Category|Brand) (\d+) not found$"), "REF_NOT_FOUND",
     lambda m: f"{m.group(2)} id li {'kategoriya' if m.group(1) == 'Category' else 'brend'} topilmadi."),
    (re.compile(r"^Product external_id '(.+?)' already exists$"), "ALREADY_EXISTS",
     lambda m: f"'{m.group(1)}' 1C kodi boshqa tovarda band."),
    (re.compile(r"^barcode (\S+) belongs to another product \(id=(\d+)(?:, ext=(.*))?\)$"), "BARCODE_TAKEN",
     lambda m: f"Shtrix-kod {m.group(1)} boshqa tovarda (id={m.group(2)}"
               f"{', 1C kodi=' + m.group(3) if m.group(3) and m.group(3) != '-' else ''}) band."),
    (re.compile(r"^Barcode already exists$"), "BARCODE_TAKEN",
     lambda m: "Bu shtrix-kod allaqachon boshqa tovarda band."),
    (re.compile(r"^(name|unit) must not be empty$"), "REQUIRED_FIELDS",
     lambda m: ("Tovar nomi" if m.group(1) == "name" else "O'lchov birligi") + " bo'sh bo'lishi mumkin emas."),
    (re.compile(r"^Products not found: (.+)$"), "PRODUCT_NOT_FOUND",
     lambda m: f"Tovarlar topilmadi: {m.group(1)}. items[].product_id bazadagi mavjud tovarga ishora qilishi kerak."),
    (re.compile(r"^Cashboxes not found: (.+)$"), "CASHBOX_NOT_FOUND",
     lambda m: f"Kassalar topilmadi: {m.group(1)}. cashbox_id (sotuvda yoki to'lovda) mavjud kassaga ishora qilishi kerak."),
    (re.compile(r"^Branch with external_id '(.+?)' not found$"), "BRANCH_NOT_FOUND",
     lambda m: f"'{m.group(1)}' kodli filial topilmadi."),
    (re.compile(r"^Branch external_id '(.+?)' already exists$"), "ALREADY_EXISTS",
     lambda m: f"'{m.group(1)}' kodli filial allaqachon bor."),
    # MX Food: qarz to'lovi idempotentligi, kassa talabi, sahifalash kursori
    (re.compile(r"^Idempotency-Key already used with a different request"), "IDEMPOTENCY_CONFLICT",
     lambda m: "Bu Idempotency-Key avval BOSHQA so'rov bilan ishlatilgan. Yangi to'lov uchun yangi kalit yuboring; "
               "avvalgi natijani olish uchun GET /api/v1/customers/transactions/by-key/{key}."),
    (re.compile(r"^Idempotency-Key invalid"), "IDEMPOTENCY_KEY_INVALID",
     lambda m: "Idempotency-Key noto'g'ri: 1–100 belgi, bo'sh bo'lmasin; sarlavha va tanadagi kalit bir xil bo'lsin."),
    (re.compile(r"^cashbox (\d+) \((.+?)\) is inactive$"), "PAYMENT_ACCOUNT_INACTIVE",
     lambda m: f"Kassa {m.group(1)} ({m.group(2)}) faol emas — unga qarz to'lovi qabul qilinmaydi. Faol kassani tanlang."),
    (re.compile(r"^payment_type (\w+) does not match cashbox (\d+) \((.+?)\) type (\w+)$"), "PAYMENT_TYPE_MISMATCH",
     lambda m: f"To'lov turi {m.group(1)} kassa {m.group(2)} ({m.group(3)}) turiga ({m.group(4)}) mos emas — "
               "hisobni to'g'ri tanlang yoki payment_type ni yubormang (kassa turidan olinadi)."),
    (re.compile(r"^Cashbox required"), "CASHBOX_REQUIRED",
     lambda m: "Qarz to'lovi uchun kassa (cashbox_id) ko'rsatilmadi va kassir filialida yagona kassa topilmadi. "
               "To'lov qaysi kassaga tushganini yuboring (GET /api/v1/cashboxes/)."),
    (re.compile(r"^Cursor invalid"), "CURSOR_INVALID",
     lambda m: "Sahifalash kursori noto'g'ri yoki eskirgan: `next_cursor` ni javobdan o'zgartirmasdan yuboring, "
               "birinchi sahifa uchun kursorsiz so'rang."),
    (re.compile(r"^cashbox (\d+) \((.+?)\) belongs to branch (.+?), but the (sale|return|payment) is for branch (.+?)\."), "CASHBOX_BRANCH_MISMATCH",
     lambda m: (f"Kassa {m.group(1)} ({m.group(2)}) {m.group(3)} filialiga tegishli, {DOC_UZ[m.group(4)]} esa "
                f"{m.group(5)} filialiniki. {DOC_UZ[m.group(4)].capitalize()}ni faqat o'z filialingiz kassasi bilan yuboring "
                f"(kassa dasturida kassani qayta tanlang yoki 1C dan shu filialga kassa yuboring).")),
    (re.compile(r"^total_amount does not match"), "TOTAL_MISMATCH",
     lambda m: "total_amount tovarlar summasidan chegirmani ayirganiga teng emas. items[].amount, discount_amount va total_amount ni tekshiring."),
    (re.compile(r"^Duplicate (sale|return) conflict$"), "DUPLICATE",
     lambda m: f"Bu external_id bilan {DOC_UZ[m.group(1)]} allaqachon qabul qilingan (parallel so'rov). Qayta yuborish shart emas."),
    (re.compile(r"^Product (\d+) is not in the original sale$"), "RETURN_PRODUCT_MISMATCH",
     lambda m: f"{m.group(1)} tovar asl sotuvda yo'q — faqat shu sotuvda sotilgan tovarni qaytarish mumkin."),
    (re.compile(r"^DEBT return requires a customer$"), "RETURN_DEBT_NO_CUSTOMER",
     lambda m: "Qarzdan ayirish uchun sotuvda mijoz bo'lishi kerak — mijozsiz sotuvda qaytarish faqat pul bilan. "
               "Mijozni (customer_id / customer_external_id) yuboring yoki qaytarishni pul qatorlari bilan qiling "
               "(DEBT qatorini olib tashlang)."),
    (re.compile(r"^debt_amount (\S+) exceeds customer debt (\S+)$"), "RETURN_DEBT_EXCEEDS",
     lambda m: f"Qarzdan ayirish {m.group(1)} mijozning joriy qarzidan ({m.group(2)}) ko'p — qolganini pul bilan qaytaring."),
    (re.compile(r"^debt_amount (\S+) exceeds total_amount (\S+)$"), "RETURN_DEBT_EXCEEDS",
     lambda m: f"Qarzdan ayirish {m.group(1)} qaytarish summasidan ({m.group(2)}) ko'p."),
    (re.compile(r"^debt_amount (\S+) does not match DEBT payments (\S+)$"), "RETURN_PAYMENTS_MISMATCH",
     lambda m: f"debt_amount ({m.group(1)}) payments[] dagi DEBT qatorlari yig'indisiga ({m.group(2)}) teng emas."),
    (re.compile(r"^return payments (\S+) do not match total_amount (\S+)$"), "RETURN_PAYMENTS_MISMATCH",
     lambda m: f"Qaytarish to'lovlari yig'indisi ({m.group(1)}) total_amount ({m.group(2)}) ga teng emas: "
               "qarzdan ayirilgani + pul qatorlari = total_amount bo'lishi kerak."),
    # Oshxona: stol buyurtmalari
    (re.compile(r"^kitchen table (\d+) is busy: open order (\d+)$"), "KITCHEN_TABLE_BUSY",
     lambda m: f"Stol band — unda {m.group(2)}-buyurtma ochiq. Shu buyurtmaga taom qo'shing yoki boshqa stol tanlang."),
    (re.compile(r"^kitchen table (\d+) has an open order$"), "KITCHEN_TABLE_BUSY",
     lambda m: "Stolda ochiq buyurtma bor — avval uni yoping yoki boshqa stolga ko'chiring."),
    (re.compile(r"^kitchen hall (\d+) has open orders$"), "KITCHEN_HALL_BUSY",
     lambda m: "Xonaning stollarida ochiq buyurtmalar bor — avval ularni yoping."),
    (re.compile(r"^kitchen order (\d+) is not open \((\w+)\)$"), "KITCHEN_ORDER_NOT_OPEN",
     lambda m: f"Buyurtma ochiq emas (holati {m.group(2)}) — yopilgan yoki bekor qilingan buyurtma o'zgartirilmaydi."),
    (re.compile(r"^kitchen order has no items$"), "KITCHEN_ORDER_EMPTY",
     lambda m: "Buyurtmada taom yo'q — bo'sh hisobni yopib bo'lmaydi (bekor qiling yoki taom qo'shing)."),
    (re.compile(r"^kitchen order payments required$"), "KITCHEN_PAYMENTS_REQUIRED",
     lambda m: "To'lov ko'rsatilmagan: payments[] yuboring (mijozsiz buyurtma qarzga yopilmaydi)."),
    (re.compile(r"^kitchen payments (\S+) do not match total_amount (\S+)$"), "KITCHEN_PAYMENTS_MISMATCH",
     lambda m: f"To'lovlar yig'indisi ({m.group(1)}) hisob summasiga ({m.group(2)}) teng emas."),
    (re.compile(r"^kitchen order (\d+) uses workflow version 2$"), "WORKFLOW_VERSION_MISMATCH",
     lambda m: "Bu buyurtma oshxona v2 oqimida — v1 yo'li bilan o'zgartirilmaydi, /api/v1/kitchen/v2 ishlating."),
    (re.compile(r"^Duplicate kitchen order conflict$"), "DUPLICATE",
     lambda m: "Bu external_id bilan buyurtma allaqachon ochilgan (parallel so'rov). Qayta yuborish shart emas."),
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
    "stock": "qoldiq", "transfer": "ko'chirish", "write_off": "hisobdan chiqarish",
    "supplier_return": "ta'minotchiga qaytarish", "supplier_payment": "ta'minotchi to'lovi",
    "inventory": "reviziya", "warehouse": "ombor",
    "sale_cancel": "sotuvni bekor qilish", "barcode": "shtrix-kod", "scale_plu": "tarozi sloti",
    "shelf_life": "yaroqlilik muddati", "bundle_break": "to'plamni sochish",
}
_SYNC_HEAD = re.compile(
    r"^(?P<entity>branch|brand|cashbox|category|customer|price|product|promotion|stock|transfer|write_off|supplier_return|supplier_payment|inventory|warehouse|sale_cancel|shelf_life|bundle_break)"
    r"(?:\s+\((?P<pitem>product [^)]+)\)|\s+(?P<item>[^:]+?))?:\s*(?P<reason>.*)$", re.S)
_SYNC_BARCODE = re.compile(r"^barcode (\S+) belongs to another product \(id=(\d+)(?:, ext=(.*))?\)$")
_SYNC_PLU = re.compile(r"^scale_plu (\d+) is already used by product (\d+) \(ext=(.*)\) in this company$")
_SYNC_SALE = re.compile(r"^(?P<item>[A-Za-z0-9_\-./]+|sale_id=\S+):\s*(?P<reason>.+)$", re.S)

# sabab → (kod, o'zbekcha). Tartib muhim: aniqroq qoidalar oldinda.
SYNC_REASON_RULES: list[tuple[re.Pattern, str, Callable[[re.Match], str]]] = [
    # Aksiya (PROMOTION) — 1C dan kelgan noto'g'ri maydon/qoida: har biri aniq o'zbekcha sabab bilan.
    (re.compile(r"^item must be an object: (.*)$", re.S), "INVALID_ITEM",
     lambda m: f"element obyekt (JSON {{...}}) bo'lishi kerak: {m.group(1)}"),
    (re.compile(r"^external_id required: (.*)$", re.S), "REQUIRED_FIELDS",
     lambda m: f"external_id (1C kodi) majburiy: {m.group(1)}"),
    (re.compile(r"^external_id (.+?) not found or already deleted: (.*)$", re.S), "NOT_FOUND",
     lambda m: f"'{m.group(1)}' kodli aksiya topilmadi yoki allaqachon o'chirilgan"),
    (re.compile(r"^product_ids/product_external_ids must be a list$"), "INVALID_VALUE",
     lambda m: "product_ids va product_external_ids ro'yxat (massiv) bo'lishi kerak"),
    (re.compile(r"^category_ids/category_external_ids must be a list$"), "INVALID_VALUE",
     lambda m: "category_ids va category_external_ids ro'yxat (massiv) bo'lishi kerak"),
    (re.compile(r"^invalid value: (.*)$", re.S), "INVALID_VALUE",
     lambda m: f"value noto'g'ri son: {m.group(1)} — masalan 10 yoki 12000"),
    (re.compile(r"^(max_uses|priority) must be a whole number$"), "INVALID_VALUE",
     lambda m: f"{m.group(1)} butun son bo'lishi kerak"),
    (re.compile(r"^(time_from|time_to) must be HH:MM$"), "INVALID_VALUE",
     lambda m: f"{m.group(1)} vaqti HH:MM formatida bo'lishi kerak (masalan 09:00)"),
    (re.compile(r"^gift product not found: (.*)$", re.S), "PRODUCT_NOT_FOUND",
     lambda m: f"sovg'a tovari topilmadi: {m.group(1)} — avval tovarni (PRODUCT) yuboring yoki kodni tekshiring"),
    (re.compile(r"^unknown discount_type (.+)$"), "INVALID_VALUE",
     lambda m: f"discount_type noma'lum: {m.group(1)} — PERCENT, AMOUNT yoki FIXED_PRICE bo'lishi kerak"),
    (re.compile(r"^discount_type must be one of (.+)$"), "INVALID_VALUE",
     lambda m: f"discount_type quyidagilardan biri bo'lishi kerak: {m.group(1)}"),
    (re.compile(r"^quantities and amounts cannot be negative$"), "INVALID_VALUE",
     lambda m: "miqdorlar va summalar manfiy bo'lmasligi kerak"),
    (re.compile(r"^max_uses cannot be negative$"), "INVALID_VALUE",
     lambda m: "max_uses manfiy bo'lmasligi kerak"),
    (re.compile(r"^PERCENT: value must be between 0 and 100$"), "INVALID_VALUE",
     lambda m: "PERCENT uchun value 0 dan katta va 100 dan oshmasligi kerak"),
    (re.compile(r"^AMOUNT: value \(so'm off\) must be > 0$"), "INVALID_VALUE",
     lambda m: "AMOUNT uchun value (so'mdagi chegirma) 0 dan katta bo'lishi kerak"),
    (re.compile(r"^FIXED_PRICE: value \(the new price\) cannot be negative$"), "INVALID_VALUE",
     lambda m: "FIXED_PRICE uchun value (yangi narx) manfiy bo'lmasligi kerak"),
    (re.compile(r"^BUY_X_GET_Y: buy_qty and get_qty must be > 0.*$"), "INVALID_VALUE",
     lambda m: "BUY_X_GET_Y uchun buy_qty va get_qty 0 dan katta bo'lishi kerak (masalan 1+1: buy_qty 1, get_qty 1)"),
    (re.compile(r"^BUY_X_GET_Y: get_discount_percent must be between 0 and 100.*$"), "INVALID_VALUE",
     lambda m: "BUY_X_GET_Y uchun get_discount_percent 0 dan 100 gacha bo'lishi kerak (100 — bepul)"),
    (re.compile(r"^CART: min_amount.*must be > 0$"), "INVALID_VALUE",
     lambda m: "CART uchun min_amount (chegirma boshlanadigan savat summasi) 0 dan katta bo'lishi kerak"),
    (re.compile(r"^CART: discount_type must be PERCENT or AMOUNT.*$"), "INVALID_VALUE",
     lambda m: "CART uchun discount_type PERCENT yoki AMOUNT bo'lishi kerak (FIXED_PRICE savatga mos emas)"),
    (re.compile(r"^CART: PERCENT value must be ≤ 100$"), "INVALID_VALUE",
     lambda m: "CART uchun PERCENT value 100 dan oshmasligi kerak"),
    (re.compile(r"^CART: give a value.*$"), "INVALID_VALUE",
     lambda m: "CART uchun value (PERCENT/AMOUNT chegirma) yoki sovg'a (gift_product_id + gift_qty) ko'rsatilishi kerak"),
    (re.compile(r"^BUNDLE: value must be the set's price \(> 0\)$"), "INVALID_VALUE",
     lambda m: "BUNDLE uchun value to'plam narxi bo'lishi kerak (0 dan katta)"),
    (re.compile(r"^BUNDLE: scope must be PRODUCTS.*$"), "INVALID_VALUE",
     lambda m: "BUNDLE uchun scope PRODUCTS bo'lishi kerak (to'plam — ro'yxatdagi tovarlar)"),
    (re.compile(r"^TIERED: at least one tier.*$"), "INVALID_VALUE",
     lambda m: "TIERED uchun kamida bitta pog'ona (min_qty + price) kerak"),
    (re.compile(r"^TIERED: at most (\d+) tiers$"), "INVALID_VALUE",
     lambda m: f"TIERED uchun ko'pi bilan {m.group(1)} ta pog'ona bo'ladi"),
    (re.compile(r"^TIERED: tier (\d+) min_qty must be > 0$"), "INVALID_VALUE",
     lambda m: f"{m.group(1)}-pog'onada min_qty 0 dan katta bo'lishi kerak"),
    (re.compile(r"^TIERED: tier (\d+) price must be > 0$"), "INVALID_VALUE",
     lambda m: f"{m.group(1)}-pog'onada narx 0 dan katta bo'lishi kerak"),
    (re.compile(r"^TIERED: price must fall as the quantity grows \(tier (\d+) price (.+) is not below (.+)\)$"), "INVALID_VALUE",
     lambda m: f"TIERED: narx miqdor oshgani sari pasayishi kerak — {m.group(1)}-pog'ona narxi {m.group(2)} oldingi {m.group(3)} dan past emas"),
    (re.compile(r"^TIERED: the first tier must start at 1.*$"), "INVALID_VALUE",
     lambda m: "TIERED: birinchi pog'ona 1 dan boshlanishi kerak (aks holda kichik miqdorga narx qolmaydi)"),
    (re.compile(r"^TIERED: scope must be PRODUCTS or CATEGORIES.*$"), "INVALID_VALUE",
     lambda m: "TIERED uchun scope PRODUCTS yoki CATEGORIES bo'lishi kerak (pog'onali narx tovarlar uchun)"),
    (re.compile(r"^(start_date|end_date) noto'g'ri format \((.*)\), ISO 8601 kutiladi$", re.S), "INVALID_VALUE",
     lambda m: f"{m.group(1)} sanasi noto'g'ri: {m.group(2)} — ISO 8601 kutiladi (masalan 2026-10-01 yoki 2026-10-01T23:59:59)"),
    (re.compile(r"^end_date start_date dan oldin$"), "INVALID_VALUE",
     lambda m: "end_date start_date dan oldin bo'lishi mumkin emas"),
    # Qarz to'lovi mijozsiz (SALE_UPDATE) — eski inglizcha matn kelsa ham o'zbekcha, to'liq izoh
    (re.compile(r"^(?:.*?:\s*)?DEBT payment requires a customer$"), "SALE_DEBT_NO_CUSTOMER",
     lambda m: "qarzga sotish uchun mijoz kerak — payments[] da DEBT (qarz) to'lovi bor, sotuvda esa mijoz yo'q. "
               "customer_id yoki customer_external_id (1C kodi) yuboring, yoki DEBT qatorini naqd/karta "
               "(CASH/CARD/P2P) ga almashtiring, yoki qatorni payments[] dan olib tashlang"),
    # Qaytarishda qarzdan ayirish mijozsiz (eski inglizcha matn)
    (re.compile(r"^(?:.*?:\s*)?DEBT return requires a customer$"), "RETURN_DEBT_NO_CUSTOMER",
     lambda m: "qarzdan ayirish uchun sotuvda mijoz bo'lishi kerak — mijozsiz sotuvda qaytarish faqat pul bilan; "
               "mijozni (customer_id / customer_external_id) yuboring yoki DEBT qatorini olib tashlang"),
    # To'plam (sovg'a to'plami, apps/product/bundles.py) — PRODUCT ning `bundle` kaliti va BUNDLE_BREAK
    (re.compile(r"^bundle must be an object$"), "BUNDLE_INVALID",
     lambda m: "bundle — obyekt bo'lishi kerak: {\"quantity\": …, \"warehouse_external_id\": …, \"items\": […]} — to'plam yozilmadi"),
    (re.compile(r"^bundle items must be a list$"), "BUNDLE_INVALID",
     lambda m: "bundle.items — ro'yxat bo'lishi kerak (ichidagi tovarlar) — to'plam yozilmadi"),
    (re.compile(r"^bundle items required$"), "BUNDLE_ITEMS_REQUIRED",
     lambda m: "bundle.items majburiy — to'plam ichidagi tovarlarni yuboring (tovar hali to'plam emas) — to'plam yozilmadi"),
    (re.compile(r"^bundle has too many items \(max (\d+)\)$"), "BUNDLE_INVALID",
     lambda m: f"to'plamda tovarlar juda ko'p (ko'pi bilan {m.group(1)} ta) — to'plam yozilmadi"),
    (re.compile(r"^bundle quantity must be a whole number >= 0: (.*)$", re.S), "INVALID_QUANTITY",
     lambda m: f"bundle.quantity — to'plamlar soni, butun son (0 yoki musbat) bo'lishi kerak, kelgan: {m.group(1)} — to'plam yozilmadi"),
    (re.compile(r"^bundle item must be an object: (.*)$", re.S), "BUNDLE_INVALID",
     lambda m: f"bundle.items elementi obyekt bo'lishi kerak: {m.group(1)} — to'plam yozilmadi"),
    (re.compile(r"^bundle item needs product_external_id: (.*)$", re.S), "REQUIRED_FIELDS",
     lambda m: f"to'plam ichidagi tovarda product_external_id (1C kodi) majburiy: {m.group(1)} — to'plam yozilmadi"),
    (re.compile(r"^bundle item (\S+) quantity must be > 0: (.*)$", re.S), "INVALID_QUANTITY",
     lambda m: f"to'plamdagi {m.group(1)} tovarining miqdori 0 dan katta bo'lishi kerak, kelgan: {m.group(2)} — to'plam yozilmadi"),
    (re.compile(r"^bundle item (\S+) mode must be SUBTRACT or ADD: (.*)$", re.S), "BUNDLE_MODE_INVALID",
     lambda m: f"to'plamdagi {m.group(1)} tovarining mode kaliti SUBTRACT (ayir) yoki ADD (qo'sh) bo'lishi kerak, kelgan: {m.group(2)} — to'plam yozilmadi"),
    (re.compile(r"^bundle product cannot be marked or weighted$"), "BUNDLE_INVALID",
     lambda m: "to'plamning o'zi markirovkali yoki tarozili tovar bo'la olmaydi — to'plam yozilmadi"),
    (re.compile(r"^bundle is already an item of another bundle$"), "BUNDLE_NESTED",
     lambda m: "bu tovar boshqa to'plam ichida turibdi — to'plam ichida to'plam bo'lmaydi — to'plam yozilmadi"),
    (re.compile(r"^bundle item (\S+) not found$"), "BUNDLE_ITEM_NOT_FOUND",
     lambda m: f"to'plam ichidagi {m.group(1)} tovari topilmadi — avval tovarning o'zini (PRODUCT) yuboring — to'plam yozilmadi"),
    (re.compile(r"^bundle item (\S+) is the bundle itself$"), "BUNDLE_NESTED",
     lambda m: f"to'plam o'zining ichida bo'la olmaydi ({m.group(1)}) — to'plam yozilmadi"),
    (re.compile(r"^bundle item (\S+) is a bundle$"), "BUNDLE_NESTED",
     lambda m: f"to'plam ichidagi {m.group(1)} — o'zi to'plam; to'plam ichida to'plam bo'lmaydi — to'plam yozilmadi"),
    (re.compile(r"^bundle item (\S+) is inactive$"), "BUNDLE_ITEM_INACTIVE",
     lambda m: f"to'plam ichidagi {m.group(1)} tovari nofaol — to'plam yozilmadi"),
    (re.compile(r"^bundle item (\S+) is marked$"), "BUNDLE_ITEM_MARKED",
     lambda m: f"to'plam ichidagi {m.group(1)} — markirovkali tovar; markirovkali tovar to'plamga qo'shilmaydi — to'plam yozilmadi"),
    (re.compile(r"^bundle item (\S+) has no mxik_code$"), "BUNDLE_ITEM_NO_MXIK",
     lambda m: f"to'plam ichidagi {m.group(1)} tovarida IKPU kodi (mxik_code) yo'q — fiskal chekka kirmaydi; avval kodni yuboring — to'plam yozilmadi"),
    (re.compile(r"^bundle item (\S+) is listed twice$"), "BUNDLE_INVALID",
     lambda m: f"to'plam ichida {m.group(1)} tovari ikki marta yozilgan — bitta qatorga jamlang — to'plam yozilmadi"),
    (re.compile(r"^bundle item (\S+) has no price$"), "BUNDLE_ITEM_NO_PRICE",
     lambda m: f"to'plam ichidagi {m.group(1)} tovariga narx o'rnatilmagan — avval narxni (PRICE) yuboring — to'plam yozilmadi"),
    (re.compile(r"^bundle warehouse (\S+) not found$"), "WAREHOUSE_NOT_FOUND",
     lambda m: f"to'plam ombori {m.group(1)} topilmadi — hech narsa yozilmadi"),
    (re.compile(r"^bundle warehouse required \(warehouse_external_id\)$"), "BUNDLE_WAREHOUSE_REQUIRED",
     lambda m: "to'plam qaysi omborda turganini yuboring (warehouse_external_id) — omborlar bir nechta — hech narsa yozilmadi"),
    (re.compile(r"^not enough stock for bundle item (\S+) in warehouse (\S+): have (\S+), need (\S+)$"), "BUNDLE_STOCK_SHORT",
     lambda m: f"to'plamdagi {m.group(1)} tovari uchun {m.group(2)} omborda bo'sh qoldiq yetmaydi: bor {m.group(3)}, kerak "
               f"{m.group(4)} — to'plam yozilmadi (qoldiqni yuboring, to'plamlar sonini kamaytiring yoki tovarga qoldiqsiz "
               f"sotishga ruxsat bering: allow_negative)"),
    (re.compile(r"^quantity must be a whole number > 0: (.*)$", re.S), "INVALID_QUANTITY",
     lambda m: f"quantity — nechta to'plam sochilgani, butun musbat son bo'lishi kerak, kelgan: {m.group(1)}"),
    (re.compile(r"^product_external_id required$"), "REQUIRED_FIELDS",
     lambda m: "product_external_id (to'plamning 1C kodi) majburiy"),
    (re.compile(r"^product (\S+) is not a bundle$"), "NOT_A_BUNDLE",
     lambda m: f"{m.group(1)} tovari to'plam emas — sochib bo'lmaydi"),
    (re.compile(r"^only (\S+) bundles of (\S+) in warehouse (\S+), cannot break (\S+)$"), "BUNDLE_COUNT_SHORT",
     lambda m: f"{m.group(3)} omborda {m.group(2)} to'plamidan faqat {m.group(1)} ta bor — {m.group(4)} tasini sochib bo'lmaydi"),
    (re.compile(r"^external_id/name/value required(?:: (.*))?$", re.S), "REQUIRED_FIELDS",
     lambda m: "external_id, name va value maydonlari majburiy" + (f" (kelgan: {m.group(1)})" if m.group(1) else "")),
    (re.compile(r"^external_id/name required(?:: (.*))?$", re.S), "REQUIRED_FIELDS",
     lambda m: "external_id va name maydonlari majburiy" + (f" (kelgan: {m.group(1)})" if m.group(1) else "")),
    (re.compile(r"^product and price \(or scale_plu\) required(?:: (.*))?$", re.S), "REQUIRED_FIELDS",
     lambda m: "product_external_id (yoki product_id) va price (yoki scale_plu) majburiy" + (f" (kelgan: {m.group(1)})" if m.group(1) else "")),
    (re.compile(r"^product, warehouse, quantity required(?:: (.*))?$", re.S), "REQUIRED_FIELDS",
     lambda m: "product_external_id, warehouse_external_id va quantity majburiy" + (f" (kelgan: {m.group(1)})" if m.group(1) else "")),
    (re.compile(r"^document_id required — a snapshot cannot be deleted, send a new snapshot instead(?:: (.*))?$", re.S),
     "SNAPSHOT_NOT_DELETABLE",
     lambda m: "hujjatsiz qoldiq (surat) bekor qilinmaydi — hujjat raqamini (document_id) bering "
               "yoki to'g'ri miqdor bilan yangi surat yuboring"),
    (re.compile(r"^document_id required for correction(?:: (.*))?$", re.S), "REQUIRED_FIELDS",
     lambda m: "tuzatish (PATCH) uchun document_id majburiy — qaysi hujjat tuzatilayotganini ko'rsating"),
    (re.compile(r"^document_id required$"), "REQUIRED_FIELDS", lambda m: "document_id (hujjat raqami) majburiy"),
    (re.compile(r"^document_id required(?:: (.*))?$", re.S), "REQUIRED_FIELDS",
     lambda m: "document_id (hujjat raqami) majburiy" + (f" (kelgan: {m.group(1)})" if m.group(1) else "")),
    (re.compile(r"^quantity must be > 0(?:: (.*))?$", re.S), "INVALID_QUANTITY",
     lambda m: "quantity musbat bo'lishi kerak — chiqim miqdori" + (f" (kelgan: {m.group(1)})" if m.group(1) else "")),
    (re.compile(r"^quantity must be >= 0 \(counted amount\)(?:: (.*))?$", re.S), "INVALID_QUANTITY",
     lambda m: "quantity — sanalgan miqdor, 0 yoki musbat bo'lishi kerak" + (f" (kelgan: {m.group(1)})" if m.group(1) else "")),
    (re.compile(r"^document_id (\S+) row is unreadable, resend as a new document(?:: (.*))?$", re.S), "DOCUMENT_UNREADABLE",
     lambda m: f"{m.group(1)} hujjat qatori o'qilmadi — yangi hujjat raqami bilan qayta yuboring"),
    (re.compile(r"^quantity must be >= 0 \(0 cancels the document\)(?:: (.*))?$", re.S), "INVALID_QUANTITY",
     lambda m: "quantity 0 yoki musbat bo'lishi kerak (0 — hujjatni bekor qilish)" + (f" (kelgan: {m.group(1)})" if m.group(1) else "")),
    (re.compile(r"^items required$"), "REQUIRED_FIELDS", lambda m: "items ro'yxati bo'sh bo'lmasligi kerak"),
    (re.compile(r"^invalid (balance|vat_rate|price|quantity): (.*)$", re.S), "INVALID_VALUE",
     lambda m: f"{ {'balance': 'balans', 'vat_rate': 'QQS stavkasi (vat_rate)', 'price': 'narx', 'quantity': 'miqdor'}[m.group(1)] } noto'g'ri: {m.group(2)} — son kutiladi"),
    (re.compile(r"^invalid amount for '(.+?)': (.*)$", re.S), "INVALID_VALUE",
     lambda m: f"'{m.group(1)}' valyutasi uchun summa noto'g'ri: {m.group(2)}"),
    (re.compile(r"^invalid currency code '(.*?)'$"), "INVALID_VALUE", lambda m: f"valyuta kodi noto'g'ri: '{m.group(1)}' (masalan UZS, USD)"),
    # Valyutadagi narx (apps/currency/prices.py): kurs yuklanmaguncha narx yozilmaydi
    (re.compile(r"^currency (\S+) has no rate loaded$"), "CURRENCY_RATE_MISSING",
     lambda m: f"{m.group(1)} kursi yuklanmagan — narx yozilmadi. Avval kursni yuboring (CURRENCY_RATE) yoki admin "
               f"panel → «Valyuta kurslari» da kiriting, keyin narxni qayta yuboring"),
    (re.compile(r"^currency (\S+) has no company-wide rate loaded$"), "CURRENCY_RATE_MISSING",
     lambda m: f"{m.group(1)} uchun kompaniya kursi (filialsiz) yuklanmagan — narx yozilmadi. Kompaniya narxi "
               f"(branch_id: 0) kompaniya kursi bilan o'giriladi: kursni filialsiz yuboring yoki narxni filial bo'yicha"),
    (re.compile(r"^currency (\S+) price needs a company$"), "CURRENCY_NEEDS_COMPANY",
     lambda m: f"{m.group(1)} dagi narx kompaniyasiz (umumiy) yozilmaydi — umumiy narx faqat so'mda"),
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
    (re.compile(r"^belongs to another company(?:: (.*))?$", re.S), "COMPANY_MISMATCH",
     lambda m: "boshqa kompaniyaniki — faqat o'z kompaniyangiz yozuvlarini yuborish yoki o'chirish mumkin"),
    (re.compile(r"^product belongs to another company$"), "COMPANY_MISMATCH", lambda m: "tovar boshqa kompaniyaniki"),
    (re.compile(r"^warehouse belongs to another company(?:: (.*))?$", re.S), "COMPANY_MISMATCH", lambda m: "ombor boshqa kompaniyaniki"),
    (re.compile(r"^company_id (\S+) not found in companies$"), "COMPANY_NOT_FOUND", lambda m: f"company_id {m.group(1)} kompaniya topilmadi"),
    (re.compile(r"^scale_plu requires a company$"), "SCALE_PLU_NO_COMPANY",
     lambda m: "tarozi sloti (scale_plu) kompaniyaga bog'lanadi — kompaniyasiz (SUPERADMIN) token bilan slot berib bo'lmaydi"),
    (re.compile(r"^scale_plu must be 1\.\.(\d+): (.*)$", re.S), "SCALE_PLU_RANGE",
     lambda m: f"scale_plu 1 dan {m.group(1)} gacha butun son bo'lishi kerak, kelgan: {m.group(2)}"),
    (re.compile(r"^warehouse (\S+) does not belong\s+to branch (\S+) — nothing written(?:: (.*))?$", re.S), "BRANCH_MISMATCH",
     lambda m: f"{m.group(1)} ombori {m.group(2)} filialiga tegishli emas — hech narsa yozilmadi (ombor filialini WAREHOUSE bilan tuzating yoki to'g'ri filialni yuboring)"),
    (re.compile(r"^document_id (\S+) not found or already deleted(?:: (.*))?$", re.S), "DOCUMENT_NOT_FOUND",
     lambda m: f"{m.group(1)} hujjati topilmadi yoki allaqachon o'chirilgan"),
    (re.compile(r"^(product|warehouse) (\S+) not found(?:: (.*))?$", re.S), "NOT_FOUND",
     lambda m: ("tovar" if m.group(1) == "product" else "ombor") + f" {m.group(2)} topilmadi"),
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
    (re.compile(r"^currency (\S+) has no rate loaded for (\d{4}-\d{2}-\d{2})(?:: (.*))?$", re.S), "CURRENCY_RATE_MISSING",
     lambda m: f"{m.group(1)} kursi {m.group(2)} sanasiga yuklanmagan — element yozilmadi. Tannarx kirim kunidagi kurs "
               f"bilan so'mga o'giriladi: avval kursni yuboring (CURRENCY_RATE, valid_from shu sanadan kech bo'lmasin) "
               f"yoki admin panel → «Valyuta kurslari» da kiriting, yoki tannarxni so'mda yuboring"
               + (f" ({m.group(3)})" if m.group(3) else "")),
    # Hujjat sarlavhasi va ta'minotchi hujjatlari — gibrid rejim (apps/customer/supplier_docs.py)
    (re.compile(r"^supplier (\S+) not found — send it as a CUSTOMER first; document (\S+) was not written(?:: (.*))?$", re.S),
     "SUPPLIER_NOT_FOUND",
     lambda m: f"ta'minotchi topilmadi: {m.group(1)} — {m.group(2)} hujjati yozilmadi (qoldiq ham, qarz ham). Avval "
               f"ta'minotchini mijoz sifatida yuboring (CUSTOMER), keyin hujjatni qayta yuboring"),
    (re.compile(r"^total_amount is required with supplier_external_id \(it is the supplier's debt for document (\S+)\) — nothing written(?:: (.*))?$", re.S),
     "REQUIRED_FIELDS",
     lambda m: f"{m.group(1)} hujjatida ta'minotchi (supplier_external_id) hujjat summasisiz keldi — total_amount "
               f"majburiy: ta'minotchi qarzi shu summada yoziladi; hujjat yozilmadi"),
    (re.compile(r"^document (\S+) carries different (\S+) on its lines — nothing written(?:: (.*))?$", re.S),
     "INVALID_VALUE",
     lambda m: f"{m.group(1)} hujjatining qatorlarida {m.group(2)} har xil — bitta hujjatda u bir xil bo'lishi kerak; "
               f"hujjat yozilmadi"),
    (re.compile(r"^works only in the hybrid mode — .*?nothing written(?:: (.*))?$", re.S), "HYBRID_ONLY",
     lambda m: "ta'minotchi to'lovi hujjati faqat gibrid rejimda qabul qilinadi («1C boshqaradi» rejimida ta'minotchi "
               "balansi mijozning `balance` maydoni bilan keladi) — yozilmadi"),
    (re.compile(r"^external_id and supplier_external_id required(?:: (.*))?$", re.S), "REQUIRED_FIELDS",
     lambda m: "external_id (hujjat raqami) va supplier_external_id (ta'minotchining 1C kodi) majburiy"),
    (re.compile(r"^invalid line total_amount: (.*?) — .*? is expected(?:: (.*))?$", re.S), "INVALID_VALUE",
     lambda m: f"qator summasi (line_total / amount / total_amount) noto'g'ri: {m.group(1)} — 0 yoki undan katta son kutilgan"),
    (re.compile(r"^document header #\d+: document_id is required$"), "REQUIRED_FIELDS",
     lambda m: "hujjat sarlavhasida document_id (hujjat raqami) majburiy"),
    (re.compile(r"^document header #\d+ must be an object$"), "INVALID_ITEM",
     lambda m: "hujjat sarlavhasi JSON obyekt bo'lishi kerak"),
    (re.compile(r"^document (\S+) is declared more than once with different header values — nothing written(?:: .*)?$", re.S),
     "INVALID_VALUE",
     lambda m: f"{m.group(1)} hujjati documents[] da ikki marta har xil sarlavha bilan kelgan — hujjat yozilmadi"),
    (re.compile(r"^document (\S+) is not declared in documents\[\] — .*$", re.S), "REQUIRED_FIELDS",
     lambda m: f"{m.group(1)} hujjati uchun sarlavha documents[] da yo'q — uni qo'shing yoki eski per-qator usulidan foydalaning"),
    (re.compile(r"^invalid (cost_price|expiry_date|received_at|currency|allow_below_cost|total_amount|document_date|amount): (.*?) — .*? is expected(?:: (.*))?$", re.S),
     "INVALID_VALUE",
     lambda m: {"cost_price": "tannarx (cost_price) noto'g'ri — 0 yoki undan katta son kutilgan",
                "total_amount": "hujjat summasi (total_amount) noto'g'ri — 0 yoki undan katta son kutilgan",
                "document_date": "hujjat sanasi (document_date / paid_at) noto'g'ri — 'YYYY-MM-DD' yoki "
                                 "'YYYY-MM-DDTHH:MM:SS' kutilgan, kelajak sana bo'lmasin",
                "amount": "to'lov summasi (amount) noto'g'ri — 0 dan farqli son kutilgan",
                "currency": "tannarx valyutasi (currency) noto'g'ri — valyuta kodi kutilgan (UZS, USD, EUR …)",
                "allow_below_cost": "tannarxdan past sotish belgisi (allow_below_cost) noto'g'ri — true yoki false kutilgan",
                "expiry_date": "yaroqlilik muddati (expiry_date) noto'g'ri — 'YYYY-MM-DD' kutilgan",
                "received_at": "kirim sanasi (received_at) noto'g'ri — 'YYYY-MM-DD' yoki 'YYYY-MM-DDTHH:MM:SS' "
                               "kutilgan, kelajak sana bo'lmasin"}[m.group(1)]
               + f": {m.group(2)} — element yozilmadi" + (f" ({m.group(3)})" if m.group(3) else "")),
    (re.compile(r"^quantity must be > 0(?:: (.*))?$", re.S), "INVALID_VALUE",
     lambda m: "miqdor 0 dan katta bo'lishi kerak" + (f": {m.group(1)}" if m.group(1) else "")),
    (re.compile(r"^production_date or end_date required(?:: (.*))?$", re.S), "REQUIRED_FIELDS",
     lambda m: "ishlab chiqarilgan yoki tugash sanasidan kamida bittasi majburiy"
               + (f" (kelgan: {m.group(1)})" if m.group(1) else "")),
    (re.compile(r"^(production_date|end_date) noto'g'ri: (.*)$", re.S), "INVALID_VALUE",
     lambda m: f"{m.group(1)} sanasi noto'g'ri — ISO 'YYYY-MM-DD' yoki 'YYYY-MM-DDTHH:MM:SS' kutilgan: {m.group(2)}"),
    (re.compile(r"^product_id or product_external_id required(?:: (.*))?$", re.S), "REQUIRED_FIELDS",
     lambda m: "product_id yoki product_external_id majburiy" + (f" (kelgan: {m.group(1)})" if m.group(1) else "")),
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
        ext = m.group(3)
        ext_part = f", 1C kodi={ext}" if ext and ext != "-" else ""
        return {"entity": "shtrix-kod", "item": m.group(1), "code": "BARCODE_TAKEN",
                "message": f"shtrix-kod {m.group(1)} boshqa tovarga (id={m.group(2)}{ext_part}) biriktirilgan — bir kod bitta tovarda bo'ladi", "raw": text}
    m = _SYNC_PLU.match(text)
    if m:
        ext = m.group(3)
        ext_part = f", 1C kodi={ext}" if ext and ext != "-" else ""
        return {"entity": "tarozi sloti", "item": m.group(1), "code": "SCALE_PLU_TAKEN",
                "message": f"tarozi sloti {m.group(1)} bu kompaniyada allaqachon {m.group(2)} tovarga{ext_part} berilgan — bo'sh slot tanlang", "raw": text}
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
        # Tuzilgan xato: {"code": ..., "message": ..., "details": {...}} — kod va matn aynan shu (qarz undirish B01/B02)
        if isinstance(detail.get("code"), str) and detail.get("code"):
            return str(detail.get("message") or head), detail["code"]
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
    extra = None
    if isinstance(detail, dict) and isinstance(detail.get("code"), str) and detail.get("code"):
        # Tuzilgan xato: `detail`/`message` — o'zbekcha matn (eski klientlar matn kutadi),
        # `error.details` — dastur uchun qiymatlar (outstanding_debt, requested_amount, currency …)
        extra = {"details": detail.get("details") or {}}
        detail = message
    return _response(request, status, code, message, detail, headers=getattr(exc, "headers", None), extra=extra)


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


def validation_reason(err: dict) -> str:
    """Maydon nega rad etilgani — qisqa, mashinaga tushunarli kalit (max_length 64, required, allowed_values …)."""
    etype = err.get("type", "")
    ctx = err.get("ctx", {}) or {}
    if etype == "missing":
        return "required"
    if etype == "string_too_long":
        return f"max_length {ctx.get('max_length')}"
    if etype in ("string_too_short", "too_short"):
        return f"min_length {ctx.get('min_length')}"
    if etype == "extra_forbidden":
        return "extra_forbidden"
    if etype in ("literal_error", "enum"):
        return f"allowed_values: {ctx.get('expected', '')}"
    if etype in ("int_parsing", "int_type", "int_from_float"):
        return "integer_expected"
    if etype in ("float_parsing", "float_type", "decimal_parsing", "decimal_type"):
        return "number_expected"
    if etype in ("bool_parsing", "bool_type"):
        return "boolean_expected"
    if etype in ("string_type",):
        return "string_expected"
    if etype in ("list_type",):
        return "array_expected"
    if etype in ("dict_type", "model_type", "model_attributes_type"):
        return "object_expected"
    if etype in ("greater_than", "greater_than_equal", "less_than", "less_than_equal"):
        return str(err.get("msg") or etype)
    if etype == "value_error":
        return str(ctx.get("error") or err.get("msg", "invalid")).replace("Value error, ", "")
    return str(err.get("msg") or etype or "invalid")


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
        field = ".".join(loc) or "body"
        errors.append({
            "field": field,
            "reason": validation_reason(err),
            "problem": friendly_validation_message(err),
            "value": value,
        })
    summary = "; ".join(f"'{e['field']}': {e['problem']}" for e in errors[:5])
    if len(errors) > 5:
        summary += f" (+{len(errors) - 5} ta)"
    message = f"So'rov ma'lumotlari xato — {summary}"
    details: dict[str, Any] = {"fields": errors}
    if errors:
        # Bitta maydon uchun qulay shakl: {"field": "error", "reason": "max_length 64"} (MX Food printeri)
        details["field"] = errors[0]["field"]
        details["reason"] = errors[0]["reason"]
        details["errors"] = errors
    return _response(request, 400, "VALIDATION", message, message,
                     top={"errors": errors}, extra={"fields": errors, "details": details})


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
