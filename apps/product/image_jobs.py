"""Rasmsiz tovarlarga ommaviy rasm topish — fon vazifa (admin «Tovarlar» → «Rasmlarni ommaviy topish»).

Qanday ishlaydi:
- `start()` vazifani va qatorlarini (rasmsiz, o'chirilmagan, shtrix-kodli tovarlar; ixtiyoriy kategoriya) yozadi va
  `run()` ni fon task sifatida ishga tushiradi (`config.tasks.spawn`). Bitta kompaniyada bir vaqtda bitta faol vazifa.
- `run()` qatorlarni ketma-ket (kichik parallellik — `CONCURRENCY`) qayta ishlaydi: `image_lookup.lookup` → AUTO
  rejimida topilgan rasm darhol `images.save_product_image` bilan qo'yiladi, REVIEW rejimida nomzod saqlanadi.
  Har qator ALOHIDA qisqa tranzaksiyada (sessiya qator uchun ochiladi va yopiladi) — uzun tranzaksiya, qulf yo'q;
  qatorlar orasida pauza (`PAUSE_SECONDS`) — tashqi manba limiti va serverga yuk kam. Har `HEARTBEAT_EVERY` qatorda
  `heartbeat_at` yangilanadi; bekor qilish bayrog'i (`status = CANCELLED`) har qatorda tekshiriladi.
- Rasmi BOR tovar vazifaga kirmaydi; qo'yish paytida ham qayta tekshiriladi (shu orada qo'lda rasm qo'yilgan bo'lsa —
  SKIPPED). Mavjud rasmni almashtirish — avvalgidek faqat qo'lda (tovar dialogi).
- Server qayta ishga tushsa task yo'qoladi: `heartbeat_at` eskirgan RUNNING vazifa «to'xtab qolgan» ko'rinadi,
  `resume()` qolgan PENDING qatorlardan davom ettiradi.
- REVIEW: `apply()` tanlangan FOUND qatorlarni fon task bilan qo'yadi (bir xil xavfsiz yuklab olish yo'li).
- Nom bo'yicha qidiruv (`filters["name_search"]`, `image_search`): shtrix-kod bo'yicha topilmagan (yoki shtrix-kodi
  yo'q) tovar nomi bo'yicha qidiriladi. Nom bo'yicha topilgan rasm AUTO rejimida ham O'ZI qo'yilmaydi — FOUND bo'lib
  qoladi va vazifa «Ko'rib chiqish» holatiga o'tadi (admin tasdiqlaydi). Bayroq yo'q vazifa avvalgidek ishlaydi.
- Mahalliy rasm bazasi (`off_index`) yuklangan bo'lsa — shtrix-kod ham, nom ham o'sha bazadan qidiriladi: tarmoq
  so'rovi yo'q, shuning uchun pauza ham yo'q (minglab tovar bir necha daqiqada). API'ga so'rov faqat baza
  yuklanmagan bo'lsa ketadi (avvalgi yo'l). Rasmning o'zi qo'yilayotganda yuklab olinadi — o'shanda pauza qoladi.
- Platforma rasmlari (`image_pool`): eng birinchi qadam — boshqa kompaniya shu shtrix-kodga yuklagan rasm (tarmoqsiz,
  fayl nusxasi). AUTO da nomlar o'xshasa darhol qo'yiladi, o'xshamasa tasdiq kutadi. `filters["source"] = "pool"` —
  faqat shu manba (vazifaga faqat mos rasmi bor tovarlar kiradi).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.product import image_lookup, image_pool, image_search, images, off_index, web_images
from apps.product.models import Product, ProductBarcode, ProductImageJob, ProductImageJobItem
from config import tenancy
from config.tasks import spawn

MODES = ("AUTO", "REVIEW")
ACTIVE = ("QUEUED", "RUNNING")
CONCURRENCY = 2            # bir vaqtda nechta tovar qidiriladi (tashqi manba 3 ta so'rov/tovar)
PAUSE_SECONDS = 0.6        # tovarlar orasidagi pauza — ~60–90 tovar/daqiqa, manba limiti ichida
HEARTBEAT_EVERY = 5
STALE_AFTER = timedelta(minutes=3)
MAX_PRODUCTS = 20000

_running: dict[tuple[int, int], asyncio.Task] = {}      # (tenant, job) → task (shu jarayonda)


def is_live(tenant_id: int, job_id: int) -> bool:
    t = _running.get((tenant_id, job_id))
    return t is not None and not t.done()


def is_stale(job: ProductImageJob, tenant_id: int) -> bool:
    """RUNNING, lekin shu jarayonda task yo'q va yurak urishi eskirgan — server qayta ishga tushgan."""
    if job.status != "RUNNING" or is_live(tenant_id, job.id):
        return False
    last = job.heartbeat_at or job.started_at
    return last is None or datetime.now() - last > STALE_AFTER


# ---------- yaratish ----------
def _candidates_query(company_id: Optional[int], category_id: Optional[int], with_names: bool = False):
    """Rasmsiz tovarlar: odatda faqat shtrix-kodlilar; `with_names` — nom bo'yicha ham qidiriladi, shtrix-kod shart emas."""
    q = select(Product.id).where(Product.deleted_at.is_(None), Product.image_updated_at.is_(None)).order_by(Product.id)
    if not with_names:
        q = q.where(Product.id.in_(select(ProductBarcode.product_id)))
    if company_id is not None:
        q = q.where((Product.company_id == company_id) | (Product.company_id.is_(None)))
    if category_id is not None:
        q = q.where(Product.category_id == category_id)
    return q


async def count_candidates(session: AsyncSession, company_id: Optional[int], category_id: Optional[int] = None,
                           with_names: bool = False) -> int:
    return int(await session.scalar(select(func.count()).select_from(
        _candidates_query(company_id, category_id, with_names).subquery())) or 0)


async def active_job(session: AsyncSession, company_id: Optional[int]) -> Optional[ProductImageJob]:
    q = select(ProductImageJob).where(ProductImageJob.status.in_(ACTIVE)).order_by(ProductImageJob.id.desc())
    if company_id is not None:
        q = q.where(ProductImageJob.company_id == company_id)
    return (await session.execute(q)).scalars().first()


async def pool_matches(session: AsyncSession, tenant_id: int, company_id: Optional[int], category_id: Optional[int] = None) -> list[int]:
    """Rasmsiz tovarlardan qaysilariga platformada (boshqa kompaniyalarda) shu shtrix-kodli rasm bor — tovar id lari."""
    pairs = (await session.execute(
        select(ProductBarcode.product_id, ProductBarcode.barcode)
        .where(ProductBarcode.product_id.in_(_candidates_query(company_id, category_id).order_by(None))))).all()
    hit = await image_pool.matching(tenant_id, [b for _p, b in pairs])
    return sorted({p for p, b in pairs if image_pool.canon(b) in hit})


async def start(session: AsyncSession, *, tenant_id: int, company_id: Optional[int], mode: str,
                category_id: Optional[int], created_by: str, name_search: bool = False, pool_only: bool = False) -> ProductImageJob:
    """Vazifa + qatorlar (bitta tranzaksiya), keyin fon task. Chaqiruvchi commit qilmaydi — bu yerda qilinadi.
    Faol vazifa bo'lsa ValueError."""
    mode = (mode or "REVIEW").upper()
    if mode not in MODES:
        raise ValueError("Rejim noto'g'ri")
    if await active_job(session, company_id) is not None:
        raise ValueError("Bu kompaniyada vazifa allaqachon ketmoqda — avval uni tugating yoki bekor qiling")
    name_search = bool(name_search) and not pool_only
    if pool_only:
        ids = (await pool_matches(session, tenant_id, company_id, category_id))[:MAX_PRODUCTS]
        if not ids:
            raise ValueError("Platformada sizning rasmsiz tovarlaringizga mos rasm hozircha yo'q")
    else:
        ids = [pid for (pid,) in (await session.execute(
            _candidates_query(company_id, category_id, name_search).limit(MAX_PRODUCTS))).all()]
    if not ids:
        raise ValueError("Rasmsiz tovar topilmadi — qidiradigan narsa yo'q" if name_search else
                         "Rasmsiz va shtrix-kodli tovar topilmadi — qidiradigan narsa yo'q")
    job = ProductImageJob(company_id=company_id, mode=mode, status="QUEUED", category_id=category_id,
                          total=len(ids), created_by=created_by,
                          filters={"category_id": category_id, "name_search": name_search,
                                   **({"source": "pool"} if pool_only else {})})
    session.add(job)
    await session.flush()
    first_codes = dict((await session.execute(
        select(ProductBarcode.product_id, func.min(ProductBarcode.barcode))
        .where(ProductBarcode.product_id.in_(ids)).group_by(ProductBarcode.product_id))).all())
    session.add_all([ProductImageJobItem(job_id=job.id, product_id=pid, barcode=first_codes.get(pid)) for pid in ids])
    await session.commit()
    launch(tenant_id, job.id)
    return job


def launch(tenant_id: int, job_id: int) -> None:
    if is_live(tenant_id, job_id):
        return
    _running[(tenant_id, job_id)] = spawn(run(tenant_id, job_id), name=f"image-job-{tenant_id}-{job_id}")


async def resume(session: AsyncSession, tenant_id: int, job: ProductImageJob) -> None:
    """To'xtab qolgan (server qayta ishga tushgan) yoki FAILED vazifani qolgan qatorlardan davom ettirish."""
    job.status = "QUEUED"
    job.message = None
    job.finished_at = None
    await session.commit()
    launch(tenant_id, job.id)


async def cancel(session: AsyncSession, job: ProductImageJob) -> None:
    job.status = "CANCELLED"
    job.finished_at = datetime.now()
    await session.commit()


# ---------- ishlash ----------
async def _product_barcodes(session: AsyncSession, product_id: int) -> list[str]:
    return [b for (b,) in (await session.execute(
        select(ProductBarcode.barcode).where(ProductBarcode.product_id == product_id).order_by(ProductBarcode.id))).all() if b]


async def _apply_candidate(session: AsyncSession, tenant_id: int, item: ProductImageJobItem, candidate: dict, by: str) -> bool:
    """Nomzod rasmini tovarga qo'yadi (rasmi bo'lmasa). True — qo'yildi; False — o'tkazib yuborildi."""
    product = await session.get(Product, item.product_id)
    if product is None or product.deleted_at is not None:
        item.status, item.message = "SKIPPED", "Tovar topilmadi"
        return False
    if product.image_updated_at is not None:
        item.status, item.message = "SKIPPED", "Tovarga shu orada rasm qo'yilgan — tegilmadi"
        return False
    if candidate.get("pool_id"):
        meta = await image_pool.apply(tenant_id, product, int(candidate["pool_id"]), f"{by} (platforma rasmi)")   # fayl nusxasi
    else:
        data = await image_search.download(candidate["image_url"])    # ruxsat etilgan host — avvalgi yo'l
        meta = await images.save_product_image(tenant_id, product, data, uploaded_by=f"{by} (ommaviy qidiruv)")
    item.status = "APPLIED"
    item.candidate = candidate
    item.message = f"{meta['width']}×{meta['height']}, {meta['large_kb']} KB — {candidate.get('source_name', '')}"
    item.decided_at = datetime.now()
    return True


def uses_names(job: ProductImageJob) -> bool:
    return bool((job.filters or {}).get("name_search"))


def pool_only(job: ProductImageJob) -> bool:
    return (job.filters or {}).get("source") == "pool"


async def _process_item(tenant_id: int, job_id: int, item_id: int, mode: str, by: str, name_search: bool = False,
                        meter: Optional[dict] = None, only_pool: bool = False) -> str:
    """Bitta tovar: qidiruv (tarmoq, sessiyasiz) → qisqa tranzaksiyada natija. Qaytadi: yangi holat.
    `name_search` — shtrix-kod bo'yicha nomzod bo'lmasa nom bo'yicha qidiriladi (topilgani tasdiq kutadi)."""
    async with tenancy.tenant_session(tenant_id) as s:
        item = await s.get(ProductImageJobItem, item_id)
        if item is None or item.status != "PENDING":
            return "SKIP"
        barcodes = await _product_barcodes(s, item.product_id)
        product = await s.get(Product, item.product_id)
        if product is None or product.deleted_at is not None or product.image_updated_at is not None:
            item.status, item.message = "SKIPPED", "Tovarda rasm bor yoki tovar yo'q"
            await s.commit()
            return item.status
        product_name = product.name or ""
    meter = meter if meter is not None else {}
    try:
        pooled = await image_pool.lookup(tenant_id, barcodes, product_name)      # boshqa kompaniyalar yuklagan rasm — birinchi
    except Exception:  # noqa: BLE001 — indeks band: keyingi manbalar
        pooled = []
    if pooled or only_pool:
        found = {"candidates": pooled, "checked": barcodes, "errors": []}
        name_search = False
    elif await off_index.ready():
        # Mahalliy rasm bazasi — tarmoqsiz. Bazada yo'q kod API'dan ham so'ralmaydi (baza o'sha manbaning to'liq nusxasi).
        found = {"candidates": await off_index.by_barcodes(barcodes), "checked": barcodes, "errors": []}
    else:
        found = await image_lookup.lookup(barcodes)        # tarmoq — DB sessiyasi ochiq emas
        meter["net"] = True
    by_name: Optional[dict] = None
    await web_images.config()                              # internet qidiruvi sozlamasi (kesh) — web_enabled() shundan
    if name_search and not found["candidates"] and product_name.strip():
        if await off_index.ready():
            by_name = await image_search.search(product_name, use=["off"])           # mahalliy baza — bepul va tez
            if image_search.web_enabled() and not any(c["score"] >= image_search.GOOD_SCORE for c in by_name["candidates"]):
                web = await image_search.search(product_name, use=["web"], barcodes=barcodes)   # mos kelgani yo'q — butun internet
                meter["net"] = True
                by_name = {"candidates": sorted(by_name["candidates"] + web["candidates"],
                                                key=lambda c: -c["score"])[:image_search.MAX_CANDIDATES],
                           "errors": by_name["errors"] + web["errors"]}
        else:
            by_name = await image_search.search(product_name, use=image_search.providers(bulk=True), barcodes=barcodes)
            meter["net"] = True
        # Ommaviy ro'yxatga faqat ishonchli mosliklar tushadi — past moslik (taxmin) minglab kartani chalkashtiradi;
        # bitta tovar dialogida esa hammasi ko'rsatiladi.
        by_name["candidates"] = [c for c in by_name["candidates"] if c["score"] >= image_search.GOOD_SCORE]
    async with tenancy.tenant_session(tenant_id) as s:
        item = await s.get(ProductImageJobItem, item_id)
        if item is None or item.status != "PENDING":
            return "SKIP"
        if not found["candidates"]:
            item.status = "NOT_FOUND"
            item.message = ("; ".join(found["errors"])[:300] if found["errors"] and not found["checked"] else None) or \
                           ("Manba xatosi: " + "; ".join(found["errors"])[:250] if found["errors"] else None)
            if found["errors"] and item.message and item.message.startswith("Manba xatosi"):
                item.status = "ERROR"
            if by_name is None or not by_name["candidates"]:
                if by_name is not None and by_name["errors"] and item.status == "NOT_FOUND":
                    item.message = ("Nom bo'yicha qidiruv: " + "; ".join(by_name["errors"]))[:300]
                await s.commit()
                return item.status
            # Shtrix-kod bo'yicha topilmadi, nom bo'yicha nomzod bor — tasdiq kutadi (AUTO da ham o'zi qo'yilmaydi)
            item.candidates = by_name["candidates"]
            item.candidate = by_name["candidates"][0]
            item.status = "FOUND"
            item.message = f"Nom bo'yicha topildi (moslik {round(item.candidate.get('score', 0) * 100)}%) — tekshirib tasdiqlang"
            await s.commit()
            return item.status
        item.candidates = found["candidates"]
        item.candidate = found["candidates"][0]
        item.status = "FOUND"
        weak = item.candidate.get("pool_id") and item.candidate.get("score") is not None \
            and item.candidate["score"] < image_pool.AUTO_SCORE
        if weak:
            # Shtrix-kod mos, lekin nomlar o'xshamaydi (kod noto'g'ri biriktirilgan bo'lishi mumkin) — tasdiq kutadi
            item.message = "Shtrix-kod mos, lekin tovar nomi boshqacha — tekshirib tasdiqlang"
        elif mode == "AUTO":
            if not item.candidate.get("pool_id"):
                meter["net"] = True                         # rasm yuklab olinadi (platforma rasmi — fayl nusxasi, tarmoqsiz)
            try:
                await _apply_candidate(s, tenant_id, item, item.candidate, by)
            except Exception as e:  # noqa: BLE001 — bitta tovar xatosi vazifani to'xtatmaydi
                item.status, item.message = "ERROR", f"Qo'yilmadi: {str(e)[:250]}"
        await s.commit()
        return item.status


async def _bump(tenant_id: int, job_id: int, status: str, *, heartbeat: bool) -> None:
    """Hisoblagichlar — bitta UPDATE, qulfsiz."""
    values = {"processed": ProductImageJob.processed + 1}
    if status in ("FOUND", "APPLIED"):
        values["found"] = ProductImageJob.found + 1
    if status == "APPLIED":
        values["applied"] = ProductImageJob.applied + 1
    if status == "NOT_FOUND":
        values["not_found"] = ProductImageJob.not_found + 1
    if status == "ERROR":
        values["errors"] = ProductImageJob.errors + 1
    if heartbeat:
        values["heartbeat_at"] = datetime.now()
    async with tenancy.tenant_session(tenant_id) as s:
        await s.execute(update(ProductImageJob).where(ProductImageJob.id == job_id).values(**values))
        await s.commit()


async def _status_of(tenant_id: int, job_id: int) -> Optional[str]:
    async with tenancy.tenant_session(tenant_id) as s:
        return await s.scalar(select(ProductImageJob.status).where(ProductImageJob.id == job_id))


async def run(tenant_id: int, job_id: int) -> None:
    """Fon task: PENDING qatorlar tugaguncha yoki bekor qilinguncha."""
    try:
        async with tenancy.tenant_session(tenant_id) as s:
            job = await s.get(ProductImageJob, job_id)
            if job is None or job.status not in ("QUEUED", "RUNNING"):
                return
            job.status = "RUNNING"
            job.started_at = job.started_at or datetime.now()
            job.heartbeat_at = datetime.now()
            mode, by, name_search, only_pool = job.mode, job.created_by or "admin", uses_names(job), pool_only(job)
            pending = [i for (i,) in (await s.execute(
                select(ProductImageJobItem.id).where(ProductImageJobItem.job_id == job_id, ProductImageJobItem.status == "PENDING")
                .order_by(ProductImageJobItem.id))).all()]
            await s.commit()

        sem = asyncio.Semaphore(CONCURRENCY)
        done = 0

        async def one(item_id: int) -> None:
            nonlocal done
            async with sem:
                meter: dict = {}
                try:
                    status = await _process_item(tenant_id, job_id, item_id, mode, by, name_search, meter, only_pool)
                except Exception as e:  # noqa: BLE001
                    status = "ERROR"
                    meter["net"] = True
                    try:
                        async with tenancy.tenant_session(tenant_id) as s2:
                            await s2.execute(update(ProductImageJobItem).where(ProductImageJobItem.id == item_id)
                                             .values(status="ERROR", message=str(e)[:300]))
                            await s2.commit()
                    except Exception:  # noqa: BLE001
                        pass
                done += 1
                if status != "SKIP":
                    await _bump(tenant_id, job_id, status, heartbeat=(done % HEARTBEAT_EVERY == 0))
                if meter.get("net"):
                    await asyncio.sleep(PAUSE_SECONDS)      # tashqi manbaga so'rov ketdi — odob pauzasi; mahalliy baza — pauzasiz

        cancelled = False
        for start_idx in range(0, len(pending), CONCURRENCY * 5):
            if await _status_of(tenant_id, job_id) == "CANCELLED":
                cancelled = True
                break
            chunk = pending[start_idx:start_idx + CONCURRENCY * 5]
            await asyncio.gather(*(one(i) for i in chunk))

        async with tenancy.tenant_session(tenant_id) as s:
            job = await s.get(ProductImageJob, job_id)
            if job is None:
                return
            if cancelled or job.status == "CANCELLED":
                job.status = "CANCELLED"
            else:
                # Nom bo'yicha topilganlar AUTO rejimida ham tasdiq kutadi — ular qolgan bo'lsa «Ko'rib chiqish»
                # (AUTO da tasdiq kutadiganlar: nom bo'yicha topilgan va nomi o'xshamagan platforma rasmlari)
                job.status = "REVIEW" if job.found > job.applied else "DONE"
            job.finished_at = datetime.now()
            job.heartbeat_at = datetime.now()
            await s.commit()
    except Exception as e:  # noqa: BLE001 — vazifa yiqilsa holat FAILED, sabab yoziladi
        try:
            async with tenancy.tenant_session(tenant_id) as s:
                await s.execute(update(ProductImageJob).where(ProductImageJob.id == job_id)
                                .values(status="FAILED", message=str(e)[:500], finished_at=datetime.now()))
                await s.commit()
        except Exception:  # noqa: BLE001
            pass
    finally:
        _running.pop((tenant_id, job_id), None)


# ---------- REVIEW: tanlanganlarni qo'yish ----------
async def apply(tenant_id: int, job_id: int, item_ids: Optional[list[int]], by: str, choice: Optional[dict[int, int]] = None) -> None:
    """FOUND qatorlarni qo'yish (fon). `item_ids=None` — hammasi; `choice` — qator → nomzod indeksi."""
    async with tenancy.tenant_session(tenant_id) as s:
        q = select(ProductImageJobItem.id).where(ProductImageJobItem.job_id == job_id, ProductImageJobItem.status == "FOUND")
        if item_ids is not None:
            q = q.where(ProductImageJobItem.id.in_(item_ids))
        ids = [i for (i,) in (await s.execute(q.order_by(ProductImageJobItem.id))).all()]
    for item_id in ids:
        async with tenancy.tenant_session(tenant_id) as s:
            item = await s.get(ProductImageJobItem, item_id)
            if item is None or item.status != "FOUND":
                continue
            cand = item.candidate or {}
            if choice and item_id in choice and item.candidates and 0 <= choice[item_id] < len(item.candidates):
                cand = item.candidates[choice[item_id]]
            try:
                ok = await _apply_candidate(s, tenant_id, item, cand, by)
            except Exception as e:  # noqa: BLE001
                ok = False
                item.status, item.message = "ERROR", f"Qo'yilmadi: {str(e)[:250]}"
            await s.commit()
        async with tenancy.tenant_session(tenant_id) as s:
            values = {"heartbeat_at": datetime.now()}
            if ok:
                values["applied"] = ProductImageJob.applied + 1
            elif item.status == "ERROR":
                values["errors"] = ProductImageJob.errors + 1
            await s.execute(update(ProductImageJob).where(ProductImageJob.id == job_id).values(**values))
            await s.commit()
        await asyncio.sleep(PAUSE_SECONDS / 2)
    async with tenancy.tenant_session(tenant_id) as s:
        job = await s.get(ProductImageJob, job_id)
        if job is not None and job.status == "REVIEW":
            left = await s.scalar(select(func.count()).select_from(ProductImageJobItem).where(
                ProductImageJobItem.job_id == job_id, ProductImageJobItem.status == "FOUND"))
            if not left:
                job.status, job.finished_at = "DONE", datetime.now()
            await s.commit()


def launch_apply(tenant_id: int, job_id: int, item_ids: Optional[list[int]], by: str, choice: Optional[dict[int, int]] = None) -> None:
    spawn(apply(tenant_id, job_id, item_ids, by, choice), name=f"image-job-apply-{tenant_id}-{job_id}")


async def skip(session: AsyncSession, item: ProductImageJobItem, by: str) -> None:
    item.status, item.message, item.decided_at = "SKIPPED", f"{by} rad etdi", datetime.now()
    await session.commit()
