"""«Qayta hisoblash kerak» belgilarini ORM o'zgarishlaridan yozish (B16, B6a).

Terminal holati faqat rasm yuklanganda emas, a'zoning kirish huquqiga ta'sir qiladigan HAR o'zgarishda
qayta hisoblanishi kerak: abonement sotildi / bekor bo'ldi / muzlatildi, tashrif yozildi (qolgan
tashriflar), qarz o'zgardi (`customers.balance`), a'zo bloklandi, rasm / rozilik o'zgardi, tarif yoki
sozlama o'zgardi. Bu yo'llar ko'p (admin, POS, kassa, 1C, portal), shuning uchun har birida qo'lda belgi
qo'yish o'rniga — `apps/realtime/emitter.py` naqshi:

  1. `after_flush` — o'zgargan obyektlardan a'zo id lari yig'iladi (SQL yo'q, faqat xotira);
  2. `after_flush_postexec` — belgilar shu tranzaksiyaga qo'shiladi (commit'ning keyingi flush'ida
     yoziladi; rollback bo'lsa — belgi ham yo'q);
  3. `after_commit` — faqat fon ishchini uyg'otadi (`terminal_worker.kick`), so'rov kutmaydi.

Magazin va oshxonada: fitnes obyektlari u yerda umuman o'zgarmaydi, `Customer` o'zgarishi esa
FAQAT fitnes kompaniyasida hisobga olinadi (kompaniya turi xotiradagi keshdan — so'rov yo'q).
"""
from __future__ import annotations

import asyncio
import logging
import re

from sqlalchemy import event
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.orm import Session

from apps.customer.models import Customer
from apps.fitness.models import (FitnessAccessMark, FitnessFreeze, FitnessMember, FitnessSetting,
                                 FitnessStaffFace, FitnessSubscription, FitnessTariff, FitnessVisit)
from apps.user.models import User
from config import tenancy

log = logging.getLogger(__name__)

PENDING_KEY = "fitness_marks"
WRITTEN_KEY = "fitness_marks_written"
ALL = "*"
_DB_RE = re.compile(r"company_(\d+)_db")

#: `Customer` ning shu ustunlari kirishga ta'sir qiladi (qarz — balans, ism — terminalda, o'chirish)
CUSTOMER_FIELDS = ("balance", "name", "deleted_at")
#: a'zo kartasining shu ustunlari (blok, rasm, rozilik)
MEMBER_FIELDS = ("is_blocked", "photo_key", "face_consent_at", "deleted_at")
#: sozlamaning shu qismi o'zgarsa — hamma a'zo
SETTING_FIELDS = ("values",)
#: xodimning (`users`) terminalga ta'sir qiladigan ustunlari: holat (blok), o'chirish, terminaldagi nomi
USER_FIELDS = ("user_status", "deleted_at", "first_name", "last_name", "username")
#: xodim yuz kartasi (`fitness_staff_faces`)
STAFF_FACE_FIELDS = ("on_terminal", "photo_key", "face_consent_at", "deleted_at")
WATCHED = (FitnessSubscription, FitnessVisit, FitnessFreeze, FitnessMember, FitnessTariff, FitnessSetting, Customer,
           FitnessStaffFace, User)
#: xodim belgisi (`bridge_sync.STAFF_PREFIX`)
STAFF = "staff:"


def _changed(obj, attrs: tuple[str, ...]) -> bool:
    try:
        state = sa_inspect(obj)
        return any(state.attrs[a].history.has_changes() for a in attrs if a in state.attrs)
    except Exception:  # noqa: BLE001
        return True


def _tenant_of(session: Session):
    """Sessiya QAYSI bazaga yozayotgani — avval bazaning o'zidan (so'rov boshqa kompaniya bazasini
    ochgan bo'lishi mumkin), aniqlanmasa joriy kompaniya."""
    try:
        match = _DB_RE.search(str(session.get_bind().url.database or ""))
        if match:
            return int(match.group(1))
    except Exception:  # noqa: BLE001
        pass
    return tenancy.current_tenant_id()


def _is_fitness(session: Session) -> bool:
    """Joriy kompaniya fitnesmi — faqat xotiradagi keshdan (flush ichida so'rov yo'q)."""
    tid = _tenant_of(session)
    if tid is None:
        return False
    tenant = tenancy.cached_tenants().get(tid)
    return tenant is not None and str(getattr(tenant, "business_type", "") or "").upper() == "FITNESS"


def _collect(session: Session, flush_context) -> None:
    """1-qadam: o'zgargan obyektlardan belgilar ro'yxati (`session.info`)."""
    pending: set = session.info.setdefault(PENDING_KEY, set())
    customer_checked: bool | None = None
    for obj in list(session.new) + list(session.dirty) + list(session.deleted):
        cls = type(obj)
        if cls is FitnessAccessMark or cls not in WATCHED:
            continue
        if obj in session.dirty and not session.is_modified(obj, include_collections=False):
            # qiymat o'zgarmagan (masalan holatni qayta hisoblash o'sha qiymatni yozdi) — belgi yo'q,
            # aks holda fon ishchining o'z o'qishi yangi belgi tug'dirib, cheksiz aylanardi
            continue
        if cls is FitnessSubscription:
            if obj.customer_id is not None:
                pending.add(int(obj.customer_id))        # holat, sanalar, tashriflar, bekor — hammasi
        elif cls is FitnessVisit:
            # `checked_out_at` — «Kirish va chiqish» terminalida chiqqan odamning «zalda» ochiqligi
            # yopilishi uchun (`access.exit_open`); qiymat o'zgarmasa belgi yo'q (`is_modified` yuqorida)
            if obj in session.new or _changed(obj, ("is_cancelled", "result", "checked_out_at")):
                if obj.customer_id is not None:
                    pending.add(int(obj.customer_id))
        elif cls is FitnessFreeze:
            if obj.subscription_id is not None:
                pending.add(f"sub:{int(obj.subscription_id)}")
        elif cls is FitnessMember:
            if (obj in session.new or obj in session.deleted or _changed(obj, MEMBER_FIELDS)) \
                    and obj.customer_id is not None:
                pending.add(int(obj.customer_id))
        elif cls is FitnessTariff:
            if obj not in session.new:
                pending.add(ALL)           # vaqt oynasi / muddat — shu tarifdagi hamma
        elif cls is FitnessSetting:
            if obj not in session.new and _changed(obj, SETTING_FIELDS):
                pending.add(ALL)
        elif cls is FitnessStaffFace:
            if (obj in session.new or obj in session.deleted or _changed(obj, STAFF_FACE_FIELDS)) \
                    and obj.user_id is not None:
                pending.add(f"{STAFF}{int(obj.user_id)}")
        elif cls is User:
            # xodim bloklandi / o'chirildi / ismi o'zgardi — faqat FITNES kompaniyasida (magazinda so'rov ham yo'q)
            if obj in session.new or obj.id is None:
                continue                   # yangi xodimning yuz kartasi hali yo'q
            if not (obj in session.deleted or _changed(obj, USER_FIELDS)):
                continue
            if customer_checked is None:
                customer_checked = _is_fitness(session)
            if customer_checked:
                pending.add(f"{STAFF}{int(obj.id)}")
        elif cls is Customer:
            if obj in session.new or obj.id is None:
                continue                   # yangi mijoz hali terminalda yo'q
            if not (obj in session.deleted or _changed(obj, CUSTOMER_FIELDS)):
                continue
            if customer_checked is None:
                customer_checked = _is_fitness(session)
            if customer_checked:
                pending.add(int(obj.id))
    if not pending:
        session.info.pop(PENDING_KEY, None)


def _write(session: Session, flush_context) -> None:
    """2-qadam: belgilar shu tranzaksiyaga (keyingi flush'da yoziladi)."""
    pending = session.info.pop(PENDING_KEY, None)
    if not pending:
        return
    written: set = session.info.setdefault(WRITTEN_KEY, set())
    for item in pending:
        if item in written:
            continue
        written.add(item)
        if item == ALL:
            session.add(FitnessAccessMark(customer_id=None, reason="change:all"))
        elif isinstance(item, str):
            session.add(FitnessAccessMark(customer_id=None, reason=item[:60]))     # `sub:<id>` / `staff:<id>`
        else:
            session.add(FitnessAccessMark(customer_id=int(item), reason="change"))


#: Core DML (`update(Customer)…` — masalan 1C mijozlar yuki) — qaysi qatorlar o'zgargani noma'lum
CORE_TABLES = {"customers", "fitness_subscriptions", "fitness_freezes", "fitness_members", "fitness_visits",
               "fitness_tariffs", "fitness_settings", "fitness_staff_faces", "users"}


def _on_execute(orm_execute_state) -> None:
    """ORM'siz `insert/update/delete` — hamma a'zo qayta hisoblanadi (faqat fitnes kompaniyasida).

    Bu yerda flush bo'lmasligi mumkin, shuning uchun belgi darhol sessiyaga qo'shiladi (commit'da yoziladi).
    """
    from sqlalchemy.sql.dml import Delete, Insert, Update

    stmt = orm_execute_state.statement
    if not isinstance(stmt, (Insert, Update, Delete)):
        return
    table = getattr(getattr(stmt, "table", None), "name", None)
    if table not in CORE_TABLES:
        return
    session = orm_execute_state.session
    if not _is_fitness(session):
        return
    written: set = session.info.setdefault(WRITTEN_KEY, set())
    if ALL in written:
        return
    written.add(ALL)
    session.add(FitnessAccessMark(customer_id=None, reason="change:all"))


def _after_commit(session: Session) -> None:
    """3-qadam: fon ishchini uyg'otadi. Savepoint commit'i — hali haqiqiy commit emas."""
    if session.get_nested_transaction() is not None:
        return
    written = session.info.pop(WRITTEN_KEY, None)
    session.info.pop(PENDING_KEY, None)
    if not written:
        return
    tid = _tenant_of(session)
    if tid is None:
        return
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return                              # sinxron kontekst (migratsiya, skript) — fon ishchi o'zi oladi
    try:
        from apps.fitness import terminal_worker

        terminal_worker.kick(int(tid))
    except Exception as e:  # noqa: BLE001 — uyg'otish bo'lmasa ham belgi bazada, tsikl oladi
        log.debug("terminal ishchisi uyg'otilmadi: %s", e)


def _after_rollback(session: Session) -> None:
    if session.get_nested_transaction() is not None:
        # savepoint qaytarildi — shu savepoint'dagi belgilar ham ketdi; qayta yozilishi uchun eslatmani
        # tozalaymiz (tashqi tranzaksiyada qolgan o'zgarish keyingi flush'da qayta yig'iladi)
        session.info.pop(WRITTEN_KEY, None)
        session.info.pop(PENDING_KEY, None)
        return
    session.info.pop(WRITTEN_KEY, None)
    session.info.pop(PENDING_KEY, None)


def install() -> None:
    """Bir marta, ilova ko'tarilganda (`app.py`)."""
    if getattr(install, "_done", False):
        return
    event.listen(Session, "after_flush", _collect)
    event.listen(Session, "after_flush_postexec", _write)
    event.listen(Session, "do_orm_execute", _on_execute)
    event.listen(Session, "after_commit", _after_commit)
    event.listen(Session, "after_rollback", _after_rollback)
    install._done = True  # type: ignore[attr-defined]
