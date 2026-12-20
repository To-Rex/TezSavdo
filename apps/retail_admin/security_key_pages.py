"""Retail admin — Kompaniya o‘chirish va xavfsizlik kalitlari (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/companies/{company_id}/delete", response_class=HTMLResponse)
async def company_delete_page(
    company_id: int,
    request: Request,
    user: User = Depends(get_admin_user),
):
    """Kompaniyani butunlay o'chirish — avval nima o'chishini ko'rsatadi (baza, hajmi, qatorlar), tasdiq so'raydi."""
    t, refused = await _company_delete_guard(company_id, user)
    if refused is not None:
        return refused
    async with tenancy.tenant_session(company_id) as ts:
        company = (await ts.execute(select(Company).where(Company.id == company_id))).scalar_one_or_none()
        if company is None:
            return _redirect("/companies", err="Kompaniya topilmadi")
        preview = await company_reset.preview_company_reset(ts)
        branches = (await ts.execute(select(func.count(Branch.id)).where(Branch.deleted_at.is_(None)))).scalar() or 0
    size = await tenancy.tenant_database_size(t)
    return _render(request, "company_delete.html", user,
                   company=company, tenant=t, db_name=t.db_name, preview=preview, branches=branches,
                   size_mb=(round(size / 1048576, 1) if size is not None else None),
                   labels={x: company_reset.label_of(x) for x in company_reset.full_tables()},
                   tables=company_reset.full_tables(),
                   backup_ok=company_reset.backup_available(),
                   selected_here=request.cookies.get(ADMIN_TENANT_COOKIE, "") == str(company_id))

@router.post("/companies/{company_id}/delete")
async def company_delete_apply(
    company_id: int,
    request: Request,
    confirm_name: str = Form(""),
    password: str = Form(""),
    user: User = Depends(get_admin_user),
):
    """O'chirishning o'zi: nom aynan yozilgan va SUPERADMIN paroli to'g'ri bo'lsa — pg_dump bo'lsa avval to'liq
    nusxa (olinmasa o'chirish BOSHLANMAYDI), keyin `tenancy.delete_tenant`: markaziy indekslar, kesh, baza.
    Boshqa kompaniyalarga tegilmaydi. Natija dastur logida va markaziy yozuvning izohida."""
    t, refused = await _company_delete_guard(company_id, user)
    if refused is not None:
        return refused
    async with tenancy.tenant_session(company_id) as ts:
        company = (await ts.execute(select(Company).where(Company.id == company_id))).scalar_one_or_none()
        if company is None:
            return _redirect("/companies", err="Kompaniya topilmadi")
        name = (company.name or "").strip()
    if confirm_name.strip() != name:
        return _redirect(f"/companies/{company_id}/delete", err="Tasdiqlash uchun kompaniya nomi aynan yozilishi kerak")
    if not await _verify_superadmin_password(user, password):
        return _redirect(f"/companies/{company_id}/delete", err="SUPERADMIN paroli noto'g'ri")
    backup = None
    if company_reset.backup_available():
        try:
            backup = await company_reset.dump_tenant_database(t, "before_delete")
        except Exception as e:  # noqa: BLE001 — nusxa olinmasa o'chirish BOSHLANMAYDI
            return _redirect(f"/companies/{company_id}/delete", err=f"Zaxira nusxa olinmadi, o'chirish bekor: {str(e)[:150]}")
    try:
        result = await tenancy.delete_tenant(
            company_id, deleted_by=user.username,
            note=f"«{name}»" + (f", nusxa {os.path.basename(backup)}" if backup else ", nusxasiz (pg_dump yo'q)"))
    except Exception as e:  # noqa: BLE001
        return _redirect(f"/companies/{company_id}/delete", err=f"O'chirilmadi: {str(e)[:200]}")
    await company_reset.after_delete_cleanup(company_id)
    msg = (f"Kompaniya «{name}» o'chirildi: baza {result['db_name']} "
           + ("o'chirildi" if result["dropped"] else "serverda topilmadi")
           + f", login indeksidan {result['index_rows']} ta yozuv"
           + (f"; nusxa: {os.path.basename(backup)}" if backup else "; nusxa olinmadi (pg_dump yo'q)"))
    if request.cookies.get(ADMIN_TENANT_COOKIE, "") == str(company_id):
        # o'chirilgan kompaniya tanlangan edi — tanlov bekor, «Kompaniyalar» ro'yxatiga
        resp = _redirect("/companies", msg=msg)
        resp.delete_cookie(ADMIN_TENANT_COOKIE)
        return resp
    return _redirect("/companies", msg=msg)

@router.post("/companies/{company_id}/security-key")
async def security_key_create(
    company_id: int,
    key: str = Form(...),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/companies", err="Faqat SUPERADMIN")
    # Har kompaniya o'z bazasida: kalit tanlangan kompaniyaga emas, aynan shu kompaniyaning bazasiga yoziladi
    async with _company_db(company_id, session) as s:
        exists = (await s.execute(
            select(SecurityKey).where(SecurityKey.company_id == company_id))).scalar_one_or_none()
        if exists:
            exists.key = key.strip()
        else:
            s.add(SecurityKey(company_id=company_id, key=key.strip()))
        await s.commit()
    return _redirect("/companies", msg="Kalit saqlandi")

@router.post("/security-keys/{key_id}/delete")
async def security_key_delete(
    key_id: int,
    company_id: Optional[int] = Form(None),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/companies", err="Faqat SUPERADMIN")
    async with _company_db(company_id, session) as s:
        row = (await s.execute(select(SecurityKey).where(SecurityKey.id == key_id))).scalar_one_or_none()
        if row:
            await s.delete(row)
            await s.commit()
    return _redirect("/companies", msg="Kalit o'chirildi")

__all__ = ['company_delete_page', 'company_delete_apply', 'security_key_create', 'security_key_delete']
