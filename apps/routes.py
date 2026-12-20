from fastapi import APIRouter

from .activity import routes as activity_routes
from .alembic_version import routes as alembic_version_routes
from .app_version import routes as app_version_routes
from .branch import routes as branch_routes
from .company import routes as company_routes
from .device import routes as device_routes
from .location import routes as location_routes
from .notification import routes as notification_routes
from .system_monitor import routes as system_monitor_routes
from .user import routes as user_routes
from .user import user_manager_routes as user_manager_routes
from .apikey import routes as apikey_routes
from .working_session_tracking import routes as working_session_routes
from .database_backup import routes as database_backup_routes
from .desktop_update import routes as desktop_update_routes
from .label_request import routes as label_request_routes
from .realtime import routes as realtime_routes
from .station import routes as station_routes
from .analytics import routes as analytics_routes
from .branch_data import routes as branch_data_routes
from .ai_query import routes as ai_query_routes
from .bridge import routes as bridge_routes
from .mxmanager import api as mxmanager_api

# Retail (oziq-ovqat) modullari
from .product import routes as product_routes
from .warehouse import routes as warehouse_routes
from .customer import routes as customer_routes
from .customer import supplier_routes
from .customer import mobile_routes as customer_mobile_routes
from .customer import order_routes as customer_order_routes
from .promotion import routes as promotion_routes
from .sale import routes as sale_routes
from .cashback import routes as cashback_routes
from .marking import routes as marking_routes
from .fiscal import routes as fiscal_routes
from .mxik import routes as mxik_routes
from .sync import routes as sync_routes
from .receipt_template import routes as receipt_template_routes
from .branch_setting import routes as branch_setting_routes
from .cart_removal import routes as cart_removal_routes
from .stock_analysis import routes as stock_analysis_routes
from .low_stock import routes as low_stock_routes
from .expiring import routes as expiring_routes
from .kitchen import routes as kitchen_routes
from .trade import api_routes as trade_api_routes

# Barcha modellar ro'yxatdan o'tgach — javoblarga 1C kodlarini biriktirish
from .base import external_refs  # noqa: E402,F401

main_router = APIRouter(
    prefix="/api/v1",
)

main_router.include_router(user_routes.router)
main_router.include_router(user_manager_routes.router)
main_router.include_router(apikey_routes.router)
main_router.include_router(branch_routes.router)
main_router.include_router(location_routes.router)
main_router.include_router(app_version_routes.router)
main_router.include_router(working_session_routes.router)
main_router.include_router(notification_routes.router)
main_router.include_router(company_routes.router)
main_router.include_router(device_routes.router)
main_router.include_router(system_monitor_routes.router)
main_router.include_router(activity_routes.router)
main_router.include_router(alembic_version_routes.router)
main_router.include_router(database_backup_routes.router)
main_router.include_router(desktop_update_routes.router)
main_router.include_router(label_request_routes.router)
main_router.include_router(station_routes.router)
main_router.include_router(realtime_routes.router)
main_router.include_router(analytics_routes.router)
main_router.include_router(branch_data_routes.router)
main_router.include_router(ai_query_routes.router)
main_router.include_router(bridge_routes.router)
# MXManager o'zini ro'yxatga oladi (`POST /api/v1/mxmanager/checkin`) — Omborchi hisobi bilan
main_router.include_router(mxmanager_api.router)

# Retail (oziq-ovqat) modullari
main_router.include_router(product_routes.router)
main_router.include_router(warehouse_routes.router)
main_router.include_router(customer_routes.router)
# Ta'minotchi qarzdorligi — 1C o'qiydi (`GET /api/v1/suppliers/balances`, `/documents`)
main_router.include_router(supplier_routes.router)
main_router.include_router(cashback_routes.router)
main_router.include_router(customer_mobile_routes.router)
main_router.include_router(customer_mobile_routes.admin_router)
# Fitnes mijoz kabineti (portal) — mavjud mobil API bilan bir prefiksda (`/api/v1/mobile/fitness/*`)
from .fitness import portal as fitness_portal_routes  # noqa: E402
main_router.include_router(fitness_portal_routes.router)
# Yuz terminali ko'prigi (docs/FITNESS_FACE_TERMINAL.md) — `/api/v1/fitness/bridge/*`
from .fitness import bridge_routes as fitness_bridge_routes  # noqa: E402
main_router.include_router(fitness_bridge_routes.router)
from .fitness import bridge_ws as fitness_bridge_ws  # noqa: E402 — WSS `/api/v1/fitness/bridge/ws`
main_router.include_router(fitness_bridge_ws.router)
main_router.include_router(customer_order_routes.router)
from .customer import picking_routes as customer_picking_routes  # noqa: E402
main_router.include_router(customer_picking_routes.router)
from .telegram_courier import routes as telegram_courier_routes  # noqa: E402
main_router.include_router(telegram_courier_routes.router)
from .customer_bot import routes as customer_bot_routes  # noqa: E402  — mijoz boti (webhook, do'kon ilovasi kirishi)
main_router.include_router(customer_bot_routes.router)
from .customer_app import routes as customer_app_routes  # noqa: E402  — alohida mijoz ilovasi (sozlama, kompaniyaga qo'shilish)
main_router.include_router(customer_app_routes.router)
main_router.include_router(promotion_routes.router)
main_router.include_router(sale_routes.router)
main_router.include_router(sale_routes.returns_router)
main_router.include_router(sale_routes.cashbox_router)
main_router.include_router(marking_routes.router)
main_router.include_router(fiscal_routes.router)
main_router.include_router(mxik_routes.router)
main_router.include_router(sync_routes.router)
main_router.include_router(receipt_template_routes.router)
main_router.include_router(branch_setting_routes.router)
main_router.include_router(cart_removal_routes.router)
main_router.include_router(stock_analysis_routes.router)
main_router.include_router(low_stock_routes.router)
main_router.include_router(expiring_routes.router)
# Oshxona (KITCHEN): xonalar, stollar, stol buyurtmalari — yopilganda oddiy sotuv
main_router.include_router(kitchen_routes.router)
main_router.include_router(trade_api_routes.router)
# Nasiya savdo mobil API (`/api/v1/trade/nasiya/...`) — faqat NASIYASAVDA kompaniyalarida
from .nasiya import api_routes as nasiya_api_routes  # noqa: E402
main_router.include_router(nasiya_api_routes.router)
# Kitchen v2 — to'liq restoran kontrakti (/kitchen/v2): bron, bo'limlar, ticketlar, kunlik porsiya, davomat, chop, rasm
from .kitchen.v2.router import router as kitchen_v2_router  # noqa: E402
main_router.include_router(kitchen_v2_router)
