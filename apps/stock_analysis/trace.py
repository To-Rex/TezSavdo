"""Farqni izlash: analiz qatoridagi tovar bo'yicha barcha manbalardan farqning
qayerda va qachon paydo bo'lganini aniqlash.

Hisob: bazadagi hozirgi qoldiqdan sanoqdan KEYINGI harakatlar ayiriladi —
sanoq vaqtidagi baza qoldig'i chiqadi; farq = fayl − shu qoldiq. Sotuv va
qaytarish vaqti sifatida kassa vaqti (sold_at / returned_at) olinadi, server
qabul qilgan vaqt emas — kechikib yuklangan chek o'z davriga tushadi.

Manbalar:
  · ombor harakatlari jurnali (sotuv, qaytarish, bekor, tahrir, 1C hujjatlari,
    qoldiq tuzatishlari) — yurgan qoldiq bilan;
  · sotuvlar: 1C ga yetib bormaganlar (navbat holati, xatosi), bekor qilingan
    lekin omborga qaytmaganlar, bir hujjat ikki marta ayirilgani, manfiy
    qoldiqqa sotilganlar, kechikib yuklanganlar, omborsiz (qoldiq ayirilmagan)
    va boshqa ombordan sotilganlar, sotuv tahrirlari (kim, qachon, nega);
  · kassa yuklashlari: server rad etgan cheklar (sync_logs POS_BATCH xabari,
    qurilma nomi bilan) va API loglaridagi xatoli so'rovlar;
  · smena: chek qaysi Z hisobotga tushgani;
  · 1C: navbat, oxirgi qoldiq surati, sinxronizatsiya xatolari.
Natija: sabab nomzodlari (aniq va ehtimoliy), tushuntirilmagan farq, kunlar
bo'yicha jadval (qachon) va hujjatlar bilan jurnal (qayerda).
"""
import re
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api_log import service as api_log
from apps.device.models import Device
from apps.product.models import Product, ProductBarcode
from apps.sale.models import Sale, SaleItem, SaleReturn, SaleRevision, SaleStatus
from apps.station.models import PosStation, ShiftReport
from apps.stock_analysis.models import StockAnalysis, StockAnalysisRow
from apps.stock_analysis.service import scope_warehouses
from apps.sync.models import SyncDirection, SyncLog, SyncQueue, SyncStatus
from apps.user.models import User
from apps.warehouse.models import MovementType, Stock, StockMovement, Warehouse

TYPE_LABELS = {
    "SALE": "Sotuv", "RETURN": "Qaytarish", "SALE_CANCEL": "Sotuv bekor (omborga qaytdi)",
    "RETURN_CANCEL": "Qaytarish bekor (ombordan chiqdi)",
    "SALE_EDIT": "Sotuv tahriri", "INCOME": "Kirim (1C)", "WRITE_OFF": "Hisobdan chiqarish (1C)",
    "SUPPLIER_RETURN": "Ta'minotchiga qaytarish (1C)", "ADJUSTMENT": "1C qoldiq tuzatish",
    "TRANSFER_IN": "O'tkazma kirim", "TRANSFER_OUT": "O'tkazma chiqim",
}
CORRECTION_TYPES = {"INCOME", "WRITE_OFF", "SUPPLIER_RETURN", "ADJUSTMENT", "TRANSFER_IN", "TRANSFER_OUT"}
DAYS_CHOICES = (7, 30, 90, 365)
LATE_UPLOAD = timedelta(minutes=10)
POS_LOG_PATHS = ("/api/v1/sync/pos", "/api/v1/sales")


def _dec(v) -> Decimal:
    return Decimal(str(v)) if v is not None else Decimal(0)


def _q(v) -> str:
    """Miqdor matni: 1.000 → 1, 2.500 → 2.5."""
    v = Decimal(str(v))
    return format(v.normalize(), "f")


def _name(u: Optional[User]) -> str:
    if u is None:
        return ""
    return " ".join(x for x in [u.first_name, u.last_name] if x) or u.username


def _mentions(text: str, needles: list[str]) -> bool:
    low = (text or "").lower()
    return any(n and n.lower() in low for n in needles)


async def trace(session: AsyncSession, head: StockAnalysis, row: StockAnalysisRow, days: int = 30) -> dict:
    days = days if days in DAYS_CHOICES else 30
    product = await session.get(Product, row.product_id) if row.product_id else None
    wh = await scope_warehouses(session, head.company_id, head.warehouse_id)
    wh_ids = list(wh)
    counted_at = head.counted_at or head.created_at
    now = datetime.now()
    since = min(counted_at, now) - timedelta(days=days)
    out: dict = {
        "product": product, "warehouses": wh, "counted_at": counted_at, "since": since, "days": days,
        "file_qty": _dec(row.file_qty) if row.file_qty is not None else None,
        "movements": [], "candidates": [], "after_count": {"count": 0, "qty": Decimal(0), "types": {}},
        "db_now": None, "db_at_count": None, "diff": None, "unexplained": None, "unexplained_if_1c": None,
        "sure_effect": Decimal(0), "onec_effect": Decimal(0), "journal_sum": None, "journal_gap": Decimal(0),
        "last_snapshot": None, "sync_errors": [], "refused": [], "api_errors": [], "other_error_batches": 0,
        "timeline": [], "revisions": [], "shifts": {},
    }
    if product is None or not wh_ids:
        out["verdict"] = "Tovar bazada topilmagan — jurnal yo'q"
        return out

    # ---------- qoldiq va jurnal
    db_now = Decimal(0)
    for (q,) in (await session.execute(
        select(Stock.quantity).where(Stock.product_id == product.id, Stock.warehouse_id.in_(wh_ids))
    )).all():
        db_now += _dec(q)
    journal_sum = _dec((await session.execute(
        select(func.coalesce(func.sum(StockMovement.quantity), 0))
        .where(StockMovement.product_id == product.id, StockMovement.warehouse_id.in_(wh_ids),
               StockMovement.deleted_at.is_(None))
    )).scalar())
    movements = (await session.execute(
        select(StockMovement)
        .where(StockMovement.product_id == product.id, StockMovement.warehouse_id.in_(wh_ids),
               StockMovement.deleted_at.is_(None), StockMovement.created_at >= since)
        .order_by(StockMovement.created_at, StockMovement.id)
    )).scalars().all()
    last_snapshot = (await session.execute(
        select(StockMovement)
        .where(StockMovement.product_id == product.id, StockMovement.warehouse_id.in_(wh_ids),
               StockMovement.deleted_at.is_(None), StockMovement.movement_type == MovementType.ADJUSTMENT)
        .order_by(StockMovement.created_at.desc(), StockMovement.id.desc()).limit(1)
    )).scalar_one_or_none()
    restored_docs = {d for (d,) in (await session.execute(
        select(StockMovement.document_id)
        .where(StockMovement.product_id == product.id, StockMovement.warehouse_id.in_(wh_ids),
               StockMovement.deleted_at.is_(None), StockMovement.movement_type == MovementType.SALE_CANCEL)
    )).all() if d}

    # ---------- hujjatlar: sotuvlar, qaytarishlar, 1C navbati, kassir / nuqta, smena
    doc_ids = {m.document_id for m in movements if m.document_id}
    sales: dict[str, Sale] = {}
    returns: dict[str, SaleReturn] = {}
    queue: dict[str, SyncQueue] = {}
    users: dict[int, User] = {}
    stations: dict[int, str] = {}
    if doc_ids:
        for s in (await session.execute(select(Sale).where(Sale.external_id.in_(doc_ids)))).scalars().all():
            sales[s.external_id] = s
        for r in (await session.execute(select(SaleReturn).where(SaleReturn.external_id.in_(doc_ids)))).scalars().all():
            returns[r.external_id] = r
        for qe in (await session.execute(
            select(SyncQueue).where(SyncQueue.external_id.in_(doc_ids), SyncQueue.status != SyncStatus.DONE)
            .order_by(SyncQueue.id)
        )).scalars().all():
            queue[qe.external_id] = qe

    # Omborsiz (qoldiq ayirilmagan) va boshqa ombordan sotilgan cheklar — shu tovar bilan
    other_sales = (await session.execute(
        select(Sale, SaleItem.quantity).join(SaleItem, SaleItem.sale_id == Sale.id)
        .where(SaleItem.product_id == product.id, Sale.deleted_at.is_(None), Sale.status != SaleStatus.CANCELLED,
               func.coalesce(Sale.sold_at, Sale.created_at) >= since,
               or_(Sale.warehouse_id.is_(None), Sale.warehouse_id.notin_(wh_ids)))
        .order_by(func.coalesce(Sale.sold_at, Sale.created_at))
    )).all()
    other_wh_names: dict[int, str] = {}
    other_ids = {s.warehouse_id for s, _ in other_sales if s.warehouse_id is not None}
    if other_ids:
        other_wh_names = dict((await session.execute(select(Warehouse.id, Warehouse.name).where(Warehouse.id.in_(other_ids)))).all())
    all_sales = list(sales.values()) + [s for s, _ in other_sales]
    uids = {s.cashier_id for s in all_sales if s.cashier_id} | {r.cashier_id for r in returns.values() if r.cashier_id}
    if uids:
        for u in (await session.execute(select(User).where(User.id.in_(uids)))).scalars().all():
            users[u.id] = u
    sids = {s.station_id for s in all_sales if s.station_id}
    shifts: list[ShiftReport] = []
    if sids:
        stations = dict((await session.execute(select(PosStation.id, PosStation.name).where(PosStation.id.in_(sids)))).all())
        shifts = (await session.execute(
            select(ShiftReport).where(ShiftReport.kind == "Z", ShiftReport.station_id.in_(sids),
                                      ShiftReport.period_to >= since, ShiftReport.deleted_at.is_(None))
            .order_by(ShiftReport.period_from)
        )).scalars().all()

    def shift_for(sale: Optional[Sale], at: datetime) -> Optional[ShiftReport]:
        if sale is None or not sale.station_id:
            return None
        for z in shifts:
            if z.station_id == sale.station_id and z.period_from <= at < z.period_to:
                return z
        return None

    def sale_bits(sale: Optional[Sale], ret: Optional[SaleReturn], at: datetime) -> dict:
        z = shift_for(sale, at)
        return {
            "cashier": _name(users.get(sale.cashier_id)) if sale is not None and sale.cashier_id else
                       (_name(users.get(ret.cashier_id)) if ret is not None and ret.cashier_id else ""),
            "station": stations.get(sale.station_id, "") if sale is not None and sale.station_id else "",
            "shift": z,
        }

    # ---------- yurgan qoldiq: oynadagi harakatlar jurnal tartibida
    window_sum = sum((_dec(m.quantity) for m in movements), Decimal(0))
    balance = db_now - window_sum
    rows = []
    after = out["after_count"]
    by_doc: dict[str, list] = {}
    for m in movements:
        q = _dec(m.quantity)
        balance += q
        t = m.movement_type.value if hasattr(m.movement_type, "value") else str(m.movement_type)
        sale = sales.get(m.document_id or "")
        ret = returns.get(m.document_id or "")
        qe = queue.get(m.document_id or "")
        # Kassa vaqti: sotuv/qaytarish o'z vaqtida, server qabul qilgan vaqt emas
        at = m.created_at
        if sale is not None and sale.sold_at:
            at = sale.sold_at
        elif ret is not None and ret.returned_at:
            at = ret.returned_at
        late = m.created_at - at if m.created_at - at > LATE_UPLOAD else None
        synced = None
        if sale is not None:
            synced = bool(sale.synced_to_1c)
        elif ret is not None:
            synced = bool(ret.synced_to_1c)
        rec = {
            "m": m, "at": at, "doc": m.document_id or "", "type": t, "label": TYPE_LABELS.get(t, t), "qty": q,
            "balance": balance, "warehouse": wh.get(m.warehouse_id, str(m.warehouse_id)),
            "after_count": at > counted_at, "late": late, "sale": sale, "ret": ret, "queue": qe, "synced": synced,
            "negative": balance < 0 and q < 0, **sale_bits(sale, ret, at),
        }
        rows.append(rec)
        if t == "SALE" and m.document_id:
            by_doc.setdefault(m.document_id, []).append(rec)
        if rec["after_count"]:
            after["count"] += 1
            after["qty"] += q
            after["types"][t] = after["types"].get(t, Decimal(0)) + q
    out["movements"] = list(reversed(rows))
    out["db_now"] = db_now
    out["journal_sum"] = journal_sum
    out["journal_gap"] = db_now - journal_sum
    out["last_snapshot"] = last_snapshot
    db_at_count = db_now - after["qty"]
    out["db_at_count"] = db_at_count
    file_qty = out["file_qty"]
    diff = None if file_qty is None else file_qty - db_at_count
    out["diff"] = diff

    # ---------- sabab nomzodlari (ta'siri: fayl − baza farqiga qo'shiladigan miqdor)
    cands = out["candidates"]

    def add(key, label, effect: Decimal, count: int, items: list, sure: bool, note: str = ""):
        # `rows`, not `items`: Jinja'da dict.items metodi ustun keladi
        cands.append({"key": key, "label": label, "effect": effect, "count": count, "rows": items, "sure": sure, "note": note})

    def pseudo(sale: Sale, qty: Decimal, note: str = "") -> dict:
        at = sale.sold_at or sale.created_at
        return {"m": None, "at": at, "doc": sale.external_id, "sale": sale, "ret": None, "qty": qty, "note": note,
                **sale_bits(sale, None, at)}

    unsynced = [r for r in rows if r["type"] == "SALE" and not r["after_count"] and r["sale"] is not None
                and r["sale"].status != SaleStatus.CANCELLED and not r["sale"].synced_to_1c]
    if unsynced:
        add("unsynced_sales", "1C ga yetib bormagan cheklar", sum((-r["qty"] for r in unsynced), Decimal(0)),
            len({r["doc"] for r in unsynced}), unsynced, False,
            "fayl 1C dan bo'lsa: 1C bu sotuvlarni hali ayirmagan — 1C qoldig'i bazadan shunchaga ko'p")
    unsynced_ret = [r for r in rows if r["type"] == "RETURN" and not r["after_count"] and r["ret"] is not None and not r["ret"].synced_to_1c]
    if unsynced_ret:
        add("unsynced_returns", "1C ga yetib bormagan qaytarishlar", sum((-r["qty"] for r in unsynced_ret), Decimal(0)),
            len({r["doc"] for r in unsynced_ret}), unsynced_ret, False,
            "fayl 1C dan bo'lsa: 1C bu qaytarishlarni hali qo'shmagan")
    cancelled = [r for r in rows if r["type"] == "SALE" and r["sale"] is not None
                 and r["sale"].status == SaleStatus.CANCELLED and r["doc"] not in restored_docs]
    if cancelled:
        add("cancelled_not_restored", "Bekor qilingan, lekin omborga qaytmagan sotuv",
            sum((-r["qty"] for r in cancelled), Decimal(0)), len(cancelled), cancelled, True,
            "chek bekor qilingan, tovar bazada qaytarilmagan — baza kam ko'rsatadi")
    no_wh = [pseudo(s, -_dec(q), "ombor biriktirilmagan — qoldiq ayirilmagan") for s, q in other_sales if s.warehouse_id is None]
    if no_wh:
        before = [p for p in no_wh if p["at"] <= counted_at]
        add("no_warehouse", "Omborsiz sotuv — qoldiq ayirilmagan", sum((p["qty"] for p in before), Decimal(0)),
            len(no_wh), no_wh, True,
            "kassada ombor biriktirilmagan: tovar sotilgan, baza qoldig'i o'zgarmagan — baza ko'p ko'rsatadi")
    other_wh = [pseudo(s, -_dec(q), f"ombor: {other_wh_names.get(s.warehouse_id, s.warehouse_id)}")
                for s, q in other_sales if s.warehouse_id is not None]
    if other_wh:
        add("other_warehouse", "Boshqa ombordan sotilgan", Decimal(0), len(other_wh), other_wh, False,
            "sotuv boshqa omborga yozilgan; tovar aslida shu yerdan olingan bo'lsa — shu yerda kamomat, u yerda ortiqcha")
    dups, dup_effect = [], Decimal(0)
    for doc, recs in by_doc.items():
        if len(recs) > 1:
            dups.extend(recs[1:])
            dup_effect += sum((-r["qty"] for r in recs[1:]), Decimal(0))
    if dups:
        add("duplicates", "Bir chek ikki marta ayirilgan", dup_effect, len(dups), dups, True,
            "jurnalda bitta hujjat takror yozilgan — baza kam ko'rsatadi")
    negative = [r for r in rows if r["negative"]]
    if negative:
        add("negative", "Manfiy qoldiqqa sotilgan", Decimal(0), len(negative), negative, False,
            "bazada yetarli qoldiq bo'lmagan — jurnal sanoqdan oldin ham noto'g'ri (kirim yozilmagan yoki 1C qoldig'i eskirgan)")
    late_rows = [r for r in rows if r["late"]]
    if late_rows:
        worst = max(r["late"] for r in late_rows)
        add("late_uploads", "Kechikib yuklangan cheklar", Decimal(0), len(late_rows), late_rows, False,
            f"kassa oflayn bo'lgan: chek sotilgandan {int(worst.total_seconds() // 3600)} soatgacha keyin serverga tushgan — kassa vaqti bo'yicha o'z davriga qo'yildi")
    corrections = [r for r in rows if r["type"] in CORRECTION_TYPES]
    if corrections:
        add("corrections", "1C tuzatishlari va hujjatlari", Decimal(0), len(corrections), corrections, False,
            "1C qoldiq surati / kirim / hisobdan chiqarish — farq 1C tomonida paydo bo'lgan bo'lishi mumkin")
    if out["journal_gap"] != 0:
        add("journal_gap", "Jurnal va qoldiq mos emas", Decimal(0), 1, [], True,
            f"harakatlar yig'indisi {_q(journal_sum)} ≠ qoldiq {_q(db_now)} — qoldiq jurnalsiz o'zgargan")

    # Sotuv tahrirlari (1C / ofis): kim, qachon, nega
    sale_ids = {s.id for s in all_sales}
    revisions = []
    if sale_ids:
        by_id = {s.id: s for s in all_sales}
        for rv in (await session.execute(
            select(SaleRevision).where(SaleRevision.sale_id.in_(sale_ids)).order_by(SaleRevision.changed_at.desc())
        )).scalars().all():
            s = by_id.get(rv.sale_id)
            if s is None:
                continue
            note = f"{rv.source}{' · ' + rv.changed_by if rv.changed_by else ''}{' · ' + rv.reason if rv.reason else ''} · rev {rv.revision}"
            revisions.append({"m": None, "at": rv.changed_at, "doc": s.external_id, "sale": s, "ret": None,
                              "qty": Decimal(0), "note": note, **sale_bits(s, None, rv.changed_at)})
    out["revisions"] = revisions
    if revisions:
        add("revisions", "Sotuv tahrirlangan", Decimal(0), len(revisions), revisions, False,
            "1C yoki ofis chekni o'zgartirgan — qatorlar / miqdor farqi shu yerdan bo'lishi mumkin (chek sahifasida tahrir tarixi)")

    # ---------- kassa yuklashlari: server rad etgan cheklar
    needles = [product.name, product.external_id or ""] + list(doc_ids)
    barcodes = [b for (b,) in (await session.execute(
        select(ProductBarcode.barcode).where(ProductBarcode.product_id == product.id)
    )).all()]
    pos_logs = (await session.execute(
        select(SyncLog).where(SyncLog.direction == SyncDirection.FROM_POS, SyncLog.created_at >= since,
                              SyncLog.message.isnot(None), SyncLog.message.notlike("%errors=0%"))
        .order_by(SyncLog.created_at.desc()).limit(500)
    )).scalars().all()
    refused, others = [], 0
    for lg in pos_logs:
        if _mentions(lg.message, needles):
            refused.append(lg)
        else:
            others += 1
    device_names: dict[str, Device] = {}
    dev_ids = {lg.entity_id for lg in refused if lg.entity_id}
    if dev_ids:
        for d in (await session.execute(select(Device).where(Device.device_uuid.in_(dev_ids)))).scalars().all():
            device_names[d.device_uuid] = d
    out["refused"] = [{"log": lg, "device": device_names.get(lg.entity_id or "")} for lg in refused[:20]]
    out["other_error_batches"] = others
    if refused:
        add("refused_uploads", "Server rad etgan cheklar (kassa yuklashi)", Decimal(0), len(refused),
            [], False,
            "chek serverga yetmagan: kassada sotilgan, bazada yo'q — sabab va qurilma quyida; kassa qayta yuborguncha bazada bo'lmaydi")

    # API loglari (Redis, oxirgi so'rovlar): xatoli POS so'rovlari shu tovar bilan
    api_hits = []
    try:
        entries = await api_log.fetch(limit=api_log.max_entries())
    except Exception:  # noqa: BLE001 — log saqlagich yo'q bo'lsa ham sahifa ochiladi
        entries = []
    pid_re = re.compile(rf'"product_id"\s*:\s*{product.id}\b')
    for e in entries:
        try:
            path = str(e.get("path") or "")
            if not path.startswith(POS_LOG_PATHS):
                continue
            ts = float(e.get("ts") or 0)
            at = datetime.fromtimestamp(ts) if ts else None
            if at is None or at < since:
                continue
            status = int(e.get("status_code") or 0)
            summary = str(e.get("summary") or "")
            bad = status >= 400 or bool(e.get("error")) or _mentions(summary, ["error", "xato", "rad"])
            if not bad:
                continue
            body = str(e.get("request_body") or "") + " " + str(e.get("response_body") or "")
            if not (pid_re.search(body) or _mentions(body, [b for b in barcodes if b] + list(doc_ids) + [product.name])):
                continue
            api_hits.append({"at": at, "path": path, "status": status, "summary": summary or str(e.get("error") or "")[:200],
                             "client": e.get("client") or "", "source": e.get("source") or ""})
        except Exception:  # noqa: BLE001
            continue
    out["api_errors"] = api_hits[:20]
    if api_hits:
        add("api_errors", "API loglarida xatoli so'rovlar", Decimal(0), len(api_hits), [], False,
            "kassa so'rovi xato bilan qaytgan (vaqt, holat, sabab quyida) — o'sha paytda chek serverga tushmagan")

    sure_effect = sum((c["effect"] for c in cands if c["sure"] and c["key"] != "journal_gap"), Decimal(0))
    onec_effect = sum((c["effect"] for c in cands if c["key"] in ("unsynced_sales", "unsynced_returns")), Decimal(0))
    out["sure_effect"] = sure_effect
    out["onec_effect"] = onec_effect
    out["unexplained"] = None if diff is None else diff - sure_effect
    out["unexplained_if_1c"] = None if diff is None else diff - sure_effect - onec_effect

    # ---------- 1C sinxronizatsiya xatolari: shu hujjatlar yoki tovar bo'yicha oxirgilari
    keys = set(doc_ids) | ({product.external_id} if product.external_id else set())
    out["sync_errors"] = (await session.execute(
        select(SyncLog).where(SyncLog.status.in_(["ERROR", "PARTIAL"]), SyncLog.entity_id.in_(keys))
        .order_by(SyncLog.id.desc()).limit(5)
    )).scalars().all() if keys else []

    # ---------- kunlar bo'yicha: qachon nima bo'lgan
    days_map: dict = {}

    def day(at: datetime) -> dict:
        d = at.date()
        return days_map.setdefault(d, {"date": d, "sales_n": 0, "sales_qty": Decimal(0), "returns_qty": Decimal(0),
                                       "corrections_qty": Decimal(0), "flags": {}})

    def flag(at: datetime, key: str):
        f = day(at)["flags"]
        f[key] = f.get(key, 0) + 1

    for r in rows:
        dd = day(r["at"])
        if r["type"] == "SALE":
            dd["sales_n"] += 1
            dd["sales_qty"] += -r["qty"]
        elif r["type"] in ("RETURN", "SALE_CANCEL", "RETURN_CANCEL"):
            dd["returns_qty"] += r["qty"]
        elif r["type"] in CORRECTION_TYPES:
            dd["corrections_qty"] += r["qty"]
        if r["after_count"]:
            flag(r["at"], "after")
    for c in cands:
        if c["key"] in ("corrections", "revisions"):
            continue
        for r in c["rows"]:
            flag(r["at"], c["key"])
    for item in out["refused"]:
        flag(item["log"].created_at, "refused_uploads")
    for item in api_hits:
        flag(item["at"], "api_errors")
    out["timeline"] = sorted(days_map.values(), key=lambda d: d["date"], reverse=True)
    out["count_day"] = counted_at.date()
    out["snapshot_day"] = last_snapshot.created_at.date() if last_snapshot else None

    if diff is None:
        out["verdict"] = "Faylda miqdor yo'q — sanoq bilan solishtirib bo'lmaydi"
    elif diff == 0:
        out["verdict"] = "Sanoq vaqtida farq yo'q"
    else:
        what = "kamomat" if diff < 0 else "ortiqcha"
        left = out["unexplained"]
        if left == 0:
            out["verdict"] = f"{what.capitalize()} {_q(abs(diff))}: jurnaldagi aniq sabablar bilan to'liq tushuntirildi"
        elif out["unexplained_if_1c"] == 0:
            out["verdict"] = f"{what.capitalize()} {_q(abs(diff))}: 1C ga yetib bormagan hujjatlar bilan to'liq tushuntiriladi — 1C navbatini yuboring"
        else:
            hint = " — server rad etgan cheklarni tekshiring" if refused or api_hits else ""
            out["verdict"] = f"{what.capitalize()} {_q(abs(diff))}: tushuntirilmagan {_q(abs(left))} — haqiqiy {what} ehtimoli yuqori{hint}"
    return out


FLAG_LABELS = {
    "unsynced_sales": "1C navbat", "unsynced_returns": "1C navbat (qaytarish)", "cancelled_not_restored": "bekor qaytmagan",
    "no_warehouse": "omborsiz sotuv", "other_warehouse": "boshqa ombor", "duplicates": "takror", "negative": "manfiy qoldiq",
    "late_uploads": "kechikib yuklangan", "refused_uploads": "rad etilgan yuklash", "api_errors": "API xato",
    "after": "sanoqdan keyin",
}
