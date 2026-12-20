"""Yuz terminali ko'prigini boshqa kompaniya yoki filialga o'tkazish (egasining talabi 2026-12-04: «terminalni uzib
boshqa kompaniya yoki filialga bog'lash qiyinchilik tug'dirmasin; SUPERADMIN boshqa kompaniya / filialga o'tkaza olsin»).

Avvalgi yo'l — «Uzish» (kalit va terminal parollari o'chadi, ko'prik qayta ro'yxatga yoziladi, seriya qayta kiritiladi,
SUPERADMIN qayta bog'laydi). Endi ko'prik ISHLASHDA davom etadi — kaliti ham, terminal parollari ham o'zgarmaydi:

  * **o'sha kompaniyaning boshqa filiali** — darhol: ko'prik, uning terminallari va seriya yozuvlari yangi filialga;
  * **boshqa kompaniya** — ikki bosqich, XAVFSIZLIK uchun: avval eski kompaniya odamlari qurilmadan O'CHIRILADI
    (aks holda `mx15` yozuvi qurilmada qolib, yangi kompaniyada 15-raqamli BOSHQA mijoz bo'lib eshikdan o'tardi).
    `start` — terminallarga `leaving_at` belgisi (yangi odam yozilmaydi, `bridge_sync`), hamma qator ABSENT
    (o'chirish ishi ko'prikka ketadi). Ko'prik o'chirib bo'lgach (`remaining == 0`) `finish` o'zi ishlaydi
    (`maybe_finish` — ack yo'llarida): ko'prik va seriyalar yangi kompaniyaga, eski terminallar nofaol (tarix
    qoladi), ko'prikka `RESYNC` (terminallarini yangi kompaniyaga bildiradi). WebSocket eski kompaniyada qolmaydi —
    `bridge_ws` kalit tekshiruvida kompaniya o'zgarganini ko'rib ulanishni yopadi, ko'prik yangisiga ulanadi.
    Qurilma aloqada bo'lmasa SUPERADMIN `force` bilan kutmasdan o'tkazadi — o'shanda eski yozuvlar qurilmada
    qolishi mumkinligi oynada aytiladi.

Hech narsa commit qilinmaydi — chaqiruvchi commit qiladi (`control` va eski kompaniya sessiyasi).
"""
from __future__ import annotations

import json
import secrets
from datetime import datetime
from typing import Optional

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from apps.fitness import access as acc
from apps.fitness import bridge_service as bs
from apps.fitness.control_models import ACTIVE, FitnessBridge, FitnessCommand, FitnessTerminalSerial
from apps.fitness.models import FitnessTerminal, FitnessTerminalPerson


class MoveError(ValueError):
    """Odam tilidagi rad sababi (sahifa shu matnni ko'rsatadi)."""


def moving(row: FitnessBridge) -> bool:
    return row.move_tenant_id is not None


async def _terminals(session: AsyncSession, bridge_id: int) -> list[FitnessTerminal]:
    return list((await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.bridge_id == bridge_id))).scalars().all())


async def _serials(control: AsyncSession, terminals: list[FitnessTerminal], tenant_id: int) -> list[FitnessTerminalSerial]:
    rows = (await control.execute(
        select(FitnessTerminalSerial).where(FitnessTerminalSerial.tenant_id == tenant_id))).scalars().all()
    return [s for s in rows if any(bs.same_serial(s.serial, t.serial) for t in terminals)]


async def remaining(session: AsyncSession, bridge_id: int) -> int:
    """Qurilmadan hali o'chirilmagan odamlar (o'tkazilayotgan terminallarda): yetkazilmagan yoki ABSENT emas."""
    ids = [t.id for t in await _terminals(session, bridge_id) if t.leaving_at is not None]
    if not ids:
        return 0
    return int((await session.execute(
        select(func.count()).select_from(FitnessTerminalPerson).where(
            FitnessTerminalPerson.terminal_id.in_(ids),
            (FitnessTerminalPerson.state != acc.ABSENT) | (FitnessTerminalPerson.applied_rev < FitnessTerminalPerson.rev))
    )).scalar() or 0)


async def change_branch(control: AsyncSession, session: AsyncSession, row: FitnessBridge, *, branch_id: Optional[int]) -> None:
    """O'sha kompaniya ichida boshqa filialga — darhol (odamlar bazasi bir xil, qurilmani tozalash kerak emas)."""
    terminals = await _terminals(session, int(row.id))
    row.branch_id = branch_id
    for t in terminals:
        t.branch_id = branch_id
    for s in await _serials(control, terminals, int(row.tenant_id)):
        s.branch_id = branch_id
    await control.flush()
    await session.flush()


async def start(control: AsyncSession, session: AsyncSession, row: FitnessBridge, *, tenant_id: int,
                branch_id: Optional[int], by: str, now: Optional[datetime] = None) -> int:
    """Boshqa kompaniyaga o'tkazishni boshlaydi (`session` — ESKI kompaniya bazasi). Qaytadi: qurilmadan o'chiriladigan
    odamlar soni (0 — darhol `finish` qilsa bo'ladi)."""
    if row.status != ACTIVE or row.tenant_id is None:
        raise MoveError("Ko'prik faol emas — avval kompaniyaga bog'lang")
    if int(tenant_id) == int(row.tenant_id):
        raise MoveError("Bu o'sha kompaniya — filialni almashtiring")
    now = now or datetime.now()
    row.move_tenant_id, row.move_branch_id = int(tenant_id), branch_id
    row.move_requested_at, row.move_by = now, (by or "")[:150] or None
    terminals = await _terminals(session, int(row.id))
    ids = [t.id for t in terminals]
    for t in terminals:
        t.leaving_at = t.leaving_at or now
    if ids:
        # hamma odam (a'zo va xodim) qurilmadan o'chirilsin: holat ABSENT, `rev` oshadi; qayta hisob kutilmaydi
        await session.execute(
            update(FitnessTerminalPerson)
            .where(FitnessTerminalPerson.terminal_id.in_(ids), FitnessTerminalPerson.state != acc.ABSENT)
            .values(state=acc.ABSENT, reason="moving", rev=FitnessTerminalPerson.rev + 1, sync_state="PENDING",
                    tries=0, next_check_at=None))
        await session.execute(
            update(FitnessTerminalPerson).where(FitnessTerminalPerson.terminal_id.in_(ids))
            .values(next_check_at=None))
    await control.flush()
    await session.flush()
    return await remaining(session, int(row.id))


async def cancel(control: AsyncSession, session: AsyncSession, row: FitnessBridge) -> None:
    """O'tkazishni bekor qilish — terminallar avvalgidek ishlaydi; odamlar keyingi hisobda qaytadan yoziladi."""
    from apps.fitness import bridge_sync as bsync

    row.move_tenant_id = row.move_branch_id = row.move_requested_at = row.move_by = None
    for t in await _terminals(session, int(row.id)):
        t.leaving_at = None
    await bsync.mark(session, customer_id=None, reason="terminal")
    await control.flush()
    await session.flush()


async def finish(control: AsyncSession, session: AsyncSession, row: FitnessBridge, *, company_name: str = "",
                 now: Optional[datetime] = None) -> int:
    """Ko'prikni yangi kompaniyaga o'tkazadi (`session` — ESKI kompaniya). Qaytadi: yangi kompaniya id si."""
    if not moving(row):
        raise MoveError("O'tkazish so'ralmagan")
    now = now or datetime.now()
    old_tid, new_tid, new_branch = int(row.tenant_id), int(row.move_tenant_id), row.move_branch_id
    terminals = await _terminals(session, int(row.id))
    for s in await _serials(control, terminals, old_tid):
        s.tenant_id, s.branch_id = new_tid, new_branch
    ids = [t.id for t in terminals]
    if ids:
        # eski kompaniyada: terminal nofaol (hodisalar tarixi qoladi), odam qatorlari kerak emas
        from sqlalchemy import delete
        await session.execute(delete(FitnessTerminalPerson).where(FitnessTerminalPerson.terminal_id.in_(ids)))
    for t in terminals:
        t.is_active, t.online = False, False
    row.tenant_id, row.branch_id = new_tid, new_branch
    row.company_name = (company_name or "")[:200] or None
    row.linked_by, row.linked_at = row.move_by, now
    row.move_tenant_id = row.move_branch_id = row.move_requested_at = row.move_by = None
    # ko'prik terminallarini yangi kompaniyaga bildirsin (yangi kompaniyada terminal qatorlari yaratiladi)
    control.add(FitnessCommand(request_id=secrets.token_hex(8), bridge_id=int(row.id), kind="RESYNC",
                               payload=json.dumps({"tenant_id": new_tid}), created_by=row.linked_by,
                               expires_at=bs.command_expiry(now)))
    await control.flush()
    await session.flush()
    return new_tid


async def maybe_finish(tenant_id: int, bridge_id: int) -> bool:
    """Ack yo'llaridan keyin: o'tkazish so'ralgan va qurilma tozalangan bo'lsa — tugatadi. Xatosi ack ni buzmaydi."""
    from config import tenancy

    try:
        async with tenancy.control_session() as control:
            row = await bs.by_id(control, int(bridge_id))
            if row is None or not moving(row) or row.tenant_id != tenant_id:
                return False
            async with tenancy.tenant_session(int(tenant_id)) as session:
                if await remaining(session, int(bridge_id)):
                    return False
                target = await tenancy.get_tenant(int(row.move_tenant_id))
                await finish(control, session, row, company_name=getattr(target, "name", "") or "")
                await session.commit()
            await control.commit()
        return True
    except Exception:  # noqa: BLE001 — keyingi ack da qayta urinadi
        import logging
        logging.getLogger(__name__).exception("ko'prikni o'tkazish tugamadi: bridge=%s", bridge_id)
        return False
