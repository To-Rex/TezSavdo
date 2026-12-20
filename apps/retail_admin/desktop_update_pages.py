"""Retail admin — Desktop dasturlar yangilanishlari (router: `common.router`)."""
from __future__ import annotations

from apps.retail_admin.common import *  # noqa: F401,F403

@router.get("/desktop-updates", response_class=HTMLResponse)
async def desktop_updates_page(
    request: Request,
    session: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Har dastur o'z tab'ida: kassa (`?app=pos`, standart), MXManager (`?app=godex`) va MX Food (`?app=food`)."""
    app = _desktop_app(request.query_params.get("app"))
    show_deleted = request.query_params.get("deleted") == "1"
    query = (select(DesktopAppVersion).where(DesktopAppVersion.app == app)
             .order_by(DesktopAppVersion.id.desc()).limit(200))
    if not show_deleted:
        query = query.where(DesktopAppVersion.deleted_at.is_(None))
    releases = (await session.execute(query)).scalars().all()
    active = [r for r in releases if r.deleted_at is None]
    latest = active[0] if active else None
    deleted_count = (await session.execute(
        select(func.count(DesktopAppVersion.id))
        .where(DesktopAppVersion.deleted_at.isnot(None), DesktopAppVersion.app == app)
    )).scalar() or 0
    # Tab sarlavhalarida har dasturning joriy versiyasi
    current: dict[str, str | None] = {}
    for kind in APP_KINDS:
        current[kind] = (await session.execute(
            select(DesktopAppVersion.version)
            .where(DesktopAppVersion.app == kind, DesktopAppVersion.deleted_at.is_(None))
            .order_by(DesktopAppVersion.id.desc()).limit(1))).scalar_one_or_none()
    return _render(
        request, "desktop_updates.html", user,
        releases=releases, latest=latest,
        show_deleted=show_deleted, deleted_count=deleted_count,
        url_mode=os.getenv("UPDATES_URL_MODE", "proxy"),
        app=app, app_title=APP_TITLES.get(app, app), tabs=DESKTOP_APP_TABS, current=current,
        tab=next((t for t in DESKTOP_APP_TABS if t["key"] == app), DESKTOP_APP_TABS[0]),
    )

@router.get("/desktop-updates/{release_id}/download")
async def desktop_update_download(
    release_id: int,
    session: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Relizning ZIP faylini panelдан yuklab olish (o'chirilganini ham)."""
    release = (await session.execute(
        select(DesktopAppVersion).where(DesktopAppVersion.id == release_id)
    )).scalar_one_or_none()
    if not release:
        return _redirect("/desktop-updates", err="Reliz topilmadi")
    back = _desktop_back(release.app)
    try:
        stat = await run_in_threadpool(minio_storage.get_object_stat, release.object_key)
    except Exception as e:
        return _redirect(back, err=f"MinIO xatosi: {str(e)[:120]}")
    if stat is None:
        return _redirect(back, err="Fayl omborda topilmadi")
    headers = {"Content-Disposition": f'attachment; filename="{_desktop_file(release)}"'}
    if isinstance(stat.get("size"), int) and stat["size"] > 0:
        headers["Content-Length"] = str(stat["size"])
    return StreamingResponse(
        minio_storage.stream_object(release.object_key),
        media_type="application/zip",
        headers=headers,
    )

@router.post("/desktop-updates/{release_id}/delete")
async def desktop_update_delete(
    release_id: int,
    session: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Relizni ro'yxatdan olib qo'yish. Yumshoq o'chirish: yozuv saqlanadi,
    ZIP esa MinIO'da arxiv papkasiga ko'chiriladi — shunda o'sha versiyani
    qayta yuklash mumkin bo'ladi, eski fayl ham yo'qolmaydi."""
    if not is_superadmin(user):
        return _redirect("/desktop-updates", err="Faqat SUPERADMIN o'chira oladi")
    release = (await session.execute(
        select(DesktopAppVersion).where(DesktopAppVersion.id == release_id)
    )).scalar_one_or_none()
    if not release:
        return _redirect("/desktop-updates", err="Reliz topilmadi")
    back = _desktop_back(release.app)
    if release.deleted_at is not None:
        return _redirect(back, err="Bu reliz allaqachon olib qo'yilgan")

    # Bir xil faylga ishora qiluvchi boshqa aktiv reliz bo'lsa (qayta joriy
    # qilingan nusxa) — faylni ko'chirmaymiz, aks holda o'sha reliz buziladi
    shared = (await session.execute(
        select(func.count(DesktopAppVersion.id)).where(
            DesktopAppVersion.object_key == release.object_key,
            DesktopAppVersion.id != release.id,
            DesktopAppVersion.deleted_at.is_(None),
        )
    )).scalar() or 0

    moved = False
    if not shared:
        archive_key = f"{DESKTOP_ARCHIVE_PREFIX}{'app' if release.app == APP_POS else release.app}-{release.version}-{release.id}.zip"
        try:
            moved = await run_in_threadpool(minio_storage.move_object, release.object_key, archive_key)
        except Exception as e:
            return _redirect(back, err=f"MinIO xatosi: {str(e)[:120]}")
        if moved:
            release.object_key = archive_key

    release.deleted_at = datetime.now()
    await session.commit()
    where = "arxivga ko'chirildi" if moved else "fayl o'z joyida qoldi"
    return _redirect(
        back,
        msg=f"{release.version} ro'yxatdan olindi ({where})",
    )

@router.post("/desktop-updates/{release_id}/restore")
async def desktop_update_restore(
    release_id: int,
    session: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/desktop-updates", err="Faqat SUPERADMIN tiklay oladi")
    release = (await session.execute(
        select(DesktopAppVersion).where(DesktopAppVersion.id == release_id)
    )).scalar_one_or_none()
    if not release:
        return _redirect("/desktop-updates", err="Reliz topilmadi")
    back = _desktop_back(release.app)
    if release.deleted_at is None:
        return _redirect(back, err="Bu reliz allaqachon aktiv")

    # O'shandan keyin xuddi shu raqam bilan yangi reliz yuklangan bo'lishi
    # mumkin — ikkitasi bir vaqtda aktiv bo'la olmaydi
    clash = (await session.execute(
        select(DesktopAppVersion).where(
            DesktopAppVersion.app == release.app,
            DesktopAppVersion.version == release.version,
            DesktopAppVersion.deleted_at.is_(None),
        )
    )).scalar_one_or_none()
    if clash is not None:
        return _redirect(
            back,
            err=f"{release.version} versiyasi qayta yuklangan — avval uni olib qo'ying",
        )

    # Faylni arxivdan asosiy papkaga qaytaramiz
    if release.object_key.startswith(DESKTOP_ARCHIVE_PREFIX):
        active_key = _desktop_key(release.app, release.version)
        try:
            if await run_in_threadpool(minio_storage.move_object, release.object_key, active_key):
                release.object_key = active_key
        except Exception as e:
            return _redirect(back, err=f"MinIO xatosi: {str(e)[:120]}")

    release.deleted_at = None
    await session.commit()
    return _redirect(back, msg=f"{release.version} tiklandi")

@router.post("/desktop-updates/upload")
async def desktop_update_upload(
    version: str = Form(...),
    notes: str = Form(""),
    mandatory: str = Form(""),
    app: str = Form("pos"),
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    app = _desktop_app(app)
    back = _desktop_back(app)
    if not is_superadmin(user):
        return _redirect(back, err="Faqat SUPERADMIN reliz chiqara oladi")
    version = version.strip()
    if not version:
        return _redirect(back, err="Versiya kiritilmadi")
    # Faqat shu dasturning AKTIV relizlari orasida takrorlanmasin — olib
    # qo'yilgan raqamni qayta yuklash mumkin (eski yozuv tarixda qoladi)
    if (await session.execute(
            select(DesktopAppVersion).where(
                DesktopAppVersion.app == app,
                DesktopAppVersion.version == version,
                DesktopAppVersion.deleted_at.is_(None),
            )
    )).scalar_one_or_none():
        return _redirect(back, err=f"'{version}' versiyasi allaqachon mavjud")

    content = await file.read()
    if not content.startswith(b"PK\x03\x04"):
        return _redirect(back, err="Fayl ZIP arxiv emas")

    object_key = _desktop_key(app, version)
    try:
        await run_in_threadpool(minio_storage.upload_bytes, object_key, content, content_type="application/zip")
    except Exception as e:
        return _redirect(back, err=f"MinIO xatosi: {str(e)[:120]}")

    from apps.desktop_update.routes import checksum_of
    digest, size = checksum_of(content)
    session.add(DesktopAppVersion(
        app=app,
        version=version,
        object_key=object_key,
        notes=notes.strip() or None,
        mandatory=bool(mandatory),
        sha256=digest,
        size_bytes=size,
    ))
    await session.commit()
    size_mb = len(content) / 1024 / 1024
    return _redirect(back, msg=f"{APP_TITLES.get(app, app)} {version} yuklandi ({size_mb:.1f} MB)")

@router.post("/desktop-updates/{release_id}/update")
async def desktop_update_edit(
    release_id: int,
    notes: str = Form(""),
    mandatory: str = Form(""),
    session: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    if not is_superadmin(user):
        return _redirect("/desktop-updates", err="Faqat SUPERADMIN o'zgartira oladi")
    release = (await session.execute(
        select(DesktopAppVersion).where(DesktopAppVersion.id == release_id)
    )).scalar_one_or_none()
    if not release:
        return _redirect("/desktop-updates", err="Reliz topilmadi")
    release.notes = notes.strip() or None
    release.mandatory = bool(mandatory)
    await session.commit()
    return _redirect(_desktop_back(release.app), msg="Saqlandi")

@router.post("/desktop-updates/{release_id}/republish")
async def desktop_update_republish(
    release_id: int,
    session: AsyncSession = Depends(get_control_session),
    user: User = Depends(get_admin_user),
):
    """Eski relizni yana joriy qilish (rollback) — yozuv o'chirilmaydi,
    o'sha ZIP yangi reliz sifatida ro'yxat boshiga qo'yiladi."""
    if not is_superadmin(user):
        return _redirect("/desktop-updates", err="Faqat SUPERADMIN qayta chiqara oladi")
    release = (await session.execute(
        select(DesktopAppVersion).where(DesktopAppVersion.id == release_id)
    )).scalar_one_or_none()
    if not release:
        return _redirect("/desktop-updates", err="Reliz topilmadi")

    base = release.version.split("+re")[0]
    suffix = 1
    while (await session.execute(select(DesktopAppVersion).where(
            DesktopAppVersion.app == release.app,
            DesktopAppVersion.version == f"{base}+re{suffix}"))).scalar_one_or_none():
        suffix += 1
    session.add(DesktopAppVersion(
        app=release.app,
        version=f"{base}+re{suffix}",
        object_key=release.object_key,
        notes=release.notes,
        mandatory=release.mandatory,
        sha256=release.sha256,              # o'sha fayl — yig'indi va hajm ham o'sha
        size_bytes=release.size_bytes,
    ))
    await session.commit()
    return _redirect(_desktop_back(release.app), msg=f"{base} qayta joriy qilindi")

__all__ = ['desktop_updates_page', 'desktop_update_download', 'desktop_update_delete', 'desktop_update_restore', 'desktop_update_upload', 'desktop_update_edit', 'desktop_update_republish']
