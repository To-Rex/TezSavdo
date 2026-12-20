"""Admin «API hujjatlari» sahifasi uchun ma'lumotnoma — ilovaning o'z OpenAPI sxemasidan
(`app.openapi()`) yig'iladi, shuning uchun har endpoint, har parametr, body va javob
kaliti (ichma-ich) shu yerda: sxema o'zgarsa hujjat ham o'zgaradi. Ustiga o'zbekcha
qatlam: kategoriya sarlavhalari (`TAG_TITLES`), bo'limlar (`SECTIONS`), izohsiz
endpointlar uchun «nima uchun» matni (`NOTES`), izohsiz kalitlar uchun nom bo'yicha
tushuntirish (`KEY_HINTS`). `docs/*.md` qo'llanmalari ham shu sahifada o'qiladi.
Faqat o'qiydi; bazaga tegmaydi; natija jarayon xotirasida keshlanadi."""
from __future__ import annotations

import hashlib
import html
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from apps.retail_admin import api_docs_1c as docs_1c
from typing import Any

import markdown as _markdown

# --------------------------------------------------------------------------- kategoriyalar

# Teg → o'zbekcha sarlavha. Sxemadagi teg tavsifi (app.py OPENAPI_TAGS) blurb bo'ladi.
TAG_TITLES: dict[str, str] = {
    "Authentication": "Autentifikatsiya",
    "Sync": "1C sinxronizatsiya",
    "1C Bridge": "1C ko'prik (bridge)",
    "Stock analysis": "Qoldiq analizi (1C → solishtirish)",
    "Low stock": "Tugayotgan tovarlar (chegara, Excel)",
    "Branch Data": "Filial ma'lumotlari (1C o'qish)",
    "Suppliers": "Ta'minotchilar qarzdorligi (1C o'qish)",
    "MXIK (Tasnif)": "MXIK (Tasnif) ma'lumotnomasi",
    "Products": "Tovarlar va narxlar",
    "Warehouses": "Omborlar va qoldiq",
    "Cashboxes": "Kassalar",
    "Branches": "Filiallar",
    "Sales": "Sotuvlar",
    "Returns": "Qaytarishlar",
    "Customers": "Mijozlar va qarz",
    "Customer Auth": "Kirish (Auth)",
    "Customer Profile": "Profil va balans",
    "Customer Companies": "Kompaniyalar va korporativ",
    "Customer Catalog": "Katalog va sevimlilar",
    "Customer Orders": "Buyurtmalar",
    "Customer Picking": "Yig'uvchi (buyurtma yig'ish)",
    "Telegram Courier": "Telegram kuryer boti (webhook)",
    "Customer Addresses": "Manzillar",
    "Customer Delivery": "Kuryer (yetkazib berish)",
    "Customer Mobile Admin": "Admin (SUPERADMIN)",
    "Fiscal": "Fiskal cheklar (E-POS)",
    "Marking": "Markirovka",
    "Promotions": "Aksiyalar",
    "Sotuv nuqtalari": "Sotuv nuqtalari (kassa stansiyalari)",
    "Oshxona": "Oshxona: xonalar, stollar, buyurtmalar",
    "Oshxona v2": "Oshxona v2: restoran kontrakti (joylar, bron, ticketlar, hisob, davomat, chop, rasm)",
    "Fitnes POS": "Fitnes kassa API (JSON)",
    "Expiring": "Yaroqlilik muddati (muddati tugayotganlar)",
    "Retail Admin": "Admin panel ichki JSON API",
    "MCP": "MCP server (Model Context Protocol)",
    "retail-admin": "Admin panel ichki API",
    "Jonli ulanish (realtime)": "Jonli ulanish (realtime)",
    "Label Requests": "Etiketka so'rovlari",
    "Desktop Update": "Desktop dasturlar yangilanishlari (kassa, MXManager, MX Food)",
    "Working Sessions": "Ish smenalari",
    "Devices": "Qurilmalar",
    "User Locations": "Joylashuvlar (GPS)",
    "User Manager": "Foydalanuvchilar",
    "Companies": "Kompaniyalar",
    "Manager Analytics": "Analitika (menejer hisobotlari)",
    "Notifications": "Bildirishnomalar (push)",
    "AI Query": "MX Agent (AI so'rov)",
    "Activity": "Faollik jurnali",
    "App-Version Management": "Mobil ilova versiyalari",
    "File Management": "Fayllar",
    "System Monitor": "Tizim monitoringi",
    "Database Backup": "Baza zaxira nusxasi",
    "Admin - Alembic Version": "Migratsiya versiyasi (Alembic)",
    "-": "Tizim (tegsiz endpointlar)",
}

TAG_BLURBS: dict[str, str] = {
    "Nasiya savdo": "Nasiya savdo paneli: kredit tariflari, nasiya shartnomalari, to'lov grafigi va to'lovlar (faqat NASIYASAVDA).",
    "Nasiya savdo (mobil)": "Nasiya savdo mobil API: tariflar, shartnomalar, to'lovlar (JWT, faqat NASIYASAVDA).",
    "MXIK (Tasnif)": "Markaziy Tasnif (IKPU/MXIK) ma'lumotnomasi: Excel shablonidan import, qidiruv, tovarlarga shtrix-kod bo'yicha to'ldirish.",
    "Sotuv nuqtalari": "Kassa stansiyalari: ro'yxat, biriktirish, smena hisobotlari.",
    "Oshxona": "Oshxona (KITCHEN) rejimi: xonalar (zallar) va stollar, stol xaritasi (FREE/BUSY), stol buyurtmasi "
               "(ochish, taom qo'shish, ko'chirish, yopish → oddiy sotuv, bekor qilish), oshxona ekrani navbati. "
               "Qo'llanma: «Oshxona» (KITCHEN.md).",
    "Oshxona v2": "Restoran uchun to'liq kontrakt `/api/v1/kitchen/v2` (85 endpoint): qavat/hudud/joy va bron, oshxona "
                  "bo'limlari va kunlik porsiya ledgeri, buyurtma (moliya/oshxona/bandlik — uch mustaqil holat), ticketlar va "
                  "miqdor bucketlari, hisob (settle → oddiy sotuv), qaytarish, GPS davomat, Windows print agent, taom rasmlari, "
                  "tarkibli taomlar (quote), kassirning o'ziga xizmat hisobi, kunni qayta ochish va kunlar tarixi, hisobot boti "
                  "kaliti, kompaniya profili, top-taomlar hisoboti. "
                  "Har mutatsiya `Idempotency-Key` + `expected_version`. Magazin API'si o'zgarmaydi. Qo'llanma: KITCHEN_V2.md.",
    "Jonli ulanish (realtime)": "Kassa dasturi uchun jonli hodisalar oqimi (katalog, qoldiq, sotuv o'zgarishlari).",
    "Label Requests": "Kassa → MXManager etiketka (narx yorlig'i) so'rovlari.",
    "User Manager": "Kompaniya foydalanuvchilari (kassir, menejer, admin): yaratish, o'zgartirish, bloklash.",
    "Manager Analytics": "Menejer hisobotlari: sotuv dinamikasi, tovarlar, kassirlar, mijozlar.",
    "Customer Auth": "Telefon + OTP kirish: kod so'rash, tasdiqlash (hisob yo'q bo'lsa avtomatik ochiladi), token yangilash.",
    "Customer Profile": "Profil (ism), kompaniyalardagi balans/qarz va kashbek bonusi (balans, harakatlar, faol qoidalar).",
    "Customer Companies": "Mijoz kompaniyalari ro'yxati, kompaniya filiallari (do'konlar) va korporativ hisob: xodimlar hamda o'z yetkazib beruvchilari.",
    "Customer Catalog": "Kompaniya katalogi (narxlar serverdan), sevimli tovarlar.",
    "Customer Orders": "Buyurtmalar: yaratish, tarix, batafsil, bekor qilish; xodimlar uchun qabul qilish (sotuv + qarz) va rad etish.",
    "Customer Picking": "Yig'uvchi (PICKER, kassa ilovasi) uchun: filial navbatidagi mijoz buyurtmasini olish, qatorlarni skaner/qo'lda belgilash (topildi / yo'q / o'rniga), tayyor deb yakunlash; qabulda sotuv yig'ilgan miqdor bilan yoziladi.",
    "Customer Addresses": "Saqlangan yetkazib berish manzillari.",
    "Customer Delivery": "Kuryer: yetkazib berishlar, holatni yangilash, manzil (joylashuv).",
    "Customer Mobile Admin": "SUPERADMIN uchun: mijoz hisoblarini boshqarish (rol, tur, holat), kuryerga buyurtma biriktirish.",
    "-": "Ildiz manzil, o'rnatish sahifasi va texnik tekshiruvlar.",
}

# Bo'limlar (sahifadagi tartib) va ularga kiruvchi teglar.
SECTIONS: list[tuple[str, str, list[str]]] = [
    ("integration", "1C integratsiyasi", ["Sync", "1C Bridge", "Branch Data", "Suppliers", "Stock analysis", "MXIK (Tasnif)"]),
    ("trade", "Savdo", ["Sales", "Returns", "Customers", "Fiscal", "Marking", "Promotions", "Nasiya savdo"]),
    ("mobile", "Mijoz ilovasi (mobil)", ["Customer Auth", "Customer Profile", "Customer Companies",
                                          "Customer Catalog", "Customer Orders", "Customer Picking", "Telegram Courier", "Customer Addresses",
                                          "Customer Delivery", "Customer Mobile Admin", "Nasiya savdo (mobil)"]),
    ("catalog", "Katalog, ombor, tuzilma", ["Products", "Warehouses", "Low stock", "Expiring", "Cashboxes", "Branches"]),
    ("pos", "Kassa dasturi", ["Sotuv nuqtalari", "Oshxona", "Oshxona v2", "Fitnes POS", "Jonli ulanish (realtime)", "Label Requests", "Desktop Update",
                              "Working Sessions", "Devices", "User Locations"]),
    ("management", "Boshqaruv", ["Authentication", "User Manager", "Companies", "Manager Analytics", "Notifications",
                                  "AI Query", "Activity", "App-Version Management", "File Management", "Retail Admin", "MCP"]),
    ("system", "Tizim", ["System Monitor", "Database Backup", "Admin - Alembic Version", "-"]),
]

# Izohsiz (docstring'siz) endpointlar uchun «nima uchun xizmat qiladi» — kalit: "METHOD /path".
NOTES: dict[str, str] = {
    "GET /": "Ildiz manzil: admin panel yoki Swagger sahifasiga yo'naltiradi.",
    "GET /setup": "Birinchi o'rnatish sahifasi (bazaga ulanish sozlamalari) — brauzer uchun HTML.",
    "POST /setup/test": "Kiritilgan baza ulanish sozlamalarini tekshiradi (ulanib ko'radi).",
    "POST /setup/test-current": "Joriy (.env dagi) baza ulanishini tekshiradi.",
    "POST /setup/save": "Baza sozlamalarini saqlaydi — faqat o'rnatish bosqichida ishlatiladi.",
    "POST /api/v1/authentication/register": "Yangi foydalanuvchini ro'yxatdan o'tkazish (login, parol, rol, filial). Javobda foydalanuvchi ma'lumoti.",
    "POST /api/v1/authentication/login": "Login va parol bilan kirish. Javobdagi `access_token` keyingi so'rovlarda `Authorization: Bearer …` sifatida yuboriladi; token ichida `tid` (kompaniya) bor — so'rov shu kompaniya bazasiga tushadi. `refresh_token` bilan muddati tugagan tokenni qayta login qilmasdan yangilash mumkin.",
    "POST /api/v1/authentication/login-legacy": "Eski (legacy) kirish usuli — `access_tokens` jadvalidagi doimiy token qaytaradi; eski 1C integratsiyalari uchun saqlangan.",
    "POST /api/v1/authentication/refresh-token": "`refresh_token` orqali yangi `access_token` olish.",
    "GET /api/v1/authentication/logout": "Joriy tokenni bekor qilish (chiqish).",
    "POST /api/v1/authentication/api-key-login": "API kalit (mx1c_…) → JWT almashinuvi (ixtiyoriy: kalitning o'zini `Authorization: Bearer mx1c_…` yoki `X-API-KEY` sarlavhasida to'g'ridan-to'g'ri yuborsa ham bo'ladi). 1C uchun foydalanuvchi ochmasdan kirish: kalit kompaniyaga bog'langan, bloklansa darhol ishlamaydi.",
    "POST /api/v1/mobile/auth/request-code": "Telefonga tasdiqlash kodi yuborish (SMS provayderi sozlanmagan bo'lsa javobda `dev_code` qaytadi).",
    "POST /api/v1/mobile/auth/verify": "Kodni tekshirish — hisob yo'q bo'lsa avtomatik ochiladi; javobda access/refresh token, hisob va kompaniyalar.",
    "GET /api/v1/mobile/app/{code}": "Alohida ilova (bitta kompaniyaning o'z mobil ilovasi) sozlamasi — ochiq, token shart emas: `tenant_id`, kompaniya va ilova nomi, `business_type`, `logo_url`, `color`, `signup`, `signup_confirm` / `signup_confirm_branches` (yangi mijoz do'konda tasdiqlanadimi), do'kon havolalari. Kalit noto'g'ri yoki ilova o'chirilgan — 404 `APP_NOT_FOUND`. Qo'llanma: docs/CUSTOMER_APP.md.",
    "POST /api/v1/mobile/app/{code}/join": "Kirgan mijoz hisobini alohida ilova kompaniyasiga qo'shish (har ochilishda chaqirsa bo'ladi): `status` EXISTING | LINKED | CREATED, `company` (kompaniyalar ro'yxatidagi yozuv shakli), `account`, `app`. Yangi mijoz kompaniya ruxsat bergandagina ochiladi (1C sozlangan bo'lsa avval 1C da). Xatolar: 404 `APP_NOT_FOUND`, 403 `SIGNUP_CLOSED`, 403 `ACCOUNT_BLOCKED`, 503 `SIGNUP_UNAVAILABLE`, 403 `CONFIRM_REQUIRED` — kompaniya har yangi ulanishni do'konda tasdiqlaydi (ro'yxatdagi mijozni ham; ilovada allaqachon ulangan hisob qayta so'ralmaydi): hali ulanmagan, ilova `GET /mobile/qr` dagi QR ni ko'rsatadi (kassa skanerlaydi) va shu so'rovni takrorlaydi.",
    "GET /api/v1/mobile/companies/{tenant_id}/catalog": "Kompaniya katalogi: tovarlar (narxlari bilan), kategoriyalar, mijoz balansi va sevimli tovar kodlari. `branch_id` berilsa — narx filial kaskadi bo'yicha (filial → kompaniya → umumiy). `price` — sotiladigan narx (faol «Tovarga chegirma» aksiyasi bo'lsa chegirmali), `old_price` — chegirmagacha; `labels` — admin + aksiya yorliqlari; `image_url` — 400×400 karta. Kategoriyada `image_url`, `color`. `discounted=1` — faqat chegirmalilar, foiz bo'yicha.",
    "GET /api/v1/mobile/companies/{tenant_id}/recommendations": "Savat ostidagi tavsiyalar: birga sotib olinadiganlar (sotuv tarixi) → shu kategoriya → chegirmalilar → ommabop; `cart` — savatdagi `external_id` lar (javobda qaytmaydi). Tovar shakli katalogdagi bilan bir xil.",
    "GET /api/v1/mobile/companies/{tenant_id}/banners": "«Nima yangiliklar?» bannerlari: faqat hozir faol, rasmi bor, filiali bo'sh yoki shu `branch_id`; admin tartibida. `link` — category | product | promotion | url.",
    "GET /api/v1/mobile/companies/{tenant_id}/branches": "Kompaniyaning faol filiallari (do'konlari): id, nomi, 1C kodi, `last_branch_id` (oxirgi QR biriktirilgan filial) va `default_branch_id` — mobil ilova do'kon tanlab, `branch_id`ni katalog va buyurtmaga yuboradi.",
    "POST /api/v1/mobile/orders": "Buyurtma yaratish — nom va narx server katalogidan olinadi, mijoz yuborgan qiymatlarga ishonilmaydi.",
    "GET /api/v1/mobile/balance": "Mijozning hamma kompaniyalardagi balansi/qarzi va kashbek bonusi (qarzdan alohida).",
    "GET /api/v1/mobile/cashback": "Kashbek: bonus balansi, oxirgi harakatlar va faol qoidalar (bonus sotuv yakunlanganda avtomatik hisoblanadi); keshbek muddati — `expiry` (qoida, eng yaqin kuyish `next`, sana bo'yicha `upcoming`), har kirimda `valid_until`/`remaining`/`state`.",
    "GET /api/v1/mobile/qr": "Mijozning QR payload'i (imzolangan, 60 soniya) — kassa skanerlab mijozni kompaniyaga biriktiradi.",
    "POST /api/v1/customers/attach-by-qr": "Kassa skanerlagan QR → global hisob → kassir kompaniyasiga bog'lash; idempotent, korporativ hisoblar ham shu yo'l bilan bog'lanadi. Kassirning filiali `last_branch_id` sifatida yoziladi — mijoz ilovasida sukut do'kon bo'ladi. Topish: faol bog'lanish → telefon (eng eskisi) → yangi (1C sozlangan bo'lsa avval 1C da). Natija `X-Attach-Result` sarlavhasida: `EXISTING` / `LINKED` / `CREATED`.",
    "GET /api/v1/user-manager": "Kompaniya foydalanuvchilari ro'yxati (kassir, menejer, admin) — rol va filial bo'yicha filtr bilan.",
    "GET /api/v1/user-manager/{user_id}": "Bitta foydalanuvchi ma'lumoti.",
    "PATCH /api/v1/user-manager/{user_id}": "Foydalanuvchini qisman o'zgartirish (ism, rol, filial, holat, parol) — faqat yuborilgan maydonlar o'zgaradi.",
    "DELETE /api/v1/user-manager/{user_id}": "Foydalanuvchini o'chirish (bloklash) — uning sotuv tarixi saqlanadi.",
    "POST /api/v1/user-manager/create": "Yangi foydalanuvchi (kassir/menejer) yaratish.",
    "POST /api/v1/branches/": "Yangi filial yaratish; `external_id` — 1C filial kodi.",
    "GET /api/v1/branches/": "Kompaniya filiallari ro'yxati.",
    "GET /api/v1/branches/{branch_id}": "Bitta filial.",
    "PUT /api/v1/branches/{branch_id}": "Filial ma'lumotini yangilash (nom, manzil, 1C kodi, fiskal modul sozlamalari).",
    "DELETE /api/v1/branches/{branch_id}": "Filialni o'chirish (soft delete — yozuv belgilanadi, tarix saqlanadi).",
    "POST /api/v1/locations/": "Foydalanuvchi joylashuvini (GPS nuqtasi) yozish — mobil ilova yuboradi.",
    "GET /api/v1/locations/": "Barcha joylashuv yozuvlari (menejer nazorati uchun).",
    "POST /api/v1/locations/batch": "Bir nechta joylashuv nuqtasini bitta so'rovda yozish (oflayn to'plangan).",
    "GET /api/v1/locations/{location_id}": "Bitta joylashuv yozuvi.",
    "PUT /api/v1/locations/{location_id}": "Joylashuv yozuvini o'zgartirish.",
    "DELETE /api/v1/locations/{location_id}": "Joylashuv yozuvini o'chirish.",
    "GET /api/v1/locations/user-history/{user_id}": "Foydalanuvchining joylashuv tarixi (marshrut).",
    "GET /api/v1/apps/": "Mobil ilovalar ro'yxati (versiya boshqaruvi).",
    "POST /api/v1/apps/": "Yangi mobil ilova yozuvi yaratish.",
    "GET /api/v1/apps/latest-version": "Ilovaning eng so'nggi versiyasi — mobil ilova ishga tushganda yangilanish borligini shu yerdan tekshiradi.",
    "GET /api/v1/apps/{app_id}": "Bitta ilova.",
    "PUT /api/v1/apps/{app_id}": "Ilova ma'lumotini yangilash.",
    "DELETE /api/v1/apps/{app_id}": "Ilovani o'chirish.",
    "POST /api/v1/apps/{app_id}/versions": "Ilovaga yangi versiya qo'shish (APK havolasi, o'zgarishlar ro'yxati, majburiylik).",
    "GET /api/v1/apps/{app_id}/versions": "Ilova versiyalari ro'yxati.",
    "GET /api/v1/apps/versions/{version_id}": "Bitta versiya.",
    "PUT /api/v1/apps/versions/{version_id}": "Versiyani o'zgartirish.",
    "DELETE /api/v1/apps/versions/{version_id}": "Versiyani o'chirish.",
    "POST /api/v1/apps/upload-apk": "APK faylini yuklash (multipart) — javobda fayl havolasi.",
    "POST /api/v1/working-sessions/create": "Ish smenasini boshlash/yozish (kassir ishga kelganda).",
    "GET /api/v1/working-sessions": "Ish smenalari ro'yxati (davr, foydalanuvchi bo'yicha).",
    "GET /api/v1/working-sessions/{session_id}": "Bitta smena.",
    "DELETE /api/v1/working-sessions/{session_id}": "Smena yozuvini o'chirish.",
    "GET /api/v1/working-sessions/user/{user_id}": "Foydalanuvchining smenalari.",
    "GET /api/v1/working-sessions/user/{user_id}/start-time": "Foydalanuvchining bugungi ish boshlagan vaqti.",
    "POST /api/v1/notifications/create": "Bildirishnoma yaratish (ichki).",
    "POST /api/v1/notifications/send-to-user": "Foydalanuvchiga push yuborish (foydalanuvchi id bo'yicha).",
    "POST /api/v1/notifications/send-to-user-1c": "1C kodi (`user_1c_id`) bo'yicha foydalanuvchiga push yuborish — 1C tomonidan chaqiriladi.",
    "POST /api/v1/notifications/send-by-key": "Kalit (key) bo'yicha guruhga push yuborish.",
    "GET /api/v1/notifications": "Barcha bildirishnomalar (admin).",
    "GET /api/v1/notifications/user": "Joriy foydalanuvchining bildirishnomalari.",
    "GET /api/v1/notifications/{notification_id}": "Bitta bildirishnoma.",
    "DELETE /api/v1/notifications/{notification_id}": "Bildirishnomani o'chirish.",
    "GET /api/v1/notifications/company/{company_id}": "Kompaniya bildirishnomalari.",
    "POST /api/v1/notifications/{notification_id}/read": "Bildirishnomani o'qilgan deb belgilash.",
    "GET /api/v1/notifications/unread-count": "O'qilmaganlar soni (ilova belgisi uchun).",
    "POST /api/v1/notifications/read-multiple": "Bir nechta bildirishnomani o'qilgan deb belgilash.",
    "POST /api/v1/notifications/firebase-config": "Firebase (FCM) xizmat kaliti faylini yuklash — push ishlashi uchun.",
    "POST /api/v1/companies/": "Yangi kompaniya yaratish — unga alohida baza ochiladi (SUPERADMIN).",
    "GET /api/v1/companies/": "Kompaniyalar ro'yxati.",
    "GET /api/v1/companies/{company_id}": "Bitta kompaniya.",
    "PUT /api/v1/companies/{company_id}": "Kompaniya ma'lumotini yangilash (nom, INN, 1C manzili, tokenlar).",
    "DELETE /api/v1/companies/{company_id}": "Kompaniyani o'chirish / faolsizlantirish.",
    "POST /api/v1/companies/{company_id}/security-keys": "Kompaniya uchun xavfsizlik (API) kaliti yaratish.",
    "GET /api/v1/companies/{company_id}/security-keys": "Kompaniya kalitlari ro'yxati.",
    "GET /api/v1/companies/security-keys/{key_id}": "Bitta kalit.",
    "PUT /api/v1/companies/security-keys/{key_id}": "Kalitni o'zgartirish (nom, faol/nofaol).",
    "DELETE /api/v1/companies/security-keys/{key_id}": "Kalitni o'chirish.",
    "POST /api/v1/devices/checkin": "Kassa dasturi o'zini bildiradi (har qanday rol): qurilma `device_uuid` bo'yicha yaratiladi/yangilanadi, `last_seen` — hozir; `start=true` — ish sessiyasi ham yoziladi. Kassa tizimga kirganda, ishga tushganda va har 5 daqiqada chaqiradi; admin paneldagi «Qurilmalar» va «Ish sessiyalari» shundan to'ladi.",
    "POST /api/v1/devices/logs": "Kassa o'z xatolar jurnalini yuboradi (fonda, har qanday rol): `device_uuid`, `device_name`, `platform`, `os_version`, `app_version`, `entries[{key, at, kind, message, stack}]`. `key` bo'yicha idempotent; yozuv mazmuni uchun 4xx yo'q (uzun matn kesiladi); javob `{saved, keys}` — qabul qilingan kalitlar. Admin panel: «Kassa xatolari» (faqat SUPERADMIN).",
    "POST /api/v1/devices/": "Qurilmani ro'yxatga olish (kassa kompyuteri, telefon) — push tokeni bilan.",
    "GET /api/v1/devices/": "Qurilmalar ro'yxati.",
    "GET /api/v1/devices/{device_id}": "Bitta qurilma.",
    "PUT /api/v1/devices/{device_id}": "Qurilma ma'lumotini yangilash (push token, holat).",
    "DELETE /api/v1/devices/{device_id}": "Qurilmani o'chirish.",
    "GET /api/v1/system-monitor/": "Server holati umumiy (CPU, xotira, disk, baza) — SUPERADMIN.",
    "GET /api/v1/system-monitor/cpu": "CPU yuklanishi.",
    "GET /api/v1/system-monitor/memory": "Xotira (RAM) holati.",
    "GET /api/v1/system-monitor/disk": "Disk hajmi va bandligi.",
    "GET /api/v1/system-monitor/database": "Baza holati (ulanishlar, hajm).",
    "GET /api/v1/system-monitor/network": "Tarmoq statistikasi.",
    "GET /api/v1/system-monitor/processes": "Server jarayonlari ro'yxati.",
    "GET /api/v1/activity": "Foydalanuvchi faolligi jurnali (kim, qachon, qaysi amal).",
    "GET /api/v1/database/export": "Baza nusxasini (pg_dump) yuklab olish.",
    "POST /api/v1/database/import": "Nusxadan tiklash (fayl yuklash) — mavjud ma'lumot almashadi, ehtiyot bo'ling.",
    "POST /api/v1/database/import/by-password": "Parol bilan tasdiqlangan tiklash.",
    "GET /api/v1/label-requests/{request_id}": "Bitta etiketka so'rovi (holati, tovarlari).",
    "PUT /api/v1/stations/{station_id}": "Sotuv nuqtasini o'zgartirish (nom, filial, faol/nofaol).",
    "GET /api/v1/analytics/products": "Tovarlar kesimida hisobot: sotilgan miqdor va summa, davr bo'yicha.",
    "GET /api/v1/branch-data/{code}/info": "Filial haqida umumiy ma'lumot (nom, kodlar, omborlar va kassalar). `{code}` — filialning 1C kodi.",
    "GET /api/v1/branch-data/{code}/warehouses": "Filial omborlari (1C kodlari bilan).",
    "GET /api/v1/branch-data/{code}/stocks": "Filial omborlaridagi joriy qoldiqlar.",
    "GET /api/v1/branch-data/{code}/stock-movements": "Qoldiq harakatlari tarixi (sotuv, qaytarish, tuzatish, ko'chirish, reviziya) — davr bo'yicha.",
    "GET /api/v1/branch-data/{code}/cashboxes": "Filial kassalari.",
    "GET /api/v1/branch-data/{code}/products": "Filial ko'radigan tovarlar (katalog).",
    "GET /api/v1/branch-data/{code}/mxik": "**1C uchun yengil MXIK eksporti**: kompaniya tovarlarining `external_id`, shtrix-kodlari, `mxik_code`, `package_code`, `gtin`, `is_marked`, `updated_at` — narx/kategoriya/rasm yo'q. `only_filled=true` (default) — faqat kodi to'ldirilganlar; `updated_after` — delta; `external_id`/`barcode`/`search` — aniq tovar; `with_names=true` — Tasnif nomi. Tartib `updated_at, id`, `limit` ≤ 2000.",
    "GET /api/v1/branch-data/{code}/prices": "Filial narxlari (umumiy va filialga xos).",
    "GET /api/v1/branch-data/{code}/customers": "Mijozlar va qarz balanslari.",
    "GET /api/v1/branch-data/{code}/promotions": "Filialda amal qilayotgan aksiyalar.",
    "GET /api/v1/suppliers/balances": "**Ta'minotchilar qarzdorligi** (1C o'qiydi): har ta'minotchining 1C kodi, nomi va balansi valyutalar kesimida (`balances[]`: `currency`, `amount`, `direction`). Ishora: MUSBAT — kompaniya ta'minotchiga qarzdor (`WE_OWE`), MANFIY — ta'minotchi qarzdor / avans (`OWES_US`). Filtr: `state` = `all` | `debt` | `advance` | `nonzero`, `search`, `updated_since` (delta), `skip` / `limit`. Faqat o'qish — balansni `POST /sync/from-1c` (`STOCK` sarlavhasi, `SUPPLIER_RETURN`, `SUPPLIER_PAYMENT`) o'zgartiradi. Rahbar rollari va 1C kaliti uchun (kassirga yopiq).",
    "GET /api/v1/suppliers/documents": "**Ta'minotchi hujjatlari** (gibrid rejim; 1C solishtirish uchun o'qiydi): balansni tashkil qilgan kirim (`RECEIPT`), qaytarish (`RETURN`) va to'lov (`PAYMENT`) hujjatlari — `document_id`, ta'minotchi, `amount` (balansga ta'siri: kirim musbat, qaytarish / to'lov manfiy), `total_amount`, `currency`, `document_date`, `source` (`1C` | `APP`), `deleted`. Filtr: `supplier_external_id`, `kind`, `source`, `date_from` / `date_to`, `updated_since`, `include_deleted`, `skip` / `limit`. «1C boshqaradi» rejimida ro'yxat bo'sh.",
    "POST /api/v1/ai-query": "MX Agent: tabiiy tilda savol (masalan «bugungi eng ko'p sotilgan tovarlar») — javob matn va jadval ko'rinishida.",
    "POST /api/v1/products/categories": "Kategoriya yaratish (`external_id` — 1C kodi).",
    "GET /api/v1/products/categories": "Kategoriyalar ro'yxati.",
    "PUT /api/v1/products/categories/{category_id}": "Kategoriyani o'zgartirish.",
    "DELETE /api/v1/products/categories/{category_id}": "Kategoriyani o'chirish (soft delete).",
    "POST /api/v1/products/brands": "Brend yaratish.",
    "GET /api/v1/products/brands": "Brendlar ro'yxati.",
    "PUT /api/v1/products/brands/{brand_id}": "Brendni o'zgartirish.",
    "POST /api/v1/products/prices": "Narx yozish/yangilash (upsert): tovar + filial (bo'sh — umumiy narx) + narx; tarozi PLU ham shu yerda.",
    "GET /api/v1/products/prices": "Narxlar ro'yxati (tovar/filial bo'yicha filtr).",
    "POST /api/v1/products/barcodes": "Tovarga shtrix-kod qo'shish (bir tovarda bir nechta bo'lishi mumkin).",
    "GET /api/v1/products/by-barcode/{barcode}": "Shtrix-kod bo'yicha tovarni topish (kassa skaneri uchun).",
    "POST /api/v1/products/": "Tovar yaratish (nom, 1C kodi, birlik, QQS, MXIK, shtrix-kodlar).",
    "GET /api/v1/products/": "Tovarlar ro'yxati (qidiruv, kategoriya, brend, sahifalash).",
    "GET /api/v1/products/{product_id}": "Bitta tovar (shtrix-kodlari va narxlari bilan).",
    "DELETE /api/v1/products/{product_id}": "Tovarni o'chirish (soft delete — sotuv tarixi saqlanadi).",
    "GET /api/v1/warehouses/stocks": "Qoldiqlar ro'yxati (ombor — id yoki 1C kodi `warehouse_external_id`, tovar bo'yicha filtr; `date_from`/`date_to` — shu davrda o'zgarganlari).",
    "GET /api/v1/warehouses/stock-movements": "Qoldiq harakatlari tarixi (SALE, RETURN, ADJUSTMENT, TRANSFER, WRITE_OFF, INVENTORY_AUDIT …).",
    "POST /api/v1/warehouses/": "Ombor yaratish (filialga biriktirilgan, `external_id` — 1C kodi).",
    "GET /api/v1/warehouses/": "Omborlar ro'yxati.",
    "GET /api/v1/warehouses/{warehouse_id}": "Bitta ombor.",
    "PUT /api/v1/warehouses/{warehouse_id}": "Omborni o'zgartirish.",
    "DELETE /api/v1/warehouses/{warehouse_id}": "Omborni o'chirish (soft delete).",
    "POST /api/v1/customers/": "Mijoz yaratish (nom, telefon, 1C kodi, boshlang'ich balans; `gender` MALE/FEMALE, `birth_date` yoki `age`).",
    "GET /api/v1/customers/": "Mijozlar ro'yxati (qidiruv, qarzdorlar filtri).",
    "GET /api/v1/customers/{customer_id}": "Bitta mijoz (balansi bilan).",
    "PUT /api/v1/customers/{customer_id}": "Mijozni o'zgartirish (jinsi `gender`, tug'ilgan sana `birth_date` yoki yosh `age` ham).",
    "DELETE /api/v1/customers/{customer_id}": "Mijozni o'chirish (soft delete).",
    "POST /api/v1/customers/transactions": "Mijoz balansi tranzaksiyasi: qarz to'lovi, qarz, tuzatish — balans o'zgaradi, to'lov 1C'ga PAYMENT sifatida boradi. Idempotent: `Idempotency-Key` (yoki `idempotency_key`) — bir kalit + bir xil tana → avvalgi natija (200, REPLAYED), boshqa tana → 409; javobda `balance_after`, `operation`, `cashier_id`, `branch_id`, `server_time`. Boshqa filial kassasi 400 CASHBOX_BRANCH_MISMATCH. PAYMENT qolgan qarzdan oshmaydi (409 DEBT_EXCEEDED / NO_OUTSTANDING_DEBT, 422 AMOUNT_INVALID, `error.details`); kassa faol bo'lsin (400 PAYMENT_ACCOUNT_INACTIVE), to'lov turi kassa turidan (mos kelmasa 400 PAYMENT_TYPE_MISMATCH).",
    "GET /api/v1/customers/transactions/by-key/{key}": "Idempotency-Key bo'yicha tranzaksiya (timeoutdan keyin natijani tekshirish); 404 — yozilmagan, qayta yuborish xavfsiz.",
    "GET /api/v1/customers/transactions/{transaction_id}": "Bitta tranzaksiya id bo'yicha (`external_id` = TX-{id}).",
    "GET /api/v1/cashback/transactions": "Kashbek harakatlari (ACCRUAL/SPEND/EXPIRE/CORRECTION) — mijoz/sotuv/filial 1C kodlari bilan; `external_id` = CB-<sotuv>. 1C pull: `synced_to_1c=false` — olinganlar avtomatik belgilanadi (`mark_synced=false` — faqat ko'rish); filtrlar customer_id, sale_id, kind, date_from, date_to.",
    "GET /api/v1/cashback/transactions/{transaction_id}": "Bitta kashbek harakati.",
    "GET /api/v1/cashback/settings": "Kashbek sozlamalari (faqat o'qish): bonus bilan to'lash (yoqilgan, chek ulushi) va keshbek muddati — `expiry.mode` NONE (muddatsiz) / ROLLING (olingan kunidan N kun-oy) / PERIOD (davr oxirida kuyadi), joriy davr chegaralari. Har kirimning kuyish payti — `transactions[].expires_at`, kuyganda `EXPIRE` harakati.",
    "GET /api/v1/cashback/rules": "Kashbek qoidalari (faqat o'qish): scope ALL/CATEGORY/PRODUCT, foiz/fiks, shartlar, filial va tovar 1C kodlari.",
    "GET /api/v1/branch-data/{code}/cashback": "Filial sotuvlaridan hisoblangan kashbek harakatlari — 1C pull rejimi (`synced_to_1c=false`, `mark_synced`).",
    "GET /api/v1/customers/{customer_id}/transactions": "Mijozning balans tarixi.",
    "GET /api/v1/customers/{customer_id}/summary": "Mijoz haqida umumiy ma'lumot (kassadagi mijoz kartasi boshi): aloqa, 1C kodi, ta'minotchi/korporativ, balans (qarz/haqdorlik), kashbek, hamma vaqt bo'yicha yig'indilar — xaridlar (soni, jami, qarzga olingani, birinchi/oxirgi), qaytarishlar, qarz to'lovlari.",
    "GET /api/v1/customers/{customer_id}/history": "Mijozning hamma harakatlari bitta ro'yxatda, yangisi birinchi: xaridlar (`SALE`, qatorlarida keyin qaytarilgan miqdor), qaytarishlar (`RETURN` — qarzdan ayirilgani / pul berilgani) va qarz to'lovlari (`PAYMENT`). `kinds=SALE,RETURN,PAYMENT`, `has_debt`, `date_from`/`date_to`, `skip`/`limit`. Kassadagi «Xaridlar tarixi» shu yerdan oladi.",
    "POST /api/v1/promotions/": "Aksiya yaratish (turi, chegirma, muddat, tovarlar).",
    "GET /api/v1/promotions/": "Aksiyalar ro'yxati.",
    "GET /api/v1/promotions/{promotion_id}": "Bitta aksiya.",
    "PUT /api/v1/promotions/{promotion_id}": "Aksiyani o'zgartirish.",
    "DELETE /api/v1/promotions/{promotion_id}": "Aksiyani o'chirish.",
    "POST /api/v1/sales/": "Kassa sotuvni yozadi: `external_id` (kassa raqami — takror yuborilsa ikkinchi marta yozilmaydi), qatorlar, to'lovlar (CASH/CARD/DEBT …), mijoz, kassa va ombor. Qoldiq ombordan yechiladi, sotuv 1C navbatiga tushadi, fiskal filialda chek PENDING bo'ladi.",
    "GET /api/v1/sales/": "Sotuvlar ro'yxati (filial, kassa, mijoz, 1C'ga yuborilganmi, qarzlimi; `skip`/`limit` sahifalash).",
    "GET /api/v1/sales/page": "Sotuvlarning kursorli sahifasi — xuddi shu filtrlar, javob `{items, has_more, next_cursor, total?, limit}`; tartib sotuv vaqti + id (barqaror), orada yangi savdo kelsa takror/tushib qolish yo'q. `with_total=true` — jami soni.",
    "GET /api/v1/sales/by-external-id/{external_id}": "Sotuvni kassa raqami (`external_id`) bo'yicha olish.",
    "GET /api/v1/sales/{sale_id}": "Bitta sotuv (qatorlar — `product_name`/`unit` sotuv paytidagi snapshot bilan, to'lovlar, fiskal chek, qaytarilgan miqdorlar).",
    "POST /api/v1/returns/": "Qaytarish hujjati: asl sotuv (`sale_id` / `sale_external_id`), qaytarilgan qatorlar, pul qaysi kassadan qaytgani (`payments[]`; DEBT — qarz kamaytirildi), markirovka kodlari. `debt_amount` — kassir tanlovi: qaytarishning mijoz qarzidan ayiriladigan qismi (0 — hammasi pul bilan); berilmasa avtomatik — shu sotuvdan qolgan qarz yopiladi. Javobda `debt_amount`/`paid_amount` — qanchasi qarzdan, qanchasi pul bilan. Qoldiq omborga qaytadi, sotuv holati PARTIAL_RETURN/RETURNED bo'ladi, 1C'ga RETURN sifatida boradi.",
    "GET /api/v1/returns/": "Qaytarishlar ro'yxati. `sale_id` — bitta sotuvniki; `synced_to_1c=false` — 1C hali olmaganlari (javobdan keyin avtomatik sinxronlangan deb belgilanadi, `mark_synced=false` — faqat ko'rish) — sotuvlar bilan bir xil pull rejimi.",
    "GET /api/v1/returns/{return_id}": "Bitta qaytarish.",
    "POST /api/v1/cashboxes/": "Kassa yaratish (filial, nom, `external_id`).",
    "GET /api/v1/cashboxes/": "Kassalar ro'yxati: `id`, `name`, `type` (CASH/CARD/TRANSFER/OTHER, legacy null), `is_active`, `branch_id` (null — umumiy), `sort_order`.",
    "PUT /api/v1/cashboxes/{cashbox_id}": "Kassani o'zgartirish.",
    "DELETE /api/v1/cashboxes/{cashbox_id}": "Kassani o'chirish (soft delete).",
    "GET /api/v1/marking/": "Markirovka kodlari ro'yxati (holati: SOLD, RETURNED …; sotuv bo'yicha).",
    "GET /api/v1/marking/by-code": "Bitta kod holatini tekshirish (DataMatrix matni bo'yicha).",
    "PUT /api/v1/marking/{marking_id}": "Kod holatini qo'lda o'zgartirish.",
    "GET /api/v1/fiscal/receipts": "Fiskal cheklar ro'yxati (holati PENDING/SUCCESS/FAILED, davr).",
    "GET /api/v1/sync/queue": "TezSavdo → 1C navbati (SALE/RETURN/PAYMENT yozuvlari; holati PENDING/DONE/FAILED).",
    "POST /api/v1/sync/queue/{queue_id}/retry": "Navbatdagi yozuvni qayta yuborishga qo'yish (FAILED → PENDING).",
    "GET /api/v1/sync/logs": "Sinxronizatsiya jurnali (1C'dan kelganlar va yuborilganlar, xatolari bilan).",
}
NOTES.setdefault("POST /api/v1/sync/from-1c",
                 "1C → TezSavdo: tovar, narx, qoldiq, ombor, kassa, filial, mijoz, aksiya va hujjatlar (kirim/chiqim, "
                 "ko'chirish, hisobdan chiqarish, reviziya, sotuv/qaytarishni bekor qilish, sotuvni tahrirlash) — `entity_type` bo'yicha; "
                 "har tur «Turlar» bo'limida. `STOCK` / `SUPPLIER_RETURN` da ixtiyoriy `document` yoki `documents` "
                 "so'rov ildizida hujjat sarlavhasini beradi (qatorlarda `amount`/`line_total`/`total_amount` — qatorning o'z summasi).")
NOTES.setdefault("PATCH /api/v1/sync/from-1c",
                 "1C hujjatini tuzatish (STOCK, WRITE_OFF, SUPPLIER_RETURN, INVENTORY_AUDIT — to'g'ri miqdor; PRICE, "
                 "STOCK_TRANSFER, SALE_CANCEL, RETURN_CANCEL, SALE_UPDATE, SUPPLIER_PAYMENT — POST bilan bir xil). "
                 "`STOCK` / `SUPPLIER_RETURN` da `document`/`documents` bilan hujjat sarlavhasi ham yangilanadi.")
NOTES.setdefault("DELETE /api/v1/sync/from-1c",
                 "1C hujjatini bekor qilish (WRITE_OFF, SUPPLIER_RETURN, STOCK, STOCK_TRANSFER): qator «o'chirilgan» "
                 "deb belgilanadi, ta'siri qoldiqdan qaytariladi; bazadan hech narsa o'chirilmaydi. SALE — sotuvni "
                 "o'chirish (POST + SALE_DELETE bilan bir xil): sotuv bekor qilinib «O'chirilgan» deb belgilanadi. "
                 "SUPPLIER_PAYMENT (gibrid rejim) — ta'minotchi to'lovini bekor qilish: balans qaytariladi.")
for _m in ("GET", "POST", "PUT", "PATCH", "DELETE"):
    NOTES[f"{_m} /api/v1/bridge/onec/{{rest_of_path}}"] = (
        "1C HTTP-servisiga to'g'ridan-to'g'ri ko'prik: `rest_of_path` 1C manziliga uzatiladi, so'rov tanasi va "
        "javob o'zgarishsiz o'tadi (kompaniyaning 1C manzili va login/paroli bilan)."
    )

# Sxemada izohi yo'q kalitlar uchun — nom bo'yicha umumiy tushuntirish.
KEY_HINTS: dict[str, str] = {
    "id": "Yozuvning TezSavdo ichki id si (server beradi).",
    "logo_url": "Kompaniya logotipi — public rasm manzili (token shart emas, `?v=` versiya); logotip yo'q — null.",
    "image_url": "Rasm manzili — public (`?v=` versiya); tovar API'da katta (≤1200 px), mijoz katalogida 400×400 karta (kesilmagan); rasm yo'q — null.",
    "image_large_url": "Tovar rasmi (katta, ≤1200 px, WEBP) — public manzil; rasm yo'q — null.",
    "old_price": "Chegirmagacha narx (faol aksiya bo'lsa); chegirma yo'q — null. Bor bo'lsa doim `old_price > price`.",
    "labels": "Qisqa yorliqlar ro'yxati (har biri ≤ 20 belgi): admin yozgani + aksiya («2+1»).",
    "thumb_url": "Tovar thumbnail'i (300×300, WEBP) — ro'yxatlar uchun; rasm yo'q — null.",
    "images": "Tovarning hamma rasmlari tartibda, birinchisi — asosiy rasm. Mijoz katalogida `image_url`, `image_large_url`, `thumb_url` (rasm yo'q — bo'sh ro'yxat); `/sync/catalog` da `image_url`, `thumb_url` — faqat bir nechta rasmli tovarda, aks holda null.",
    "card_url": "Rasmning 400×400 karta ko'rinishi (kesilmagan) — public manzil.",
    "latitude": "Joylashuv — kenglik (WGS84, ±90, 7 xonagacha); `longitude` bilan birga; yo'q — null.",
    "longitude": "Joylashuv — uzunlik (WGS84, ±180, 7 xonagacha); `latitude` bilan birga; yo'q — null.",
    "external_id": "1C'dagi kod (kompaniya ichida unikal) — ikki tizimni bog'laydigan kalit.",
    "company_id": "Kompaniya id; ADMIN uchun avtomatik (berilmaydi).",
    "branch_id": "Filial id (serverniki).",
    "branch_external_id": "Filialning 1C kodi.",
    "warehouse_id": "Ombor id.",
    "warehouse_external_id": "Omborning 1C kodi.",
    "cashbox_id": "Kassa id.",
    "cashbox_external_id": "Kassaning 1C kodi.",
    "customer_id": "Mijoz id.",
    "customer_external_id": "Mijozning 1C kodi.",
    "product_id": "Tovar id.",
    "product_external_id": "Tovarning 1C kodi.",
    "user_id": "Foydalanuvchi id.",
    "created_at": "Yozilgan vaqt (server, ISO 8601).",
    "updated_at": "Oxirgi o'zgargan vaqt (ISO 8601).",
    "deleted_at": "O'chirilgan vaqt (soft delete); null — faol.",
    "is_active": "Faolmi (false — ro'yxatlarda ko'rinmaydi, tarix saqlanadi).",
    "name": "Nomi.",
    "description": "Izoh / tavsif.",
    "skip": "Nechta yozuvni o'tkazib yuborish (sahifalash boshi).",
    "limit": "Nechta yozuv qaytarish (sahifa hajmi).",
    "page": "Sahifa raqami (1 dan).",
    "page_size": "Sahifadagi yozuvlar soni.",
    "search": "Qidiruv matni (nom, kod, shtrix-kod).",
    "date_from": "Davr boshi (ISO 8601).",
    "date_to": "Davr oxiri (ISO 8601).",
    "status": "Holat.",
    "quantity": "Miqdor (kasr bo'lishi mumkin — tarozili tovar).",
    "price": "Narx (so'm).",
    "amount": "Summa (so'm).",
    "total_amount": "Jami summa (so'm).",
    "discount": "Chegirma (so'm).",
    "discount_amount": "Chegirma summasi (so'm).",
    "barcode": "Shtrix-kod.",
    "barcodes": "Shtrix-kodlar ro'yxati.",
    "unit": "O'lchov birligi (dona, kg …).",
    "vat_rate": "QQS foizi.",
    "cost_price": "Tannarx (kirim narxi) — admin paneldagi sotuv statistikasida foyda hisobi uchun.",
    "mxik_code": "IKPU (MXIK) kodi — fiskal chek uchun majburiy.",
    "package_code": "Fiskal o'ram (qadoq) kodi.",
    "gtin": "GTIN (markirovka).",
    "is_marked": "Markirovkali tovar (kassa DataMatrix kod talab qiladi).",
    "is_weighted": "Tarozili tovar (kasr miqdor).",
    "allow_negative": "Kassada «Qoldiqsiz sotish (minusga)» sozlamasi o'chiq bo'lsa ham shu tovar sotiladi.",
    "phone": "Telefon raqami.",
    "email": "Elektron pochta.",
    "username": "Login.",
    "password": "Parol (yozishda; javobda hech qachon qaytmaydi).",
    "user_type": "Rol: SUPERADMIN, ADMIN, MANAGER, SUPERVISOR, CASHIER …",
    "access_token": "Kirish tokeni — `Authorization: Bearer <token>`.",
    "refresh_token": "Yangilash tokeni (`/authentication/refresh-token`).",
    "token_type": "Token turi (bearer).",
    "detail": "Xato sababi (o'zbekcha matn yoki tuzilma).",
    "message": "Xabar matni.",
    "items": "Qatorlar (elementlar) ro'yxati.",
    "payments": "To'lovlar ro'yxati (turi, summa, kassa).",
    "payment_type": "To'lov turi: CASH, CARD, TRANSFER, DEBT …",
    "sale_id": "Sotuv id.",
    "sale_external_id": "Sotuvning kassa raqami (external_id).",
    "reason": "Sabab (izoh).",
    "note": "Izoh.",
    "document_id": "Hujjat raqami (1C) — takror yuborilganda ikki marta qo'llanmaydi.",
    "sold_at": "Sotuv vaqti.",
    "returned_at": "Qaytarish vaqti.",
    "synced_to_1c": "1C'ga yetkazilganmi.",
    "onec_document_id": "1C hujjat raqami.",
    "fiscal_status": "Fiskal chek holati: NOT_REQUIRED, PENDING, DONE, FAILED.",
    "fiscal_sign": "Fiskal belgi.",
    "terminal_id": "Fiskal modul terminal id.",
    "receipt_seq": "Fiskal chek raqami.",
    "qr_code": "OFD tekshiruv havolasi (chekdagi QR).",
    "errors": "Xatolar ro'yxati (element bo'yicha).",
    "problems": "Xato tafsilotlari (kod va sabab bilan).",
    "created": "Yangi yaratilganlar soni.",
    "updated": "Yangilanganlar soni.",
    "skipped": "O'tkazib yuborilganlar soni.",
    "processed": "Qabul qilinganlar soni.",
    "total": "Jami.",
    "code": "Kod — filial ma'lumotlarida filialning 1C kodi, markirovkada tekshirilayotgan kod.",
    "rest_of_path": "1C HTTP-servisi manzilining qolgan qismi (ko'prik shu manzilga uzatadi).",
    "tenant_id": "Kompaniya id (SUPERADMIN uchun aniq tanlov; oddiy token o'z kompaniyasini o'zi biladi).",
    "mark_synced": "true — `synced_to_1c=false` bilan tortib olinganlar shu zahoti sinxronlangan deb belgilanadi (1C pull rejimi).",
    "updated_after": "Delta: faqat shu vaqtdan keyin o'zgargan yozuvlar (ISO, server vaqti). Javobdagi eng katta `updated_at` keyingi so'rovga beriladi.",
    "only_filled": "true — faqat MXIK yoki o'ram kodi to'ldirilgan tovarlar; false — hammasi (kodsizlarni topish uchun).",
    "with_names": "true — `mxik_name` (Tasnif ma'lumotnomasidagi nom) ham qo'shiladi.",
    "dry_run": "true — faqat reja/tekshiruv, hech narsa yozilmaydi.",
    "q": "Qidiruv matni.",
    "file": "Yuklanadigan fayl (multipart/form-data).",
}

# Bosh sahifadagi «Eng kerakli endpointlar» — (usul, manzil, qisqa nom); sxemada bo'lmagani tashlab ketiladi.
QUICK_LINKS: list[tuple[str, str, str]] = [
    ("POST", "/api/v1/authentication/login", "Token olish (login, parol)"),
    ("POST", "/api/v1/sync/from-1c", "1C → TezSavdo: tovar, narx, qoldiq, mijoz, hujjatlar"),
    ("GET", "/api/v1/branch-data/{code}/sales", "Filial sotuvlari (1C o'qiydi)"),
    ("GET", "/api/v1/branch-data/{code}/returns", "Filial qaytarishlari"),
    ("GET", "/api/v1/branch-data/{code}/payments", "Filial qarz to'lovlari (1C o'qiydi)"),
    ("GET", "/api/v1/branch-data/{code}/stocks", "Filial qoldiqlari"),
    ("GET", "/api/v1/branch-data/{code}/mxik", "MXIK kodlari — 1C uchun yengil eksport"),
    ("GET", "/api/v1/suppliers/balances", "Ta'minotchilar qarzdorligi (1C o'qiydi)"),
    ("GET", "/api/v1/products/", "Tovarlar ro'yxati"),
    ("GET", "/api/v1/warehouses/stocks", "Qoldiqlar"),
    ("POST", "/api/v1/warehouses/stocks/adjust/batch", "Qoldiq tuzatish (bir nechta)"),
    ("POST", "/api/v1/sales/", "Kassa sotuvini yozish"),
    ("POST", "/api/v1/returns/", "Qaytarish hujjati"),
    ("GET", "/api/v1/sync/queue", "1C'ga yuborish navbati"),
    ("GET", "/api/v1/fiscal/receipts", "Fiskal cheklar holati"),
]

GUIDES: list[tuple[str, str]] = [
    ("1c", "1C_RETAIL_API.md"),
    ("quickstart", "1C_QUICKSTART.md"),      # yangi dasturchi uchun: tartib, birinchi so'rovlar, sinov rejimi, 1C kodi
    ("errors", "API_ERRORS.md"),             # xatolar lug'ati: kod, sabab, tuzatish
    ("changelog", "API_CHANGELOG.md"),       # nima o'zgardi (API o'zgarganda shu fayl ham yangilanadi)
    ("bundles", "BUNDLES.md"),               # to'plam (sovg'a to'plami): qoidalar, 1C `bundle` / BUNDLE_BREAK, kassa
    ("ai", "AI_ASSISTANT.md"),
    ("ai-chat", "AI_CHAT.md"),
    ("mcp", "MCP.md"),                       # saytni superadminning o'z AI siga ulash (Claude Code, Claude Desktop, Cursor)
    ("read", "DATA_READ_API.md"),
    ("analytics", "ANALYTICS.md"),
    ("realtime", "REALTIME.md"),
    ("stations", "STATIONS.md"),
    ("kitchen", "KITCHEN.md"),
    ("labels", "LABEL_REQUESTS.md"),
    ("main-cashier", "MAIN_CASHIER.md"),
    ("mxik", "MXIK_IMPORT.md"),
    ("multi-tenant", "MULTI_TENANT.md"),
    ("database", "DATABASE_MAP.md"),
    # Bog'langan dasturlar va qolgan mavzular (2026-11-22) — MX Agent har savolga loyiha qoidalari bilan javob bersin
    ("ecosystem", "ECOSYSTEM.md"),           # umumiy xarita: backend, kassa, MXManager, MX Food, 1C — kim kim bilan gaplashadi
    ("kassa", "KASSA.md"),                   # kassa dasturi (NaqdSavdo): ekranlar, offline, sinxron, huquqlar, muammolar
    ("mxmanager", "MXMANAGER.md"),           # etiketka va tarozi dasturi
    ("mx-food", "MX_FOOD_BACKEND.md"),       # MX Food (restoran desktop) — backend bilan kelishuv
    ("kitchen-v2", "KITCHEN_V2.md"),
    ("multi-currency", "MULTI_CURRENCY.md"),
    ("customer-mobile", "CUSTOMER_MOBILE_API.md"),
    ("customer-app", "CUSTOMER_APP.md"),
    ("telegram-shop", "TELEGRAM_SHOP.md"),
    ("telegram-courier", "TELEGRAM_COURIER.md"),
    ("sms", "SMS_GATEWAY.md"),
    ("branch-settings", "BRANCH_SETTINGS.md"),
    ("receipt-template", "RECEIPT_TEMPLATE.md"),
    ("low-stock", "LOW_STOCK.md"),
    ("stock-analysis", "QOLDIQ_ANALIZ.md"),
    ("cart-removals", "CART_REMOVALS.md"),
    ("admin-roles", "RETAIL_ADMIN_ROLES.md"),
    ("updates", "AI_KNOWLEDGE.md"),   # MX Agent biladigan so'nggi o'zgarishlar (2026-12-12)
]
# «API hujjatlari» bo'limi YO'Q rollar ham o'qiy oladigan qo'llanmalar (ish qoidalari, dasturlar qanday ishlashi) — MX Agent
# oddiy xodimning «bu qanday ishlaydi?» savoliga ham javob bersin. Ichki tuzilish (baza xaritasi, multi-tenant), integratsiya
# va API texnik qo'llanmalari — faqat «API hujjatlari» bo'limi borlarga. Serverga joylash (DEPLOY) hech kimga berilmaydi.
PUBLIC_GUIDES: frozenset[str] = frozenset({
    "ecosystem", "kassa", "mxmanager", "mx-food", "main-cashier", "multi-currency", "telegram-shop", "telegram-courier",
    "customer-app", "stations", "labels", "kitchen", "low-stock", "stock-analysis", "cart-removals", "branch-settings",
    "receipt-template", "admin-roles", "mxik", "analytics", "ai-chat", "updates",
})
DOCS_DIR = Path(__file__).resolve().parents[2] / "docs"

METHOD_ORDER = {"get": 0, "post": 1, "put": 2, "patch": 3, "delete": 4}


# --------------------------------------------------------------------------- model

@dataclass
class Row:
    path: str
    type: str
    required: bool
    description: str
    example: str
    depth: int


@dataclass
class Param:
    name: str
    where: str          # path | query | header | cookie
    type: str
    required: bool
    description: str
    example: str
    enum: list[str]


@dataclass
class Body:
    content_type: str
    schema_name: str
    rows: list[Row]
    example: str
    is_file: bool
    file_fields: list[str]


@dataclass
class Resp:
    status: str
    description: str
    schema_name: str
    rows: list[Row]
    example: str


@dataclass
class Op:
    id: str
    method: str
    path: str
    summary: str
    purpose: str
    description_html: str
    params: list[Param]
    body: Body | None
    responses: list[Resp]
    secured: bool
    deprecated: bool
    tag: str
    try_json: str = ""
    # /sync/from-1c: har `entity_type` bo'yicha ma'lumotnoma (api_docs_1c.py); boshqa endpointlarda bo'sh
    entities: list = field(default_factory=list)
    entity_intro: str = ""
    hidden: bool = False               # OpenAPI sxemasidan tashqaridagi ichki/yordamchi API (app.routes dan)
    source: str = "openapi"            # openapi | hidden

    @property
    def response_keys(self) -> list[tuple[str, str]]:
        return docs_1c.RESPONSE_KEYS if self.entities else []

    @property
    def entity_order(self) -> str:
        return docs_1c.ORDER

    @property
    def entity_rules(self) -> list[str]:
        return docs_1c.RULES

    @property
    def key(self) -> str:
        return f"{self.method.upper()} {self.path}"

    @property
    def success(self) -> list["Resp"]:
        """2xx javoblar — asosiy jadval sifatida ko'rsatiladi."""
        return [r for r in self.responses if r.status.startswith("2")]

    @property
    def errors(self) -> list["Resp"]:
        return [r for r in self.responses if not r.status.startswith("2")]

    @property
    def meta(self) -> str:
        """Kartaning yopiq holatida bir qatorli xulosa: nechta parametr, nima yuboriladi, nima qaytadi."""
        parts = []
        n = len(self.params)
        if n:
            parts.append(f"{n} ta parametr")
        if self.entities:
            parts.append(f"{len(self.entities)} ta entity_type")
        if self.body:
            parts.append("yuboriladi: " + (self.body.schema_name or ("fayl" if self.body.is_file else "JSON")))
        ok = self.success
        if ok and ok[0].schema_name:
            parts.append("qaytadi: " + ok[0].schema_name)
        elif ok:
            parts.append("qaytadi: HTTP " + ok[0].status)
        return " · ".join(parts) if parts else "parametrsiz"

    @property
    def curl_body(self) -> str:
        """curl uchun bir qatorli JSON misol (fayl bo'lsa — ko'rsatma)."""
        if not self.body:
            return ""
        if self.body.is_file:
            return ""
        try:
            text = json.dumps(json.loads(self.body.example), ensure_ascii=False, separators=(", ", ": "))
        except (TypeError, ValueError):
            text = " ".join(self.body.example.split())
        return text.replace("'", "'\\''")  # shell'da bitta qo'shtirnoq ichida xavfsiz


@dataclass
class Category:
    slug: str
    tag: str
    title: str
    blurb: str
    section: str
    ops: list[Op] = field(default_factory=list)


@dataclass
class Section:
    key: str
    title: str
    categories: list[Category] = field(default_factory=list)


@dataclass
class Catalog:
    sections: list[Section]
    by_slug: dict[str, Category]
    op_count: int
    version: str
    intro_html: str
    index_json: str
    quick: list[dict] = field(default_factory=list)
    login_example: str = '{"username": "kassir1", "password": "***"}'
    from_1c: dict = field(default_factory=dict)  # bosh sahifadagi «1C → TezSavdo» bloki (api_docs_1c)
    signature: str = ""                          # joriy sxema + yopiq routelar + 1C hujjatlari imzosi
    hidden_count: int = 0

    def neighbours(self, slug: str) -> tuple[Category | None, Category | None]:
        """Bo'limlar tartibida oldingi va keyingi kategoriya (sahifa boshidagi navigatsiya uchun)."""
        flat = [c for sec in self.sections for c in sec.categories]
        for i, c in enumerate(flat):
            if c.slug == slug:
                return (flat[i - 1] if i > 0 else None, flat[i + 1] if i + 1 < len(flat) else None)
        return None, None


@dataclass
class Guide:
    slug: str
    file: str
    title: str
    html: str = ""
    toc: list[tuple[int, str, str]] = field(default_factory=list)  # (level, anchor, text)


# --------------------------------------------------------------------------- yordamchilar

def slugify(tag: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", tag.lower()).strip("-")
    return s or "other"


def md(text: str) -> str:
    """Markdown → HTML (jadval, kod bloklari); bo'sh → ''."""
    if not (text or "").strip():
        return ""
    return _markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists"])


def _deref(spec: dict, schema: dict | None) -> tuple[dict, str]:
    """$ref ni ochadi; (sxema, nomi yoki '')."""
    name = ""
    seen = 0
    while isinstance(schema, dict) and "$ref" in schema and seen < 10:
        name = schema["$ref"].rsplit("/", 1)[-1]
        schema = (spec.get("components", {}).get("schemas", {}) or {}).get(name, {}) or {}
        seen += 1
    return (schema or {}), name


def _variants(spec: dict, schema: dict) -> list[dict]:
    """anyOf/oneOf ichidagi null bo'lmagan variantlar (ochilgan); oddiy sxema — o'zi."""
    for key in ("anyOf", "oneOf"):
        if key in schema:
            out = []
            for v in schema[key]:
                vd, _ = _deref(spec, v)
                if vd.get("type") == "null":
                    continue
                out.append(v)
            return out or [{}]
    if "allOf" in schema:
        merged: dict = {"type": "object", "properties": {}, "required": []}
        for part in schema["allOf"]:
            pd, _ = _deref(spec, part)
            merged["properties"].update(pd.get("properties") or {})
            merged["required"] += pd.get("required") or []
            if pd.get("enum"):
                return [pd]
        return [merged]
    return [schema]


def _core(spec: dict, schema: dict) -> tuple[dict, str, bool]:
    """Asosiy (null bo'lmagan) variant: (ochilgan sxema, nomi, ixtiyoriymi)."""
    schema, name = _deref(spec, schema)
    optional = any(
        (_deref(spec, v)[0].get("type") == "null") for v in (schema.get("anyOf") or schema.get("oneOf") or [])
    )
    variants = _variants(spec, schema)
    core, cname = _deref(spec, variants[0])
    return core, (cname or name), optional


def _is_decimal(spec: dict, schema: dict) -> bool:
    vs = [(_deref(spec, v)[0]) for v in (schema.get("anyOf") or [])]
    types = {v.get("type") for v in vs}
    return types >= {"number", "string"}


def type_text(spec: dict, schema: dict | None) -> str:
    schema, name = _deref(spec, schema or {})
    if not schema:
        return "any"
    if _is_decimal(spec, schema):
        return "decimal (raqam yoki \"12.50\")"
    core, cname, optional = _core(spec, schema)
    variants = _variants(spec, schema)
    if len(variants) > 1:
        text = " | ".join(type_text(spec, v) for v in variants)
    elif core.get("enum"):
        text = "enum: " + " | ".join(str(e) for e in core["enum"])
    else:
        t = core.get("type")
        if t == "array":
            text = f"array<{type_text(spec, core.get('items'))}>"
        elif t == "object" or "properties" in core:
            text = f"object {cname}".strip() if cname else "object"
            if not core.get("properties") and isinstance(core.get("additionalProperties"), dict):
                text = f"object<kalit, {type_text(spec, core['additionalProperties'])}>"
        elif t == "string":
            fmt = core.get("format")
            text = "string" + (f" ({'fayl' if fmt == 'binary' else fmt})" if fmt else "")
        elif t:
            text = str(t)
        else:
            text = cname or "any"
    return text + (" · ixtiyoriy (null)" if optional else "")


def _fmt_example(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        return str(value)


def _own_example(schema: dict) -> tuple[bool, Any]:
    if isinstance(schema.get("examples"), list) and schema["examples"]:
        return True, schema["examples"][0]
    if "example" in schema:
        return True, schema["example"]
    if "default" in schema and schema["default"] is not None:
        return True, schema["default"]
    return False, None


def example_value(spec: dict, schema: dict | None, stack: tuple[str, ...] = ()) -> Any:
    """Sxema bo'yicha namuna qiymat: maydon misoli (`examples`/`example`/`default`) bo'lsa — o'sha,
    bo'lmasa tipga qarab. Ichma-ich obyektlarda hamma kalit chiqadi; rekursiya to'xtatiladi."""
    raw, _ = _deref(spec, schema or {})
    ok, val = _own_example(raw)
    if ok:
        return val
    core, name, _ = _core(spec, raw)
    ok, val = _own_example(core)
    if ok:
        return val
    if core.get("enum"):
        return core["enum"][0]
    t = core.get("type")
    if t == "array":
        items = core.get("items") or {}
        inner = example_value(spec, items, stack)
        return [inner] if inner is not None else []
    if t == "object" or "properties" in core:
        if name and name in stack:
            return {}
        props = core.get("properties") or {}
        if not props and isinstance(core.get("additionalProperties"), dict):
            return {"kalit": example_value(spec, core["additionalProperties"], stack)}
        st = stack + ((name,) if name else ())
        return {k: example_value(spec, v, st) for k, v in props.items()}
    if _is_decimal(spec, raw) or _is_decimal(spec, core):
        return "0.00"
    if t == "integer":
        return 0
    if t == "number":
        return 0
    if t == "boolean":
        return False
    if t == "string":
        fmt = core.get("format")
        return {"date-time": "2026-09-22T14:05:00", "date": "2026-09-22", "binary": "(fayl)",
                "uuid": "3f2c8c1e-9c1a-4d5b-8f2a-1b2c3d4e5f60", "email": "user@example.uz"}.get(fmt, "string")
    return None


def _desc(spec: dict, prop: dict, key: str) -> str:
    d = (prop or {}).get("description") or ""
    if not d:
        core, _, _ = _core(spec, prop or {})
        d = core.get("description") or core.get("title", "") if core.get("description") else ""
    if not d:
        d = KEY_HINTS.get(key, "")
    if not d and key.endswith("_id") and len(key) > 3:
        d = f"{key[:-3].replace('_', ' ').capitalize()} yozuvining id si (serverniki, ro'yxatdan olinadi)."
    if not d and key.endswith("_external_id"):
        d = f"{key[:-12].replace('_', ' ').capitalize()} yozuvining 1C kodi."
    return d


def flatten(spec: dict, schema: dict | None, prefix: str = "", rows: list[Row] | None = None,
            depth: int = 0, stack: tuple[str, ...] = (), limit: int = 400) -> list[Row]:
    """Sxemaning barcha kalitlari — ichma-ich (`items[].product_id`), tipi, majburiyligi, izohi, misoli."""
    rows = rows if rows is not None else []
    if depth > 8 or len(rows) >= limit:
        return rows
    core, name, _ = _core(spec, schema or {})
    if core.get("type") == "array":
        icore, iname, _ = _core(spec, core.get("items") or {})
        if icore.get("properties") or icore.get("type") == "array" or isinstance(icore.get("additionalProperties"), dict):
            flatten(spec, core.get("items"), prefix + "[]", rows, depth, stack, limit)
        return rows
    props = core.get("properties") or {}
    required = set(core.get("required") or [])
    if not props and isinstance(core.get("additionalProperties"), dict):
        sub = core["additionalProperties"]
        rows.append(Row(f"{prefix}.{{kalit}}" if prefix else "{kalit}", type_text(spec, sub), False,
                        "Ixtiyoriy kalit — qiymati o'ngdagi tipda.", _fmt_example(example_value(spec, sub, stack)), depth))
        return rows
    for key, prop in props.items():
        if len(rows) >= limit:
            rows.append(Row(prefix + "…", "…", False, "Ro'yxat qisqartirildi — to'liq sxema Swagger'da.", "", depth))
            return rows
        path = f"{prefix}.{key}" if prefix and not prefix.endswith("[]") else (f"{prefix}.{key}" if prefix else key)
        pcore, pname, _ = _core(spec, prop or {})
        ex = example_value(spec, prop, stack) if not (pcore.get("properties") or pcore.get("type") == "array") else None
        rows.append(Row(path, type_text(spec, prop), key in required, _desc(spec, prop, key), _fmt_example(ex), depth))
        if pname and pname in stack:
            rows.append(Row(path + ".…", f"(rekursiv: {pname})", False, "Shu tuzilmaning o'zi takrorlanadi.", "", depth + 1))
            continue
        nested = pcore.get("properties") or isinstance(pcore.get("additionalProperties"), dict)
        if pcore.get("type") == "array":
            icore, _, _ = _core(spec, pcore.get("items") or {})
            nested = bool(icore.get("properties") or icore.get("type") == "array" or isinstance(icore.get("additionalProperties"), dict))
        if nested:
            flatten(spec, prop, path, rows, depth + 1, stack + ((pname,) if pname else ()), limit)
    return rows


def _pretty(value: Any) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, indent=2)
    except (TypeError, ValueError):
        return str(value)


def _schema_name(spec: dict, schema: dict | None) -> str:
    _, name = _deref(spec, schema or {})
    if name:
        return name
    core, cname, _ = _core(spec, schema or {})
    if core.get("type") == "array":
        _, iname = _deref(spec, core.get("items") or {})
        return f"{iname}[]" if iname else ""
    return cname


def _param(spec: dict, p: dict) -> Param:
    schema = p.get("schema") or {}
    core, _, _ = _core(spec, schema)
    ex = p.get("example")
    if ex is None and isinstance(p.get("examples"), dict) and p["examples"]:
        first = next(iter(p["examples"].values()))
        ex = first.get("value") if isinstance(first, dict) else first
    if ex is None:
        ok, val = _own_example(schema)
        ex = val if ok else (example_value(spec, schema) if p.get("in") == "path" else None)
    return Param(
        name=p.get("name", ""), where=p.get("in", "query"), type=type_text(spec, schema),
        required=bool(p.get("required")), description=p.get("description") or _desc(spec, schema, p.get("name", "")),
        example=_fmt_example(ex), enum=[str(e) for e in (core.get("enum") or [])],
    )


def _body(spec: dict, op: dict) -> Body | None:
    rb = op.get("requestBody")
    if not rb:
        return None
    content = rb.get("content") or {}
    if not content:
        return None
    ct = next(iter(content))
    entry = content[ct] or {}
    schema = entry.get("schema") or {}
    rows = flatten(spec, schema)
    ex = entry.get("example")
    if ex is None and isinstance(entry.get("examples"), dict) and entry["examples"]:
        first = next(iter(entry["examples"].values()))
        ex = first.get("value") if isinstance(first, dict) else first
    if ex is None:
        ex = example_value(spec, schema)
    core, _, _ = _core(spec, schema)
    file_fields = [k for k, v in (core.get("properties") or {}).items()
                   if _core(spec, v)[0].get("format") == "binary"
                   or (_core(spec, v)[0].get("type") == "array" and _core(spec, _core(spec, v)[0].get("items") or {})[0].get("format") == "binary")]
    is_file = ct.startswith("multipart/") or bool(file_fields)
    return Body(content_type=ct, schema_name=_schema_name(spec, schema), rows=rows, example=_pretty(ex),
                is_file=is_file, file_fields=file_fields)


def _responses(spec: dict, op: dict) -> list[Resp]:
    out = []
    for status, r in (op.get("responses") or {}).items():
        content = (r or {}).get("content") or {}
        schema = None
        for ct, entry in content.items():
            if "json" in ct:
                schema = (entry or {}).get("schema")
                break
        rows = flatten(spec, schema) if schema else []
        ex = ""
        if schema:
            entry = next((e for c, e in content.items() if "json" in c), {}) or {}
            val = entry.get("example")
            if val is None and isinstance(entry.get("examples"), dict) and entry["examples"]:
                first = next(iter(entry["examples"].values()))
                val = first.get("value") if isinstance(first, dict) else first
            if val is None:
                val = example_value(spec, schema)
            ex = _pretty(val)
        desc = (r or {}).get("description") or ""
        if status == "422":
            desc = "Validatsiya xatosi — bu tizimda 400 kod va `errors[]` (maydon bo'yicha) shaklida keladi."
        elif status == "200" and desc in ("Successful Response", ""):
            desc = "Muvaffaqiyatli javob."
        elif status == "201" and desc in ("Successful Response", ""):
            desc = "Yaratildi."
        out.append(Resp(status=status, description=desc, schema_name=_schema_name(spec, schema) if schema else "",
                        rows=rows, example=ex))
    return out


def _fallback_purpose(method: str, path: str, summary: str) -> str:
    m = method.upper()
    last = path.rstrip("/").rsplit("/", 1)[-1]
    if m == "GET":
        base = "Bitta yozuvni id bo'yicha o'qish." if last.startswith("{") else "Ro'yxat / ma'lumot o'qish (filtrlar — parametrlar jadvalida)."
    elif m == "POST":
        base = "Yangi yozuv yaratish yoki amal bajarish (so'rov tanasi — pastda)."
    elif m in ("PUT", "PATCH"):
        base = "Mavjud yozuvni o'zgartirish."
    else:
        base = "Yozuvni o'chirish (tizimda odatda soft delete — tarix saqlanadi)."
    return f"{base}" + (f" ({summary})" if summary else "")


def _first_paragraph(text: str) -> str:
    for para in re.split(r"\n\s*\n", (text or "").strip()):
        p = " ".join(para.split())
        if p:
            return p
    return ""


def _description_html(desc: str, purpose: str) -> str:
    """Docstring'ning qolgan qismi (maqsad sifatida chiqarilgan birinchi xatboshisiz)."""
    if not desc:
        return ""
    paras = [p for p in re.split(r"\n\s*\n", desc.strip()) if p.strip()]
    if paras and " ".join(paras[0].split()) == purpose:
        paras = paras[1:]
    return md("\n\n".join(paras))


def _build_op(spec: dict, method: str, path: str, op: dict) -> Op:
    key = f"{method.upper()} {path}"
    desc = (op.get("description") or "").strip()
    summary = op.get("summary") or ""
    purpose = NOTES.get(key) or _first_paragraph(desc) or _fallback_purpose(method, path, summary)
    tag = (op.get("tags") or ["-"])[0]
    params = [_param(spec, p) for p in (op.get("parameters") or [])]
    body = _body(spec, op)
    o = Op(
        id=re.sub(r"[^a-zA-Z0-9_]+", "-", op.get("operationId") or f"{method}-{path}"),
        method=method.upper(), path=path, summary=summary, purpose=purpose,
        description_html=_description_html(desc, purpose),
        params=params, body=body, responses=_responses(spec, op),
        secured=bool(op.get("security")), deprecated=bool(op.get("deprecated")), tag=tag,
    )
    if path == "/api/v1/sync/from-1c":
        # Sxema `items[]` ni ochib bera olmaydi — turlar bo'yicha ma'lumotnoma shu yerdan
        o.entities = docs_1c.entities_for(o.method)
        o.entity_intro = docs_1c.METHOD_INTRO.get(o.method, "")
    o.try_json = json.dumps({
        "id": o.id, "method": o.method, "path": o.path,
        "params": [{"name": p.name, "in": p.where, "required": p.required, "example": p.example, "enum": p.enum}
                   for p in params],
        "body": None if body is None else {"content_type": body.content_type, "example": body.example,
                                             "is_file": body.is_file, "file_fields": body.file_fields,
                                             "fields": [r.path for r in body.rows if r.depth == 0]},
    }, ensure_ascii=False).replace("</", "<\\/")
    return o


def _is_hidden_api(path: str) -> bool:
    """OpenAPI dan yashirilgan, lekin amalda API bo'lib ishlaydigan routelar (JSON, `/api/`, `/mcp`, ichki API)."""
    return bool(
        path.startswith("/api/") or path == "/mcp" or "/api/" in path
        or path.endswith(".json")
        or path.startswith("/retail-admin/fitness/pos/api/")
        or path.startswith("/retail-admin/mxmanager/api/")
    )


def _hidden_param_type(info) -> str:
    ann = getattr(info, "annotation", None)
    name = getattr(ann, "__name__", None)
    if name:
        return {"str": "string", "int": "integer", "float": "number", "bool": "boolean"}.get(name, name)
    return str(ann or "string")


def _build_hidden_op(method: str, path: str, route, tag: str) -> Op:
    """FastAPI route (include_in_schema=False) → ixcham Op: docstring, parametrlar, yopiq API belgisi."""
    doc = (route.endpoint.__doc__ or "").strip()
    summary = ""
    purpose = NOTES.get(f"{method.upper()} {path}") or _first_paragraph(doc) or _fallback_purpose(method, path, summary)
    params: list[Param] = []
    dep = getattr(route, "dependant", None)
    if dep is not None:
        for group, where in ((dep.path_params, "path"), (dep.query_params, "query"),
                             (dep.header_params, "header"), (dep.cookie_params, "cookie")):
            for f in group:
                info = f.field_info
                params.append(Param(
                    name=getattr(f, "alias", None) or f.name, where=where, type=_hidden_param_type(info),
                    required=bool(info.is_required()), description=getattr(info, "description", "") or "",
                    example="", enum=[],
                ))
        body_params = list(getattr(dep, "body_params", []) or [])
    else:
        body_params = []
    body = None
    if body_params:
        names = [getattr(p, "alias", None) or p.name for p in body_params]
        body = Body(content_type="application/json", schema_name="JSON", rows=[], example=json.dumps(
            {n: "" for n in names}, ensure_ascii=False, indent=2), is_file=False, file_fields=[])
    purpose = " ".join(purpose.split())
    op_id = "hidden-" + re.sub(r"[^a-zA-Z0-9_]+", "-", f"{method.lower()}-{path}").strip("-")
    return Op(
        id=op_id, method=method.upper(), path=path, summary=summary, purpose=purpose,
        description_html=_description_html(doc, purpose), params=params, body=body,
        responses=[Resp("200", "Yopiq/yordamchi API endpoint — javob tuzilishi OpenAPI sxemasida yo'q; "
                               "tavsif yuqorida va endpoint hujjatida.", "", [], "")],
        secured=True, deprecated=False, tag=tag, hidden=True, source="hidden",
        try_json=json.dumps({"id": op_id, "method": method.upper(), "path": path,
                             "params": [{"name": p.name, "in": p.where, "required": p.required,
                                         "type": p.type, "description": p.description} for p in params],
                             "body": None if body is None else {"content_type": "application/json", "example": body.example,
                                                                 "fields": []}}, ensure_ascii=False).replace("</", "<\\/"),
    )


def _hidden_routes(app) -> list[tuple[str, str, object]]:
    from fastapi.routing import APIRoute

    out: list[tuple[str, str, object]] = []
    seen: set[tuple[str, str]] = set()
    for r in getattr(app, "routes", []) or []:
        if not isinstance(r, APIRoute) or r.include_in_schema:
            continue
        for method in sorted((r.methods or ()) - {"HEAD", "OPTIONS"}):
            key = (method.upper(), r.path)
            if key in seen or not _is_hidden_api(r.path):
                continue
            seen.add(key)
            out.append((key[0], key[1], r))
    return out


def build_catalog(spec: dict, app=None) -> Catalog:
    tag_desc = {t.get("name"): t.get("description", "") for t in (spec.get("tags") or [])}
    cats: dict[str, Category] = {}
    op_count = 0
    hidden_count = 0
    for path, item in (spec.get("paths") or {}).items():
        for method, op in (item or {}).items():
            if method not in METHOD_ORDER:
                continue
            tag = (op.get("tags") or ["-"])[0]
            if tag not in cats:
                section = next((k for k, _t, tags in SECTIONS if tag in tags), "management")
                cats[tag] = Category(slug=slugify(tag), tag=tag,
                                     title=TAG_TITLES.get(tag, tag),
                                     blurb=tag_desc.get(tag) or TAG_BLURBS.get(tag, ""), section=section)
            cats[tag].ops.append(_build_op(spec, method, path, op))
            op_count += 1
    if app is not None:
        for method, path, route in _hidden_routes(app):
            raw_tag = (route.tags or [None])[0]
            tag = raw_tag or ("MCP" if path == "/mcp" else "Retail Admin")
            if tag not in cats:
                same_slug = next((t for t in cats if slugify(t) == slugify(tag)), None)
                if same_slug is not None:
                    tag = same_slug
                else:
                    section = next((k for k, _t, tags in SECTIONS if tag in tags), None)
                    if section is None:
                        section = "pos" if tag == "Fitnes POS" else "catalog" if tag == "Expiring" else "management"
                    cats[tag] = Category(slug=slugify(tag), tag=tag, title=TAG_TITLES.get(tag, tag),
                                         blurb=TAG_BLURBS.get(tag, ""), section=section)
            cats[tag].ops.append(_build_hidden_op(method, path, route, tag))
            op_count += 1
            hidden_count += 1
    for c in cats.values():
        c.ops.sort(key=lambda o: (o.path, METHOD_ORDER[o.method.lower()]))
    sections: list[Section] = []
    for key, title, tags in SECTIONS:
        sec = Section(key=key, title=title)
        listed = [cats[t] for t in tags if t in cats]
        extra = sorted((c for c in cats.values() if c.section == key and c not in listed), key=lambda c: c.title)
        sec.categories = listed + extra
        if sec.categories:
            sections.append(sec)
    by_slug = {c.slug: c for c in cats.values()}
    index = [{"m": o.method, "p": o.path, "t": o.purpose[:140], "c": c.slug, "ct": c.title, "id": o.id,
              "k": " ".join(r.path for r in (o.body.rows if o.body else [])[:40])
                   + (" " + docs_1c.search_terms() if o.entities else "")}
             for c in cats.values() for o in c.ops]
    by_key = {o.key: (c, o) for c in cats.values() for o in c.ops}
    quick = [{"method": m, "path": p, "title": t, "slug": by_key[f"{m} {p}"][0].slug, "id": by_key[f"{m} {p}"][1].id}
             for m, p, t in QUICK_LINKS if f"{m} {p}" in by_key]
    info = spec.get("info") or {}
    login = by_key.get("POST /api/v1/authentication/login")
    cat = Catalog(sections=sections, by_slug=by_slug, op_count=op_count, version=str(info.get("version", "")),
                  intro_html=md(info.get("description") or ""),
                  index_json=json.dumps(index, ensure_ascii=False).replace("</", "<\\/"), quick=quick,
                  hidden_count=hidden_count)
    from_1c = by_key.get("POST /api/v1/sync/from-1c")
    if from_1c:
        cat.from_1c = {"slug": from_1c[0].slug, "id": from_1c[1].id, "entities": docs_1c.ENTITIES,
                       "order": docs_1c.ORDER}
    if login and login[1].curl_body:
        cat.login_example = login[1].curl_body
    return cat


_CACHE: dict[int, tuple[tuple[str, str], Catalog]] = {}
_ROUTE_SIGS: dict[int, str] = {}


def _route_signature(app) -> str:
    """Ilovaning HAMMA routelari (OpenAPI ga chiqarilgan + yashirin) imzosi — yangi/o'zgargan route darhol ko'rinadi."""
    from fastapi.routing import APIRoute

    items = []
    for r in getattr(app, "routes", []) or []:
        if not isinstance(r, APIRoute):
            continue
        ep = r.endpoint
        methods = ",".join(sorted((r.methods or ()) - {"HEAD", "OPTIONS"}))
        doc = getattr(ep, "__doc__", "") or ""
        items.append((r.path, methods, bool(r.include_in_schema), getattr(ep, "__module__", ""),
                      getattr(ep, "__qualname__", ""), hashlib.sha1(doc.encode("utf-8")).hexdigest(), id(ep)))
    return hashlib.sha1(json.dumps(items, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def catalog_for(app) -> Catalog:
    """Ilovaning OpenAPI sxemasi + yashirin API routelaridan katalog. Reaktiv kesh: route yoki 1C hujjati
    o'zgarsa katalog O'ZI qayta yig'iladi (deploy/restart kutilmaydi)."""
    route_sig = _route_signature(app)
    key = (route_sig, docs_1c.fingerprint())
    cached = _CACHE.get(id(app))
    if cached and cached[0] == key:
        return cached[1]
    prev = _ROUTE_SIGS.get(id(app))
    if prev is not None and prev != route_sig and hasattr(app, "openapi_schema"):
        app.openapi_schema = None                  # route qo'shildi/o'chdi — FastAPI sxemasini qayta yig'sin
    _ROUTE_SIGS[id(app)] = route_sig
    spec = app.openapi()
    cat = build_catalog(spec, app=app)
    cat.signature = hashlib.sha1(f"{route_sig}:{key[1]}".encode()).hexdigest()
    _CACHE.clear()
    _CACHE[id(app)] = (key, cat)
    return cat


# --------------------------------------------------------------------------- Postman eksporti

def _postman_request(op: Op) -> dict:
    """Bitta endpoint → Postman Collection v2.1 so'rovi."""
    segments: list[str] = []
    path_vars: list[dict] = []
    for seg in op.path.strip("/").split("/"):
        if seg.startswith("{") and seg.endswith("}"):
            name = seg[1:-1]
            param = next((p for p in op.params if p.name == name and p.where == "path"), None)
            segments.append(":" + name)
            path_vars.append({"key": name, "value": (param.example if param and param.example else "") or "1"})
        else:
            segments.append(seg)
    query: list[dict] = []
    for p in op.params:
        if p.where == "query":
            query.append({
                "key": p.name, "value": p.example or "",
                "description": p.description or "", "disabled": not p.required,
            })
    raw = "{{baseUrl}}/" + "/".join(segments)
    if query:
        raw += "?" + "&".join(f"{q['key']}={q['value']}" for q in query)
    url: dict = {"raw": raw, "host": ["{{baseUrl}}"], "path": segments}
    if path_vars:
        url["variable"] = path_vars
    if query:
        url["query"] = query
    request: dict = {
        "method": op.method,
        "header": [],
        "url": url,
        "description": op.purpose or op.summary or "",
    }
    if op.body and not op.body.is_file and op.body.example:
        request["header"].append({
            "key": "Content-Type", "value": op.body.content_type or "application/json",
        })
        request["body"] = {
            "mode": "raw", "raw": op.body.example,
            "options": {"raw": {"language": "json"}},
        }
    return {"name": f"{op.method} {op.path}", "request": request}


def postman_collection(cat: Catalog, origin: str = "https://market.mxsoft.uz") -> dict:
    """Postman Collection v2.1: bo'limlar alohida papka, har kategoriya ichki papka,
    mobil ilova bo'limi — o'z papkasida (SECTIONS dagi `mobile`)."""
    items: list[dict] = []
    for sec in cat.sections:
        sub: list[dict] = []
        for c in sec.categories:
            sub.append({"name": c.title, "item": [_postman_request(op) for op in c.ops]})
        if sub:
            items.append({"name": sec.title, "item": sub})
    return {
        "info": {
            "name": "TezSavdo API",
            "description": "TezSavdo API — bo'limlar bo'yicha papkalangan. Token: POST /api/v1/authentication/login.",
            "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
        },
        "variable": [
            {"key": "baseUrl", "value": origin},
            {"key": "token", "value": ""},
        ],
        "auth": {"type": "bearer", "bearer": [{"key": "token", "value": "{{token}}", "type": "string"}]},
        "item": items,
    }


# --------------------------------------------------------------------------- qo'llanmalar (docs/*.md)

def _guide_title(path: Path) -> str:
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("# "):
                return line[2:].strip().replace("`", "")
    except OSError:
        pass
    return path.stem


def guides_info() -> list[Guide]:
    out = []
    for slug, file in GUIDES:
        p = DOCS_DIR / file
        if p.exists():
            out.append(Guide(slug=slug, file=file, title=_guide_title(p)))
    return out


_GUIDE_CACHE: dict[str, tuple[tuple[int, int], Guide]] = {}


def render_guide(slug: str) -> Guide | None:
    file = dict(GUIDES).get(slug)
    if not file:
        return None
    p = DOCS_DIR / file
    if not p.exists():
        return None
    try:
        st = p.stat()
        fsig = (st.st_mtime_ns, st.st_size)
    except OSError:
        return None
    cached = _GUIDE_CACHE.get(slug)
    if cached and cached[0] == fsig:
        return cached[1]
    text = p.read_text(encoding="utf-8")
    m = _markdown.Markdown(extensions=["tables", "fenced_code", "sane_lists", "toc"])
    body = m.convert(text)
    # Hujjatlar bir-biriga .md havola bilan bog'langan — shu sahifa ichidagi manzilga aylantiramiz.
    by_file = {f: s for s, f in GUIDES}
    def _link(mo):
        target = mo.group(1)
        base = target.split("#", 1)[0]
        if base in by_file:
            frag = ("#" + target.split("#", 1)[1]) if "#" in target else ""
            return f'href="/retail-admin/api-docs/guide/{by_file[base]}{frag}"'
        return mo.group(0)
    body = re.sub(r'href="([A-Za-z0-9_./-]+\.md(?:#[^"]*)?)"', _link, body)
    toc: list[tuple[int, str, str]] = []
    def _walk(tokens, level=1):
        for t in tokens:
            toc.append((t.get("level", level), t.get("id", ""), html.unescape(t.get("name", ""))))
            _walk(t.get("children") or [], level + 1)
    _walk(getattr(m, "toc_tokens", []) or [])
    g = Guide(slug=slug, file=file, title=_guide_title(p), html=body, toc=[t for t in toc if t[0] <= 3])
    _GUIDE_CACHE[slug] = (fsig, g)
    return g
