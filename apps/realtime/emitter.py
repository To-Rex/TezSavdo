"""ORM o'zgarishlarini jonli hodisaga aylantirish.

Har sessiya commit bo'lganda unda o'zgargan tovar / narx / shtrix-kod / qoldiq /
mijoz / kassa / aksiya yozuvlari yig'ilib bitta `changed` hodisasi sifatida tarqatiladi —
qaysi joydan yozilganidan qat'i nazar (API, admin panel, 1C yuk, sotuv, kirim).
ORM obyektlari `after_flush` da (id'lari bilan), 1C yukidagi kabi Core
`insert … on conflict` / `update` / `delete` bayonotlari `do_orm_execute` da
(jadval bo'yicha, id'siz — `more: true`) ushlanadi. Kassa dasturi hodisani olib
o'zining `updated_after` delta-sinxronlashini chaqiradi; shuning uchun id'lar
faqat ma'lumot uchun, 200 tadan ko'p bo'lsa `more: true` bilan qisqartiriladi.
"""
from __future__ import annotations

import asyncio
import logging
import re

from sqlalchemy import event
from sqlalchemy.orm import Session
from sqlalchemy.sql.dml import Delete, Insert, Update

from sqlalchemy import inspect as sa_inspect

from apps.customer.models import Customer
from apps.kitchen.v2.events import envelope as kitchen_envelope, outbox as kitchen_outbox
from apps.kitchen.v2.models import KitchenEvent
from apps.nasiya.models import ProductTag
from apps.product.models import Price, Product, ProductBarcode
from apps.promotion.models import Promotion, PromotionCategory, PromotionProduct
from apps.realtime.bus import publish
from apps.sale.models import Cashbox, Sale
from apps.station.models import PosStation
from apps.warehouse.models import Stock
from config import tenancy
from config.tasks import spawn

log = logging.getLogger("realtime")

# model → (hodisa maydoni, qaysi atributi id sifatida ketadi)
WATCHED: dict[type, tuple[str, str]] = {
    Product: ("products", "id"),
    Price: ("prices", "product_id"),
    ProductBarcode: ("barcodes", "product_id"),
    Stock: ("stocks", "product_id"),
    Customer: ("customers", "id"),
    Cashbox: ("cashboxes", "id"),
    # aksiya (chegirma) — MXManager yorliqdagi narxni, kassa chegirmani shu zahoti yangilaydi
    Promotion: ("promotions", "id"),
    PromotionProduct: ("promotions", "promotion_id"),
    PromotionCategory: ("promotions", "promotion_id"),
    # Nasiya tovar tamg'alari — ochiq sahifalar ro'yxatni sahifa yangilamasdan yangilaydi
    ProductTag: ("nasiya_tags", "product_id"),
}
ID_CAP = 200
_DB_RE = re.compile(r"company_(\d+)_db")
# jadval nomi → hodisa maydoni (Core bayonotlar uchun)
TABLES: dict[str, str] = {
    "products": "products", "prices": "prices", "product_barcodes": "barcodes",
    "stocks": "stocks", "customers": "customers", "cashboxes": "cashboxes",
    "promotions": "promotions", "promotion_products": "promotions", "promotion_categories": "promotions",
    "nasiya_product_tags": "nasiya_tags",
}
UNKNOWN = -1  # "qaysi qatorlar — noma'lum" belgisi


def _collect(session: Session, flush_context) -> None:
    pending = session.info.setdefault("rt_pending", {})
    for obj in list(session.new) + list(session.dirty) + list(session.deleted):
        if isinstance(obj, KitchenEvent):
            # Durable outbox qatori (kitchen `emit()` yoki `events.outbox()`): commitdan keyin konvert bilan nashr
            if obj in session.new:
                session.info.setdefault("rt_kitchen", []).append(obj)
            continue
        spec = WATCHED.get(type(obj))
        if spec is None:
            continue
        field, attr = spec
        value = getattr(obj, attr, None)
        if value is not None:
            pending.setdefault(field, set()).add(int(value))
    _collect_outbox(session)


def _changed(obj, *attrs: str) -> bool:
    try:
        st = sa_inspect(obj)
        return any(st.attrs[a].history.has_changes() for a in attrs)
    except Exception:  # noqa: BLE001
        return True


def _collect_outbox(session: Session) -> None:
    """Kassir ekranlari uchun durable hodisalar (spec B5) — qaysi yo'ldan yozilganidan qat'i nazar: sotuv
    (yaratildi / bekor / tahrir), mijoz balansi, sotuv nuqtasi (smena), to'lov kassasi. Qatorlar
    `after_flush_postexec` da qo'shiladi (flush ichida yangi obyekt qo'shib bo'lmaydi) va commit'ning keyingi
    flush'ida o'sha tranzaksiyada yoziladi. Faqat id/holat — PII/moliya yo'q."""
    wanted = session.info.setdefault("rt_outbox_wanted", [])
    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, Sale):
            if obj in session.new:
                kind = "created"
            elif _changed(obj, "status", "cancelled_at"):
                kind = "cancelled" if getattr(obj.status, "value", obj.status) == "CANCELLED" else "status"
            elif _changed(obj, "revision", "total_amount", "customer_id", "fiscal_status"):
                kind = "updated"
            else:
                continue
            wanted.append(("sale.changed", obj.branch_id, {"sale_id": obj.id, "external_id": obj.external_id, "kind": kind,
                                                            "status": str(getattr(obj.status, "value", obj.status) or ""),
                                                            "customer_id": obj.customer_id, "sales_station_id": obj.station_id},
                           f"sale:{obj.id}:{kind}"))
        elif isinstance(obj, Customer) and obj not in session.new and _changed(obj, "balance", "bonus_balance"):
            wanted.append(("customer.balance.changed", None, {"customer_id": obj.id}, f"customer:{obj.id}"))
        elif isinstance(obj, PosStation) and (obj in session.new or _changed(obj, "is_open", "occupied_device", "occupied_by", "is_active", "name", "deleted_at")):
            wanted.append(("sales_station.changed", obj.branch_id, {"sales_station_id": obj.id, "is_open": bool(obj.is_open),
                                                                     "is_active": bool(getattr(obj, "is_active", True))},
                           f"station:{obj.id}:{int(bool(obj.is_open))}"))
        elif isinstance(obj, Cashbox) and (obj in session.new or _changed(obj, "name", "type", "is_active", "branch_id", "deleted_at", "sort_order")):
            wanted.append(("cashbox.changed", None, {"cashbox_id": obj.id, "branch_id": obj.branch_id,
                                                      "is_active": bool(getattr(obj, "is_active", True))}, f"cashbox:{obj.id}"))


def _write_outbox(session: Session, flush_context) -> None:
    """Flush tugadi — kutilayotgan kassir hodisalari outbox qatoriga aylanadi (shu tranzaksiyada)."""
    wanted = session.info.pop("rt_outbox_wanted", None)
    if not wanted:
        return
    for type_, branch_id, payload, key in wanted:
        if payload.get("sale_id") is None and type_ == "sale.changed":
            continue
        try:
            kitchen_outbox(session, type_, branch_id=branch_id, payload=payload, dedupe_key=key)
        except Exception as e:  # noqa: BLE001
            log.debug("outbox skip %s: %s", type_, e)


def _on_execute(orm_execute_state) -> None:
    """Core DML (1C yuklari: `pg_insert … on_conflict_do_update`, `update(Product)…`) —
    qaysi qatorlar o'zgargani noma'lum, jadval belgilanadi."""
    stmt = orm_execute_state.statement
    if not isinstance(stmt, (Insert, Update, Delete)):
        return
    table = getattr(stmt, "table", None)
    field = TABLES.get(getattr(table, "name", None))
    if field is None:
        return
    orm_execute_state.session.info.setdefault("rt_pending", {}).setdefault(field, set()).add(UNKNOWN)


def _tenant_of(session: Session):
    tid = tenancy.current_tenant_id()
    if tid is not None:
        return tid
    try:
        m = _DB_RE.search(str(session.get_bind().url.database or ""))
        if m:
            return int(m.group(1))
    except Exception:
        pass
    return tenancy.effective_tenant_id()


def _emit(session: Session) -> None:
    # SQLAlchemy `after_commit` savepoint (begin_nested) yopilganda ham chaqiriladi — u paytda tashqi
    # tranzaksiya hali commit bo'lmagan: hodisalar faqat haqiqiy commitda chiqadi (rollbackdan hodisa chiqmaydi,
    # `operation_id` kabi keyin yoziladigan maydonlar to'liq bo'ladi)
    if session.get_nested_transaction() is not None:
        return
    _emit_kitchen(session)
    session.info.pop("rt_outbox_seen", None)
    pending = session.info.pop("rt_pending", None)
    if not pending:
        return
    event_body: dict = {"type": "changed", "more": False}
    for field, ids in pending.items():
        if UNKNOWN in ids:
            event_body["more"] = True
            ids = ids - {UNKNOWN}
        ordered = sorted(ids)
        if len(ordered) > ID_CAP:
            event_body["more"] = True
            ordered = ordered[:ID_CAP]
        event_body[field] = ordered
    tid = _tenant_of(session)
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return  # sinxron kontekst (migratsiya, skript) — hodisa yo'q
    spawn(publish(tid, event_body))


def _emit_kitchen(session: Session) -> None:
    """Commit bo'lgan outbox qatorlari — jonli kanalga bir marta (`_rt_published`); kitchen `publish_pending` qolganini oladi."""
    rows = session.info.pop("rt_kitchen", None)
    if not rows:
        return
    tid = _tenant_of(session)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return
    for ev in rows:
        if getattr(ev, "_rt_published", False) or ev.id is None:
            continue
        ev._rt_published = True
        try:
            spawn(publish(tid, kitchen_envelope(ev)))
        except Exception as e:  # noqa: BLE001
            log.debug("kitchen event publish skipped: %s", e)


def _discard(session: Session) -> None:
    if session.get_nested_transaction() is not None:
        # Savepoint rollback: faqat shu savepoint'da qo'shilgan (endi transient) outbox qatorlari tushib qoladi,
        # tashqi tranzaksiyadagilar commit'ni kutadi
        rows = session.info.get("rt_kitchen")
        if rows:
            session.info["rt_kitchen"] = [ev for ev in rows if sa_inspect(ev).persistent or sa_inspect(ev).pending]
        session.info.pop("rt_outbox_wanted", None)
        return
    session.info.pop("rt_pending", None)
    session.info.pop("rt_kitchen", None)
    session.info.pop("rt_outbox_wanted", None)
    session.info.pop("rt_outbox_seen", None)


def install() -> None:
    """Bir marta, ilova ko'tarilganda."""
    if getattr(install, "_done", False):
        return
    event.listen(Session, "after_flush", _collect)
    event.listen(Session, "after_flush_postexec", _write_outbox)
    event.listen(Session, "do_orm_execute", _on_execute)
    event.listen(Session, "after_commit", _emit)
    event.listen(Session, "after_rollback", _discard)
    install._done = True  # type: ignore[attr-defined]
