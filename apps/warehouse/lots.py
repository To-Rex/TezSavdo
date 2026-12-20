"""FIFO partiya hisobi — sotuv, kirim, qaytarish (egasining qarori 2026-12-04).

**Yoqilganmi** (`enabled()`). 1C o'chiq kompaniyada (`apps/sync/gate.py`) va GIBRID rejimda
(`companies.onec_hybrid`, 2026-12-18): gibridda 1C bilan ayirboshlash ishlaydi, 1C qoldiq elementida tannarx /
yaroqlilik / kirim sanasini yuboradi (`sync.services` — STOCK) va partiya shundan ochiladi. Oddiy «1C boshqaradi»
rejimida modul ISHLATILMAYDI — u yerda qoldiq 1C dan butun raqam bilan keladi, tannarxsiz.

**Yagona kirish nuqtasi.** Qoldiq o'zgarishlari `apply_stock_change`
(`apps/warehouse/services.py`) va 1C hujjat yo'li `_shift_stock` orqali o'tadi — ikkalasi
`_apply_lots` ni chaqiradi; chaqiruvchilar o'zgarmaydi.

**Asosiy tenglik (yumshatma):** shu tovar × ombor partiyalari qoldig'i yig'indisi =
`max(stocks.quantity, 0)`. Qoldiq minusga tushsa partiyalar 0 da turadi (partiya manfiy
bo'lmaydi); keyingi kirim avval o'sha minusni yopadi, faqat ortgani partiyaga tushadi.
Tenglik buzilib qolsa (1C dan o'chirilgan kompaniya, filial tozalash, tiklash) —
`reconcile()` tenglaydi.

**Amallar:**

  * `receive()` — kirim: yangi partiya (miqdor, tannarx, yaroqlilik).
  * `consume()` — chiqim: FIFO bo'yicha eng eski partiyadan; tannarx qaytadi.
  * `restore()` — qaytarish / storno / chek tahriri: SOTUVDA olingan partiyalarga qaytaradi
    (`source_document_id` — sotuv raqami); bir sotuvdan bir necha qaytarishda ham partiyaga
    sotuvda olinganidan ko'p qaytmaydi.
  * `take_back()` — qaytarishni bekor qilish: qaytarish qo'ygan partiyalardan qayta oladi.
  * `receive_like()` — ko'chirish: qabul qiluvchi omborda manba partiyalarining tannarxi,
    yaroqlilik sanasi va kirim sanasi bilan partiya ochiladi.
  * `reconcile()` — partiyalarni joriy qoldiqqa tenglash.

**Minusga sotuv.** Partiya yetmasa qolgani partiyasiz iz (`lot_id` NULL) bo'lib yoziladi —
kassa oflayn sotuvni rad etmaydi, faqat iz qoladi.

Commit qilmaydi — chaqiruvchi commit qiladi (mavjud konvensiya).
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from apps.warehouse.lot_models import (
    SOURCE_ADJUSTMENT,
    SOURCE_INCOME,
    SOURCE_RETURN,
    StockLot,
    StockLotMove,
)

ZERO = Decimal("0")

#: Partiya izi yo'q (yetmagan miqdor) — iz izohi
SHORTFALL = "SHORTFALL"
#: Qaytarishda partiya topilmadi (eski sotuv, partiyasiz) — yangi partiya ochiladi
RESTORE_NEW = "RESTORE_NEW"
#: `reconcile()` yozadigan hujjat turi
RECONCILE = "LOT_RECONCILE"
#: Sotuv yechimi shu hujjat turlarida (qaytarish / storno shulardan qaytaradi)
SALE_TYPES = ("SALE", "SALE_EDIT")
_CACHE_KEY = "lots_enabled"


async def enabled(session: AsyncSession) -> bool:
    """Bu kompaniyada partiya hisobi yoqilganmi: 1C o'chiq YOKI gibrid rejim (`wanted`).

    Bir sessiya ichida BIR MARTA bazadan o'qiladi: sotuvning har qatori, 1C ning ming qatorli qoldiq hujjati —
    qo'shimcha so'rovsiz. Bayroq almashtirilganda `forget_enabled()`.
    """
    from apps.company.models import Company
    from config import tenancy

    tid = tenancy.current_tenant_id()
    key = (_CACHE_KEY, tid)
    info = session.info
    if key not in info:
        row = None if tid is None else (await session.execute(
            select(Company.onec_enabled, Company.onec_hybrid).where(Company.id == tid))).first()
        # kompaniya qatori yo'q — `gate.is_enabled` dagidek «1C yoqilgan» (partiya yo'q)
        info[key] = row is not None and wanted(row[0], row[1])
    return bool(info[key])


def wanted(onec_enabled, onec_hybrid) -> bool:
    """Rejimdan: «dastur boshqaradi» (1C o'chiq) va «gibrid» — partiya yuritiladi; «1C boshqaradi» — yo'q.
    `onec_enabled` bo'sh (bayroqdan oldingi qator) — yoqilgan deb olinadi."""
    return onec_enabled is False or bool(onec_hybrid)


def forget_enabled(session: AsyncSession) -> None:
    for key in [k for k in session.info if isinstance(k, tuple) and k and k[0] == _CACHE_KEY]:
        session.info.pop(key, None)


async def receive(
    session: AsyncSession, *, product_id: int, warehouse_id: int, quantity: Decimal,
    cost_price: Decimal = ZERO, expiry_date: Optional[date] = None,
    received_at: Optional[datetime] = None, source: str = SOURCE_INCOME,
    document_type: Optional[str] = None, document_id: Optional[str] = None,
    note: Optional[str] = None, currency: Optional[tuple] = None, allow_below_cost: Optional[bool] = None,
) -> StockLot:
    """Yangi partiya ochadi (kirim). Miqdor musbat bo'lishi kerak. `currency` — tannarx boshqa valyutada kelgan
    bo'lsa (asl narx, valyuta kodi, kurs): `cost_price` baribir so'mda, bular yonida saqlanadi.
    `allow_below_cost=False` — partiyani tannarxidan past sotish taqiqlangan (`price_floors`)."""
    quantity = Decimal(quantity or 0)
    if quantity <= ZERO:
        raise ValueError("partiya miqdori musbat bo'lsin")
    lot = StockLot(
        product_id=product_id, warehouse_id=warehouse_id,
        quantity=quantity, quantity_left=quantity,
        cost_price=Decimal(cost_price or 0),
        received_at=received_at or datetime.now(),
        expiry_date=expiry_date, source=source,
        document_type=document_type, document_id=document_id, note=(note or None) and note[:255],
    )
    lot.cost_cur, lot.cost_currency, lot.currency_rate = currency or (None, None, None)
    lot.allow_below_cost = allow_below_cost
    session.add(lot)
    await session.flush()
    return lot


async def consume(
    session: AsyncSession, *, product_id: int, warehouse_id: int, quantity: Decimal,
    document_type: str, document_id: Optional[str] = None, note: Optional[str] = None,
    fallback_cost: Decimal = ZERO, source_document_id: Optional[str] = None,
) -> tuple[Decimal, list[dict]]:
    """FIFO bo'yicha partiyalardan yechadi.

    Qaytadi: `(jami_tannarx, izlar)` — `izlar` har partiya uchun
    `{lot_id, quantity, cost_price, expiry_date, received_at}`. Tannarx — olingan miqdorlarning yig'indisi.

    Partiya yetmasa (minusga sotuv) qolgani `lot_id=None` bo'lgan iz sifatida
    qaytadi — `fallback_cost` (yoki tovarning oxirgi partiya tannarxi) bilan.
    """
    need = Decimal(quantity or 0)
    total_cost = ZERO
    moves: list[dict] = []
    if need <= ZERO:
        return total_cost, moves

    rows = (await session.execute(
        select(StockLot)
        .where(StockLot.product_id == product_id,
               StockLot.warehouse_id == warehouse_id,
               StockLot.quantity_left > 0)
        .order_by(StockLot.received_at, StockLot.id)
        .with_for_update()
    )).scalars().all()
    taken = await _take(session, rows, need, document_type=document_type, document_id=document_id,
                        note=note, source_document_id=source_document_id)
    for move in taken:
        need -= move["quantity"]
        total_cost += move["quantity"] * move["cost_price"]
    moves.extend(taken)

    if need > ZERO:
        cost = await _shortfall_cost(session, product_id, fallback_cost)
        total_cost += need * cost
        session.add(StockLotMove(
            lot_id=None, product_id=product_id, warehouse_id=warehouse_id,
            quantity=-need, cost_price=cost,
            document_type=document_type, document_id=document_id, source_document_id=source_document_id,
            note=((note or "") or SHORTFALL)[:255],
        ))
        moves.append({"lot_id": None, "quantity": need, "cost_price": cost, "expiry_date": None, "received_at": None})

    await session.flush()
    return total_cost, moves


async def _take(session: AsyncSession, lots: Iterable[StockLot], need: Decimal, *, document_type: str,
                document_id: Optional[str], note: Optional[str], source_document_id: Optional[str],
                caps: Optional[dict[int, Decimal]] = None) -> list[dict]:
    """Berilgan partiyalardan (tartibda) `need` gacha oladi; `caps` — partiya boshiga yuqori chegara."""
    moves: list[dict] = []
    for lot in lots:
        if need <= ZERO:
            break
        limit = Decimal(lot.quantity_left)
        if caps is not None:
            limit = min(limit, caps.get(lot.id, ZERO))
        take = min(limit, need)
        if take <= ZERO:
            continue
        lot.quantity_left = Decimal(lot.quantity_left) - take
        if Decimal(lot.quantity_left) <= ZERO:
            lot.quantity_left = ZERO
            lot.is_closed = True
        need -= take
        cost = Decimal(lot.cost_price or 0)
        session.add(StockLotMove(
            lot_id=lot.id, product_id=lot.product_id, warehouse_id=lot.warehouse_id,
            quantity=-take, cost_price=cost, document_type=document_type, document_id=document_id,
            source_document_id=source_document_id, note=(note or None) and note[:255],
        ))
        moves.append({"lot_id": lot.id, "quantity": take, "cost_price": cost,
                      "expiry_date": lot.expiry_date, "received_at": lot.received_at})
    return moves


async def _shortfall_cost(session: AsyncSession, product_id: int, fallback_cost: Decimal = ZERO) -> Decimal:
    """Partiyasiz yechim tannarxi: berilgan qiymat, bo'lmasa tovarning oxirgi partiyasi, bo'lmasa tovar tannarxi."""
    if Decimal(fallback_cost or 0) > ZERO:
        return Decimal(fallback_cost)
    last = (await session.execute(
        select(StockLot.cost_price)
        .where(StockLot.product_id == product_id)
        .order_by(StockLot.received_at.desc(), StockLot.id.desc())
        .limit(1))).scalar_one_or_none()
    if last is not None:
        return Decimal(last)
    from apps.product.models import Product

    value = (await session.execute(select(Product.cost_price).where(Product.id == product_id))).scalar_one_or_none()
    return Decimal(value or 0)


async def restore(
    session: AsyncSession, *, product_id: int, warehouse_id: int, quantity: Decimal,
    document_type: str, source_document_type: Optional[str] = None, document_id: Optional[str] = None,
    note: Optional[str] = None, source_document_id: Optional[str] = None,
    source_types: Iterable[str] = SALE_TYPES,
) -> Decimal:
    """Qaytarish / storno / chek tahriri — SOTUVDA olingan partiyalarga qaytaradi.

    `source_document_id` — sotuv raqami (berilmasa `document_id`): shu sotuvning yechim izlari (`SALE`,
    `SALE_EDIT`) topiladi va har partiyaga «sotuvda olingan − shu sotuv bo'yicha avval qaytarilgan» dan ko'p
    qaytarilmaydi. Partiyalar yetmasa (sotuv partiya hisobidan oldin bo'lgan, minusga sotilgan) — qolgani yangi
    partiya bo'lib ochiladi (`RESTORE_NEW`).

    Qaytadi: qaytarilgan tannarx.
    """
    qty = Decimal(quantity or 0)
    if qty <= ZERO:
        return ZERO
    source = source_document_id or document_id
    types = tuple(source_types) if source_document_type is None else (source_document_type,) + tuple(
        t for t in source_types if t != source_document_type)

    available: dict[int, Decimal] = {}
    order: list[int] = []
    if source:
        taken = (await session.execute(
            select(StockLotMove.lot_id, StockLotMove.quantity)
            .where(StockLotMove.product_id == product_id, StockLotMove.warehouse_id == warehouse_id,
                   StockLotMove.document_type.in_(types), StockLotMove.document_id == source,
                   StockLotMove.quantity < 0, StockLotMove.lot_id.is_not(None))
            .order_by(StockLotMove.id.desc()))).all()
        for lot_id, amount in taken:
            if lot_id not in available:
                order.append(lot_id)
                available[lot_id] = ZERO
            available[lot_id] += -Decimal(amount)
        if available:
            back = (await session.execute(
                select(StockLotMove.lot_id, func.coalesce(func.sum(StockLotMove.quantity), 0))
                .where(StockLotMove.product_id == product_id, StockLotMove.warehouse_id == warehouse_id,
                       StockLotMove.source_document_id == source, StockLotMove.quantity > 0,
                       StockLotMove.lot_id.in_(list(available)))
                .group_by(StockLotMove.lot_id))).all()
            for lot_id, amount in back:
                available[lot_id] = available.get(lot_id, ZERO) - Decimal(amount or 0)

    need = qty
    cost_back = ZERO
    if order:
        lots = {lot.id: lot for lot in (await session.execute(
            select(StockLot).where(StockLot.id.in_(order)).with_for_update())).scalars().all()}
        for lot_id in order:
            if need <= ZERO:
                break
            lot = lots.get(lot_id)
            amount = min(available.get(lot_id, ZERO), need)
            if lot is None or amount <= ZERO:
                continue
            lot.quantity_left = Decimal(lot.quantity_left) + amount
            lot.is_closed = Decimal(lot.quantity_left) <= ZERO
            cost = Decimal(lot.cost_price or 0)
            session.add(StockLotMove(
                lot_id=lot_id, product_id=product_id, warehouse_id=warehouse_id, quantity=amount, cost_price=cost,
                document_type=document_type, document_id=document_id, source_document_id=source,
                note=(note or None) and note[:255],
            ))
            cost_back += amount * cost
            need -= amount

    if need > ZERO:
        cost = await _shortfall_cost(session, product_id)
        lot = await receive(
            session, product_id=product_id, warehouse_id=warehouse_id, quantity=need,
            cost_price=cost, source=SOURCE_RETURN, document_type=document_type,
            document_id=document_id, note=(note or "") or RESTORE_NEW,
        )
        session.add(StockLotMove(
            lot_id=lot.id, product_id=product_id, warehouse_id=warehouse_id,
            quantity=need, cost_price=cost, document_type=document_type,
            document_id=document_id, source_document_id=source, note=((note or "") or RESTORE_NEW)[:255],
        ))
        cost_back += need * cost

    await session.flush()
    return cost_back


async def take_back(
    session: AsyncSession, *, product_id: int, warehouse_id: int, quantity: Decimal, return_document_id: str,
    document_type: str, document_id: Optional[str] = None, note: Optional[str] = None,
    return_types: Iterable[str] = ("RETURN",),
) -> tuple[Decimal, list[dict]]:
    """Qaytarishni bekor qilish — qaytarish QO'YGAN partiyalardan qayta oladi (qaytarishdan keyin sotilgan bo'lsa —
    qolganidan), yetmagani FIFO bo'yicha. Qaytadi: `(tannarx, izlar)`."""
    need = Decimal(quantity or 0)
    if need <= ZERO:
        return ZERO, []
    put = (await session.execute(
        select(StockLotMove.lot_id, func.coalesce(func.sum(StockLotMove.quantity), 0))
        .where(StockLotMove.product_id == product_id, StockLotMove.warehouse_id == warehouse_id,
               StockLotMove.document_type.in_(tuple(return_types)), StockLotMove.document_id == return_document_id,
               StockLotMove.quantity > 0, StockLotMove.lot_id.is_not(None))
        .group_by(StockLotMove.lot_id))).all()
    caps = {lot_id: Decimal(amount or 0) for lot_id, amount in put}
    if caps:
        again = (await session.execute(
            select(StockLotMove.lot_id, func.coalesce(func.sum(StockLotMove.quantity), 0))
            .where(StockLotMove.source_document_id == return_document_id, StockLotMove.quantity < 0,
                   StockLotMove.lot_id.in_(list(caps)))
            .group_by(StockLotMove.lot_id))).all()
        for lot_id, amount in again:
            caps[lot_id] = caps.get(lot_id, ZERO) + Decimal(amount or 0)
    moves: list[dict] = []
    total = ZERO
    if caps:
        lots = (await session.execute(
            select(StockLot).where(StockLot.id.in_(list(caps)), StockLot.quantity_left > 0)
            .order_by(StockLot.received_at, StockLot.id).with_for_update())).scalars().all()
        moves = await _take(session, lots, need, document_type=document_type, document_id=document_id, note=note,
                            source_document_id=return_document_id, caps=caps)
        for move in moves:
            need -= move["quantity"]
            total += move["quantity"] * move["cost_price"]
    if need > ZERO:
        more_cost, more = await consume(session, product_id=product_id, warehouse_id=warehouse_id, quantity=need,
                                        document_type=document_type, document_id=document_id, note=note,
                                        source_document_id=return_document_id)
        total += more_cost
        moves.extend(more)
    await session.flush()
    return total, moves


async def receive_like(
    session: AsyncSession, *, product_id: int, warehouse_id: int, quantity: Decimal, template: list[dict],
    fallback_cost: Decimal = ZERO, document_type: Optional[str] = None, document_id: Optional[str] = None,
    note: Optional[str] = None,
) -> Decimal:
    """Ko'chirishda qabul qiluvchi omborga: manba partiyalarining (`consume` izlari) tannarxi, yaroqlilik sanasi va
    KIRIM sanasi bilan partiyalar ochadi — FIFO tartibi va tannarx ko'chishda yo'qolmaydi. Qolgani `fallback_cost`."""
    # shortcut: asl valyuta (`cost_cur` …) ko'chirishda ko'chmaydi — yangi partiyada faqat so'mdagi tannarx; hisobotda
    # ko'chirilgan partiyaning asl valyutasi kerak bo'lsa `consume` izlariga uch ustun qo'shiladi
    need = Decimal(quantity or 0)
    total = ZERO
    for row in template:
        if need <= ZERO:
            break
        take = min(Decimal(row.get("quantity") or 0), need)
        if take <= ZERO:
            continue
        cost = Decimal(row.get("cost_price") or 0)
        await receive(session, product_id=product_id, warehouse_id=warehouse_id, quantity=take, cost_price=cost,
                      expiry_date=row.get("expiry_date"), received_at=row.get("received_at") or datetime.now(),
                      source=SOURCE_INCOME, document_type=document_type, document_id=document_id, note=note)
        total += take * cost
        need -= take
    if need > ZERO:
        await receive(session, product_id=product_id, warehouse_id=warehouse_id, quantity=need,
                      cost_price=fallback_cost, source=SOURCE_INCOME, document_type=document_type,
                      document_id=document_id, note=note)
        total += need * Decimal(fallback_cost or 0)
    return total


async def document_lots(session: AsyncSession, *, product_id: int, warehouse_id: int, document_type: str,
                        document_id: str, open_only: bool = False) -> list[StockLot]:
    """Shu hujjat ochgan partiyalar (eng eskisi birinchi), qulflangan."""
    query = select(StockLot).where(StockLot.product_id == product_id, StockLot.warehouse_id == warehouse_id,
                                   StockLot.document_type == document_type, StockLot.document_id == document_id)
    if open_only:
        query = query.where(StockLot.quantity_left > 0)
    return list((await session.execute(
        query.order_by(StockLot.received_at, StockLot.id).with_for_update())).scalars().all())


async def take_from_document(
    session: AsyncSession, *, product_id: int, warehouse_id: int, quantity: Decimal, document_type: str,
    document_id: str, note: Optional[str] = None,
) -> tuple[Decimal, list[dict]]:
    """Kirim hujjati kamaytirildi yoki bekor qilindi: avval SHU hujjat ochgan partiyalardan olinadi, yetmagani
    (o'sha partiyadan allaqachon sotilgan) — FIFO. Oddiy FIFO eng ESKI partiyani yeb, bekor qilingan hujjatning
    partiyasini qoldirardi — tannarx noto'g'ri chiqardi. Qaytadi: `(tannarx, izlar)`."""
    need = Decimal(quantity or 0)
    if need <= ZERO:
        return ZERO, []
    own = await document_lots(session, product_id=product_id, warehouse_id=warehouse_id,
                              document_type=document_type, document_id=document_id, open_only=True)
    moves = await _take(session, own, need, document_type=document_type, document_id=document_id, note=note,
                        source_document_id=None)
    total = sum((move["quantity"] * move["cost_price"] for move in moves), ZERO)
    need -= sum((move["quantity"] for move in moves), ZERO)
    if need > ZERO:
        more_cost, more = await consume(session, product_id=product_id, warehouse_id=warehouse_id, quantity=need,
                                        document_type=document_type, document_id=document_id, note=note)
        total += more_cost
        moves.extend(more)
    await session.flush()
    return total, moves


async def lots_sum(session: AsyncSession, product_id: int, warehouse_id: int) -> Decimal:
    """Partiyalar qoldig'i yig'indisi — `max(stocks.quantity, 0)` bilan teng bo'lishi kerak."""
    value = (await session.execute(
        select(func.coalesce(func.sum(StockLot.quantity_left), 0))
        .where(StockLot.product_id == product_id,
               StockLot.warehouse_id == warehouse_id))).scalar()
    return Decimal(value or 0)


async def on_hand_cost(session: AsyncSession, product_id: int, warehouse_id: int) -> Decimal:
    """Ombordagi tovarning partiyalar bo'yicha tannarxi (o'rtacha emas — yig'indi)."""
    value = (await session.execute(
        select(func.coalesce(func.sum(StockLot.quantity_left * StockLot.cost_price), 0))
        .where(StockLot.product_id == product_id,
               StockLot.warehouse_id == warehouse_id))).scalar()
    return Decimal(value or 0)


async def document_unit_costs(session: AsyncSession, document_id: str) -> dict[int, Decimal]:
    """Sotuv hujjatining tovar boshiga bir dona tannarxi — `SALE` va `SALE_EDIT` izlari bo'yicha (chek tahriridan
    keyin qatorlarning tannarxi shundan)."""
    rows = (await session.execute(
        select(StockLotMove.product_id, func.sum(StockLotMove.quantity),
               func.sum(StockLotMove.quantity * StockLotMove.cost_price))
        .where(StockLotMove.document_id == document_id, StockLotMove.document_type.in_(SALE_TYPES))
        .group_by(StockLotMove.product_id))).all()
    out: dict[int, Decimal] = {}
    for pid, qty, cost in rows:
        qty, cost = -Decimal(qty or 0), -Decimal(cost or 0)
        if qty > ZERO:
            out[int(pid)] = (cost / qty).quantize(Decimal("0.0001"))
    return out


async def price_floors(session: AsyncSession, *, product_ids: Iterable[int],
                       warehouse_ids: Iterable[int]) -> dict[tuple[int, int], Decimal]:
    """«Eng past ruxsat etilgan sotuv narxi» (kassaga `/sync/catalog` → `stocks[].min_price`): tovar × ombor →
    tannarxidan past sotish TAQIQLANGAN (`allow_below_cost = false`) OCHIQ partiyalarning ENG QIMMAT tannarxi.

    Nega eng qimmati: kassa oflayn sotadi va qaysi partiyadan chiqishini bilmaydi — shu narxdan past bo'lmasa
    taqiqlangan birorta partiya ham zararga sotilmaydi. Taqiqli partiya yo'q (yoki tannarxi noma'lum — 0) — kalit yo'q.
    """
    products, warehouses = list(set(product_ids)), list(set(warehouse_ids))
    if not products or not warehouses:
        return {}
    rows = (await session.execute(
        select(StockLot.product_id, StockLot.warehouse_id, func.max(StockLot.cost_price))
        .where(StockLot.product_id.in_(products), StockLot.warehouse_id.in_(warehouses),
               StockLot.quantity_left > 0, StockLot.cost_price > 0, StockLot.allow_below_cost.is_(False))
        .group_by(StockLot.product_id, StockLot.warehouse_id))).all()
    return {(int(pid), int(wid)): Decimal(cost) for pid, wid, cost in rows}


async def safe_price_floors(session: AsyncSession, **kwargs) -> dict[tuple[int, int], Decimal]:
    """`price_floors` — partiya hisobi yoqilgan kompaniyada va savepoint ichida: xatosi (ustun hali yo'q) katalogni
    buzmaydi, chegara bo'lmaydi. Partiya hisobi o'chiq kompaniyada so'rov ham yuborilmaydi."""
    try:
        async with session.begin_nested():
            return await price_floors(session, **kwargs) if await enabled(session) else {}
    except Exception:  # noqa: BLE001
        return {}


async def document_trail(session: AsyncSession, document_id: Optional[str]) -> dict[int, list[dict]]:
    """Sotuv hujjati qaysi partiyalardan olgani — faqat O'QISH (sotuv sahifasidagi «Kirim izi»).

    tovar → `[{quantity, cost_price, lot}]`: `quantity` — shu partiyadan olingan SOF miqdor (chek tahriri —
    `SALE_EDIT` — hisobga olingan; qaytarish / storno alohida hujjat, bu yerga kirmaydi), `cost_price` — sotuvga
    yozilgan bir dona tannarx (so'mda), `lot` — partiya (`None` — partiyasiz: minusga sotilgan). Eng eski kirim birinchi.
    """
    if not document_id:
        return {}
    rows = (await session.execute(
        select(StockLotMove.product_id, StockLotMove.lot_id, func.sum(StockLotMove.quantity),
               func.sum(StockLotMove.quantity * StockLotMove.cost_price))
        .where(StockLotMove.document_id == document_id, StockLotMove.document_type.in_(SALE_TYPES))
        .group_by(StockLotMove.product_id, StockLotMove.lot_id))).all()
    taken = {(int(pid), lot_id): [-Decimal(qty or 0), -Decimal(cost or 0)] for pid, lot_id, qty, cost in rows}
    for (pid, lot_id), (qty, cost) in taken.items():
        # tahrirda partiyasiz (minusga sotilgan) miqdor YANGI partiyaga qaytgan (`RESTORE_NEW`) — partiyasiz izdan ayriladi
        if lot_id is not None and qty < ZERO and (pid, None) in taken:
            taken[(pid, None)][0] += qty
            taken[(pid, None)][1] += cost
    lot_ids = [lot_id for (_pid, lot_id), (qty, _cost) in taken.items() if lot_id is not None and qty > ZERO]
    lots = {lot.id: lot for lot in (await session.execute(
        select(StockLot).where(StockLot.id.in_(lot_ids or [0])))).scalars().all()}
    out: dict[int, list[dict]] = {}
    for (pid, lot_id), (qty, cost) in taken.items():
        if qty > ZERO:
            out.setdefault(pid, []).append({"quantity": qty, "cost_price": (cost / qty).quantize(Decimal("0.0001")),
                                            "lot": lots.get(lot_id)})
    for draws in out.values():
        draws.sort(key=lambda d: (d["lot"] is None, getattr(d["lot"], "received_at", None) or datetime.min,
                                  getattr(d["lot"], "id", 0)))
    return out


async def reconcile(session: AsyncSession, *, warehouse_ids: Optional[Iterable[int]] = None,
                    note: str = "Partiyalar qoldiqqa tenglandi") -> dict:
    """Partiyalarni joriy qoldiqqa tenglaydi: har tovar × ombor uchun partiyalar yig'indisi = `max(qoldiq, 0)`.

    Kerak bo'lganda: 1C o'chirilganda (shu paytgacha partiya yuritilmagan), filial tozalash / tiklashdan keyin.
    Ortiqcha partiya — FIFO bo'yicha eng eskisidan yechiladi; yetmagani — yangi partiya (tovar tannarxi bilan).
    Qaytadi: `{"added": N, "removed": N}` (tuzatilgan qatorlar soni).
    """
    wh = None if warehouse_ids is None else sorted({int(w) for w in warehouse_ids})
    if wh is not None and not wh:
        return {"added": 0, "removed": 0}
    scope_s = "" if wh is None else "AND s.warehouse_id = ANY(:wh)"
    scope_l = "" if wh is None else "AND warehouse_id = ANY(:wh)"
    rows = (await session.execute(text(f"""
        WITH lots AS (
            SELECT product_id, warehouse_id, sum(quantity_left) AS left_qty FROM stock_lots
             WHERE quantity_left > 0 {scope_l} GROUP BY product_id, warehouse_id
        ), stock AS (
            SELECT s.product_id, s.warehouse_id, sum(s.quantity) AS qty FROM stocks s
             WHERE s.deleted_at IS NULL {scope_s} GROUP BY s.product_id, s.warehouse_id
        )
        SELECT COALESCE(stock.product_id, lots.product_id) AS product_id,
               COALESCE(stock.warehouse_id, lots.warehouse_id) AS warehouse_id,
               GREATEST(COALESCE(stock.qty, 0), 0) - COALESCE(lots.left_qty, 0) AS diff,
               p.cost_price
          FROM stock FULL OUTER JOIN lots
            ON lots.product_id = stock.product_id AND lots.warehouse_id = stock.warehouse_id
          JOIN products p ON p.id = COALESCE(stock.product_id, lots.product_id)
         WHERE GREATEST(COALESCE(stock.qty, 0), 0) <> COALESCE(lots.left_qty, 0)
         ORDER BY 1, 2
    """), {"wh": wh} if wh is not None else {})).all()
    added = removed = 0
    now = datetime.now()
    for product_id, warehouse_id, diff, cost in rows:
        diff = Decimal(diff or 0)
        if diff > ZERO:
            await receive(session, product_id=product_id, warehouse_id=warehouse_id, quantity=diff,
                          cost_price=Decimal(cost or 0), received_at=now, source=SOURCE_ADJUSTMENT,
                          document_type=RECONCILE, note=note)
            added += 1
        elif diff < ZERO:
            lots = (await session.execute(
                select(StockLot).where(StockLot.product_id == product_id, StockLot.warehouse_id == warehouse_id,
                                       StockLot.quantity_left > 0)
                .order_by(StockLot.received_at, StockLot.id).with_for_update())).scalars().all()
            await _take(session, lots, -diff, document_type=RECONCILE, document_id=None, note=note,
                        source_document_id=None)
            removed += 1
    await session.flush()
    return {"added": added, "removed": removed}


async def reconcile_if_enabled(session: AsyncSession, *, warehouse_ids: Optional[Iterable[int]] = None,
                               note: str = "Partiyalar qoldiqqa tenglandi") -> dict:
    """`reconcile` — faqat partiya hisobi yoqilgan kompaniyada, savepoint ichida: xatosi asosiy amalni buzmaydi."""
    try:
        if not await enabled(session):
            return {"added": 0, "removed": 0}
        async with session.begin_nested():
            return await reconcile(session, warehouse_ids=warehouse_ids, note=note)
    except Exception:  # noqa: BLE001
        return {"added": 0, "removed": 0}
