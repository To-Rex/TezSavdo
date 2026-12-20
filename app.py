import asyncio
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, ConfigDict, Field
import jinja2
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from apps.sync.worker import start_sync_worker, stop_sync_worker
from apps.billing.worker import start_billing_worker, stop_billing_worker
from config.database import create_all_tables, engine
from config.db_setup import apply_and_reconnect, recover_current_engine, test_connection, get_current_db_params
from apps.routes import main_router
import firebase_admin
from firebase_admin import credentials


import mimetypes

mimetypes.add_type(
    'application/vnd.android.package-archive',
    '.apk'
)


def _get_firebase_credentials():
    project_id = os.getenv("FIREBASE_PROJECT_ID")
    if not project_id:
        return None
    private_key = os.getenv("FIREBASE_PRIVATE_KEY", "").replace("\\n", "\n")
    cred_dict = {
        "type": os.getenv("FIREBASE_TYPE", "service_account"),
        "project_id": project_id,
        "private_key_id": os.getenv("FIREBASE_PRIVATE_KEY_ID"),
        "private_key": private_key,
        "client_email": os.getenv("FIREBASE_CLIENT_EMAIL"),
        "client_id": os.getenv("FIREBASE_CLIENT_ID"),
        "auth_uri": os.getenv("FIREBASE_AUTH_URI"),
        "token_uri": os.getenv("FIREBASE_TOKEN_URI"),
        "auth_provider_x509_cert_url": os.getenv("FIREBASE_AUTH_PROVIDER_X509_CERT_URL"),
        "client_x509_cert_url": os.getenv("FIREBASE_CLIENT_X509_CERT_URL"),
        "universe_domain": os.getenv("FIREBASE_UNIVERSE_DOMAIN"),
    }
    return credentials.Certificate(cred_dict)


# @asynccontextmanager
# async def create_db(app: FastAPI):
#     await create_all_tables()
#     print("[+] All tables created")
#     yield

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 0. Jonli hodisalar: ORM commit'laridan `changed` hodisalari (Redis)
    try:
        from apps.realtime.emitter import install as install_realtime
        install_realtime()
    except Exception as e:
        print(f"[!] realtime emitter not installed: {e}")
    # 0a. Yuz terminali: kirishga ta'sir qiladigan har o'zgarishda «qayta hisoblash» belgisi (faqat fitnes)
    try:
        from apps.fitness import access_hooks as fitness_access_hooks
        fitness_access_hooks.install()
    except Exception as e:
        print(f"[!] fitness access hooks not installed: {e}")
    # 0b. IKPU (MXIK) avto-to'ldirish: IKPU'siz yozilgan tovar commit'dan keyin fonda Tasnif'dan to'ldiriladi
    try:
        from apps.mxik import autofill as mxik_autofill
        mxik_autofill.install()
    except Exception as e:
        print(f"[!] MXIK autofill hook not installed: {e}")
    # 1. Database logic
    try:
        await create_all_tables()
        app.state.db_connected = True
        # `engine` (sqladmin'siz ham kerak) standart tenant bazasiga bog'lanadi
        from config.database import bind_default_engine
        bind_default_engine()
        print("[+] All tables created")
        # Tasnif (mxik_codes) qidiruv indekslari — fonda, startup'ni kutdirmaydi
        try:
            from apps.mxik import indexes as mxik_indexes
            mxik_indexes.schedule()
            # Takliflar mavjud tovarlarning tayyor MXIK kodlaridan o'rganadi — fonda
            from apps.mxik import learn as mxik_learn
            mxik_learn.schedule_backfill()
            # Platforma rasmlari indeksi (boshqa kompaniyalarga shtrix-kod bo'yicha taklif) — fonda, kuniga bir marta
            from apps.product import image_pool
            image_pool.schedule_sync()
            # IKPU'siz tovarlar bir marta supuriladi (faqat shular; davriy emas — keyin yozuv hook'i va
            # Tasnif importi ishlaydi); indekslar qurilib ulgurishi uchun biroz kechikib
            from apps.mxik import autofill as mxik_autofill
            mxik_autofill.schedule_sweep("startup", delay=90)
        except Exception as e:  # noqa: BLE001
            print(f"[!] Tasnif indekslari rejalashtirilmadi: {e}")
    except Exception as e:
        app.state.db_connected = False
        print(f"[!] Database connection failed: {e}")
        print("[!] Serving database setup page at http://0.0.0.0:8002/setup")

    # 2. Login indeksi (login → kompaniya): yo'q yozuvlar to'ldiriladi, takror loginlar logga
    if app.state.db_connected:
        from config.tasks import spawn
        from config import tenancy as _tenancy
        spawn(_tenancy.rebuild_user_index_logged())

    # 3. Firebase logic (Check if already initialized to prevent crash)
    if not firebase_admin._apps:
        cred = _get_firebase_credentials()
        if cred:
            firebase_admin.initialize_app(cred)
            print("[+] Firebase Admin initialized")
        else:
            print("[!] Firebase not configured (FIREBASE_* env vars missing). Push notifications disabled.")

    # 4. Pre-warm Redis connection
    try:
        from config.redis import get_redis
        r = await get_redis()
        if r is not None:
            await r.ping()          # haqiqatan ulanishini tekshiramiz
            print("[+] Redis connected")
        else:
            print("[!] Redis not available — caching disabled")
    except Exception as e:
        print(f"[!] Redis init failed: {e}")

    # 4b. PostgreSQL mijoz asboblari (faqat zaxira nusxa uchun). Hozircha
    #     HECH QAYERDA o'rnatilmaydi (build ham, runtime ham) — tarmoq sekin.
    #     Faqat tekshiriladi; startup hech narsani kutmaydi. docs/DEPLOY.md.
    try:
        from apps.database_backup.pg_tools import find_tool, start_background_install
        _pg_dump = find_tool("pg_dump")
        if _pg_dump:
            print(f"[+] pg_dump: {_pg_dump}")
        elif start_background_install():
            print("[!] pg_dump not found — fetching PostgreSQL client tools in the background")
        else:
            print("[!] pg_dump not found — database export/import unavailable "
                  "(install intentionally skipped for now, see docs/DEPLOY.md)")
    except Exception as e:
        print(f"[!] pg tools check failed: {e}")

    # 5. 1C sync worker (retail sync_queue -> 1C)
    if app.state.db_connected:
        try:
            start_sync_worker()
        except Exception as e:
            print(f"[!] 1C sync worker failed to start: {e}")
        try:
            start_billing_worker()
        except Exception as e:
            print(f"[!] billing worker failed to start: {e}")
        # Keshbek muddati: muddati o'tgan bonusni kuydiradigan fon vazifa (apps/cashback/expiry_worker.py)
        try:
            from apps.cashback.expiry_worker import start_expiry_worker
            start_expiry_worker()
        except Exception as e:
            print(f"[!] cashback expiry worker failed to start: {e}")
        # Valyutadagi narx: kelajak sanali kurs kuchga kirganda so'mdagi narxni qayta hisoblaydi (apps/currency/price_worker.py)
        try:
            from apps.currency.price_worker import start_price_worker
            start_price_worker()
        except Exception as e:
            print(f"[!] price currency worker failed to start: {e}")
        # Markaziy bank kursi: avtomatik yuklashni yoqqan kompaniyalarga (standart — hech kim) kunlik kurs (apps/currency/cbu.py)
        try:
            from apps.currency.cbu import start_worker as start_cbu_worker
            start_cbu_worker()
        except Exception as e:
            print(f"[!] central bank rates worker failed to start: {e}")
        # MX Agent: rejali hisobotlar va kuzatuvlar (apps/ai_chat/schedules.py) — vaqti kelgan rejalarni bajaradi
        try:
            from apps.ai_chat import schedules as ai_schedules
            ai_schedules.start_worker(app)
        except Exception as e:
            print(f"[!] ai schedule worker failed to start: {e}")
        # MX Agent: Gapiring v2 (mahalliy o'zbekcha TTS) modelini fonda tayyorlash — birinchi javob kutmasin
        try:
            from apps.ai_chat import gapiring_tts
            if gapiring_tts.configured():
                from config.tasks import spawn as _spawn_ai
                _spawn_ai(gapiring_tts.warmup(), name="ai-gapiring-warmup")
        except Exception as e:  # noqa: BLE001
            print(f"[!] ai gapiring warmup failed to start: {e}")
        # Yuz terminali (docs/FITNESS_FACE_TERMINAL.md): belgilar, muddatlar, eski hodisalar (B18)
        try:
            from apps.fitness import terminal_worker as fitness_terminal_worker
            fitness_terminal_worker.start()
        except Exception as e:
            print(f"[!] fitness terminal worker failed to start: {e}")
        # Telegram kuryer botlari (polling rejimidagilar) — admin paneldan yoqilganlari qayta ko'tariladi
        try:
            from apps.telegram_courier import poller as telegram_poller
            n = await telegram_poller.start_all()
            if n:
                print(f"[*] telegram courier bots (polling): {n}")
        except Exception as e:
            print(f"[!] telegram poller failed to start: {e}")
        # Telegram mijoz botlari: umumiy bot bekor qilingan (har kompaniya o'z botini ulaydi) — undan qolgan yozuvlar
        # bir marta yopiladi; keyin polling rejimidagi botlar qayta ko'tariladi
        try:
            from apps.customer_bot import service as customer_bot_service
            async with _tenancy.control_session() as control:
                retired = await customer_bot_service.retire_shared(control)
                if retired:
                    await control.commit()
                    print(f"[*] telegram customer bots: umumiy bot yozuvlari yopildi: {retired}")
        except Exception as e:
            print(f"[!] customer bot cleanup failed: {e}")
        try:
            from apps.customer_bot import poller as customer_bot_poller
            n = await customer_bot_poller.start_all()
            if n:
                print(f"[*] telegram customer bots (polling): {n}")
        except Exception as e:
            print(f"[!] customer bot poller failed to start: {e}")
        # SMS shlyuzi: `.env` dagi XABARCHI_API_KEY (eski usul) bir marta umumiy shlyuzga ko'chadi
        try:
            from apps.sms import service as sms_service
            async with _tenancy.control_session() as control:
                if await sms_service.bootstrap_from_env(control):
                    await control.commit()
                    print("[*] sms gateway: XABARCHI_API_KEY → umumiy shlyuz")
        except Exception as e:
            print(f"[!] sms gateway bootstrap failed: {e}")

    yield

    stop_sync_worker()
    stop_billing_worker()
    try:
        from apps.cashback.expiry_worker import stop_expiry_worker
        stop_expiry_worker()
    except Exception:  # noqa: BLE001
        pass
    try:
        from apps.currency.price_worker import stop_price_worker
        stop_price_worker()
    except Exception:  # noqa: BLE001
        pass
    try:
        from apps.currency.cbu import stop_worker as stop_cbu_worker
        stop_cbu_worker()
    except Exception:  # noqa: BLE001
        pass
    try:
        from apps.ai_chat import schedules as ai_schedules
        await ai_schedules.stop_worker()
    except Exception:  # noqa: BLE001
        pass
    try:
        from apps.fitness import terminal_worker as fitness_terminal_worker
        await fitness_terminal_worker.stop()
    except Exception:  # noqa: BLE001
        pass
    try:
        from apps.telegram_courier import poller as telegram_poller
        telegram_poller.stop_all()
    except Exception:  # noqa: BLE001
        pass
    try:
        from apps.customer_bot import poller as customer_bot_poller
        customer_bot_poller.stop_all()
    except Exception:  # noqa: BLE001
        pass

API_DESCRIPTION = """
TezSavdo Retail backend: kassa (desktop POS), 1C sinxronizatsiya, admin panel va ma'lumot o'qish API'lari.

**Umumiy qoidalar**
- Autentifikatsiya: `Authorization: Bearer <JWT>` (`POST /api/v1/authentication/login`) yoki `X-API-KEY`.
  Token qaysi kompaniyaniki bo'lsa (`tid`), so'rov o'sha kompaniya bazasiga tushadi (har kompaniya alohida baza).
  Markaziy SUPERADMIN kompaniyani `X-Tenant-Id` sarlavhasi bilan tanlaydi.
- `external_id` = 1C'dagi kod (kompaniya ichida unikal); id'lar (`branch_id`, `warehouse_id`, ...) serverniki, ro'yxatlardan olinadi.
- `company_id` ADMIN uchun berilmaydi — o'z kompaniyasi avtomatik; boshqa kompaniya ko'rsatilsa `403 COMPANY_MISMATCH`.
- Xatolar bir xil formatda va o'zbekcha: `detail`/`message` (sabab), `error{status, code, message, detail, path, method, request_id, time}`,
  javob sarlavhasida `X-Request-ID`. Validatsiya xatosi `400` va `errors[]` (maydon bo'yicha).
- Har sxemadagi maydon izohi va misoli — "Schema" ko'rinishida; request body'da real misol qiymatlar.
- 1C integratsiyasi tavsifi: `docs/1C_RETAIL_API.md`, o'qish API: `docs/DATA_READ_API.md`.
"""

OPENAPI_TAGS = [
    {"name": "Authentication", "description": "Login, token yangilash, ro'yxatdan o'tish. JWT ichida `tid` (kompaniya) va `sa` (markaziy superadmin)."},
    {"name": "Companies", "description": "Kompaniyalar. Yangi kompaniya = alohida baza (SUPERADMIN)."},
    {"name": "Branches", "description": "Filiallar (`external_id` — 1C filial kodi)."},
    {"name": "Warehouses", "description": "Omborlar, qoldiqlar, qoldiq tuzatish va ombordan omborga ko'chirish."},
    {"name": "Cashboxes", "description": "Kassalar — filialga biriktirilgan; sotuv to'lovi shu kassaga tushadi."},
    {"name": "Products", "description": "Tovarlar, kategoriya, brend, shtrix-kod, narxlar (kompaniya/filial), tarozi PLU."},
    {"name": "Promotions", "description": "Aksiyalar va chegirmalar."},
    {"name": "Customers", "description": "Mijozlar, qarz (debt) va balans tranzaksiyalari."},
    {"name": "Sales", "description": "Sotuvlar: yaratish (kassa), bekor qilish (storno), tahrirlash (reviziya tarixi bilan)."},
    {"name": "Returns", "description": "Qaytarishlar — sotuv bo'yicha tovar qaytarish."},
    {"name": "Oshxona", "description": "Oshxona (KITCHEN): xonalar (zallar), stollar, stol xaritasi, stol buyurtmalari va oshxona navbati. Hisob yopilganda oddiy sotuv yaratiladi (qoldiq, qarz, fiskal, 1C — sotuv qoidalari bilan); buyurtma o'zi 1C'ga chiqmaydi."},
    {"name": "Marking", "description": "Markirovka kodlari (Asl belgi) holati."},
    {"name": "Fiscal", "description": "Fiskal cheklar va ularning holati."},
    {"name": "Sync", "description": "1C sinxronizatsiya: 1C→server (`from-1c`), server→1C navbati, kassa (`pos`) sync, katalog."},
    {"name": "1C Bridge", "description": "1C bilan to'g'ridan-to'g'ri ko'prik."},
    {"name": "Low stock", "description": "Tugayotgan tovarlar: qoldiq chegaraga teng yoki kam (tovarning o'z minimal qoldig'i yoki filialning dona / kg chegarasi) — ro'yxat, Excel, chegaralarni o'zgartirish. MXManager «Tugayotganlar» sahifasi va xabarlari shu API'dan."},
    {"name": "Stock analysis", "description": "Qoldiq analizi: 1C qoldiq ro'yxatini (admin paneldagi Excel o'rniga) JSON bilan yuboradi — baza bilan solishtiriladi, natija admin panelning «Qoldiq analizi» bo'limida va shu API orqali o'qiladi. Tovar va qoldiqlar o'zgarmaydi."},
    {"name": "Branch Data", "description": "Filial bo'yicha ma'lumot o'qish (hisobotlar uchun)."},
    {"name": "Devices", "description": "Qurilmalar (kassa kompyuterlari, telefonlar) va ularning holati."},
    {"name": "User Locations", "description": "Foydalanuvchi joylashuvi (websocket/HTTP)."},
    {"name": "Working Sessions", "description": "Ish sessiyalari (smena) kuzatuvi."},
    {"name": "Notifications", "description": "Push/ichki bildirishnomalar."},
    {"name": "App-Version Management", "description": "Mobil ilova versiyalari."},
    {"name": "Desktop Update", "description": "Desktop dasturlar yangilanishlari — kassa, MXManager, MX Food (versiya tekshiruvi, yuklab olish)."},
    {"name": "Activity", "description": "Foydalanuvchi faolligi jurnali."},
    {"name": "System Monitor", "description": "Server holati: CPU, xotira, disk, baza, Redis."},
    {"name": "Database Backup", "description": "Baza nusxasi (pg_dump) — asboblar mavjud bo'lsa."},
    {"name": "Admin - Alembic Version", "description": "Migratsiya versiyasi (texnik)."},
    {"name": "AI Query", "description": "MX Agent — tabiiy tilda so'rovlar."},
    {"name": "File Management", "description": "Fayllar (yuklash, o'chirish)."},
    {"name": "Retail Admin", "description": "Admin panel (HTML sahifalar) — brauzer uchun, JSON emas."},
]

app = FastAPI(
    title="TezSavdoPos API",
    description=API_DESCRIPTION,
    version="1.0.1",
    lifespan=lifespan,
    openapi_tags=OPENAPI_TAGS,
)
app.state.db_connected = False


class CORSAnyOriginMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if request.method == "OPTIONS":
            response = Response()
        else:
            response = await call_next(request)

        origin = request.headers.get("origin", "*")
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Methods"] = "*"
        response.headers["Access-Control-Allow-Headers"] = "*"
        response.headers["Access-Control-Max-Age"] = "86400"
        return response


app.add_middleware(CORSAnyOriginMiddleware)

# Multi-tenant: har so'rov qaysi kompaniya bazasiga borishini tokendan
# aniqlaydi (eng tashqi qatlam — pastda oxirgi add_middleware)
from apps.base.tenant_middleware import TenantMiddleware  # noqa: E402

# API loglari (Redis halqa buferi; katta oqimlarga tegmaydi, fon yozuvi)
from apps.api_log.middleware import ApiLogMiddleware  # noqa: E402

app.add_middleware(ApiLogMiddleware)


# ---- Yagona xato formati: HTTPException, validatsiya (422 -> 400), bazaviy
#      cheklov va kutilmagan istisnolar — hammasi o'zbekcha izoh, kod va
#      request_id bilan (apps/base/errors.py) ----
from apps.base.errors import install_error_handlers  # noqa: E402

install_error_handlers(app)
# Kitchen v2 xato formati ({"error": {code, message, details, retryable}, "request_id"}) — faqat V2Error uchun,
# retail formati o'zgarmaydi
from apps.kitchen.v2.errors import install as install_kitchen_v2_errors  # noqa: E402

install_kitchen_v2_errors(app)

# cred = credentials.Certificate("config/config_notification.json")
# firebase_admin.initialize_app(cred)


# Ommaviy landing — domenga qarab (`apps/landing.py`): mxfood.uz → MX Food (restoran / oshxona),
# qolgan hamma domen → TezSavdo (kassa / ombor / 1C). Admin panelga alohida kirish (`/retail-admin/login`).
# Har til o'z manzilida — qidiruv tizimi uchun sahifa tayyor holda (`apps/landing_seo.py`):
# `/` o'zbekcha, `/ru`, `/en`; `/uz` — `/` ning o'zi (301). HEAD ham javob oladi (havola tekshirgichlar).
def _landing(request: Request, lang: str):
    if not request.app.state.db_connected:
        return RedirectResponse(url="/setup")
    from apps import landing
    return landing.response_for(request, lang)


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
async def landing_page(request: Request):
    return _landing(request, "uz")


@app.api_route("/ru", methods=["GET", "HEAD"], include_in_schema=False)
async def landing_page_ru(request: Request):
    return _landing(request, "ru")


@app.api_route("/en", methods=["GET", "HEAD"], include_in_schema=False)
async def landing_page_en(request: Request):
    return _landing(request, "en")


@app.api_route("/uz", methods=["GET", "HEAD"], include_in_schema=False)
async def landing_page_uz():
    return RedirectResponse(url="/", status_code=301)

# ---- Database Setup Routes (available even when DB is down) ----
_SETUP_TEMPLATES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")
_setup_jinja_env = jinja2.Environment(
    loader=jinja2.FileSystemLoader(_SETUP_TEMPLATES_DIR),
    autoescape=True,
)


class DBSettings(BaseModel):
    """Sozlash sahifasi (/setup): markaziy (control) PostgreSQL ulanishi — tekshirish va .env ga saqlash."""

    host: str = Field(description="PostgreSQL server manzili (IP yoki host).", examples=["83.149.105.190"])
    port: int = Field(description="Port.", examples=[5433])
    user: str = Field(description="Foydalanuvchi.", examples=["postgres"])
    password: str = Field(description="Parol.", examples=["toor"])
    database: str = Field(description="Markaziy baza nomi (tenants, control_users). Tenant bazalari shu serverda company_<id>_db.", examples=["MXMarket"])

    model_config = ConfigDict(json_schema_extra={"examples": [
        {"host": "83.149.105.190", "port": 5433, "user": "postgres", "password": "toor", "database": "MXMarket"}]})


@app.get("/setup")
async def setup_page(request: Request):
    template = _setup_jinja_env.get_template("setup_db.html")
    html = template.render({
        "request": request,
        "host": "",
        "port": "5432",
        "user": "",
        "password": "",
        "database": "",
    })
    return HTMLResponse(content=html)


@app.post("/setup/test")
async def setup_test(settings: DBSettings):
    ok, err = await test_connection(
        host=settings.host,
        port=settings.port,
        user=settings.user,
        password=settings.password,
        database=settings.database,
    )
    return JSONResponse(
        {"success": True} if ok else {"success": False, "error": err}
    )


@app.post("/setup/test-current")
async def setup_test_current(request: Request):
    params = get_current_db_params()
    if not params:
        return JSONResponse({"success": False, "error": "No current config found"})
    ok, err = await test_connection(
        host=params["host"],
        port=int(params["port"]),
        user=params["user"],
        password=params["password"],
        database=params["database"],
    )
    if ok:
        recovered = await recover_current_engine()
        if recovered:
            request.app.state.db_connected = True
        return JSONResponse({"success": True, "recovered": recovered})
    return JSONResponse({"success": False, "error": err})


@app.post("/setup/save")
async def setup_save(settings: DBSettings, request: Request):
    try:
        saved, reconnected, db_url, error = await apply_and_reconnect(
            host=settings.host,
            port=settings.port,
            user=settings.user,
            password=settings.password,
            database=settings.database,
        )
        if not saved:
            return JSONResponse({"success": False, "error": error or "Failed to save"})
        if reconnected:
            request.app.state.db_connected = True
            return JSONResponse(
                {"success": True, "reconnected": True, "db_url": db_url}
            )
        return JSONResponse(
            {"success": True, "reconnected": False, "error": error}
        )
    except Exception as e:
        return JSONResponse({"success": False, "error": str(e)})


_last_health_check: float = 0.0
_HEALTH_CHECK_INTERVAL = 5


class DBSetupMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        global _last_health_check
        import time as _time

        now = _time.monotonic()
        if now - _last_health_check > _HEALTH_CHECK_INTERVAL:
            _last_health_check = now
            try:
                from config.database import check_db_alive, engine
                alive = await check_db_alive()
                previous = request.app.state.db_connected
                request.app.state.db_connected = alive
                if previous and not alive:
                    try:
                        await engine.dispose()
                    except Exception:
                        pass
            except Exception:
                if request.app.state.db_connected:
                    request.app.state.db_connected = False

        path = request.url.path
        db_ok = request.app.state.db_connected
        is_setup = path.startswith("/setup")
        is_excluded = any(path.startswith(p) for p in ("/static", "/favicon.ico", "/robots.txt", "/sitemap.xml")) \
            or (path.startswith(("/google", "/yandex_")) and path.endswith(".html"))   # egalikni tasdiqlash fayllari

        if db_ok and is_setup and path.rstrip("/") not in ("/setup/test", "/setup/test-current"):
            return RedirectResponse(url="/", status_code=302)

        if not db_ok and not is_setup and not is_excluded:
            return RedirectResponse(url="/setup", status_code=302)

        return await call_next(request)


app.add_middleware(DBSetupMiddleware)
app.add_middleware(TenantMiddleware)


# Javoblarni siqish: 1 KB dan katta JSON/HTML/CSV gzip bilan ketadi (katalog 5000
# tovar ≈ 5 MB → ~0.5 MB; kassa mobil tarmoqda ham tez oladi). Fayl yuklab olish
# yo'llari va Range (qismli yuklash) so'rovlari tegilmaydi; Starlette o'zi
# zip/rasm/video va SSE (text/event-stream) ni siqmaydi. Eng tashqi qatlam —
# pastda oxirgi add_middleware.
_NO_GZIP_PREFIXES = ("/static", "/media", "/api/v1/database/", "/api/v1/app/", "/api/v1/apps/",
                     "/retail-admin/ai/send", "/retail-admin/ai/actions/")   # AI chat javobi — jonli oqim, to'planmasin


class SelectiveGZipMiddleware(GZipMiddleware):
    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope.get("path") or ""
            if path.startswith(_NO_GZIP_PREFIXES) or any(k == b"range" for k, _v in scope.get("headers") or ()):
                await self.app(scope, receive, send)
                return
        await super().__call__(scope, receive, send)


app.add_middleware(SelectiveGZipMiddleware, minimum_size=1024)

# admin
app.include_router(main_router)

# Retail admin panel (Jinja2 frontend)
from apps.retail_admin import routes as retail_admin_routes
from apps.retail_admin.di import SECTIONS, AdminForbidden, AdminLoginRequired

# «Rasmlarni ommaviy topish» sahifalari ASOSIY admin routerdan OLDIN: `/products/image-jobs` yo'li
# `/products/{product_id}` bilan to'qnashmasin (aks holda 400 VALIDATION: product_id butun son kutilgan)
from apps.retail_admin import product_image_job_pages as retail_admin_product_image_jobs  # noqa: E402
app.include_router(retail_admin_product_image_jobs.router)
app.include_router(retail_admin_routes.router)
# Tashqi savdo (`/trade`) — DISTRIBUTION kompaniyalar uchun alohida xodim paneli.
# Admin panelga tegmaydi; router o'zi kompaniya turini tekshiradi.
from apps.trade import marking_routes as trade_marking_routes  # noqa: E402
from apps.trade import photo_routes as trade_photo_routes  # noqa: E402
from apps.trade import report_routes as trade_report_routes  # noqa: E402
from apps.trade import routes as trade_routes  # noqa: E402
from apps.trade import ws as trade_ws  # noqa: E402

app.include_router(trade_routes.router)
app.include_router(trade_marking_routes.router)
app.include_router(trade_photo_routes.router)
app.include_router(trade_report_routes.router)
app.include_router(trade_ws.router)
# Nasiya savdo paneli (`/trade/nasiya`, `/trade/api/nasiya/...`) — faqat NASIYASAVDA kompaniyalarida
from apps.nasiya import routes as nasiya_routes  # noqa: E402
app.include_router(nasiya_routes.router)
# Tovar galereyasi (bitta tovarga bir nechta rasm) — `/retail-admin/products/{id}/gallery…`
from apps.retail_admin import product_gallery_pages as retail_admin_product_gallery  # noqa: E402
app.include_router(retail_admin_product_gallery.router)
# Oshxona bo'limi (xonalar va stollar, buyurtmalar) — alohida modul, o'sha /retail-admin prefiksi
from apps.retail_admin import kitchen_pages as retail_admin_kitchen  # noqa: E402

app.include_router(retail_admin_kitchen.router)
from apps.retail_admin import kitchen_v2_pages as retail_admin_kitchen_v2  # noqa: E402
app.include_router(retail_admin_kitchen_v2.router)
# Veb-kassa PWA — manifest, ikonkalar, service worker (`/retail-admin/kassa*`; ommaviy, token talab qilmaydi)
from apps.retail_admin import pwa as retail_admin_pwa  # noqa: E402
app.include_router(retail_admin_pwa.router)
from apps.retail_admin import fitness_pages as retail_admin_fitness  # noqa: E402
app.include_router(retail_admin_fitness.router)
from apps.retail_admin import fitness_pos_api as retail_admin_fitness_pos  # noqa: E402
app.include_router(retail_admin_fitness_pos.router)
from apps.retail_admin import fitness_terminal_pages as retail_admin_fitness_term  # noqa: E402
app.include_router(retail_admin_fitness_term.router)
from apps.retail_admin import fitness_face_pages as retail_admin_fitness_face  # noqa: E402
app.include_router(retail_admin_fitness_face.router)
# Xodimlar yuz terminalida + bir martalik (kunlik) mijozlar (2026-12-04)
from apps.retail_admin import fitness_staff_pages as retail_admin_fitness_staff  # noqa: E402
app.include_router(retail_admin_fitness_staff.router)
from apps.retail_admin import fitness_guest_pages as retail_admin_fitness_guests  # noqa: E402
app.include_router(retail_admin_fitness_guests.router)
# Magazin veb-kassasi (2026-12-04): kassa dasturi nusxasi brauzerda, kassa API si orqali
from apps.retail_admin import webpos_pages as retail_admin_webpos  # noqa: E402
app.include_router(retail_admin_webpos.router)

from apps.retail_admin import telegram_pages as retail_admin_telegram  # noqa: E402
app.include_router(retail_admin_telegram.router)
from apps.retail_admin import customer_bot_pages as retail_admin_customer_bot  # noqa: E402
app.include_router(retail_admin_customer_bot.router)
from apps.retail_admin import customer_app_pages as retail_admin_customer_app  # noqa: E402
app.include_router(retail_admin_customer_app.router)
from apps.retail_admin import customer_confirm_pages as retail_admin_customer_confirm  # noqa: E402
app.include_router(retail_admin_customer_confirm.router)
from apps.retail_admin import currency_pages as retail_admin_currency  # noqa: E402
app.include_router(retail_admin_currency.router)
from apps.retail_admin import sms_pages as retail_admin_sms  # noqa: E402
app.include_router(retail_admin_sms.router)
from apps.retail_admin import customer_payment_pages as retail_admin_customer_payments  # noqa: E402
app.include_router(retail_admin_customer_payments.router)
from apps.retail_admin import debt_due_pages as retail_admin_debt_due  # noqa: E402
app.include_router(retail_admin_debt_due.router)
from apps.retail_admin import delivery_report_pages as retail_admin_delivery_reports  # noqa: E402
app.include_router(retail_admin_delivery_reports.router)
from apps.retail_admin import banner_pages as retail_admin_banners  # noqa: E402
app.include_router(retail_admin_banners.router)
from apps.retail_admin import ai_chat_pages as retail_admin_ai_chat  # noqa: E402
app.include_router(retail_admin_ai_chat.router)
# Ovozli boshqaruv API (`/retail-admin/voice/parse`, `/voice/transcribe`) — mavjud ovoz manbasidan foydalanadi
from apps.voice_control import routes as voice_control_routes  # noqa: E402
app.include_router(voice_control_routes.router)
from apps.retail_admin import ai_manage_pages as retail_admin_ai_manage  # noqa: E402
app.include_router(retail_admin_ai_manage.router)
from apps.retail_admin import ai_memory_pages as retail_admin_ai_memory  # noqa: E402
app.include_router(retail_admin_ai_memory.router)
from apps.retail_admin import ai_shared_pages as retail_admin_ai_shared  # noqa: E402
app.include_router(retail_admin_ai_shared.router)
# MCP: saytni superadminning o'z AI siga ulash — `POST /mcp` (docs/MCP.md) va boshqaruv sahifasi `/retail-admin/ai/mcp`
from apps.retail_admin import mcp_pages as retail_admin_mcp  # noqa: E402
app.include_router(retail_admin_mcp.router)
from apps.mcp_server import routes as mcp_routes  # noqa: E402
app.include_router(mcp_routes.router)
from apps.retail_admin import fiscal_problem_pages as retail_admin_fiscal_problems  # noqa: E402
app.include_router(retail_admin_fiscal_problems.router)
# «Kassa xatolari» — kassalar yuborgan xatolar jurnali (faqat SUPERADMIN)
from apps.retail_admin import till_log_pages as retail_admin_till_logs  # noqa: E402
app.include_router(retail_admin_till_logs.router)
from apps.retail_admin import fiscal_code_pages as retail_admin_fiscal_codes  # noqa: E402
app.include_router(retail_admin_fiscal_codes.router)
# MX Manager — do'kondagi etiketka/tarozi dasturini masofadan boshqarish (`/retail-admin/mxmanager`, apps/mxmanager)
from apps.mxmanager import routes as mxmanager_routes  # noqa: E402
app.include_router(mxmanager_routes.router)
from apps.retail_admin import fiscal_sold_pages as retail_admin_fiscal_sold  # noqa: E402
app.include_router(retail_admin_fiscal_sold.router)
from apps.retail_admin import integration_pages as retail_admin_integration  # noqa: E402
app.include_router(retail_admin_integration.router)
# «Profil va passkey» + passkey bilan kirish (docs/PASSKEY.md) — `/retail-admin/profile`, `/retail-admin/passkey/…`
from apps.retail_admin import passkey_pages as retail_admin_passkey  # noqa: E402
app.include_router(retail_admin_passkey.router)

# Mijoz veb-kabineti (telefon + OTP, buyurtmalar)
from apps.customer import web_routes as customer_web_routes  # noqa: E402

app.include_router(customer_web_routes.router)
# Telegram mijoz botining do'kon ilovasi (Mini App) — /tgapp/{bot}
from apps.customer_bot import app_routes as customer_bot_app  # noqa: E402

app.include_router(customer_bot_app.router)


@app.exception_handler(AdminLoginRequired)
async def _retail_admin_login_redirect(request: Request, exc: AdminLoginRequired):
    return RedirectResponse(url="/retail-admin/login", status_code=303)


@app.exception_handler(AdminForbidden)
async def _retail_admin_forbidden(request: Request, exc: AdminForbidden):
    """Rolga ochilmagan bo'lim: bosh sahifa, sabab bilan (bo'limlar ROLE_ACCESS'da).

    Kassir/sotuvchi (`exc.till`) — o'z kassasiga qaytariladi va bu keyingi so'rovda QAYTA yo'naltirilmasin
    (`?err=` bilan `/` ga emas — aks holda qayta urinishda cheksiz aylanardi)."""
    from urllib.parse import quote
    if exc.till:
        return RedirectResponse(url=exc.till + "?err=" + quote("Bu sahifa kassir uchun ochilmagan — kassa bilan ishlang"),
                                status_code=303)
    name = SECTIONS.get(exc.section, exc.section)
    return RedirectResponse(url="/retail-admin/?err=" + quote(f"«{name}» bo'limi sizning rolingiz uchun ochilmagan"),
                            status_code=303)

from starlette.templating import Jinja2Templates
templates = Jinja2Templates(directory="templates")

print(f"Current Directory: {os.getcwd()}")
print(f"Media folder exists: {os.path.exists('media')}")

# Brauzer va qidiruv robotlari o'zi so'raydigan ikki manzil — JSON 404 (va
# API logida «xato») o'rniga to'g'ri javob. Bu server — API va admin panel:
# indekslanmaydi, ikonka yo'q (204 — brauzer boshqa so'ramaydi).
@app.api_route("/robots.txt", methods=["GET", "HEAD"], include_in_schema=False)
async def robots_txt(request: Request):
    # Ommaviy landing indekslanadi; API, admin panel va setup — yo'q. Qoidalar hamma domenda
    # bir xil, oxirida shu domen sahifasining xaritasi (`Sitemap:`) — apps/landing_seo.py.
    from apps import landing
    return landing.robots_for(request)


@app.api_route("/sitemap.xml", methods=["GET", "HEAD"], include_in_schema=False)
async def sitemap_xml(request: Request):
    from apps import landing
    return landing.sitemap_for(request)


# Qidiruv tizimlarining «egalikni tasdiqlash» fayllari (Google Search Console, Yandex Webmaster): fayl
# `static/verify/` ga qo'yiladi va sayt ildizidan, hamma domenda ochiladi. Nom qat'iy shaklda — boshqa fayl
# bu yo'ldan berilmaydi (apps/landing_seo.py `verification_file`).
def _verification(name: str):
    from fastapi import HTTPException

    from apps import landing
    res = landing.verification_for(name)
    if res is None:
        raise HTTPException(status_code=404, detail="Not Found")
    return res


@app.api_route("/google{token}.html", methods=["GET", "HEAD"], include_in_schema=False)
async def google_verification_file(token: str):
    return _verification(f"google{token}.html")


@app.api_route("/yandex_{token}.html", methods=["GET", "HEAD"], include_in_schema=False)
async def yandex_verification_file(token: str):
    return _verification(f"yandex_{token}.html")


@app.get("/favicon.ico", include_in_schema=False)
async def favicon_ico():
    return Response(status_code=204)


app.mount("/static", StaticFiles(directory="static"), name="static")

def _serving_options() -> dict:
    """Server rejimi (docs/DEPLOY.md «Ishlash rejimi»).

    Ilgari prod ham `reload=True` bilan ishlardi: fayl kuzatuvchisi, bitta
    jarayon. Endi standart — reload'siz; `UVICORN_RELOAD=1` faqat dev uchun.
    `WEB_CONCURRENCY=N` — N ta worker jarayoni (standart 1: C2 jonli kuzatuv
    kanali va Activity fayl ombori bitta jarayonga mo'ljallangan; ko'p worker
    kerak bo'lsa avval o'shalar Redis'ga ko'chirilsin). Qiymat bolalarga env
    orqali o'tadi — tenant pool'lari shunga qarab kichrayadi (config/tenancy.py).
    """
    reload = os.getenv("UVICORN_RELOAD", "").strip().lower() in ("1", "true", "yes", "on")
    try:
        workers = max(1, int(os.getenv("WEB_CONCURRENCY", "1") or 1))
    except ValueError:
        workers = 1
    if reload:
        os.environ["WEB_CONCURRENCY"] = "1"
        return {"reload": True}
    os.environ["WEB_CONCURRENCY"] = str(workers)
    options: dict = {"reload": False}
    if workers > 1:
        options["workers"] = workers
    return options


if __name__ == "__main__":
    import asyncio
    from dotenv import load_dotenv
    load_dotenv()

    import uvicorn
    PORT = int(os.getenv("PORT", "8002"))
    options = _serving_options()

    # Nazoratchi jarayon (reload yoki bir nechta worker) bolalarni ishga tushirishdan
    # oldin migratsiyani bir marta bajaradi — bolalar tayyor sxemani ko'radi.
    # Bitta jarayonli rejimda bu ish lifespan'ning o'zida (xuddi shu funksiya)
    # bo'ladi: bu yerda chaqirilsa, yopilgan loop'ga bog'langan pool'lar qolardi.
    if options.get("reload") or options.get("workers"):
        try:
            asyncio.run(create_all_tables())
        except Exception:
            pass

    uvicorn.run("app:app", host="0.0.0.0", port=PORT, **options)
