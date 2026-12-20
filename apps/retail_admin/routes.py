"""Retail admin panel — `/retail-admin` (Jinja2 SSR), kichik router modullari yig‘indisi.

Barcha route'lar `apps/retail_admin/common.py` dagi bitta `router` ga qo‘shiladi; bo‘limlar
o‘z modullarida (product_pages, sale_pages, customer_pages, warehouse_pages va h.k.).
Mavjud importlar (`from apps.retail_admin.routes import _render, product_detail, router …`)
o‘zgarishsiz ishlaydi — bu fayl ularni qayta eksport qiladi.
"""
from __future__ import annotations

import sys as _sys
import types as _types

from apps.retail_admin import common as _common
from apps.retail_admin.common import *  # noqa: F401,F403
from apps.retail_admin.admin_auth_pages import *  # noqa: F401,F403
from apps.retail_admin.dashboard_pages import *  # noqa: F401,F403
from apps.retail_admin.company_pages import *  # noqa: F401,F403
from apps.retail_admin.branch_pages import *  # noqa: F401,F403
from apps.retail_admin.user_pages import *  # noqa: F401,F403
from apps.retail_admin.product_pages import *  # noqa: F401,F403
from apps.retail_admin.catalog_pages import *  # noqa: F401,F403
from apps.retail_admin.warehouse_pages import *  # noqa: F401,F403
from apps.retail_admin.customer_pages import *  # noqa: F401,F403
from apps.retail_admin.customer_order_pages import *  # noqa: F401,F403
from apps.retail_admin.cashback_pages import *  # noqa: F401,F403
from apps.retail_admin.apikey_pages import *  # noqa: F401,F403
from apps.retail_admin.promotion_pages import *  # noqa: F401,F403
from apps.retail_admin.sale_pages import *  # noqa: F401,F403
from apps.retail_admin.cart_removal_pages import *  # noqa: F401,F403
from apps.retail_admin.cashbox_pages import *  # noqa: F401,F403
from apps.retail_admin.fiscal_pages import *  # noqa: F401,F403
from apps.retail_admin.sync_pages import *  # noqa: F401,F403
from apps.retail_admin.user_detail_pages import *  # noqa: F401,F403
from apps.retail_admin.session_device_pages import *  # noqa: F401,F403
from apps.retail_admin.notification_pages import *  # noqa: F401,F403
from apps.retail_admin.api_log_pages import *  # noqa: F401,F403
from apps.retail_admin.desktop_update_pages import *  # noqa: F401,F403
from apps.retail_admin.mobile_app_pages import *  # noqa: F401,F403
from apps.retail_admin.security_key_pages import *  # noqa: F401,F403
from apps.retail_admin.system_pages import *  # noqa: F401,F403
from apps.retail_admin.admin_update_pages import *  # noqa: F401,F403
from apps.retail_admin.station_pages import *  # noqa: F401,F403
from apps.retail_admin.api_docs_pages import *  # noqa: F401,F403
from apps.retail_admin.stock_analysis_pages import *  # noqa: F401,F403

__all__ = [name for name in list(globals()) if not name.startswith("__")]

# Eski testlar/kod `routes.PER_PAGE = ...`, `patch.object(routes, "authenticate_any", ...)` kabi
# monkeypatch qiladi — o'zgaruvchan umumiy sozlamalar `common` ga ham yozilsin (xatti-harakat o'zgarmasin).
class _RoutesModule(_types.ModuleType):
    def __setattr__(self, name, value):
        if hasattr(_common, name):
            setattr(_common, name, value)
        super().__setattr__(name, value)


_sys.modules[__name__].__class__ = _RoutesModule
