"""Tovarga IKPU (MXIK) kodini AVTOMATIK to'ldirish — tovar yozilgan zahoti, zaxira tarzida supurish.

Kassa IKPU'siz tovar satrini fiskal chekka kiritmaydi (modul `classCode`siz satrni rad etadi); shu
holat sotuvgacha hal bo'lsin: MXIK'i bo'sh yoki noto'g'ri formatdagi tovar yozilganda — admin panel,
API, kassadan yaratish, 1C yuki — Tasnif'dan shtrix-kod bo'yicha bir ma'noli kod topilsa darhol
yoziladi. Qoidalar mxik-fill sahifasiniki bilan bir xil (`apps.mxik.fill`): faqat haqiqiy GS1 kodlar,
tovarning barcha kodlari aynan bitta MXIK'ga ishora qilsagina; to'g'ri 17 raqamli kod hech qachon
o'zgarmaydi; hech narsa o'chirilmaydi; noaniq / Tasnif'da yo'q / GS1 kodsiz — qo'lda qoladi.

Uch nuqta:
- ORM yozuvlari: `after_flush`da MXIK'siz yangi / o'zgargan tovarlar va yangi shtrix-kodlarning
  tovarlari yig'iladi, `after_commit`da fonda o'sha tovarlar uchun to'ldirish — 2–3 so'rov,
  narxi katalog hajmiga emas, o'zgargan tovarlar soniga bog'liq;
- 1C yuki (`upsert_products`): Core bayonotlar ORM hook'iga ko'rinmaydi — partiya uchun shu
  tranzaksiyada chaqiriladi (`fill_in_session`);
- supurish (`sweep_all`): startup'da bir marta va Tasnif ma'lumotnomasi yuklanganda — hamma
  kompaniya bo'yicha, faqat IKPU'siz tovarlar ustidan; davriy emas, hodisaga bog'liq.

Jurnal: `sync_logs` MXIK_AUTOFILL (manba, qaysi tovarga qaysi kod, almashtirilgan noto'g'ri qiymat).
Yozuv ORM orqali — commit bilan jonli `changed(products)` hodisasi ketadi, kassalar katalogni delta
bilan yangilaydi, fiskal sahifasida tovar «Tayyor» bo'ladi."""
from __future__ import annotations

import asyncio
import re
from typing import Callable, Iterable

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from apps.mxik import fill
from apps.product.models import Product, ProductBarcode
from config import tenancy
from config.tasks import spawn

ENTITY = "MXIK_AUTOFILL"
USERNAME = "avto"
LOCK_KEY = 85014404766544  # pg_try_advisory_lock: supurishni bir vaqtda bitta jarayon qiladi
_DB_RE = re.compile(r"company_(\d+)_db")
_INFO_KEY = "mxik_autofill"

# Testlar va diagnostika almashtira oladi: tenant sessiyasi va tenantlar ro'yxati.
session_factory: Callable[[int], object] = tenancy.tenant_session
list_tenants = tenancy.list_tenants

# Hozir ketayotgan fon ishlari (testlar `drain()` bilan kutadi).
_running: set[asyncio.Task] = set()

# Oxirgi natijalar (diagnostika): {"sweep": {...}, "last": "…"}
STATUS: dict[str, object] = {}


# ---------- yadro ----------

async def fill_for(
    tenant: AsyncSession,
    control: AsyncSession,
    product_ids: Iterable[int] | None,
    *,
    source: str,
    company_id: int | None = None,
    commit: bool = True,
) -> fill.FillPlan:
    """Berilgan tovarlar (yoki `None` — kompaniyaning barcha IKPU'siz tovarlari) uchun reja va
    bir ma'noli mosliklarni yozish. Hech narsa topilmasa yozuv ham, jurnal ham yo'q."""
    ids = None if product_ids is None else sorted({int(i) for i in product_ids})
    if ids is not None and not ids:
        return fill.FillPlan()
    plan = await fill.plan_fill(tenant, control, company_id, product_ids=ids)
    if plan.matched:
        await fill.apply_fill(tenant, plan, USERNAME, company_id, commit=commit, entity_type=ENTITY,
                              source=source)
    return plan


async def fill_in_session(tenant: AsyncSession, product_ids: Iterable[int], *, source: str,
                          company_id: int | None = None) -> int:
    """Chaqiruvchining tenant sessiyasida, uning tranzaksiyasi ichida (commit chaqiruvchida) —
    1C yuki shunday ishlatadi. Markaziy sessiya o'zi ochiladi. Xato hech qachon tashqariga chiqmaydi."""
    try:
        async with tenancy.control_session() as control:
            plan = await fill_for(tenant, control, product_ids, source=source, company_id=company_id, commit=False)
            return plan.applied
    except Exception as e:  # noqa: BLE001 — avto-to'ldirish asosiy ishni to'xtatmaydi
        print(f"[!] MXIK avto-to'ldirish ({source}): {e}")
        return 0


async def fill_later(tenant_id: int | None, product_ids: Iterable[int], *, source: str = "yozuv") -> int:
    """Fonda, o'z sessiyalarida: ORM commit'idan keyin chaqiriladi."""
    if tenant_id is None:
        return 0
    try:
        async with session_factory(tenant_id) as tenant:  # type: ignore[attr-defined]
            async with tenancy.control_session() as control:
                plan = await fill_for(tenant, control, product_ids, source=source, company_id=tenant_id)
                if plan.applied:
                    STATUS["last"] = f"{source}: kompaniya {tenant_id}, {plan.applied} tovar"
                return plan.applied
    except Exception as e:  # noqa: BLE001
        print(f"[!] MXIK avto-to'ldirish (kompaniya {tenant_id}, {source}): {e}")
        return 0


async def sweep_all(reason: str = "sweep") -> dict[int, int]:
    """Hamma faol kompaniya bo'yicha IKPU'siz tovarlarni to'ldirish; {tenant: yozilgan soni}.
    Bir vaqtda bitta jarayon (advisory lock); bir kompaniya bazasi ochilmasa qolganlari davom etadi."""
    out: dict[int, int] = {}
    async with tenancy.control_engine.connect() as lock_conn:
        lock_conn = await lock_conn.execution_options(isolation_level="AUTOCOMMIT")
        got = bool((await lock_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY})).scalar())
        if not got:
            STATUS["sweep"] = f"{reason}: boshqa jarayon bajarmoqda"
            return out
        try:
            for t in await list_tenants():
                try:
                    async with session_factory(t.id) as tenant:  # type: ignore[attr-defined]
                        async with tenancy.control_session() as control:
                            plan = await fill_for(tenant, control, None, source=reason, company_id=t.id)
                            out[t.id] = plan.applied
                except Exception as e:  # noqa: BLE001
                    print(f"[!] MXIK avto-to'ldirish supurish, kompaniya {t.id}: {e}")
        finally:
            try:
                await lock_conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
            except Exception:  # noqa: BLE001 — ulanish yopilsa qulf o'zi bo'shaydi
                pass
    STATUS["sweep"] = f"{reason}: " + (", ".join(f"{k}: {v}" for k, v in out.items() if v) or "yozilgan tovar yo'q")
    total = sum(out.values())
    if total:
        print(f"[+] MXIK avto-to'ldirish ({reason}): {total} tovarga Tasnif'dan kod yozildi")
    return out


def schedule_sweep(reason: str, delay: float = 0.0) -> asyncio.Task:
    """Supurishni fonda rejalashtiradi (startup, Tasnif import)."""
    async def _run():
        if delay:
            await asyncio.sleep(delay)
        await sweep_all(reason)
    return _track(spawn(_run(), name=f"mxik-autofill-{reason}"))


def _track(task: asyncio.Task) -> asyncio.Task:
    _running.add(task)
    task.add_done_callback(_running.discard)
    return task


async def drain() -> None:
    """Ketayotgan fon ishlarini kutish (testlar uchun)."""
    while _running:
        await asyncio.gather(*list(_running), return_exceptions=True)


# ---------- ORM hook ----------

def _wants_fill(product: Product) -> bool:
    return (product.id is not None and getattr(product, "deleted_at", None) is None
            and getattr(product, "is_active", True) is not False
            and not fill.is_valid_mxik(getattr(product, "mxik_code", None)))


def _collect(session: Session, flush_context) -> None:
    """Flush'da: MXIK'siz tovarlar va yangi shtrix-kodlarning tovarlari."""
    ids: set[int] | None = None
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, Product):
            if _wants_fill(obj):
                ids = ids if ids is not None else set()
                ids.add(int(obj.id))
        elif isinstance(obj, ProductBarcode) and obj in session.new and obj.product_id is not None:
            ids = ids if ids is not None else set()
            ids.add(int(obj.product_id))
    if ids:
        session.info.setdefault(_INFO_KEY, set()).update(ids)


def _tenant_of(session: Session) -> int | None:
    tid = tenancy.current_tenant_id()
    if tid is not None:
        return tid
    try:
        m = _DB_RE.search(str(session.get_bind().url.database or ""))
        if m:
            return int(m.group(1))
    except Exception:  # noqa: BLE001
        pass
    return tenancy.effective_tenant_id()


def _after_commit(session: Session) -> None:
    ids = session.info.pop(_INFO_KEY, None)
    if not ids:
        return
    tid = _tenant_of(session)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return  # sinxron kontekst (migratsiya, skript)
    _track(spawn(fill_later(tid, ids), name="mxik-autofill"))


def _discard(session: Session) -> None:
    session.info.pop(_INFO_KEY, None)


def install() -> None:
    """Bir marta, ilova ko'tarilganda: har sessiyaning commit'idan keyin IKPU'siz yozilgan tovarlar
    fonda to'ldiriladi."""
    if getattr(install, "_done", False):
        return
    event.listen(Session, "after_flush", _collect)
    event.listen(Session, "after_commit", _after_commit)
    event.listen(Session, "after_rollback", _discard)
    install._done = True  # type: ignore[attr-defined]
