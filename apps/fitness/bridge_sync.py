"""A'zo holatini hisoblash va «kerakli holat» qatorlarini yangilash (B12–B19, B6a).

Uch qadam (B16–B17), `apps/realtime/emitter.py` naqshi bilan:

  1. asosiy amal **o'z tranzaksiyasida** «qayta hisoblash kerak» belgisini yozadi (B6a) —
     buni `access_hooks` ORM hodisalari o'zi qiladi (abonement, muzlatish, tashrif, qarz, blok, rasm,
     tarif, sozlama), qaysi yo'ldan yozilganidan qat'i nazar;
  2. so'rov hisobni **kutmaydi** — commitdan keyin hisob fonda (`terminal_worker.kick`);
  3. server o'sha orada o'chsa belgi bazada qoladi va fon ishchi keyingi tsiklda bajaradi.

Shu sabab sotuv / to'lov / bloklash sekinlashmaydi, o'zgarish esa yo'qolmaydi.
"""
from __future__ import annotations

import json
import logging
import time
from datetime import date, datetime, timedelta
from typing import Optional

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.models import Customer
from apps.fitness import access as acc
from apps.fitness import passage
from apps.fitness import people
from apps.fitness import rules as rl
from apps.fitness import service as fsvc
from apps.fitness.models import (FitnessAccessMark, FitnessMember, FitnessSetting, FitnessStaffFace,
                                 FitnessSubscription, FitnessTerminal, FitnessTerminalPerson)

log = logging.getLogger(__name__)

MARKS = "fitness_access_marks"
#: belgi sababi `sub:<id>` — abonement (muzlatish) bo'yicha; a'zo fon ishchida aniqlanadi
SUB_PREFIX = "sub:"
#: belgi sababi `staff:<id>` — xodim (`users.id`) terminal holati (2026-12-04)
STAFF_PREFIX = "staff:"
#: ish turi ↔ kerakli holat (Q3, B28)
JOB_TYPE = {acc.OPEN: "UPSERT", acc.CLOSED: "CLOSE", acc.ABSENT: "DELETE"}
#: bir so'rovda bitta terminalga ko'pi bilan shuncha ish (bitta terminal qolganlarini to'smasin)
JOBS_PER_TERMINAL = 200


def rev_seed() -> int:
    """Yangi qatorning boshlang'ich `rev` i — daqiqalar soni (1970 dan).

    Qator o'chirilib (uzoq yopiq — tozalash) keyin qayta yaratilsa, `rev` 1 dan boshlansa ko'prik uni
    «eski» deb tashlardi (u o'sha odamning oldingi `rev` ini eslab qolgan) va a'zo terminalga qaytmasdi.
    Vaqtdan olingan boshlang'ich qiymat har doim oldingisidan katta (bitta qatorda bir daqiqada bir
    necha marta o'zgarish bo'lsa ham — oradan kamida `face_keep_days` o'tadi).
    """
    return int(time.time() // 60)


# --------------------------------------------------------------------------- belgilar (B6a)


async def mark(session: AsyncSession, *, customer_id: Optional[int], reason: str) -> None:
    """«Qayta hisoblash kerak» belgisini **shu tranzaksiyada** yozadi (B16, 2-qadam).

    `customer_id=None` — hamma a'zo (sozlama yoki tarif o'zgarganda). Odatda bu shart emas —
    `access_hooks` o'zgarishlarni o'zi ushlaydi; bu funksiya aniq sabab bilan qo'lda belgi qo'yish uchun.
    """
    session.add(FitnessAccessMark(customer_id=customer_id, reason=(reason or "change")[:60]))
    # commit bo'lgach fon ishchi darhol uyg'onsin (`access_hooks._after_commit`)
    from apps.fitness.access_hooks import WRITTEN_KEY

    session.info.setdefault(WRITTEN_KEY, set()).add(("manual", customer_id, reason))


async def mark_staff(session: AsyncSession, *, user_id: int, reason: str = "staff") -> None:
    """Xodim terminal holatini qayta hisoblash belgisi (shu tranzaksiyada). Odatda `access_hooks` o'zi qo'yadi."""
    session.add(FitnessAccessMark(customer_id=None, reason=f"{STAFF_PREFIX}{int(user_id)}"[:60]))
    from apps.fitness.access_hooks import WRITTEN_KEY

    session.info.setdefault(WRITTEN_KEY, set()).add(("staff", int(user_id), reason))


def _prefixed_id(reason: str, prefix: str) -> Optional[int]:
    tail = reason[len(prefix):] if reason.startswith(prefix) else ""
    return int(tail) if tail.isdigit() else None


async def take_marks(session: AsyncSession, limit: int = 2000) -> tuple[Optional[list[int]], bool, list[int]]:
    """Belgilarni o'qib, o'chiradi. Qaytadi: (mijoz id lar, hammasi bayrog'i, xodim id lar).

    `None` — hamma a'zo (va hamma xodim). `sub:<id>` sababli belgilar abonement egasiga aylantiriladi,
    `staff:<id>` — xodim (`users.id`, 2026-12-04). Bir vaqtda ikki ishchi bo'lsa ham bir belgini ikki marta
    olmaydi (`SKIP LOCKED`). Chaqiruvchi commit qiladi.
    """
    rows = (await session.execute(
        select(FitnessAccessMark).order_by(FitnessAccessMark.id).limit(limit)
        .with_for_update(skip_locked=True))).scalars().all()
    if not rows:
        return [], False, []
    every = any(r.customer_id is None and not str(r.reason or "").startswith((SUB_PREFIX, STAFF_PREFIX))
                for r in rows)
    ids = {int(r.customer_id) for r in rows if r.customer_id is not None}
    sub_ids, staff_ids = set(), set()
    for r in rows:
        reason = str(r.reason or "")
        if r.customer_id is not None:
            continue
        sub_id = _prefixed_id(reason, SUB_PREFIX)
        if sub_id is not None:
            sub_ids.add(sub_id)
        staff_id = _prefixed_id(reason, STAFF_PREFIX)
        if staff_id is not None:
            staff_ids.add(staff_id)
    if sub_ids and not every:
        owners = (await session.execute(
            select(FitnessSubscription.customer_id).where(FitnessSubscription.id.in_(sub_ids)))).scalars().all()
        ids.update(int(c) for c in owners if c is not None)
    await session.execute(delete(FitnessAccessMark).where(
        FitnessAccessMark.id.in_([r.id for r in rows])))
    return (None if every else sorted(ids)), every, ([] if every else sorted(staff_ids))


async def pending_marks(session: AsyncSession) -> int:
    return len((await session.execute(select(FitnessAccessMark.id).limit(1000))).scalars().all())


# --------------------------------------------------------------------------- sozlama (o'qish)


async def _setting_values(session: AsyncSession) -> dict:
    """Sozlama qiymatlari — faqat O'QISH (`get_setting` kabi yangi qator yaratmaydi)."""
    row = (await session.execute(
        select(FitnessSetting.values).order_by(FitnessSetting.id).limit(1))).scalar_one_or_none()
    return dict(row or {})


async def _face_enabled(session: AsyncSession) -> bool:
    return bool((await _setting_values(session)).get("face_enabled"))


async def effective_enabled(session: AsyncSession) -> bool:
    """`face_enabled` — STANDART O'CHIQ (Q1)."""
    return await _face_enabled(session)


async def keep_days(session: AsyncSession) -> int:
    return int((await _setting_values(session)).get("face_keep_days", 30) or 30)


# --------------------------------------------------------------------------- hisob (B12–B15)


def photo_version(member: Optional[FitnessMember]) -> Optional[str]:
    """`fitness/…/face-<versiya>.jpg` → `<versiya>`."""
    if member is None or not member.photo_key:
        return None
    return member.photo_key.rsplit("face-", 1)[-1].replace(".jpg", "")


async def compute_state(session: AsyncSession, customer: Customer, *, now: datetime,
                        rules: rl.FitnessRules, enabled: bool,
                        closed_since: Optional[date] = None,
                        keep: Optional[int] = None,
                        source: Optional[fsvc.FactsSource] = None) -> tuple[acc.TerminalState, Optional[str]]:
    """Bitta a'zo uchun kerakli holat. Qaytadi: (holat, rasm versiyasi).

    Q2: ruxsat qoidasi BITTA — check-in bilan aynan bir xil faktlar (`build_facts`) va bir xil baho
    (`rules.evaluate_checkin`); `access.state_for` faqat natijani terminal holatiga o'giradi. `source` — faqat
    o'qiydigan ro'yxatlar uchun oldindan yuklangan manba (`fsvc.FactsSource`); qoida o'zgarmaydi.
    """
    today = now.date()
    source = source or fsvc.FactsSource(session)
    member = await source.card(customer.id)
    version = photo_version(member)
    if customer.deleted_at is not None:
        return acc.TerminalState(acc.ABSENT, reason="deleted", rev_reason="deleted"), version
    sub = await fsvc.active_subscription(session, customer.id, today, source=source)
    facts = await fsvc.build_facts(session, customer, sub, today, source=source)
    evaluation = rl.evaluate_checkin(facts, now=now, today=today, rules=rules)
    state = acc.state_for(facts, evaluation, now=now, today=today, rules=rules,
                          has_photo=version is not None,
                          consent=bool(member is not None and member.face_consent_at),
                          enabled=enabled, closed_since=closed_since,
                          keep_days=keep if keep is not None else await keep_days(session))
    return state, version


async def refresh_member(session: AsyncSession, customer_id: int, *, now: Optional[datetime] = None,
                         enabled: Optional[bool] = None, rules: Optional[rl.FitnessRules] = None,
                         keep: Optional[int] = None) -> int:
    """Bitta a'zoning barcha terminal qatorlarini yangilaydi. Qaytadi: o'zgargan qatorlar soni.

    `rev` faqat **haqiqiy o'zgarishda** (holat, ism, muddat, rasm) oshadi — bekorga ko'prikka ish
    yuborilmaydi.
    """
    now = now or datetime.now()
    customer = (await session.execute(select(Customer).where(Customer.id == customer_id))).scalar_one_or_none()
    if customer is None:
        return 0
    enabled = await _face_enabled(session) if enabled is None else enabled
    rules = rules or await fsvc.rules_for(session)
    keep = keep if keep is not None else await keep_days(session)
    state, version = await compute_state(session, customer, now=now, rules=rules, enabled=enabled, keep=keep)
    name = (getattr(customer, "name", "") or "")[:120]
    employee = people.member_no(customer.id)

    # boshqa kompaniyaga o'tayotgan terminalga yangi odam yozilmaydi (`bridge_move`)
    terminals = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.is_active.is_(True), FitnessTerminal.leaving_at.is_(None)))).scalars().all()
    # «Kirish va chiqish» terminali: zalda turgan odam undan chiqa olsin (`access.exit_open`)
    inside_until = None
    if state.state != acc.ABSENT and any(
            passage.normalize_direction(t.direction) == passage.BOTH for t in terminals):
        last = await fsvc.last_visit(session, customer.id, at=now)
        if last is not None:
            inside_until = passage.inside_until(
                passage.LastVisit(last.checked_in_at, last.checked_out_at), now=now,
                max_stay=timedelta(hours=rules.auto_checkout_hours))
    changed = 0
    for terminal in terminals:
        row = (await session.execute(
            select(FitnessTerminalPerson).where(FitnessTerminalPerson.terminal_id == terminal.id,
                                                FitnessTerminalPerson.customer_id == customer.id)
        )).scalar_one_or_none()
        base = state
        if inside_until is not None and passage.normalize_direction(terminal.direction) == passage.BOTH:
            base = acc.exit_open(state, inside_until=inside_until, now=now, today=now.date())
        # qatorning o'z `closed_since` i — «uzoq yopiq → ABSENT» (B18)
        row_state = acc.keep_or_absent(base, today=now.date(),
                                       closed_since=None if row is None else row.closed_since,
                                       keep_days=keep)
        created = False
        if row is None:
            # terminalda yo'q odam: faqat OCHIQ bo'lsa qo'shiladi. Vaqtinchalik yopiq (hali boshlanmagan,
            # muzlatilgan, vaqt oynasi, qarz) — qator faqat qayta baholash vaqti uchun, terminalga ish
            # ketmaydi. Uzoq muddatli to'siq (abonement yo'q / tugagan) — qator ham yo'q: yangi abonement
            # `access_hooks` orqali belgi qo'yadi.
            if row_state.state == acc.ABSENT or (
                    row_state.state == acc.CLOSED and row_state.reason not in acc.SHORT_TERM):
                continue
            row = FitnessTerminalPerson(terminal_id=terminal.id, customer_id=customer.id, employee_no=employee,
                                        rev=rev_seed() - 1, applied_rev=0)
            session.add(row)
            created = True
        if row_state.state == acc.OPEN:
            row.closed_since = None
        elif row.closed_since is None:
            row.closed_since = now.date()  # yopilgan kun — `face_keep_days` shundan sanaladi
        fields = {
            "state": row_state.state, "name": name, "valid_from": row_state.valid_from,
            "valid_to": row_state.valid_to,
            "photo_version": version, "reason": (row_state.reason or "")[:60] or None,
            "next_check_at": acc.next_check(row_state, now=now),
        }
        # vaqtlar «terminal uchun bir xil» bo'lsa eskisi qoladi (`same_moment`): yopiq odamning o'tgan
        # vaqti har hisobda siljiydi — shu sabab bekorga `rev` oshib, ko'prikka ish ketmasin
        for key in ("valid_from", "valid_to"):
            if acc.same_moment(getattr(row, key), fields[key], now=now):
                fields[key] = getattr(row, key)
        meaningful = ("state", "name", "valid_from", "valid_to", "photo_version")
        if any(getattr(row, key) != fields[key] for key in meaningful):
            row.rev = int(row.rev or 0) + 1
            row.sync_state, row.tries = "PENDING", 0
            changed += 1
        for key, value in fields.items():
            setattr(row, key, value)
        if created and row_state.state != acc.OPEN:
            # terminalda yo'q odamni «yopish» — bajariladigan ish yo'q
            row.applied_rev, row.sync_state = row.rev, "SYNCED"
    await session.flush()
    return changed


def staff_name(user) -> str:
    """Terminalda ko'rinadigan xodim nomi: ism-familiya, bo'lmasa login."""
    full = " ".join(p for p in (getattr(user, "first_name", "") or "", getattr(user, "last_name", "") or "")
                    if p.strip()).strip()
    return (full or getattr(user, "username", "") or "")[:120]


async def compute_staff_state(session: AsyncSession, user_id: int, *, now: datetime, enabled: bool,
                              keep: int, closed_since: Optional[date] = None
                              ) -> tuple[acc.TerminalState, Optional[str], str]:
    """Bitta xodim uchun kerakli holat. Qaytadi: (holat, rasm versiyasi, terminaldagi nom)."""
    from apps.user.models import User

    user = (await session.execute(select(User).where(User.id == int(user_id)))).scalar_one_or_none()
    card = (await session.execute(
        select(FitnessStaffFace).where(FitnessStaffFace.user_id == int(user_id)))).scalar_one_or_none()
    exists = user is not None and user.deleted_at is None
    status = str(getattr(getattr(user, "user_status", None), "value", getattr(user, "user_status", "")) or "ACTIVE")
    version = card.photo_key.rsplit("face-", 1)[-1].replace(".jpg", "") if card and card.photo_key else None
    state = acc.staff_state(
        enabled=enabled, exists=exists, active=exists and status.upper() == "ACTIVE",
        on_terminal=bool(card and card.on_terminal), has_photo=version is not None,
        consent=bool(card and card.face_consent_at), now=now, today=now.date(),
        closed_since=closed_since, keep_days=keep)
    return state, version, staff_name(user) if user is not None else ""


async def refresh_staff(session: AsyncSession, user_id: int, *, now: Optional[datetime] = None,
                        enabled: Optional[bool] = None, keep: Optional[int] = None) -> int:
    """Bitta xodimning barcha terminal qatorlarini yangilaydi (a'zo bilan bir xil `rev` qoidasi). Qaytadi: o'zgargan
    qatorlar soni. Xodim bazadan o'chirilgan bo'lsa ham qatori qoladi va ABSENT bo'ladi — terminaldan olib
    tashlanadi (FK yo'qligining sababi shu)."""
    now = now or datetime.now()
    enabled = await _face_enabled(session) if enabled is None else enabled
    keep = keep if keep is not None else await keep_days(session)
    employee = people.staff_no(user_id)
    # boshqa kompaniyaga o'tayotgan terminalga yangi odam yozilmaydi (`bridge_move`)
    terminals = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.is_active.is_(True), FitnessTerminal.leaving_at.is_(None)))).scalars().all()
    rows = {int(r.terminal_id): r for r in (await session.execute(
        select(FitnessTerminalPerson).where(FitnessTerminalPerson.user_id == int(user_id)))).scalars().all()}
    changed = 0
    for terminal in terminals:
        row = rows.get(int(terminal.id))
        state, version, name = await compute_staff_state(
            session, user_id, now=now, enabled=enabled, keep=keep,
            closed_since=None if row is None else row.closed_since)
        if row is None:
            if state.state != acc.OPEN:
                continue                        # terminalda yo'q, ochiq ham emas — ish yo'q
            row = FitnessTerminalPerson(terminal_id=terminal.id, customer_id=None, user_id=int(user_id),
                                        employee_no=employee, rev=rev_seed() - 1, applied_rev=0)
            session.add(row)
        if state.state == acc.OPEN:
            row.closed_since = None
        elif row.closed_since is None:
            row.closed_since = now.date()
        fields = {"state": state.state, "name": name or row.name, "valid_from": state.valid_from,
                  "valid_to": state.valid_to, "photo_version": version,
                  "reason": (state.reason or "")[:60] or None, "next_check_at": acc.next_check(state, now=now)}
        for key in ("valid_from", "valid_to"):
            if acc.same_moment(getattr(row, key), fields[key], now=now):
                fields[key] = getattr(row, key)
        if any(getattr(row, key) != fields[key] for key in ("state", "name", "valid_from", "valid_to",
                                                             "photo_version")):
            row.rev = int(row.rev or 0) + 1
            row.sync_state, row.tries = "PENDING", 0
            changed += 1
        for key, value in fields.items():
            setattr(row, key, value)
    await session.flush()
    return changed


async def staff_candidate_ids(session: AsyncSession) -> list[int]:
    """Hisoblanadigan xodimlar: yuz kartasi bor yoki terminalda qatori bor."""
    with_card = (await session.execute(select(FitnessStaffFace.user_id))).scalars().all()
    on_terminal = (await session.execute(
        select(FitnessTerminalPerson.user_id).where(FitnessTerminalPerson.user_id.is_not(None)).distinct()
    )).scalars().all()
    return sorted({int(u) for u in list(with_card) + list(on_terminal) if u is not None})


async def candidate_ids(session: AsyncSession) -> list[int]:
    """Hisoblanadigan a'zolar: rasmi bor yoki terminalda yozuvi bor. Qolgan mijozlar terminalga
    hech qachon tushmaydi — ularni hisoblash bekor ish (katta zalda minglab mijoz)."""
    with_photo = (await session.execute(
        select(FitnessMember.customer_id).where(FitnessMember.photo_key.is_not(None)))).scalars().all()
    on_terminal = (await session.execute(select(FitnessTerminalPerson.customer_id).distinct())).scalars().all()
    return sorted({int(c) for c in list(with_photo) + list(on_terminal) if c is not None})


async def refresh_all(session: AsyncSession, *, now: Optional[datetime] = None,
                      customer_ids: Optional[list[int]] = None,
                      staff_ids: Optional[list[int]] = None) -> int:
    """Belgilangan a'zolarni (yoki hammasini) qayta hisoblaydi. Fon ishchi ham shuni chaqiradi.

    `customer_ids=None` — hamma a'zo VA hamma xodim; ro'yxat berilsa — faqat o'shalar va `staff_ids` dagi
    xodimlar. Har odam o'z savepoint'ida: bittasidagi xato (hatto baza xatosi) qolganlarini to'xtatmaydi.
    """
    total = await _refresh_members(session, now=now, customer_ids=customer_ids)
    if not await _face_enabled(session):
        return total                         # o'chiq — `_refresh_members` hamma qatorni (xodimni ham) yopdi
    if customer_ids is None and staff_ids is None:
        staff_ids = await staff_candidate_ids(session)
    if staff_ids:
        keep = await keep_days(session)
        for user_id in staff_ids:
            try:
                async with session.begin_nested():
                    total += await refresh_staff(session, int(user_id), now=now, enabled=True, keep=keep)
            except Exception:  # noqa: BLE001 — bitta xodim qolganini to'xtatmasin
                log.exception("terminal holati hisoblanmadi (xodim %s)", user_id)
    return total


async def _refresh_members(session: AsyncSession, *, now: Optional[datetime] = None,
                           customer_ids: Optional[list[int]] = None) -> int:
    """A'zolar (avvalgi `refresh_all`). Yuz terminali o'chiq bo'lsa — HAMMA qator (a'zo va xodim) ABSENT."""
    now = now or datetime.now()
    enabled = await _face_enabled(session)
    if not enabled:
        # o'chiq — hamma odam terminaldan olib tashlanadi (B2)
        rows = (await session.execute(
            select(FitnessTerminalPerson).where(FitnessTerminalPerson.state != acc.ABSENT))).scalars().all()
        for row in rows:
            row.state, row.reason, row.rev = acc.ABSENT, "face_disabled", int(row.rev or 0) + 1
            row.sync_state, row.tries, row.next_check_at = "PENDING", 0, None
            row.closed_since = row.closed_since or now.date()   # sanani har safar qayta yozma
        if rows:
            await session.flush()
        return len(rows)
    ids = await candidate_ids(session) if customer_ids is None else customer_ids
    if not ids:
        return 0
    rules = await fsvc.rules_for(session)
    keep = await keep_days(session)
    total = 0
    for customer_id in ids:
        try:
            async with session.begin_nested():
                total += await refresh_member(session, customer_id, now=now, enabled=enabled, rules=rules,
                                              keep=keep)
        except Exception:  # noqa: BLE001 — bitta a'zo qolganini to'xtatmasin
            log.exception("terminal holati hisoblanmadi (mijoz %s)", customer_id)
    return total


# --------------------------------------------------------------------------- ishlar (B28)


async def state_jobs(session: AsyncSession, bridge_id: int, *, enabled: bool, limit: int = 500) -> list[dict]:
    """Shu ko'prik terminallari uchun kutayotgan ishlar: `applied_rev < rev` (Q3).

    Ish alohida saqlanmaydi — odamning HOZIRGI kerakli holati yuboriladi, shuning uchun aloqa
    uzilganda o'nta o'zgarish bitta ish bo'ladi. Boshqa ko'prik terminallari hech qachon kirmaydi
    (bir kompaniyada ikki zal — ikki ko'prik). Yuz terminali o'chiq bo'lsa faqat o'chirish ishlari.
    """
    terminals = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.is_active.is_(True),
                                      FitnessTerminal.bridge_id == bridge_id))).scalars().all()
    out: list[dict] = []
    for terminal in terminals:
        query = (select(FitnessTerminalPerson)
                 .where(FitnessTerminalPerson.terminal_id == terminal.id,
                        FitnessTerminalPerson.applied_rev < FitnessTerminalPerson.rev)
                 .order_by(FitnessTerminalPerson.id).limit(min(limit, JOBS_PER_TERMINAL)))
        if not enabled or terminal.leaving_at is not None:      # o'chiq yoki boshqa kompaniyaga o'tmoqda — faqat o'chirish
            query = query.where(FitnessTerminalPerson.state == acc.ABSENT)
        out.extend(job_of(row, terminal) for row in (await session.execute(query)).scalars().all())
    return out[:limit]


def job_of(row: FitnessTerminalPerson, terminal: FitnessTerminal) -> dict:
    return {"terminal": terminal.serial, "employee_no": row.employee_no,
            "type": JOB_TYPE.get(row.state, "DELETE"), "rev": int(row.rev),
            "name": row.name or "",
            "begin": row.valid_from.isoformat(timespec="seconds") if row.valid_from else "",
            "end": row.valid_to.isoformat(timespec="seconds") if row.valid_to else "",
            "photo_version": row.photo_version or "",
            "tries": int(row.tries or 0)}


async def requeue_terminal(session: AsyncSession, serial: str, bridge_id: int) -> int:
    """Terminal sozlandi (manzil / parol to'g'rilandi) — bajarilmay qolgan va xato bergan ishlar
    darhol qaytadan yuboriladi (`rev` oshadi). Qaytadi: nechta qator."""
    from sqlalchemy import or_, update

    terminal = (await session.execute(
        select(FitnessTerminal).where(FitnessTerminal.serial == serial,
                                      FitnessTerminal.bridge_id == bridge_id))).scalar_one_or_none()
    if terminal is None:
        return 0
    result = await session.execute(
        update(FitnessTerminalPerson)
        .where(FitnessTerminalPerson.terminal_id == terminal.id,
               or_(FitnessTerminalPerson.applied_rev < FitnessTerminalPerson.rev,
                   FitnessTerminalPerson.sync_state == "ERROR"))
        .values(rev=FitnessTerminalPerson.rev + 1, sync_state="PENDING", tries=0))
    return int(result.rowcount or 0)


async def after_command(tenant_id: int, bridge_id: int, cmd) -> None:
    """Buyruq natijasidan keyingi ish (HTTP va WebSocket uchun bitta joy)."""
    from config import tenancy

    if cmd is None or cmd.kind != "CONFIGURE_TERMINAL" or cmd.status != "DONE":
        return
    try:
        serial = (json.loads(cmd.payload or "{}") or {}).get("serial") or ""
    except (ValueError, TypeError):
        serial = ""
    if not serial:
        return
    async with tenancy.tenant_session(tenant_id) as session:
        if await requeue_terminal(session, serial, bridge_id):
            await session.commit()
