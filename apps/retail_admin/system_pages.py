"""Retail admin — Tizim holati (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/system", response_class=HTMLResponse)
async def system_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/", err="Tizim holati faqat SUPERADMIN uchun")
    sys_info, db_info, sys_err = None, None, None
    try:
        sys_info = await get_system_info()
    except Exception as e:
        sys_err = str(e)[:200]
    try:
        db_info = await get_database_info(session)
    except Exception as e:
        sys_err = (sys_err or "") + " | DB: " + str(e)[:200]
    return _render(request, "system.html", user,
                   sys=sys_info, db=db_info, sys_err=sys_err)

__all__ = ['system_page']
