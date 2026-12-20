import os
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel
import jinja2
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from apps.user.admin import UserAdmin
from apps.branch.admin import BranchAdmin
from apps.company.admin import CompanyAdmin, SecurityKeyAdmin
from apps.location.admin import LocationAdmin
from apps.app_version.admin import AppAdmin, VersionAdmin
from apps.working_session_tracking.admin import WorkingSessionAdmin
from apps.notification.admin import NotificationAdmin, NotificationUserStatusAdmin
from apps.alembic_version.admin import AlembicVersionAdmin
from apps.product.admin import (
    ProductAdmin, CategoryAdmin, BrandAdmin, ProductBarcodeAdmin, PriceAdmin,
)
from apps.warehouse.admin import WarehouseAdmin, StockAdmin, StockMovementAdmin
from apps.customer.admin import CustomerAdmin, CustomerTransactionAdmin
from apps.promotion.admin import PromotionAdmin, PromotionProductAdmin
from apps.sale.admin import (
    SaleAdmin, SaleItemAdmin, PaymentAdmin, SaleReturnAdmin, CashboxAdmin,
)
from apps.marking.admin import MarkingCodeAdmin
from apps.fiscal.admin import FiscalReceiptAdmin
from apps.sync.admin import SyncQueueAdmin, SyncLogAdmin
from apps.sync.worker import start_sync_worker, stop_sync_worker
from apps.user.seed import ensure_default_superadmin
from config.dashboard_security import authentication_backend
from config.database import create_all_tables, engine
from config.db_setup import apply_and_reconnect, recover_current_engine, test_connection, get_current_db_params
from apps.routes import main_router
from apps.app_store.routes import app_store_router
from apps.app_store.config import EXPORTS_DIR as APPSTORE_EXPORTS_DIR
from apps.bridge.proxy_1c import router as proxy_1c_router
from apps.frontend.spa import frontend_shell, mount_frontend, shell_response
from config.compression import CompressionMiddleware
from sqladmin import Admin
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
    # 1. Database logic
    try:
        await create_all_tables()
        app.state.db_connected = True
        print("[+] All tables created")
    except Exception as e:
        app.state.db_connected = False
        print(f"[!] Database connection failed: {e}")
        print("[!] Serving database setup page at http://0.0.0.0:8002/setup")

    # 2. Bo'sh bazada default SUPERADMIN, so'ng AppStore default admin (only if DB connected)
    if app.state.db_connected:
        await ensure_default_superadmin()
        try:
            from apps.app_store.services.user_service import UserService

            UserService.ensure_default_admin()
            print("[+] AppStore default admin ensured")
        except Exception as e:
            print(f"[!] Failed to seed AppStore default admin: {e}")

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

    yield

    stop_sync_worker()

app = FastAPI(
    title="MXSoft Distr Dashboard",
    description="MXSoft User Controlling Dashboard",
    version="1.0.1",
    lifespan=lifespan,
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

# API loglari (Redis halqa buferi; katta oqimlarga tegmaydi, fon yozuvi)
from apps.api_log.middleware import ApiLogMiddleware  # noqa: E402

app.add_middleware(ApiLogMiddleware)


# ---- Yagona xato formati: HTTPException, validatsiya (422 -> 400), bazaviy
#      cheklov va kutilmagan istisnolar — hammasi o'zbekcha izoh, kod va
#      request_id bilan (apps/base/errors.py) ----
from apps.base.errors import install_error_handlers  # noqa: E402

install_error_handlers(app)

# cred = credentials.Certificate("config/config_notification.json")
# firebase_admin.initialize_app(cred)


admin = Admin(
    app,
    engine,
    base_url="/sqladmin",
    authentication_backend=authentication_backend,
)

# Add it to the dashboard
admin.add_view(UserAdmin)
admin.add_view(BranchAdmin)
admin.add_view(CompanyAdmin)
admin.add_view(SecurityKeyAdmin)
admin.add_view(LocationAdmin)
admin.add_view(AppAdmin)
admin.add_view(VersionAdmin)
admin.add_view(WorkingSessionAdmin)
admin.add_view(NotificationAdmin)
admin.add_view(NotificationUserStatusAdmin)
admin.add_view(AlembicVersionAdmin)

# Retail (oziq-ovqat) admin panellari
admin.add_view(ProductAdmin)
admin.add_view(CategoryAdmin)
admin.add_view(BrandAdmin)
admin.add_view(ProductBarcodeAdmin)
admin.add_view(PriceAdmin)
admin.add_view(WarehouseAdmin)
admin.add_view(StockAdmin)
admin.add_view(StockMovementAdmin)
admin.add_view(CustomerAdmin)
admin.add_view(CustomerTransactionAdmin)
admin.add_view(PromotionAdmin)
admin.add_view(PromotionProductAdmin)
admin.add_view(SaleAdmin)
admin.add_view(SaleItemAdmin)
admin.add_view(PaymentAdmin)
admin.add_view(SaleReturnAdmin)
admin.add_view(CashboxAdmin)
admin.add_view(MarkingCodeAdmin)
admin.add_view(FiscalReceiptAdmin)
admin.add_view(SyncQueueAdmin)
admin.add_view(SyncLogAdmin)


@app.get("/")
async def redirect_root(request: Request):
    if not request.app.state.db_connected:
        return RedirectResponse(url="/setup")
    # Frontend build mavjud bo'lsa — shu domenda beriladi, aks holda /retail-admin/
    shell = frontend_shell()
    if shell is not None:
        return shell_response(shell)
    return RedirectResponse(url="/retail-admin/")

# ---- Database Setup Routes (available even when DB is down) ----
_SETUP_TEMPLATES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates")
_setup_jinja_env = jinja2.Environment(
    loader=jinja2.FileSystemLoader(_SETUP_TEMPLATES_DIR),
    autoescape=True,
)


class DBSettings(BaseModel):
    host: str
    port: int
    user: str
    password: str
    database: str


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
        recovered = await recover_current_engine(admin_obj=admin)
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
            admin_obj=admin,
        )
        if not saved:
            return JSONResponse({"success": False, "error": error or "Failed to save"})
        if reconnected:
            request.app.state.db_connected = True
            await ensure_default_superadmin()  # /setup orqali ulangan baza ham bo'sh bo'lishi mumkin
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
        is_excluded = any(path.startswith(p) for p in ("/static", "/favicon.ico", "/proxy-1c", "/assets"))

        if db_ok and is_setup and path.rstrip("/") not in ("/setup/test", "/setup/test-current"):
            return RedirectResponse(url="/", status_code=302)

        if not db_ok and not is_setup and not is_excluded:
            return RedirectResponse(url="/setup", status_code=302)

        return await call_next(request)


app.add_middleware(DBSetupMiddleware)

# Matnli javoblarni gzip bilan siqish — eng tashqi qatlam: log'ga siqilmagan body tushadi
app.add_middleware(CompressionMiddleware)

# admin
app.include_router(main_router)

# frontend uchun 1C proxy (/proxy-1c)
app.include_router(proxy_1c_router)

# Retail admin panel (Jinja2 frontend)
from apps.retail_admin import routes as retail_admin_routes
from apps.retail_admin.di import AdminLoginRequired

app.include_router(retail_admin_routes.router)


@app.exception_handler(AdminLoginRequired)
async def _retail_admin_login_redirect(request: Request, exc: AdminLoginRequired):
    return RedirectResponse(url="/retail-admin/login", status_code=303)

# appstore service
app.include_router(app_store_router)

from sqladmin.templating import Jinja2Templates
templates = Jinja2Templates(directory="templates")

print(f"Current Directory: {os.getcwd()}")
print(f"Media folder exists: {os.path.exists('media')}")

app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/appstore/exports",
          StaticFiles(directory=str(APPSTORE_EXPORTS_DIR)), name="appstore-exports")

# React frontend (frontend/dist/client) — eng oxirida, barcha routerlardan keyin
mount_frontend(app)

if __name__ == "__main__":
    import asyncio
    from dotenv import load_dotenv
    load_dotenv()

    try:
        asyncio.run(create_all_tables())
    except Exception:
        pass

    import uvicorn
    PORT = int(os.getenv("PORT", "8002"))

    uvicorn.run("app:app", host="0.0.0.0", port=PORT, reload=True)
