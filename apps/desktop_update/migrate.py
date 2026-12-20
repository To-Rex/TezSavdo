"""Tenant bazalaridagi desktop relizlarini markaziy bazaga bir marta ko'chirish.

Avval `desktop_app_versions` har kompaniya bazasida alohida edi. Endi ro'yxat
faqat markaziy (control) bazada — startup'da har faol tenantning jadvali
o'qiladi va markaziyda yo'q yozuvlar qo'shiladi:
- faol (deleted_at IS NULL) versiya bir nechta tenantda bo'lsa — eng yangi
  (created_at bo'yicha) nusxasi olinadi, markaziyda o'sha versiya faol bo'lsa
  o'tkazib yuboriladi;
- olib qo'yilgan (deleted_at) yozuvlar tarix sifatida ko'chiriladi, aynan
  o'sha (version, object_key, created_at) bor bo'lsa takrorlanmaydi.
So'ng har tenant uchun: jadvaldagi HAR BIR yozuv (version, object_key,
created_at) markaziyda borligi tekshiriladi va shundagina tenant jadvali
olib tashlanadi (DROP TABLE). Biror yozuv topilmasa jadval qoladi va
ogohlantirish chiqadi — hech qanday reliz yozuvi yo'qolmaydi.
Idempotent: qayta ishga tushganda jadval yo'q — hech narsa qilinmaydi.
"""
from __future__ import annotations

from sqlalchemy import select, text

from apps.desktop_update.models import DesktopAppVersion
from config import tenancy

_COLS = "version, object_key, notes, mandatory, created_at, updated_at, deleted_at"


async def _read_tenant_rows(t) -> list[dict]:
    eng = await tenancy.tenant_engine(t.id)
    async with eng.connect() as conn:
        has = (await conn.execute(text(
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_schema='public' AND table_name='desktop_app_versions'"))).first()
        if not has:
            return []
        rows = (await conn.execute(text(
            f"SELECT {_COLS} FROM desktop_app_versions ORDER BY id"))).mappings().all()
    return [dict(r) for r in rows]


async def _has_tenant_table(t) -> bool:
    eng = await tenancy.tenant_engine(t.id)
    async with eng.connect() as conn:
        return (await conn.execute(text(
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_schema='public' AND table_name='desktop_app_versions'"))).first() is not None


async def _drop_tenant_table(t) -> None:
    eng = await tenancy.tenant_engine(t.id)
    async with eng.begin() as conn:
        await conn.execute(text("DROP TABLE IF EXISTS desktop_app_versions"))


async def copy_tenant_versions_to_control(tenants) -> int:
    """Qaytaradi: markaziyga qo'shilgan yozuvlar soni."""
    rows: list[dict] = []
    per_tenant: dict[int, list[dict]] = {}
    with_table: list = []
    for t in tenants:
        if t.status != "active":
            continue
        try:
            if not await _has_tenant_table(t):
                continue
            with_table.append(t)
            per_tenant[t.id] = await _read_tenant_rows(t)
            rows.extend(per_tenant[t.id])
        except Exception as e:  # noqa: BLE001 — bitta tenant o'qilmasa qolganlari ko'chaveradi
            print(f"[!] tenant {t.id}: desktop relizlari o'qilmadi: {e}")
            per_tenant.pop(t.id, None)
    if not with_table:
        return 0
    added = await _merge_into_control(rows) if rows else 0
    await _retire_tenant_tables(with_table, per_tenant)
    return added


async def _retire_tenant_tables(tenants, per_tenant: dict[int, list[dict]]) -> None:
    """Har yozuvi markaziyda bor tenant jadvalini olib tashlash."""
    async with tenancy.control_session() as s:
        existing = (await s.execute(select(
            DesktopAppVersion.version, DesktopAppVersion.object_key,
            DesktopAppVersion.created_at, DesktopAppVersion.deleted_at))).all()
    have = {(v, k, c) for v, k, c, _d in existing}
    # Faol versiya markaziyda qachon e'lon qilingan — tenantdagi eskiroq
    # nusxa (bir xil versiya, eski sana) shu bilan almashgan hisoblanadi
    active_at = {v: c for v, _k, c, d in existing if d is None}

    def covered(r: dict) -> bool:
        if (r["version"], r["object_key"], r["created_at"]) in have:
            return True
        if r["deleted_at"] is not None:
            return False
        central = active_at.get(r["version"])
        return central is not None and r["created_at"] is not None and central >= r["created_at"]

    for t in tenants:
        if t.id not in per_tenant:
            continue  # o'qilmagan — tegilmaydi
        missing = [r for r in per_tenant[t.id] if not covered(r)]
        if missing:
            print(f"[!] tenant {t.id}: {len(missing)} ta desktop reliz yozuvi markaziyda topilmadi — "
                  f"jadval saqlab qolindi")
            continue
        try:
            await _drop_tenant_table(t)
            print(f"[+] tenant {t.id}: desktop_app_versions jadvali olib tashlandi "
                  f"({len(per_tenant[t.id])} ta yozuv markaziyda)")
        except Exception as e:  # noqa: BLE001
            print(f"[!] tenant {t.id}: desktop_app_versions olib tashlanmadi: {e}")


async def _merge_into_control(rows: list[dict]) -> int:
    """Qaytaradi: markaziyga qo'shilgan yozuvlar soni."""

    # Faol: har versiya uchun eng yangi nusxa; olib qo'yilganlar: hammasi
    active: dict[str, dict] = {}
    deleted: list[dict] = []
    seen_deleted: set[tuple] = set()
    for r in rows:
        if r["deleted_at"] is None:
            cur = active.get(r["version"])
            if cur is None or (r["created_at"] or 0) > (cur["created_at"] or 0):
                active[r["version"]] = r
        else:
            # Bir xil olib qo'yilgan reliz har tenantda takrorlangan — bittasi yetadi
            key = (r["version"], r["object_key"], r["created_at"])
            if key in seen_deleted:
                continue
            seen_deleted.add(key)
            deleted.append(r)

    async with tenancy.control_session() as s:
        existing = (await s.execute(select(
            DesktopAppVersion.version, DesktopAppVersion.object_key,
            DesktopAppVersion.created_at, DesktopAppVersion.deleted_at))).all()
        have_active = {v for v, _k, _c, d in existing if d is None}
        have_any = {(v, k, c) for v, k, c, _d in existing}
        to_add = [r for r in active.values() if r["version"] not in have_active]
        to_add += [r for r in deleted if (r["version"], r["object_key"], r["created_at"]) not in have_any]
        # Xronologiya bo'yicha: id tartibi = e'lon qilingan tartib (eng oxirgisi amaldagi)
        to_add.sort(key=lambda r: (r["created_at"] is None, r["created_at"]))
        for r in to_add:
            s.add(DesktopAppVersion(
                version=r["version"], object_key=r["object_key"], notes=r["notes"],
                mandatory=bool(r["mandatory"]), created_at=r["created_at"],
                updated_at=r["updated_at"], deleted_at=r["deleted_at"]))
        if to_add:
            await s.commit()
    if to_add:
        print(f"[+] desktop relizlari markaziy bazaga ko'chirildi: {len(to_add)} ta")
    return len(to_add)
