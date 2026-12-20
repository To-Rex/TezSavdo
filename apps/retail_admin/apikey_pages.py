"""Retail admin — API kalitlar (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/api-keys", response_class=HTMLResponse)
async def api_keys_page(
    request: Request,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    ctx = await _api_keys_context(control, user)
    return _render(request, "api_keys.html", user, now=datetime.now(),
                   msg=request.query_params.get("msg"),
                   err=request.query_params.get("err"), **ctx)

@router.post("/api-keys/create")
async def api_keys_create(
    request: Request,
    name: str = Form(...),
    company_id: str = Form(""),
    expires_days: str = Form(""),
    sandbox: str = Form(""),
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/api-keys", err=READONLY_ERR)
    # Kalit yuqorida tanlangan kompaniyaga yaratiladi; SUPERADMIN global rejimda
    # (kompaniya tanlanmagan) — avvalgidek formadagi kompaniya
    cid = _api_keys_scope(user)
    if cid is None and is_superadmin(user):
        cid = int(company_id) if company_id.isdigit() else None
    if cid is None:
        return _redirect("/api-keys", err="Kompaniya tanlang (yuqoridagi menyudan)")
    if not name.strip():
        return _redirect("/api-keys", err="Nomi majburiy")
    expires = None
    if expires_days.strip().isdigit() and int(expires_days) > 0:
        expires = datetime.now() + timedelta(days=int(expires_days))
    key, raw = await apikey_service.create_key(
        control, name=name, company_id=cid, expires_at=expires, created_by=user.username, sandbox=bool(sandbox))
    return _redirect("/api-keys",
                     msg=(f"Sinov kaliti yaratildi ({key.prefix}…) — u hech narsani o'zgartira olmaydi" if sandbox else
                          f"Kalit yaratildi ({key.prefix}…) — ro'yxatdagi «Nusxalash» bilan oling"))

@router.post("/api-keys/{key_id}/reveal")
async def api_keys_reveal(
    key_id: int,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Kalitni ochib beradi (nusxalash uchun) — shifrlangan nusxadan."""
    if not can_write(user):
        return JSONResponse({"detail": READONLY_ERR}, status_code=403)
    key = await control.get(ApiKey, key_id)
    if key is None or (not is_superadmin(user) and key.company_id != user.company_id):
        return JSONResponse({"detail": "Kalit topilmadi"}, status_code=404)
    raw = apikey_service.reveal_key(key)
    if raw is None:
        return JSONResponse(
            {"detail": "Bu kalitni ko'rsatib bo'lmaydi (eski yozuv) — «Almashtirish» bilan yangilang"},
            status_code=400)
    return {"api_key": raw}

@router.post("/api-keys/{key_id}/rotate")
async def api_keys_rotate(
    key_id: int,
    request: Request,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/api-keys", err=READONLY_ERR)
    key = await control.get(ApiKey, key_id)
    if key is None or (not is_superadmin(user) and key.company_id != user.company_id):
        return _redirect("/api-keys", err="Kalit topilmadi")
    new_key, raw = await apikey_service.create_key(
        control, name=key.name, company_id=key.company_id,
        expires_at=key.expires_at, created_by=user.username)
    key.status = "BLOCKED"
    await control.commit()
    return _redirect("/api-keys",
                     msg=f"Yangi kalit yaratildi ({new_key.prefix}…), eskisi ({key.prefix}…) bloklandi — ro'yxatdan nusxalab oling")

@router.post("/api-keys/{key_id}/block")
async def api_keys_block(
    key_id: int,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/api-keys", err=READONLY_ERR)
    key = await control.get(ApiKey, key_id)
    if key is None or (not is_superadmin(user) and key.company_id != user.company_id):
        return _redirect("/api-keys", err="Kalit topilmadi")
    key.status = "BLOCKED"
    await control.commit()
    return _redirect("/api-keys", msg=f"Kalit {key.prefix}… bloklandi — eski tokenlar darhol ishlamaydi")

@router.post("/api-keys/{key_id}/delete")
async def api_keys_delete(
    key_id: int,
    control: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user):
        return _redirect("/api-keys", err=READONLY_ERR)
    key = await control.get(ApiKey, key_id)
    if key is None or (not is_superadmin(user) and key.company_id != user.company_id):
        return _redirect("/api-keys", err="Kalit topilmadi")
    await control.delete(key)
    await control.commit()
    return _redirect("/api-keys", msg="Kalit o'chirildi")

__all__ = ['api_keys_page', 'api_keys_create', 'api_keys_reveal', 'api_keys_rotate', 'api_keys_block', 'api_keys_delete']
