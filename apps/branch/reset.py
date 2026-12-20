"""Filialni tozalash — to'liq yoki tanlab (doiralar bo'yicha).

docs/DATABASE_MAP.md §5.2 dagi skriptning kod ko'rinishi: bitta
tranzaksiya, faqat shu filialga tegishli yozuvlar. Filialning o'zi,
omborlari, kassalari, sotuv nuqtalari, foydalanuvchilari, tovarlar va
mijozlar qoladi. Boshqa filiallarga tegilmaydi.

Doiralar (bir nechtasi birga bo'lishi mumkin, har biri mustaqil):

- ``sales``      — sotuvlar, sotuv qatorlari, to'lovlar, tahrir tarixi, fiskal
                   cheklar, qaytarishlar (qatorlari, to'lovlari), sotuvdan kelib
                   chiqqan qarz harakat YOZUVLARI (mijoz balansi o'zgarmaydi —
                   uni ham qaytarish uchun ``debts``), sotuv turidagi qoldiq
                   harakatlari — SOTILGAN MIQDOR QOLDIQQA QAYTADI (o'chirilayotgan
                   harakatlar yig'indisining teskarisi, sotuv bo'lmagandek),
                   1C navbatidagi sotuv/qaytarish. Markirovka kodlari
                   o'chmaydi — «omborda» holatiga qaytadi.
- ``write_offs`` — filial omborlaridagi HISOBDAN CHIQARISH harakatlari (WRITE_OFF:
                   1C WRITE_OFF hujjatlari, manfiy STOCK hujjatlari, qo'lda chiqarish) —
                   yozuvlar o'chadi, chiqarilgan miqdor qoldiqqa QAYTADI (chiqarish
                   bo'lmagandek); 1C navbatidagi shu harakatlar.
- ``debts``      — filialga bog'liq qarz/to'lov harakatlari (shu filial sotuvi
                   yoki shu filial kassasi orqali), mijoz balansi TESKARI
                   qaytariladi (UZS oynasi ham, valyuta balanslari ham).
- ``stocks``     — filial omborlarining qoldiq qatorlari va butun harakat
                   tarixi, 1C navbatidagi shu harakatlar.
- ``prices``     — filialga kiritilgan narxlar (kompaniya/umumiy narx qoladi).
- ``promotions`` — filialga bog'langan aksiyalar va ularning tovar ro'yxati.
- ``labels``     — filialning etiketka so'rovlari.
- ``kitchen``    — OSHXONA buyurtmalari (v1 stol hisoblari va v2 buyurtmalar): qatorlari,
                   ticketlar, buyurtma qaytarishlari, joy bandliklari (seatings), chop
                   navbati, buyurtmaga bog'liq porsiya harakatlari (RESERVE/RELEASE/CONSUME/
                   RESTOCK — kun balanslarida band/berilgan/qaytgan 0 bo'ladi, kirim qoladi),
                   buyurtma hodisalari va idempotency kalitlari. Zal/stol/qavat, bo'limlar,
                   bronlar, kunlar va kirimlar, sozlamalar QOLADI.
- ``full``       — yuqoridagilarning hammasi.

Oshxona filialida ``sales`` tozalanganda yopilgan stol hisoblari sotuvdan UZILADI
(`kitchen_orders.sale_id`, `kitchen_order_returns.sale_return_id` → NULL) — aks holda
Postgres FK `DELETE FROM sales` ni rad etardi (2026-11-10). Sotuvdan hisoblangan /
sotuvda ishlatilgan kashbek bonusi ham sotuv bilan ketadi, mijoz `bonus_balance` teskari qaytariladi.

Bu qaytarib bo'lmaydigan amal — panelda faqat SUPERADMIN, filial nomini
qo'lda yozib tasdiqlagandan keyin; pg_dump bo'lsa avval bazaning nusxasi.
"""

from dataclasses import asdict, dataclass, field

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from apps.audit.service import capture_sales, record_reset

SCOPES = ("sales", "write_offs", "debts", "stocks", "prices", "promotions", "labels", "kitchen")
SCOPE_LABELS = {
    "sales": "Sotuvlar",
    "write_offs": "Hisobdan chiqarishlar",
    "debts": "Qarzlar",
    "stocks": "Qoldiqlar",
    "prices": "Narxlar",
    "promotions": "Aksiyalar",
    "labels": "Etiketka so'rovlari",
    "kitchen": "Oshxona buyurtmalari",
}

# Filial bo'yicha sotuv, ombor va kassa id'lari — hamma so'rov shulardan boshlanadi
_SALES = "SELECT id FROM sales WHERE branch_id = :b"
_WH = "SELECT id FROM warehouses WHERE branch_id = :b"
_CB = "SELECT id FROM cashboxes WHERE branch_id = :b"
_RETURNS = f"SELECT id FROM sale_returns WHERE sale_id IN ({_SALES})"
_PROMOS = "SELECT id FROM promotions WHERE branch_id = :b"
_MOVES = f"SELECT id FROM stock_movements WHERE warehouse_id IN ({_WH})"
_WRITE_OFFS = f"SELECT id FROM stock_movements WHERE warehouse_id IN ({_WH}) AND movement_type = 'WRITE_OFF'"
# 1C bekor qilgan (deleted_at) chiqarishlar — miqdori allaqachon qaytgan, qayta qaytarilmaydi
_LIVE_WRITE_OFFS = "movement_type = 'WRITE_OFF' AND deleted_at IS NULL"
# Filialga bog'liq qarz harakatlari: shu filial sotuvidan yoki shu filial kassasidan
_DEBTS = f"sale_id IN ({_SALES}) OR cashbox_id IN ({_CB})"
_SALE_MOVEMENTS = "('SALE','RETURN','SALE_CANCEL','RETURN_CANCEL','SALE_EDIT')"
# Oshxona: filial buyurtmalari (v1 stol hisoblari + v2), kunlar; buyurtmadan kelib chiqqan porsiya harakatlari
_KORDERS = "SELECT id FROM kitchen_orders WHERE branch_id = :b"
_KDAYS = "SELECT id FROM kitchen_days WHERE branch_id = :b"
_KORDER_MOVEMENTS = "('RESERVE','RELEASE','CONSUME','RESTOCK')"
_KORDER_EVENTS = "('order.changed','ticket.changed','kitchen.item.ready','occupancy.changed','print.job.changed')"
# Sotuvga bog'liq kashbek harakatlari (hisoblangan ACCRUAL, ishlatilgan SPEND, storno tuzatishlari)
_BONUS_TX = f"SELECT id FROM customer_bonus_transactions WHERE sale_id IN ({_SALES})"


def normalize_scopes(raw) -> set[str]:
    """Formadan kelgan doiralar → yakuniy to'plam. ``full`` = hammasi."""
    items = {str(x).strip() for x in (raw or [])}
    if "full" in items:
        return set(SCOPES)
    return {x for x in items if x in SCOPES}


@dataclass
class BranchResetPreview:
    # sales
    sales: int = 0
    sale_items: int = 0
    payments: int = 0
    revisions: int = 0
    fiscal_receipts: int = 0
    returns: int = 0
    return_items: int = 0
    return_payments: int = 0
    debt_transactions: int = 0     # sotuvdan kelib chiqqan qarz harakat yozuvlari
    marking_codes: int = 0
    sale_movements: int = 0        # sotuv turidagi qoldiq harakatlari
    restore_rows: int = 0          # qoldig'i qaytariladigan tovar×ombor qatorlari
    restore_units: float = 0       # qoldiqqa qaytadigan jami miqdor (sotilgan − qaytarilgan)
    pending_sync: int = 0          # 1C ga hali yetib bormagan sotuv/qaytarish
    # write_offs
    write_offs: int = 0            # WRITE_OFF harakatlari (filial omborlari)
    write_off_docs: int = 0        # hujjatlar soni
    write_off_units: float = 0     # qoldiqqa qaytadigan jami miqdor
    # debts
    branch_debts: int = 0          # filialga bog'liq qarz/to'lov harakatlari
    debt_customers: int = 0        # balansi qaytariladigan mijozlar
    debt_reversal: float = 0       # UZS balansga qo'shiladigan yig'indi (+ qarz kamayadi)
    # stocks
    stocks: int = 0
    movements: int = 0
    pending_stock_sync: int = 0
    # prices
    prices: int = 0
    # promotions
    promotions: int = 0
    promotion_products: int = 0
    # labels
    label_requests: int = 0
    # sales → oshxona bog'lanishlari va kashbek
    kitchen_linked_orders: int = 0     # sotuvga bog'langan (yopilgan) stol hisoblari — sotuvdan uziladi
    bonus_transactions: int = 0        # sotuvga bog'liq kashbek harakatlari
    bonus_reversal: float = 0          # mijoz bonus balansiga qaytadigan yig'indi (− ishlatilgan, + hisoblangan)
    # kitchen
    kitchen_orders: int = 0
    kitchen_open_orders: int = 0       # hali yopilmagan (OPEN) hisoblar — ular ham o'chadi
    kitchen_order_items: int = 0
    kitchen_tickets: int = 0
    kitchen_returns: int = 0
    kitchen_seatings: int = 0
    kitchen_print_jobs: int = 0
    kitchen_movements: int = 0         # buyurtmadan kelib chiqqan porsiya harakatlari
    kitchen_events: int = 0
    warehouses: list = field(default_factory=list)   # (id, name) — Excel havolalari uchun

    def total(self, scope: str) -> int:
        """Doira uchun sarlavhadagi asosiy raqam."""
        return {
            "sales": self.sales, "write_offs": self.write_offs, "debts": self.branch_debts, "stocks": self.stocks,
            "prices": self.prices, "promotions": self.promotions, "labels": self.label_requests,
            "kitchen": self.kitchen_orders,
        }[scope]


async def preview_branch_reset(session: AsyncSession, branch_id: int) -> BranchResetPreview:
    """Nima o'chishini sanab beradi — hech narsani o'zgartirmaydi."""
    p = {"b": branch_id}

    async def count(sql: str) -> int:
        return int((await session.execute(text(sql), p)).scalar() or 0)

    pv = BranchResetPreview(
        sales=await count("SELECT count(*) FROM sales WHERE branch_id = :b"),
        sale_items=await count(f"SELECT count(*) FROM sale_items WHERE sale_id IN ({_SALES})"),
        payments=await count(f"SELECT count(*) FROM payments WHERE sale_id IN ({_SALES})"),
        revisions=await count(f"SELECT count(*) FROM sale_revisions WHERE sale_id IN ({_SALES})"),
        fiscal_receipts=await count(f"SELECT count(*) FROM fiscal_receipts WHERE sale_id IN ({_SALES})"),
        returns=await count(f"SELECT count(*) FROM sale_returns WHERE sale_id IN ({_SALES})"),
        return_items=await count(f"SELECT count(*) FROM sale_return_items WHERE return_id IN ({_RETURNS})"),
        return_payments=await count(f"SELECT count(*) FROM return_payments WHERE return_id IN ({_RETURNS})"),
        debt_transactions=await count(
            f"SELECT count(*) FROM customer_transactions WHERE sale_id IN ({_SALES})"),
        marking_codes=await count(f"SELECT count(*) FROM marking_codes WHERE sale_id IN ({_SALES})"),
        sale_movements=await count(
            f"SELECT count(*) FROM stock_movements WHERE warehouse_id IN ({_WH}) "
            f"AND movement_type IN {_SALE_MOVEMENTS}"),
        pending_sync=await count(
            "SELECT count(*) FROM sync_queue WHERE status IN ('PENDING','PROCESSING') AND ("
            f"(entity_type = 'SALE' AND entity_id IN ({_SALES})) OR "
            f"(entity_type = 'RETURN' AND entity_id IN ({_RETURNS})))"),
        branch_debts=await count(f"SELECT count(*) FROM customer_transactions WHERE {_DEBTS}"),
        debt_customers=await count(
            f"SELECT count(DISTINCT customer_id) FROM customer_transactions WHERE {_DEBTS}"),
        stocks=await count(f"SELECT count(*) FROM stocks WHERE warehouse_id IN ({_WH})"),
        movements=await count(f"SELECT count(*) FROM stock_movements WHERE warehouse_id IN ({_WH})"),
        pending_stock_sync=await count(
            "SELECT count(*) FROM sync_queue WHERE status IN ('PENDING','PROCESSING') "
            f"AND entity_type = 'STOCK_MOVEMENT' AND entity_id IN ({_MOVES})"),
        prices=await count("SELECT count(*) FROM prices WHERE branch_id = :b"),
        promotions=await count("SELECT count(*) FROM promotions WHERE branch_id = :b"),
        promotion_products=await count(
            f"SELECT count(*) FROM promotion_products WHERE promotion_id IN ({_PROMOS})"),
        label_requests=await count("SELECT count(*) FROM label_requests WHERE branch_id = :b"),
        kitchen_linked_orders=await count(f"SELECT count(*) FROM kitchen_orders WHERE sale_id IN ({_SALES})"),
        bonus_transactions=await count(f"SELECT count(*) FROM customer_bonus_transactions WHERE sale_id IN ({_SALES})"),
        kitchen_orders=await count("SELECT count(*) FROM kitchen_orders WHERE branch_id = :b"),
        kitchen_open_orders=await count("SELECT count(*) FROM kitchen_orders WHERE branch_id = :b AND status = 'OPEN'"),
        kitchen_order_items=await count(f"SELECT count(*) FROM kitchen_order_items WHERE order_id IN ({_KORDERS})"),
        kitchen_tickets=await count("SELECT count(*) FROM kitchen_tickets WHERE branch_id = :b"),
        kitchen_returns=await count(f"SELECT count(*) FROM kitchen_order_returns WHERE order_id IN ({_KORDERS})"),
        kitchen_seatings=await count("SELECT count(*) FROM kitchen_seatings WHERE branch_id = :b"),
        kitchen_print_jobs=await count("SELECT count(*) FROM kitchen_print_jobs WHERE branch_id = :b"),
        kitchen_movements=await count(
            f"SELECT count(*) FROM kitchen_day_movements WHERE day_id IN ({_KDAYS}) AND type IN {_KORDER_MOVEMENTS}"),
        kitchen_events=await count(f"SELECT count(*) FROM kitchen_events WHERE branch_id = :b AND type IN {_KORDER_EVENTS}"),
    )
    pv.bonus_reversal = float((await session.execute(text(
        f"SELECT coalesce(-sum(amount), 0) FROM customer_bonus_transactions WHERE sale_id IN ({_SALES})"), p)).scalar() or 0)
    restore = (await session.execute(text(
        "SELECT count(*), coalesce(sum(-q), 0) FROM ("
        "  SELECT sum(quantity) AS q FROM stock_movements"
        f"  WHERE warehouse_id IN ({_WH}) AND movement_type IN {_SALE_MOVEMENTS}"
        "  GROUP BY product_id, warehouse_id) t"), p)).one()
    pv.restore_rows, pv.restore_units = int(restore[0] or 0), float(restore[1] or 0)
    wo = (await session.execute(text(
        "SELECT count(*), count(DISTINCT coalesce(document_id, '')), coalesce(sum(-quantity), 0) "
        f"FROM stock_movements WHERE warehouse_id IN ({_WH}) AND {_LIVE_WRITE_OFFS}"), p)).one()
    pv.write_offs, pv.write_off_docs, pv.write_off_units = int(wo[0] or 0), int(wo[1] or 0), float(wo[2] or 0)
    pv.debt_reversal = float((await session.execute(text(
        "SELECT coalesce(sum(CASE WHEN transaction_type = 'SALE' THEN amount ELSE -amount END), 0) "
        f"FROM customer_transactions WHERE ({_DEBTS}) AND coalesce(currency, 'UZS') = 'UZS'"), p)).scalar() or 0)
    pv.warehouses = [(r[0], r[1]) for r in (await session.execute(
        text("SELECT id, name FROM warehouses WHERE branch_id = :b AND deleted_at IS NULL ORDER BY id"),
        p)).all()]
    return pv


def _steps(scopes: set[str]) -> list[str]:
    """Tanlangan doiralar uchun SQL qadamlari. Tartib FK bog'lanishlariga mos:
    avval bolalar, keyin otalar; qarzlar sotuvdan OLDIN (sotuvga bog'liq
    harakatlar hali turganda balans qaytarilsin)."""
    steps: list[str] = []
    if "debts" in scopes:
        steps += [
            # Mijoz balansi TESKARI qaytariladi:
            # SALE: balans -amount edi → +amount; PAYMENT/RETURN/CORRECTION/BONUS: +amount edi → -amount
            "UPDATE customer_balances cb SET amount = cb.amount + d.rev FROM ("
            "  SELECT customer_id, coalesce(currency, 'UZS') AS currency,"
            "         SUM(CASE WHEN transaction_type = 'SALE' THEN amount ELSE -amount END) AS rev"
            f"  FROM customer_transactions WHERE {_DEBTS} GROUP BY customer_id, coalesce(currency, 'UZS')) d "
            "WHERE cb.customer_id = d.customer_id AND cb.currency = d.currency",
            "UPDATE customers c SET balance = c.balance + d.rev FROM ("
            "  SELECT customer_id, SUM(CASE WHEN transaction_type = 'SALE' THEN amount ELSE -amount END) AS rev"
            f"  FROM customer_transactions WHERE ({_DEBTS}) AND coalesce(currency, 'UZS') = 'UZS'"
            "  GROUP BY customer_id) d "
            "WHERE c.id = d.customer_id",
            f"DELETE FROM customer_transactions WHERE {_DEBTS}",
        ]
    if "sales" in scopes:
        steps += [
            # 0) 1C navbati — sotuv/qaytarish id'lari hali turganda, ENG AVVAL
            f"DELETE FROM sync_queue WHERE (entity_type = 'SALE' AND entity_id IN ({_SALES})) "
            f"OR (entity_type = 'RETURN' AND entity_id IN ({_RETURNS}))",
            # 1) qaytarishlar
            f"DELETE FROM return_payments WHERE return_id IN ({_RETURNS})",
            f"DELETE FROM sale_return_items WHERE return_id IN ({_RETURNS})",
            f"DELETE FROM sale_returns WHERE sale_id IN ({_SALES})",
            # 2) sotuvdan kelib chiqqan qarz harakat yozuvlari (balans o'zgarmaydi — ``debts`` alohida)
            f"DELETE FROM customer_transactions WHERE sale_id IN ({_SALES})",
            # 2a) kashbek: sotuvdan hisoblangan / sotuvda ishlatilgan bonus harakatlari ketadi, mijoz bonus
            #     balansi teskari qaytariladi (ACCRUAL +x edi → −x; SPEND −y edi → +y); 1C navbatidagi BONUS ham
            f"DELETE FROM sync_queue WHERE entity_type = 'BONUS' AND entity_id IN ({_BONUS_TX})",
            "UPDATE customers c SET bonus_balance = c.bonus_balance - d.total FROM ("
            f"  SELECT customer_id, sum(amount) AS total FROM customer_bonus_transactions WHERE sale_id IN ({_SALES})"
            "  GROUP BY customer_id) d WHERE c.id = d.customer_id",
            f"DELETE FROM customer_bonus_transactions WHERE sale_id IN ({_SALES})",
            # 2b) oshxona: yopilgan stol hisoblari sotuvdan uziladi (FK) — hisobning o'zi ``kitchen`` doirasida
            f"UPDATE kitchen_orders SET sale_id = NULL WHERE sale_id IN ({_SALES})",
            f"UPDATE kitchen_order_returns SET sale_return_id = NULL WHERE sale_return_id IN ({_RETURNS})",
            # 3) fiskal; markirovka — o'chmaydi, sotuvdan uziladi; sotuv turidagi qoldiq harakatlari
            f"DELETE FROM fiscal_receipts WHERE sale_id IN ({_SALES})",
            f"UPDATE marking_codes SET sale_id = NULL, status = 'IN_STOCK', sold_at = NULL "
            f"WHERE sale_id IN ({_SALES})",
            # 3a) sotilgan miqdor qoldiqqa qaytadi: o'chirilayotgan sotuv turidagi
            #     harakatlar yig'indisining teskarisi (SALE −2, RETURN +1 → +1);
            #     qoldiq qatori yo'q bo'lsa yaratiladi
            "INSERT INTO stocks (product_id, warehouse_id, quantity, created_at) "
            "SELECT m.product_id, m.warehouse_id, -sum(m.quantity), now() FROM stock_movements m "
            f"WHERE m.warehouse_id IN ({_WH}) AND m.movement_type IN {_SALE_MOVEMENTS} "
            "GROUP BY m.product_id, m.warehouse_id "
            "ON CONFLICT (product_id, warehouse_id) DO UPDATE "
            "SET quantity = stocks.quantity + EXCLUDED.quantity, updated_at = now()",
            f"DELETE FROM stock_movements WHERE warehouse_id IN ({_WH}) AND movement_type IN {_SALE_MOVEMENTS}",
            # 4) sotuvning o'zi (tahrir tarixi bilan)
            f"DELETE FROM sale_revisions WHERE sale_id IN ({_SALES})",
            f"DELETE FROM payments WHERE sale_id IN ({_SALES})",
            f"DELETE FROM sale_items WHERE sale_id IN ({_SALES})",
            "DELETE FROM sales WHERE branch_id = :b",
        ]
    if "write_offs" in scopes:
        steps += [
            # chiqarilgan miqdor qoldiqqa qaytadi (chiqarish bo'lmagandek), keyin yozuvlar ketadi
            f"DELETE FROM sync_queue WHERE entity_type = 'STOCK_MOVEMENT' AND entity_id IN ({_WRITE_OFFS})",
            "INSERT INTO stocks (product_id, warehouse_id, quantity, created_at) "
            "SELECT m.product_id, m.warehouse_id, -sum(m.quantity), now() FROM stock_movements m "
            f"WHERE m.warehouse_id IN ({_WH}) AND m.{_LIVE_WRITE_OFFS} "
            "GROUP BY m.product_id, m.warehouse_id "
            "ON CONFLICT (product_id, warehouse_id) DO UPDATE "
            "SET quantity = stocks.quantity + EXCLUDED.quantity, updated_at = now()",
            f"DELETE FROM stock_movements WHERE warehouse_id IN ({_WH}) AND movement_type = 'WRITE_OFF'",
        ]
    if "stocks" in scopes:
        steps += [
            f"DELETE FROM sync_queue WHERE entity_type = 'STOCK_MOVEMENT' AND entity_id IN ({_MOVES})",
            f"DELETE FROM stock_movements WHERE warehouse_id IN ({_WH})",
            f"DELETE FROM stocks WHERE warehouse_id IN ({_WH})",
        ]
    if "prices" in scopes:
        steps.append("DELETE FROM prices WHERE branch_id = :b")
    if "promotions" in scopes:
        steps += [
            f"DELETE FROM promotion_products WHERE promotion_id IN ({_PROMOS})",
            "DELETE FROM promotions WHERE branch_id = :b",
        ]
    if "labels" in scopes:
        steps.append("DELETE FROM label_requests WHERE branch_id = :b")
    if "kitchen" in scopes:
        steps += [
            # bolalar → ota: chop navbati, ticketlar, buyurtma qaytarishlari, joy bandliklari, qatorlar, buyurtma
            "DELETE FROM kitchen_print_jobs WHERE branch_id = :b",
            f"DELETE FROM kitchen_tickets WHERE branch_id = :b OR order_id IN ({_KORDERS})",
            f"DELETE FROM kitchen_order_returns WHERE order_id IN ({_KORDERS})",
            "DELETE FROM kitchen_seatings WHERE branch_id = :b",
            f"DELETE FROM kitchen_order_items WHERE order_id IN ({_KORDERS})",
            "DELETE FROM kitchen_orders WHERE branch_id = :b",
            # porsiya ledgeri: buyurtmadan kelib chiqqan harakatlar ketadi, kun balansida band/berilgan/qaytgan 0 —
            # kirim (RECEIPT/ADJUSTMENT/CARRY) va yo'q qilish (WASTE/WRITE_OFF) qoladi
            f"DELETE FROM kitchen_day_movements WHERE day_id IN ({_KDAYS}) AND type IN {_KORDER_MOVEMENTS}",
            f"UPDATE kitchen_day_balances SET reserved = 0, consumed = 0, restocked = 0, version = version + 1 "
            f"WHERE day_id IN ({_KDAYS})",
            # buyurtma hodisalari va idempotency kalitlari (shu kalit yana ishlatilishi mumkin bo'lsin)
            f"DELETE FROM kitchen_events WHERE branch_id = :b AND type IN {_KORDER_EVENTS}",
            "DELETE FROM kitchen_idempotency_keys WHERE branch_id = :b",
        ]
    return steps


async def reset_branch(session: AsyncSession, branch_id: int, scopes=None,
                       actor: str | None = None, branch_name: str | None = None) -> BranchResetPreview:
    """Tozalashning o'zi. Chaqiruvchi tranzaksiyani boshqaradi (commit/rollback).
    ``scopes`` berilmasa — hammasi (``full``).

    `actor` / `branch_name` — audit uchun (kim, qaysi filial). O'chiriladigan
    sotuvlarning external_id'lari `reset_audits` ga yoziladi (resetdan keyin
    ham qoladi)."""
    chosen = set(SCOPES) if scopes is None else normalize_scopes(scopes)
    if not chosen:
        raise ValueError("Tozalash doirasi tanlanmagan")
    await session.execute(text("SET LOCAL statement_timeout = 0"))  # katta filialda DELETE'lar uzoq bo'lishi mumkin
    before = await preview_branch_reset(session, branch_id)
    # O'chirishdan OLDIN: sotuvlar snapshoti (audit). Faqat reset paytida ishlaydi.
    deleted_sales = await capture_sales(session, branch_id) if "sales" in chosen else []
    p = {"b": branch_id}
    for sql in _steps(chosen):
        await session.execute(text(sql), p)
    # Partiya (FIFO, 1C o'chiq kompaniya): qoldiq SQL bilan o'zgardi — filial omborlari partiyalari qoldiqqa tenglanadi
    if chosen & {"sales", "write_offs", "stocks"}:
        from apps.warehouse import lots as lot_svc
        wh = (await session.execute(text("SELECT id FROM warehouses WHERE branch_id = :b"), p)).scalars().all()
        await lot_svc.reconcile_if_enabled(session, warehouse_ids=wh,
                                           note="Filial tozalandi — partiyalar qoldiqqa tenglandi")
    # Audit: nima o'chgani (sotuvlar ID'lari bilan) — resetdan keyin ham qoladi
    record_reset(
        session, kind="BRANCH_RESET",
        scope=", ".join(SCOPE_LABELS[x] for x in SCOPES if x in chosen),
        actor=actor, counts=asdict(before), sales=deleted_sales,
        branch_id=branch_id, branch_name=branch_name,
    )
    # Jonli kanal: text() bayonotlarini emitter ko'rmaydi — kassalar qoldiq/narx
    # o'zgarganini commit'dan keyin `changed` (more: true) bilan bilsin.
    fields = set()
    if chosen & {"sales", "write_offs", "stocks"}:
        fields.add("stocks")
    if "prices" in chosen:
        fields.add("prices")
    if fields:
        from apps.realtime.emitter import UNKNOWN
        info = getattr(session, "sync_session", session).info
        for f in fields:
            info.setdefault("rt_pending", {}).setdefault(f, set()).add(UNKNOWN)
    if chosen & {"kitchen", "sales"}:
        # Oshxona ekranlari (ofitsiant/oshpaz/kassir WebSocket) xaritani, ochiq hisoblarni va sotuvlarni qayta o'qisin
        try:
            from apps.kitchen.v2.events import outbox
            if "kitchen" in chosen:
                outbox(session, "layout.changed", branch_id=branch_id, payload={"reset": True})
                outbox(session, "order.changed", branch_id=branch_id, payload={"reset": True})
            if "sales" in chosen:
                outbox(session, "sale.changed", branch_id=branch_id, payload={"kind": "reset"})
        except Exception:  # noqa: BLE001 — signal chiqmasa ham tozalash to'g'ri
            pass
    return before
