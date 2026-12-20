# MX-Soft Distr Backend

FastAPI asosidagi distribyutorlik boshqaruv tizimi uchun backend xizmati. Autentifikatsiya, foydalanuvchi boshqaruvi, kompaniya va filial, qurilma, lokatsiya kuzatuvi, ish sessiyalari, xabarnomalar, tizim monitoringi hamda AI so'rovlar kabi modullarni o'z ichiga oladi.

## Texnologiyalar

| Texnologiya | Talab qilingan versiya | Maqsadi |
|---|---|---|
| Python | 3.10+ | Dasturlash tili |
| FastAPI | 0.135+ | Veb freymvork |
| Uvicorn | — | ASGI server |
| SQLAlchemy 2.0 | 2.0.48+ | ORM (asinxron) |
| PostgreSQL | — | Ma'lumotlar ombori (asyncpg orqali) |
| Alembic | 1.18+ | Migratsiyalar |
| SQLAdmin | 0.24+ | Admin panel |
| PyJWT | 2.9+ | JWT autentifikatsiya |
| Argon2 | 25.1+ | Parol heshlash |
| Firebase Admin | 7.4+ | Push xabarnomalar |
| httpx | 0.28+ | HTTP mijoz |
| MinIO | 7.2+ | S3 obyekt saqlash |
| Groq | — | AI so'rovlar (llama-3.3) |
| uv | — | Paket menejeri |

## Tezkor ishga tushirish

```bash
# Repositoriyani klonlash
git clone <repo-url>
cd Distr-Backend

# Bog'liqliklarni o'rnatish
uv sync

# .env faylini sozlash
cp env.exemple .env
# .env ichida DATABASE_URL, JWT_SECRET_KEY kabi parametrlarni to'ldiring

# Serverni ishga tushirish
uv run python app.py
```

Server sukut bo'yicha `http://0.0.0.0:8001` manzilida ishga tushadi. PORT qiymatini `.env` fayli orqali o'zgartirish mumkin.

## Muhit o'zgaruvchilari (`.env`)

| O'zgaruvchi | Tavsifi | Sukut qiymati |
|---|---|---|
| `DATABASE_URL` | PostgreSQL ulanish manzili | `postgresql+asyncpg://localhost:5432/postgres` |
| `PORT` | Server porti | `8002` |
| `JWT_SECRET_KEY` | JWT token imzo kaliti | `mxsoft-distr-jwt-secret-key-2026` |
| `GROQ_API_KEY` | AI so'rovlar uchun Groq API kaliti | — |
| `MINIO_ENDPOINT` | MinIO server manzili | — |
| `MINIO_BUCKET` | MinIO bucket nomi | `appstore` |
| `MINIO_SECURE` | MinIO orqali HTTPS ulanish | `false` |
| `FIREBASE_*` | Firebase Admin SDK sozlamalari | — |
| `REDIRECT_ROOT_URL` | Bosh sahifadan yo'naltirish manzili | `https://dms.mxsoft.uz` |

## Loyiha tuzilishi

```
Distr-Backend/
├── app.py                         # Asosiy ilova kirish nuqtasi
├── config/
│   ├── database.py                # PostgreSQL ulanish sozlamalari
│   ├── security.py                # Parol heshlash, JWT kalitlari
│   └── settings.py                # Ilova sozlamalari
├── apps/
│   ├── base/                      # Asosiy model (id, created_at, updated_at, deleted_at)
│   ├── user/                      # Foydalanuvchilar, autentifikatsiya, JWT
│   │   ├── routes.py              # /authentication/* endpoint'lar
│   │   ├── user_manager_routes.py # /user-manager/* CRUD
│   │   ├── authentication.py      # Autentifikatsiya logikasi
│   │   ├── jwt_handler.py         # JWT yaratish va tekshirish
│   │   ├── di.py                  # Dependency injection (avtorizatsiya qo'riqchisi)
│   │   ├── models.py              # User, UserType, UserStatus
│   │   └── schemas.py             # Pydantic sxemalar
│   ├── company/                   # Kompaniyalar
│   ├── branch/                    # Filiallar
│   ├── device/                    # Qurilmalar
│   ├── location/                  # GPS lokatsiyalar (WebSocket + REST)
│   ├── app_version/               # Ilova versiyalari
│   ├── working_session_tracking/  # Ish sessiyalari
│   ├── notification/              # Xabarnomalar (Firebase push)
│   ├── activity/                  # Faollik qaydlari
│   ├── system_monitor/            # Tizim monitoringi (protsessor, xotira, disk, MB)
│   ├── database_backup/           # Ma'lumotlar omborini eksport va import qilish
│   ├── ai_query/                  # Tabiiy til → SQL (Groq AI)
│   ├── alembic_version/           # Alembic versiyalar boshqaruvi
│   └── app_store/                 # App Store xizmati
├── managers/
│   └── c2_manager.py              # C2 (Command & Control) — real-time lokatsiya va WebSocket
├── migrations/                    # Alembic migratsiyalari
├── static/                        # Statik fayllar
└── tests/                         # Benchmark va testlar
    ├── conftest.py
    ├── test_benchmarks.py
    └── run_benchmarks.py          # Mustaqil benchmark skripti
```

## API Endpoint'lar

Barcha endpoint'lar `/api/v1` prefiksi ostida ishlaydi.

### Autentifikatsiya (`/api/v1/authentication`)

| Metod | Manzil | Kirish | Tavsifi |
|---|---|---|---|
| POST | `/register` | Shart emas | Ro'yxatdan o'tish |
| POST | `/login` | Shart emas | Tizimga kirish (JWT olish) |
| POST | `/refresh-token` | Shart emas | JWT yangilash |
| GET | `/profile` | Shart | Joriy foydalanuvchi profili |
| GET | `/logout` | Shart | Tizimdan chiqish |

### Foydalanuvchi boshqaruvi (`/api/v1/user-manager`)

| Metod | Manzil | Kirish | Tavsifi |
|---|---|---|---|
| GET | `/` | Shart | Barcha foydalanuvchilar |
| GET | `/{user_id}` | Shart | ID bo'yicha olish |
| POST | `/create` | Shart | Yangi foydalanuvchi yaratish |
| PATCH | `/{user_id}` | Shart | Foydalanuvchini yangilash (faqat yuborilgan maydonlar) |
| DELETE | `/{user_id}` | Shart | Foydalanuvchini o'chirish |

`PATCH /{user_id}` o'z hisobi uchun (kassa dasturidagi Profil → «Tahrirlash»): oddiy rol (kassir, sotuvchi,
omborchi …) faqat `email`, `phone_number`, `first_name`, `last_name`, `password` ni o'zgartira oladi — rol,
holat, filial, kompaniya, asosiy kassir / chegirma belgisi, 1C maydonlari 403. Parolni o'zgartirish uchun
`current_password` majburiy (noto'g'ri — 400); `current_password` yuborilgan har qanday o'z-tahrirda tekshiriladi.
Email o'zgarsa markaziy login indeksi ham yangilanadi. ADMIN / MANAGER / SUPERADMIN / CEO uchun avvalgidek
(boshqalarning parolini joriy parolsiz almashtiradi).

### Kompaniyalar (`/api/v1/companies`)

| Metod | Manzil | Kirish | Tavsifi |
|---|---|---|---|
| GET | `/` | Shart | Ro'yxat |
| POST | `/` | Shart | Yaratish |
| GET | `/{id}` | Shart | ID bo'yicha olish |
| PUT | `/{id}` | Shart | Yangilash |
| DELETE | `/{id}` | Shart | O'chirish |

### Filiallar (`/api/v1/branches`)

| Metod | Manzil | Kirish | Tavsifi |
|---|---|---|---|
| GET | `/` | Shart | Ro'yxat |
| POST | `/` | Shart | Yaratish |
| GET | `/{id}` | Shart | ID bo'yicha olish |
| PUT | `/{id}` | Shart | Yangilash |
| DELETE | `/{id}` | Shart | O'chirish |

### Qurilmalar (`/api/v1/devices`)

| Metod | Manzil | Kirish | Tavsifi |
|---|---|---|---|
| GET | `/` | Shart | Ro'yxat |
| POST | `/` | Shart | Yaratish |
| GET | `/{id}` | Shart | ID bo'yicha olish |
| PUT | `/{id}` | Shart | Yangilash |
| DELETE | `/{id}` | Shart | O'chirish |

### Lokatsiyalar (`/api/v1/locations`)

| Metod | Manzil | Kirish | Tavsifi |
|---|---|---|---|
| GET | `/` | Shart | Ro'yxat |
| POST | `/` | Shart | Yaratish |
| POST | `/batch` | Shart | Ommaviy yaratish (dala agentlari) |
| GET | `/{id}` | Shart | ID bo'yicha olish |
| PUT | `/{id}` | Shart | Yangilash |
| DELETE | `/{id}` | Shart | O'chirish |
| GET | `/user-history/{user_id}` | Shart | Kunlik lokatsiya tarixi |
| WS | `/ws/admvs` | Shart | Real-time WebSocket lokatsiya |

### Ilovalar (`/api/v1/apps`)

| Metod | Manzil | Kirish | Tavsifi |
|---|---|---|---|
| GET | `/` | Shart | Ro'yxat |
| POST | `/` | Shart | Yaratish |
| GET | `/latest-version` | Shart | Oxirgi versiya |
| GET | `/{id}` | Shart | ID bo'yicha olish |
| PUT | `/{id}` | Shart | Yangilash |
| DELETE | `/{id}` | Shart | O'chirish |
| POST | `/{id}/versions` | Shart | Versiya yaratish |
| GET | `/{id}/versions` | Shart | Versiyalar ro'yxati |
| GET | `/versions/{id}` | Shart | Versiya bo'yicha olish |

### Ish sessiyalari (`/api/v1/working-sessions`)

| Metod | Manzil | Kirish | Tavsifi |
|---|---|---|---|
| GET | `/` | Shart | Bugungi sessiyalar |
| POST | `/create` | Shart | Sessiya yaratish |
| GET | `/{id}` | Shart | ID bo'yicha olish |
| DELETE | `/{id}` | Shart | O'chirish |
| GET | `/user/{user_id}` | Shart | Foydalanuvchi sessiyalari |
| GET | `/user/{user_id}/start-time` | Shart | Ish boshlash vaqti |

### Xabarnomalar (`/api/v1/notifications`)

| Metod | Manzil | Kirish | Tavsifi |
|---|---|---|---|
| GET | `/` | Shart | Ro'yxat |
| POST | `/create` | Ixtiyoriy | Yaratish |
| POST | `/send-to-user` | Shart | Foydalanuvchiga yuborish |
| GET | `/user` | Shart | Joriy foydalanuvchi xabarnomalari |
| GET | `/unread-count` | Shart | O'qilmaganlar soni |
| GET | `/{id}` | Shart | ID bo'yicha olish |
| DELETE | `/{id}` | Shart | O'chirish |
| POST | `/{id}/read` | Shart | O'qildi sifatida belgilash |

### Boshqa endpoint'lar

| Metod | Manzil | Kirish | Tavsifi |
|---|---|---|---|
| GET | `/activity` | Shart | Faollik qaydlari |
| GET | `/system-monitor/` | Shart | To'liq tizim holati |
| GET | `/system-monitor/cpu` | Shart | Protsessor |
| GET | `/system-monitor/memory` | Shart | Xotira |
| GET | `/system-monitor/disk` | Shart | Disk |
| GET | `/system-monitor/database` | Shart | Ma'lumotlar ombori statistikasi |
| GET | `/system-monitor/network` | Shart | Tarmoq |
| GET | `/system-monitor/processes` | Shart | Jarayonlar |
| GET | `/database/export` | Shart | Ma'lumotlar ombori eksporti |
| POST | `/ai-query` | Shart | AI orqali tabiiy til → SQL |

## Autentifikatsiya

Barcha himoyalangan endpoint'lar `Authorization: Bearer <jwt_token>` sarlavhasini talab qiladi. `X-API-KEY` sarlavhasi orqali ham token yuborish mumkin.

Foydalanuvchi turlari:

| Turi | Tavsifi |
|---|---|
| `SUPERADMIN`, `ADMIN` | To'liq huquqli administratorlar |
| `MANAGER`, `SUPERVISOR` | O'z agentlarini boshqaruvchilar |
| `AGENT`, `DELIVERER`, `MERCHANDISER`, `VENDOR_AGENT` | Dala xodimlari |
| `CLIENT`, `DEALER`, `FACTORY`, `CEO`, `FINANCIST`, `WAREHOUSE`, `SALESMAN`, `CASHIER`, `HR`, `MARKETING`, `EXTERNAL_SELLER` | Boshqa foydalanuvchi toifalari |

## Benchmark'lar

Benchmark barcha 61 ta API endpoint'ini avtomatik tarzda test qiladi va har birining javob vaqtini o'lchaydi.

```bash
# Benchmark'ni ishga tushirish
uv run python tests/run_benchmarks.py

# Boshqa serverda ishga tushirish
BASE_URL=http://85.17.200.46:8001 uv run python tests/run_benchmarks.py

# Pytest orqali (faqat bench marker bilan)
uv run pytest tests/ -v -m bench
```

### Benchmark natijalari namunasi

```
================================================================================
ENDPOINT                                               STATUS       TIME
--------------------------------------------------------------------------------
  POST   POST /authentication/register               200 ✓   1407.0ms
  POST   POST /authentication/login                  200 ✓   1219.7ms
  GET    GET  /authentication/profile                200 ✓    545.9ms
  GET    GET  /user-manager                          200 ✓   2263.5ms
  GET    GET  /locations/                            500 ✗  29957.0ms  ← indeks kerak
  GET    GET  /activity                              200 ✓      9.5ms
  ...
--------------------------------------------------------------------------------
  Total: 61  |  OK: 49  |  FAIL: 12  |  ∑ 98.4s  |  ∅ 2007ms/req
================================================================================
```

## Admin Panel

SQLAdmin asosida `/admin` manzilida ishlaydi. Kirish ma'lumotlari: `mxsoft90 / mxsoft90`.

Admin panel orqali quyidagilarni boshqarish mumkin:
- Foydalanuvchilar, kompaniyalar, filiallar
- Sotuvlar: ro'yxat, filtrlar, statistika, CSV va **Excel eksport** (`/retail-admin/sales?format=xlsx` — har chek hamma ma'lumoti bilan: kim/qayer/qachon, holat, summa, to'lov turlari bo'yicha, satrlar, to'lovlar, qaytarishlar va satrlari, fiskal chek, markirovka kodlari, 1C, bekor qilish, tahrir; yetti varaq; filtrlar hisobga olinadi)
- Tovarlar: ro'yxat, filtrlar, CSV va **Excel eksport** (`/retail-admin/products?format=xlsx` — hamma tovar, hamma ma'lumoti bilan: kodlar, kategoriya, brend, narxlar filiallar bo'yicha, shtrix-kodlar, IKPU va holati, o'ram kodi, belgilar, tarozi PLU, qoldiqlar omborlar bo'yicha; besh varaq; filtrlar hisobga olinadi)
- Qurilmalar, lokatsiyalar
- Ilovalar va versiyalar
- Ish sessiyalari, xabarnomalar
- Alembic versiyalar

## Ma'lumotlar ombori

### Boshlang'ich sozlash

Agar `DATABASE_URL` sozlanmagan yoki PostgreSQL mavjud bo'lmasa, `/setup` sahifasi orqali ma'lumotlar ombori ulanishini sozlash mumkin.

### Migratsiyalar

Loyihada Alembic migratsiyalar qo'llaniladi. Jadvallar dastur ishga tushganda `Base.metadata.create_all()` orqali avtomatik tarzda ham yaratiladi.

### PostgreSQL ulanish sozlamalari

| Parametr | Qiymat | Tavsifi |
|---|---|---|
| `pool_size` | 10 | Asosiy ulanishlar soni |
| `max_overflow` | 20 | Qo'shimcha ulanishlar chegarasi |
| `pool_pre_ping` | True | Har bir ulanishdan oldin sog'ligini tekshirish |
| `pool_recycle` | 3600 | Ulanishlarni har soatda yangilab turish |
