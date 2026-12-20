"""Kitchen v2 router — `/api/v1/kitchen/v2`. Bo'limlar alohida modullarda; hammasi bitta teg."""
from fastapi import APIRouter

from apps.kitchen.v2 import routes_core, routes_places

router = APIRouter(prefix="/kitchen/v2", tags=["Oshxona v2"])
router.include_router(routes_core.router)
router.include_router(routes_places.router)


def include_optional(module_name: str) -> None:
    """Keyingi bosqich modullari (buyurtma, bo'limlar, davomat, chop, rasm) — mavjud bo'lsa ulanadi."""
    import importlib

    try:
        mod = importlib.import_module(f"apps.kitchen.v2.{module_name}")
    except ModuleNotFoundError:
        return
    router.include_router(mod.router)


for _name in ("routes_stations", "routes_days", "routes_orders", "routes_attendance", "routes_print", "routes_images",
              "routes_settings", "routes_catalog", "routes_composition", "routes_delegation", "routes_ws"):
    include_optional(_name)
