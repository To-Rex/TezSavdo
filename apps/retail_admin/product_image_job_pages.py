"""Retail admin — «Rasmlarni ommaviy topish»: rasmsiz tovarlarga Open Food Facts oilasidan rasm qidirish vazifalari;
ixtiyoriy — shtrix-kod bo'yicha topilmaganini NOM bo'yicha qidirish (`image_search`, topilgani tasdiq kutadi).

Bo'lim `products` (yo'l `/retail-admin/products/image-jobs…`) — ko'rish/yozish huquqi tovarlar bo'limi bilan bir xil.
Fon ish `apps/product/image_jobs.py` da; bu yerda faqat sahifalar: boshlash formasi, vazifalar ro'yxati, tafsilot
(progress JSON bilan yangilanadi), REVIEW rejimida tanlab qo'yish, bekor qilish, davom ettirish.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Form, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.product import image_jobs, image_pool, image_search, off_index, web_images
from apps.product.models import Category, Product, ProductImageJob, ProductImageJobItem
from apps.retail_admin.di import can_view, can_write, get_admin_user
from apps.retail_admin.routes import _cid, _page, _qs, _redirect, _render, _scope_by_company
from apps.user.models import User, UserType
from config import tenancy
from config.database import get_async_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)

PER_PAGE = 60
STATUS_LABELS = {"QUEUED": "Navbatda", "RUNNING": "Ketmoqda", "REVIEW": "Ko‘rib chiqish", "DONE": "Tugadi",
                 "CANCELLED": "Bekor qilingan", "FAILED": "Xato", "STALE": "To‘xtab qolgan"}
ITEM_LABELS = {"PENDING": "Navbatda", "FOUND": "Topildi", "APPLIED": "Qo‘yildi", "NOT_FOUND": "Topilmadi",
               "SKIPPED": "O‘tkazildi", "ERROR": "Xato"}
MODE_LABELS = {"AUTO": "Avtomatik qo‘yish", "REVIEW": "Ko‘rib chiqish bilan"}


def _is_super(user: User) -> bool:
    return user.user_type == UserType.SUPERADMIN


def _base_view(st: dict) -> dict:
    """Mahalliy rasm bazasi holati — sahifa va JSON uchun (sanalar matn ko'rinishida)."""
    fmt = lambda d: d.strftime("%d.%m.%Y %H:%M") if d else ""   # noqa: E731
    return {"status": st["status"], "ready": st["ready"], "running": st["running"], "stale": st["stale"], "rows": st["rows"],
            "loaded": st["loaded"], "percent": st["percent"], "message": st["message"], "started_by": st["started_by"],
            "mb_done": round(st["bytes_done"] / 1048576), "mb_total": round(st["bytes_total"] / 1048576),
            "started_at": fmt(st["started_at"]), "finished_at": fmt(st["finished_at"])}


def _web_view(cfg: dict) -> dict:
    """Internet qidiruvi holati — sahifa uchun (kalitning o'zi chiqmaydi)."""
    fmt = lambda d: d.strftime("%d.%m.%Y %H:%M") if d else ""   # noqa: E731
    return {"enabled": cfg["enabled"], "provider": cfg["provider"], "provider_name": cfg["provider_name"], "hint": cfg["hint"],
            "source": cfg["source"], "configured": cfg["configured"], "daily_limit": cfg["daily_limit"],
            "used_today": cfg["used_today"], "left": cfg["left"], "total_used": cfg["total_used"],
            "last_ok_at": fmt(cfg["last_ok_at"]), "last_error": cfg["last_error"], "last_error_at": fmt(cfg["last_error_at"]),
            "providers": web_images.PROVIDERS}


async def _pool_view(session: AsyncSession, user: User, tid: int | None) -> dict:
    """«Platforma rasmlari» kartasi: boshqalar ulashgan rasmlar, shu kompaniyaga mos kelganlari, ulashish holati."""
    view = {"others": 0, "mine": 0, "matches": 0, "sharing": True, "synced_at": "", "message": "", "tenants": 0}
    try:
        st = await image_pool.stats(tid)
        view.update(others=st["others"], mine=st["mine"], tenants=st["tenants"], message=st["message"],
                    synced_at=st["synced_at"].strftime("%d.%m.%Y %H:%M") if st["synced_at"] else "")
        if tid is not None:
            view["sharing"] = await image_pool.sharing(tid)
            if st["others"]:
                view["matches"] = len(await image_jobs.pool_matches(session, tid, _cid(user)))
    except Exception:  # noqa: BLE001 — indeks hali yo'q / baza band: karta bo'sh ko'rinadi
        pass
    return view


def _jobs_query(user: User):
    q = select(ProductImageJob).order_by(ProductImageJob.id.desc())
    if _cid(user) is not None:
        q = q.where(ProductImageJob.company_id == _cid(user))
    return q


async def _job_for(session: AsyncSession, user: User, job_id: int) -> ProductImageJob | None:
    return (await session.execute(_jobs_query(user).where(ProductImageJob.id == job_id))).scalars().first()


def _view_status(job: ProductImageJob, tid: int | None) -> str:
    return "STALE" if tid is not None and image_jobs.is_stale(job, tid) else job.status


def _progress(job: ProductImageJob, tid: int | None) -> dict:
    pct = round(job.processed * 100 / job.total, 1) if job.total else 0
    return {"id": job.id, "status": _view_status(job, tid), "status_label": STATUS_LABELS.get(_view_status(job, tid), job.status),
            "mode": job.mode, "total": job.total, "processed": job.processed, "found": job.found, "applied": job.applied,
            "not_found": job.not_found, "errors": job.errors, "percent": pct, "name_search": image_jobs.uses_names(job),
            "running": job.status in image_jobs.ACTIVE and not image_jobs.is_stale(job, tid) if tid is not None else job.status in image_jobs.ACTIVE,
            "message": job.message or "", "finished_at": job.finished_at.isoformat() if job.finished_at else None}


@router.get("/products/image-jobs", response_class=HTMLResponse)
async def image_jobs_page(
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    tid = tenancy.current_tenant_id()
    jobs = (await session.execute(_jobs_query(user).limit(30))).scalars().all()
    categories = (await session.execute(
        _scope_by_company(select(Category).where(Category.deleted_at.is_(None)), Category, user).order_by(Category.name))).scalars().all()
    without = await image_jobs.count_candidates(session, _cid(user))
    no_image_total = int(await session.scalar(select(func.count()).select_from(
        _scope_by_company(select(Product.id).where(Product.deleted_at.is_(None), Product.image_updated_at.is_(None)), Product, user).subquery())) or 0)
    active = await image_jobs.active_job(session, _cid(user))
    with_names = await image_jobs.count_candidates(session, _cid(user), with_names=True)
    pool = await _pool_view(session, user, tid)
    return _render(request, "product_image_jobs.html", user, jobs=jobs, categories=categories, without=without,
                   no_image_total=no_image_total, no_barcode=max(0, no_image_total - without), active=active,
                   with_names=with_names, uses_names=image_jobs.uses_names, pool=pool, pool_only_job=image_jobs.pool_only,
                   web=(web := _web_view(await web_images.config(force=True))), web_search=web["enabled"],
                   web_dlg=request.query_params.get("dlg") == "web",
                   web_err=request.query_params.get("err", "") if request.query_params.get("dlg") == "web" else "",
                   base=_base_view(await off_index.status(force=True)), is_super=_is_super(user),
                   base_size_hint=off_index.SIZE_HINT, base_time_hint=off_index.TIME_HINT,
                   status_labels=STATUS_LABELS, mode_labels=MODE_LABELS, view_status=lambda j: _view_status(j, tid))


# ---------- mahalliy rasm bazasi (yuklash — faqat SUPERADMIN; `{job_id}` yo'llaridan OLDIN) ----------
@router.get("/products/image-jobs/base/status")
async def image_base_status(user: User = Depends(get_admin_user)):
    return JSONResponse(_base_view(await off_index.status(force=True)))


@router.post("/products/image-jobs/base/load")
async def image_base_load(user: User = Depends(get_admin_user)):
    """Open Food Facts oilasining rasmiy eksportini yuklab mahalliy rasm bazasini qurish/yangilash — alohida jarayonda."""
    if not _is_super(user):
        return _redirect("/products/image-jobs", err="Rasm bazasini faqat SUPERADMIN yuklaydi")
    try:
        await off_index.start(user.username or f"user:{user.id}")
    except ValueError as e:
        return _redirect("/products/image-jobs", err=str(e))
    return _redirect("/products/image-jobs", msg="Rasm bazasi yuklanmoqda — bu bir necha daqiqa oladi, sahifa o'zi yangilanadi. "
                                                 "Tugaguncha qidiruv avvalgidek ishlayveradi")


@router.post("/products/image-jobs/base/cancel")
async def image_base_cancel(user: User = Depends(get_admin_user)):
    if not _is_super(user):
        return _redirect("/products/image-jobs", err="Rasm bazasini faqat SUPERADMIN boshqaradi")
    await off_index.request_cancel()
    return _redirect("/products/image-jobs", msg="Yuklash to'xtatilmoqda — avvalgi baza (bo'lsa) o'zgarmaydi")


# ---------- platforma rasmlari (boshqa kompaniyalar shu shtrix-kodga yuklagan rasm) ----------
@router.get("/products/pool-image/{pool_id}/{size}")
async def pool_image(pool_id: int, size: str, user: User = Depends(get_admin_user)):
    """Platformadagi nomzod rasmi (admin ko'rishi uchun). Manzilda manba kompaniya ko'rinmaydi."""
    if not can_view(user, "products"):
        return Response(status_code=403)
    data = await image_pool.fetch(pool_id, size)
    if data is None:
        return Response(status_code=404)
    return Response(content=data, media_type="image/webp", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/products/image-jobs/pool/start")
async def image_pool_start(mode: str = Form("REVIEW"), session: AsyncSession = Depends(get_async_session),
                           user: User = Depends(get_admin_user)):
    """Faqat platforma rasmlaridan to'ldirish: vazifaga mos rasmi bor tovarlargina kiradi (tarmoqsiz, tez)."""
    if not can_write(user, "products"):
        return _redirect("/products/image-jobs", err="Yozish huquqi yo'q")
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect("/products/image-jobs", err="Kompaniya aniqlanmadi — yuqoridagi menyudan kompaniyani tanlang")
    try:
        job = await image_jobs.start(session, tenant_id=tid, company_id=_cid(user), mode=mode if isinstance(mode, str) else "REVIEW",
                                     category_id=None, created_by=user.username or f"user:{user.id}", pool_only=True)
    except ValueError as e:
        return _redirect("/products/image-jobs", err=str(e))
    return _redirect(f"/products/image-jobs/{job.id}", msg=f"Platforma rasmlari: {job.total} ta tovar, {MODE_LABELS[job.mode].lower()}")


@router.post("/products/image-jobs/pool/share")
async def image_pool_share(share: str = Form("1"), user: User = Depends(get_admin_user)):
    """Kompaniya o'z rasmlarini boshqalarga taklif qilishni yoqadi/o'chiradi (standart — yoqilgan)."""
    if not can_write(user, "products"):
        return _redirect("/products/image-jobs", err="Yozish huquqi yo'q")
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect("/products/image-jobs", err="Kompaniya aniqlanmadi — yuqoridagi menyudan kompaniyani tanlang")
    on = share == "1"
    await image_pool.set_sharing(tid, on, user.username or f"user:{user.id}")
    return _redirect("/products/image-jobs", msg="Rasmlaringiz boshqa do'konlarga taklif qilinadi" if on else
                     "Rasmlaringiz endi boshqa do'konlarga taklif qilinmaydi (siz platforma rasmlaridan foydalana olasiz)")


@router.post("/products/image-jobs/pool/sync")
async def image_pool_sync(user: User = Depends(get_admin_user)):
    """Indeksni hamma kompaniya bo'yicha qayta tenglashtirish — faqat SUPERADMIN."""
    if not _is_super(user):
        return _redirect("/products/image-jobs", err="Indeksni faqat SUPERADMIN yangilaydi")
    res = await image_pool.sync_all(force=True)
    if res["status"] == "BUSY":
        return _redirect("/products/image-jobs", err="Indeks hozir yangilanmoqda — biroz kuting")
    return _redirect("/products/image-jobs", msg=f"Platforma rasmlari indeksi yangilandi: {res['tenants']} kompaniya, {res['images']} ta yozuv"
                     + (f" (xato: {len(res.get('failed') or [])} kompaniya)" if res.get("failed") else ""))


# ---------- internet qidiruvi (sozlash — faqat SUPERADMIN) ----------
@router.post("/products/image-jobs/web/save")
async def image_web_save(provider: str = Form(""), api_key: str = Form(""), daily_limit: str = Form("0"),
                         user: User = Depends(get_admin_user)):
    """Internet rasm qidiruvi provayderi va kaliti. Kalit jonli so'rov bilan tekshiriladi; bo'sh qoldirilsa avvalgisi qoladi."""
    if not _is_super(user):
        return _redirect("/products/image-jobs", err="Internet qidiruvini faqat SUPERADMIN sozlaydi")
    limit = int(daily_limit) if isinstance(daily_limit, str) and daily_limit.strip().isdigit() else 0
    try:
        warning = await web_images.save(provider, api_key if isinstance(api_key, str) else "", limit, user.username or f"user:{user.id}")
    except ValueError as e:
        return _redirect("/products/image-jobs?dlg=web", err=str(e))
    name = web_images.PROVIDERS.get(provider, provider)
    if warning:
        return _redirect("/products/image-jobs", err=f"{name}: {warning}")
    return _redirect("/products/image-jobs", msg=f"Internet qidiruvi yoqildi: {name}. «Sinab ko'rish» bilan natijani tekshiring")


@router.post("/products/image-jobs/web/toggle")
async def image_web_toggle(enabled: str = Form("0"), user: User = Depends(get_admin_user)):
    if not _is_super(user):
        return _redirect("/products/image-jobs", err="Internet qidiruvini faqat SUPERADMIN boshqaradi")
    on = enabled == "1"
    try:
        await web_images.set_enabled(on, user.username or f"user:{user.id}")
    except ValueError as e:
        return _redirect("/products/image-jobs", err=str(e))
    return _redirect("/products/image-jobs", msg="Internet qidiruvi yoqildi" if on else "Internet qidiruvi o'chirildi — kalit saqlanib qoldi")


@router.post("/products/image-jobs/web/remove")
async def image_web_remove(user: User = Depends(get_admin_user)):
    if not _is_super(user):
        return _redirect("/products/image-jobs", err="Internet qidiruvini faqat SUPERADMIN boshqaradi")
    await web_images.remove(user.username or f"user:{user.id}")
    return _redirect("/products/image-jobs", msg="Kalit o'chirildi — internet qidiruvi o'chiq")


@router.get("/products/image-jobs/web/test")
async def image_web_test(q: str = Query(""), barcode: str = Query(""), user: User = Depends(get_admin_user)):
    """Sinov: bitta tovar nomi bo'yicha internet qidiruvi natijasi (so'rov hisobga yoziladi). Faqat SUPERADMIN."""
    if not _is_super(user):
        return JSONResponse({"error": "Faqat SUPERADMIN"}, status_code=403)
    q = (q if isinstance(q, str) else "").strip()
    if len(q) < 2:
        return JSONResponse({"error": "Tovar nomini yozing"}, status_code=400)
    cfg = await web_images.config(force=True)
    if not cfg["enabled"]:
        return JSONResponse({"error": "Internet qidiruvi yoqilmagan — avval kalit kiriting"}, status_code=400)
    out = await image_search.search(q, use=["web"], limit=12, barcodes=[barcode] if isinstance(barcode, str) and barcode.strip() else [])
    cfg = web_images.snapshot()
    return JSONResponse({"candidates": out["candidates"], "errors": out["errors"], "queries": out["queries"],
                         "used_today": cfg["used_today"], "left": cfg["left"], "provider": cfg["provider_name"]})


@router.post("/products/image-jobs/start")
async def image_jobs_start(
    mode: str = Form("REVIEW"),
    category_id: str = Form(""),
    name_search: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    if not can_write(user, "products"):
        return _redirect("/products/image-jobs", err="Yozish huquqi yo'q")
    tid = tenancy.current_tenant_id()
    if tid is None:
        return _redirect("/products/image-jobs", err="Kompaniya aniqlanmadi — yuqoridagi menyudan kompaniyani tanlang")
    cat = int(category_id) if category_id.strip().isdigit() else None
    try:
        by_name = isinstance(name_search, str) and name_search.strip().lower() in ("1", "on", "true", "yes")
        job = await image_jobs.start(session, tenant_id=tid, company_id=_cid(user), mode=mode, category_id=cat,
                                     created_by=user.username or f"user:{user.id}", name_search=by_name)
    except ValueError as e:
        return _redirect("/products/image-jobs", err=str(e))
    return _redirect(f"/products/image-jobs/{job.id}", msg=f"Vazifa boshlandi: {job.total} ta tovar, {MODE_LABELS[job.mode].lower()}"
                     + (", topilmasa nom bo'yicha ham qidiriladi" if by_name else ""))


@router.get("/products/image-jobs/{job_id}", response_class=HTMLResponse)
async def image_job_detail(
    job_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    tid = tenancy.current_tenant_id()
    job = await _job_for(session, user, job_id)
    if job is None:
        return _redirect("/products/image-jobs", err="Vazifa topilmadi")
    f = request.query_params.get("f", "")
    page = _page(request)
    q = select(ProductImageJobItem, Product).join(Product, Product.id == ProductImageJobItem.product_id).where(ProductImageJobItem.job_id == job.id)
    if f in ITEM_LABELS:
        q = q.where(ProductImageJobItem.status == f)
    elif f == "" and job.status == "REVIEW":
        q = q.where(ProductImageJobItem.status == "FOUND")
        f = "FOUND"
    order = {"FOUND": 0, "APPLIED": 1, "ERROR": 2, "PENDING": 3, "NOT_FOUND": 4, "SKIPPED": 5}
    rows = (await session.execute(q.order_by(ProductImageJobItem.id).offset((page - 1) * PER_PAGE).limit(PER_PAGE + 1))).all()
    counts = dict((await session.execute(select(ProductImageJobItem.status, func.count()).where(ProductImageJobItem.job_id == job.id)
                                         .group_by(ProductImageJobItem.status))).all())
    category = await session.get(Category, job.category_id) if job.category_id else None
    return _render(request, "product_image_job_detail.html", user, job=job, rows=rows[:PER_PAGE], has_next=len(rows) > PER_PAGE,
                   page=page, f=f, counts=counts, item_labels=ITEM_LABELS, status_labels=STATUS_LABELS, mode_labels=MODE_LABELS,
                   progress=_progress(job, tid), category=category, qs=_qs(request), order=order,
                   name_search=image_jobs.uses_names(job), pool_only=image_jobs.pool_only(job),
                   writable=can_write(user, "products"))


@router.get("/products/image-jobs/{job_id}/progress")
async def image_job_progress(
    job_id: int,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    job = await _job_for(session, user, job_id)
    if job is None:
        return JSONResponse({"error": "Vazifa topilmadi"}, status_code=404)
    return JSONResponse(_progress(job, tenancy.current_tenant_id()))


@router.post("/products/image-jobs/{job_id}/cancel")
async def image_job_cancel(job_id: int, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    if not can_write(user, "products"):
        return _redirect(f"/products/image-jobs/{job_id}", err="Yozish huquqi yo'q")
    job = await _job_for(session, user, job_id)
    if job is None:
        return _redirect("/products/image-jobs", err="Vazifa topilmadi")
    if job.status not in image_jobs.ACTIVE:
        return _redirect(f"/products/image-jobs/{job_id}", err="Vazifa allaqachon tugagan")
    await image_jobs.cancel(session, job)
    return _redirect(f"/products/image-jobs/{job_id}", msg="Vazifa bekor qilindi — qo'yilgan rasmlar saqlanib qoladi")


@router.post("/products/image-jobs/{job_id}/resume")
async def image_job_resume(job_id: int, session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    if not can_write(user, "products"):
        return _redirect(f"/products/image-jobs/{job_id}", err="Yozish huquqi yo'q")
    tid = tenancy.current_tenant_id()
    job = await _job_for(session, user, job_id)
    if job is None or tid is None:
        return _redirect("/products/image-jobs", err="Vazifa topilmadi")
    if not (image_jobs.is_stale(job, tid) or job.status in ("FAILED", "CANCELLED")):
        return _redirect(f"/products/image-jobs/{job_id}", err="Vazifa davom ettirishga muhtoj emas")
    if await image_jobs.active_job(session, _cid(user)) not in (None, job):
        return _redirect(f"/products/image-jobs/{job_id}", err="Boshqa vazifa ketmoqda")
    await image_jobs.resume(session, tid, job)
    return _redirect(f"/products/image-jobs/{job_id}", msg="Vazifa qolgan tovarlardan davom etmoqda")


@router.post("/products/image-jobs/{job_id}/apply")
async def image_job_apply(
    job_id: int,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """REVIEW: tanlangan (yoki hamma) topilgan rasmlarni qo'yish — fon; `item_<id>=on`, `pick_<id>=<indeks>`, `all=1`."""
    if not can_write(user, "products"):
        return _redirect(f"/products/image-jobs/{job_id}", err="Yozish huquqi yo'q")
    tid = tenancy.current_tenant_id()
    job = await _job_for(session, user, job_id)
    if job is None or tid is None:
        return _redirect("/products/image-jobs", err="Vazifa topilmadi")
    form = await request.form()
    all_found = form.get("all") == "1"
    ids = [int(k[5:]) for k in form.keys() if k.startswith("item_") and k[5:].isdigit()]
    choice = {int(k[5:]): int(v) for k, v in form.items() if k.startswith("pick_") and k[5:].isdigit() and str(v).isdigit()}
    if not all_found and not ids:
        return _redirect(f"/products/image-jobs/{job_id}", err="Qo'yish uchun tovar tanlanmadi")
    image_jobs.launch_apply(tid, job.id, None if all_found else ids, user.username or f"user:{user.id}", choice)
    return _redirect(f"/products/image-jobs/{job_id}", msg=("Hamma topilgan rasmlar" if all_found else f"{len(ids)} ta rasm") + " fonda qo'yilmoqda")


@router.post("/products/image-jobs/{job_id}/items/{item_id}/skip")
async def image_job_item_skip(job_id: int, item_id: int, next: str = Form(""),
                              session: AsyncSession = Depends(get_async_session), user: User = Depends(get_admin_user)):
    if not can_write(user, "products"):
        return _redirect(f"/products/image-jobs/{job_id}", err="Yozish huquqi yo'q")
    job = await _job_for(session, user, job_id)
    item = await session.get(ProductImageJobItem, item_id) if job else None
    if job is None or item is None or item.job_id != job.id:
        return _redirect(f"/products/image-jobs/{job_id}", err="Qator topilmadi")
    if item.status != "FOUND":
        return _redirect(f"/products/image-jobs/{job_id}", err="Faqat topilgan (hali qo'yilmagan) qator rad etiladi")
    await image_jobs.skip(session, item, user.username or f"user:{user.id}")
    back = next if next.startswith("/") and not next.startswith("//") else f"/products/image-jobs/{job_id}"
    return _redirect(back, msg="Rad etildi — tovar rasmsiz qoladi, qo'lda yuklash mumkin")
