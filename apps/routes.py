from fastapi import APIRouter

from .activity import routes as activity_routes
from .alembic_version import routes as alembic_version_routes
from .app_version import routes as app_version_routes
from .branch import routes as branch_routes
from .company import routes as company_routes
from .device import routes as device_routes
from .device_errors import routes as device_errors_routes
from .location import routes as location_routes
from .notification import routes as notification_routes
from .system_monitor import routes as system_monitor_routes
from .user import routes as user_routes
from .user import user_manager_routes as user_manager_routes
from .working_session_tracking import routes as working_session_routes
from .database_backup import routes as database_backup_routes
from .desktop_update import routes as desktop_update_routes
from .branch_data import routes as branch_data_routes
from .ai_query import routes as ai_query_routes
from .api_log import routes as api_log_routes
from .bridge import routes as bridge_routes

# Retail (oziq-ovqat) modullari
from .product import routes as product_routes
from .warehouse import routes as warehouse_routes
from .customer import routes as customer_routes
from .promotion import routes as promotion_routes
from .sale import routes as sale_routes
from .marking import routes as marking_routes
from .fiscal import routes as fiscal_routes
from .sync import routes as sync_routes

# Barcha modellar ro'yxatdan o'tgach — javoblarga 1C kodlarini biriktirish
from .base import external_refs  # noqa: E402,F401

main_router = APIRouter(
    prefix="/api/v1",
)

main_router.include_router(user_routes.router)
main_router.include_router(user_manager_routes.router)
main_router.include_router(branch_routes.router)
main_router.include_router(location_routes.router)
main_router.include_router(app_version_routes.router)
main_router.include_router(working_session_routes.router)
main_router.include_router(notification_routes.router)
main_router.include_router(company_routes.router)
main_router.include_router(device_routes.router)
main_router.include_router(device_errors_routes.router)
main_router.include_router(system_monitor_routes.router)
main_router.include_router(activity_routes.router)
main_router.include_router(alembic_version_routes.router)
main_router.include_router(database_backup_routes.router)
main_router.include_router(desktop_update_routes.router)
main_router.include_router(branch_data_routes.router)
main_router.include_router(ai_query_routes.router)
main_router.include_router(api_log_routes.router)
main_router.include_router(bridge_routes.router)

# Retail (oziq-ovqat) modullari
main_router.include_router(product_routes.router)
main_router.include_router(warehouse_routes.router)
main_router.include_router(customer_routes.router)
main_router.include_router(promotion_routes.router)
main_router.include_router(sale_routes.router)
main_router.include_router(sale_routes.returns_router)
main_router.include_router(sale_routes.cashbox_router)
main_router.include_router(marking_routes.router)
main_router.include_router(fiscal_routes.router)
main_router.include_router(sync_routes.router)
