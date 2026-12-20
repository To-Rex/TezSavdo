"""Kompaniya ma'lumotlarini tozalash — to'liq yoki qisman.

Har kompaniya O'Z bazasida (multi-tenant), shuning uchun tozalash = shu
bazadagi jadvallarni bo'shatish. Doiralar (bir nechtasi birga bo'lishi mumkin):

- ``sales``    — sotuvlar, qaytarishlar, to'lovlar, tahrir tarixi, fiskal cheklar,
                 sotuvdan kelib chiqqan qarz harakatlari (mijoz balansi qaytariladi),
                 sotuv turidagi qoldiq harakatlari — **sotilgan miqdor qoldiqqa
                 qaytariladi** (qoldiq qatorlari tiklanadi; tovarlar tozalanmasa),
                 1C navbatidagi sotuv/qaytarish.
                 Markirovka kodlari o'chmaydi — «omborda» holatiga qaytadi.
- ``products`` — tovarlar, kategoriya, brend, shtrix-kodlar, narxlar, qoldiq va
                 tarixi, tarozi PLU, aksiyalar, markirovka kodlari. Sotuv qatorlari
                 tovarga bog'langani uchun ``sales`` ham avtomatik qo'shiladi.
- ``users``    — kompaniya foydalanuvchilari (1C hisobi ham), tokenlari, joylashuv,
                 ish sessiyalari, bildirishnoma holatlari; sotuvlarda kassir bo'sh qoladi,
                 qurilmalar foydalanuvchisiz qoladi. Markaziy login indeksi tozalanadi.
- ``full``     — yuqoridagilar + mijozlar (balans, qarz tarixi), filial/ombor/kassa
                 tuzilmasi, qurilmalar, bildirishnomalar, 1C navbati. Kompaniya qatori,
                 1C jurnali (sync_logs), API loglari, xavfsizlik kalitlari va dastur
                 versiyalari qoladi.

Qaytarib bo'lmaydigan amal: panelda faqat SUPERADMIN, kompaniya nomini qo'lda
yozib tasdiqlaydi; bitta tranzaksiya; pg_dump mavjud bo'lsa tozalashdan oldin
bazaning to'liq nusxasi (``backups/`` va MinIO) olinadi.
"""
import asyncio
import os
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession

from apps.audit.service import capture_sales, record_reset
from apps.database_backup import pg_tools
from config import tenancy
from config.redis import get_redis
from config.tasks import spawn

SCOPES = ("sales", "products", "users", "full")
SCOPE_LABELS = {
    "sales": "Sotuvlar",
    "products": "Tovarlar",
    "users": "Xodimlar",
    "full": "To'liq",
}

# Doira → jadvallar (ko'rsatish va sanash uchun). Tartib: avval bolalar.
SALES_TABLES = [
    "sale_revisions", "payments", "sale_items", "return_payments", "sale_return_items",
    "sale_returns", "fiscal_receipts", "sales",
]
# promotion_categories — promotions va product_categories ga FK; ro'yxatda bo'lmasa
# TRUNCATE promotions/product_categories rad etiladi.
PRODUCT_TABLES = [
    "promotion_products", "promotion_categories", "promotions", "scale_slots", "stocks",
    "stock_movements", "prices", "product_barcodes", "marking_codes", "products",
    "product_categories", "product_brands",
]
# Stansiyalar va smena hisobotlari foydalanuvchiga (va filialga) FK bilan bog'langan —
# ro'yxatda bo'lmasa TRUNCATE users ni Postgres bo'sh jadvalda ham rad etadi.
USER_TABLES = [
    "notification_user_status", "access_tokens", "locations", "working_sessions", "user_warehouses",
    "shift_reports", "pos_stations", "users",
]
# To'liq tozalashning asosiy (ko'rsatiladigan) qo'shimcha jadvallari — haqiqiy ro'yxat `full_tables()` dan
# (modellardan, FK bo'yicha to'liq) olinadi; bu ro'yxat faqat moslik uchun qoladi.
FULL_EXTRA_TABLES = [
    "customer_transactions", "customer_balances", "customers", "notifications", "devices",
    "branch_settings", "receipt_templates", "banners",
    "cashboxes", "warehouses", "branches", "sync_queue",
]
# To'liq tozalashda ham QOLADI
KEEP_TABLES = ["companies", "alembic_version", "sync_logs", "security_keys", "apps",
               "app_versions", "desktop_app_versions", "reset_audits"]

# Oshxona jadvallari — bitta guruh bo'lib ko'rsatiladi (to'liq tozalashda hammasi ketadi)
KITCHEN_PREFIX = "kitchen_"

TABLE_LABELS = {
    "sales": "Sotuvlar", "sale_items": "Sotuv qatorlari", "payments": "To'lovlar",
    "sale_returns": "Qaytarishlar", "sale_return_items": "Qaytarish qatorlari",
    "return_payments": "Qaytarish to'lovlari", "sale_revisions": "Sotuv tahrir tarixi",
    "fiscal_receipts": "Fiskal cheklar",
    "products": "Tovarlar", "product_categories": "Kategoriyalar", "product_brands": "Brendlar",
    "product_barcodes": "Shtrix-kodlar", "prices": "Narxlar", "stocks": "Qoldiq qatorlari",
    "stock_movements": "Qoldiq tarixi (harakatlar)", "scale_slots": "Tarozi PLU",
    "promotions": "Aksiyalar", "promotion_products": "Aksiya tovarlari",
    "promotion_categories": "Aksiya kategoriyalari", "marking_codes": "Markirovka kodlari",
    "users": "Xodimlar", "access_tokens": "Kirish tokenlari", "locations": "Joylashuvlar",
    "working_sessions": "Ish sessiyalari", "notification_user_status": "Bildirishnoma holatlari",
    "user_warehouses": "Foydalanuvchi omborlari",
    "shift_reports": "Smena hisobotlari (X/Z)", "pos_stations": "Kassa stansiyalari",
    "customers": "Mijozlar", "customer_balances": "Mijoz balanslari", "customer_transactions": "Qarz/to'lov harakatlari",
    "notifications": "Bildirishnomalar", "devices": "Qurilmalar", "cashboxes": "Kassalar",
    "warehouses": "Omborlar", "branches": "Filiallar",
    "branch_settings": "Filial sozlamalari", "receipt_templates": "Chek shablonlari",
    "banners": "Mijoz ilovasi bannerlari",
    "sync_queue": "1C navbati",
    "cashback_rules": "Kashbek qoidalari", "customer_bonus_transactions": "Kashbek bonus harakatlari",
    "customer_bonus_lots": "Kashbek partiyalari (muddat)", "customer_bonus_lot_uses": "Kashbek sarf izi",
    "product_expiry": "Yaroqlilik muddatlari", "product_image_jobs": "Rasm topish vazifalari",
    "product_image_job_items": "Rasm topish qatorlari", "label_requests": "Etiketka so'rovlari",
    "product_images": "Tovarning qo'shimcha rasmlari (galereya)",
    "product_bundle_items": "To'plam tarkibi (sovg'a to'plamlari)",
    "nasiya_product_tags": "Nasiya tovar tamg'alari",
    "cart_removals": "Savatdan o'chirilganlar", "stock_analyses": "Qoldiq tahlillari", "stock_analysis_rows": "Qoldiq tahlili qatorlari",
    "supervisor_grant_uses": "Rahbar tasdiqlari",
    "kitchen_orders": "Oshxona: buyurtmalar (stol hisoblari)", "kitchen_order_items": "Oshxona: buyurtma qatorlari",
    "kitchen_tickets": "Oshxona: ticketlar", "kitchen_order_returns": "Oshxona: buyurtma qaytarishlari",
    "kitchen_seatings": "Oshxona: joy bandliklari", "kitchen_reservations": "Oshxona: bronlar",
    "kitchen_halls": "Oshxona: zallar", "kitchen_tables": "Oshxona: joylar (stollar)", "kitchen_floors": "Oshxona: qavatlar",
    "kitchen_stations": "Oshxona: bo'limlar", "kitchen_station_members": "Oshxona: bo'lim a'zolari",
    "kitchen_product_settings": "Oshxona: taom sozlamalari", "kitchen_days": "Oshxona: kunlar",
    "kitchen_day_balances": "Oshxona: kun balanslari", "kitchen_day_movements": "Oshxona: porsiya harakatlari",
    "kitchen_events": "Oshxona: hodisalar", "kitchen_idempotency_keys": "Oshxona: idempotency kalitlari",
    "kitchen_print_agents": "Oshxona: chop agentlari", "kitchen_printers": "Oshxona: printerlar",
    "kitchen_print_routes": "Oshxona: chop yo'nalishlari", "kitchen_print_jobs": "Oshxona: chop navbati",
    "kitchen_print_pairing_codes": "Oshxona: chop ulanish kodlari", "kitchen_images": "Oshxona: rasm yuklamalari",
    "kitchen_price_history": "Oshxona: narx tarixi", "kitchen_branch_settings": "Oshxona: filial sozlamalari",
    "kitchen_attendance_policies": "Oshxona: davomat siyosati", "kitchen_attendance_sessions": "Oshxona: davomat sessiyalari",
    "kitchen_attendance_corrections": "Oshxona: davomat tuzatishlari", "kitchen_attendance_challenges": "Oshxona: davomat kodlari",
}


def label_of(table: str) -> str:
    return TABLE_LABELS.get(table, table)


def _all_tables() -> list[str]:
    """Tenant bazasidagi hamma jadval (modellar bo'yicha) — ``companies`` kabi saqlanadiganlardan tashqari."""
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.base.models import Base
    return [t.name for t in Base.metadata.sorted_tables if t.name not in KEEP_TABLES]


def fk_closure(tables) -> list[str]:
    """Berilgan jadvallar + ularga (bevosita yoki zanjir bilan) FK bilan bog'langan BOLA jadvallar.
    TRUNCATE ro'yxatda bo'lmagan bola jadval bo'lsa Postgres rad etadi ("cannot truncate a table referenced in a
    foreign key constraint") — oshxona filialida `kitchen_orders.sale_id`, `kitchen_order_items.product_id`,
    `kitchen_days.branch_id` kabi (2026-11-10). Ro'yxat modellardan hisoblanadi: yangi jadval qo'shilsa o'zi kiradi.
    Saqlanadigan (`KEEP_TABLES`) jadvallar kirmaydi."""
    import apps  # noqa: F401
    from apps.base.models import Base
    chosen = [t for t in tables]
    seen = set(chosen)
    changed = True
    while changed:
        changed = False
        for t in Base.metadata.sorted_tables:
            if t.name in seen or t.name in KEEP_TABLES:
                continue
            if any(fk.column.table.name in seen for fk in t.foreign_keys):
                chosen.append(t.name)
                seen.add(t.name)
                changed = True
    return chosen


def full_tables() -> list[str]:
    """To'liq tozalash: KEEP_TABLES dan tashqari hamma jadval (sotuv/tovar/foydalanuvchi/oshxona/mijoz/filial…)."""
    return _all_tables()


def kitchen_tables() -> list[str]:
    return [t for t in _all_tables() if t.startswith(KITCHEN_PREFIX)]


def extra_full_tables() -> list[str]:
    """To'liq tozalashda ko'rsatish uchun: asosiy guruhlarga kirmagan jadvallar (oshxona ham shu yerda)."""
    base = set(SALES_TABLES + PRODUCT_TABLES + USER_TABLES)
    return [t for t in full_tables() if t not in base]

_SALE_MOVEMENTS = "('SALE','RETURN','SALE_CANCEL','RETURN_CANCEL','SALE_EDIT')"

# Sotuv harakatlari ishorali (SALE −2, RETURN +1, CANCEL/EDIT — farq). Harakatlar
# o'chirilishidan oldin ularning ta'siri qoldiqqa qaytariladi: -SUM(quantity)
# qo'shiladi; qoldiq qatori yo'q bo'lsa yaratiladi. Bu branch reset bilan bir xil
# mantiq — sotuvlar tarixi bilan birga sotilgan miqdor ham omborga qaytadi.
_RESTORE_SALE_STOCK_SQL = (
    "INSERT INTO stocks (product_id, warehouse_id, quantity, created_at) "
    "SELECT m.product_id, m.warehouse_id, -sum(m.quantity), now() FROM stock_movements m "
    f"WHERE m.movement_type IN {_SALE_MOVEMENTS} AND m.warehouse_id IS NOT NULL "
    "GROUP BY m.product_id, m.warehouse_id "
    "ON CONFLICT (product_id, warehouse_id) DO UPDATE "
    "SET quantity = stocks.quantity + EXCLUDED.quantity, updated_at = now()"
)


def normalize_scopes(raw) -> set[str]:
    """Formadan kelgan doiralar → yakuniy to'plam (bog'liqliklar bilan)."""
    scopes = {str(x).strip() for x in (raw or []) if str(x).strip() in SCOPES}
    if "full" in scopes:
        return set(SCOPES)
    if "products" in scopes:
        scopes.add("sales")  # sale_items/sale_return_items → products (FK)
    return scopes


def scope_tables(scopes: set[str]) -> list[str]:
    """Doiralar → bo'shaydigan jadvallar (ko'rsatish/sanash uchun). ``full`` — hamma (KEEP_TABLES dan tashqari);
    ``products`` — tovar jadvallari + ularga FK bilan bog'langan bolalar (oshxona qatorlari, yaroqlilik, kashbek qoidasi…)."""
    if "full" in scopes:
        return full_tables()
    tables: list[str] = []
    if "sales" in scopes:
        tables += SALES_TABLES
    if "products" in scopes:
        tables += [t for t in fk_closure(PRODUCT_TABLES) if t not in tables]
    if "users" in scopes:
        tables += [t for t in USER_TABLES if t not in tables]
    return tables


@dataclass
class CompanyResetPreview:
    counts: dict = field(default_factory=dict)   # jadval → qator soni (hamma doiralar bo'yicha)
    sale_debt_transactions: int = 0              # sotuvga bog'liq qarz harakatlari
    sale_movements: int = 0                      # sotuv turidagi qoldiq harakatlari
    stock_restore_rows: int = 0                  # qoldig'i sotuv harakatlaridan tiklanadigan pozitsiyalar
    sold_marking_codes: int = 0                  # sotuvga bog'langan markirovka kodlari
    pending_sync: int = 0                        # 1C ga hali yetib bormagan sotuv/qaytarish
    sales_with_cashier: int = 0                  # kassiri bor sotuvlar (users doirasida bo'shaydi)

    def total(self, tables) -> int:
        return sum(self.counts.get(t, 0) for t in tables)


async def preview_company_reset(session: AsyncSession) -> CompanyResetPreview:
    """Nima o'chishini sanab beradi — hech narsani o'zgartirmaydi."""

    async def count(sql: str) -> int:
        return int((await session.execute(text(sql))).scalar() or 0)

    pv = CompanyResetPreview()
    for t in full_tables():
        try:
            pv.counts[t] = await count(f"SELECT count(*) FROM {t}")
        except Exception:  # noqa: BLE001 — eski bazada hali yaratilmagan jadval
            pv.counts[t] = 0
    pv.sale_debt_transactions = await count("SELECT count(*) FROM customer_transactions WHERE sale_id IS NOT NULL")
    pv.sale_movements = await count(f"SELECT count(*) FROM stock_movements WHERE movement_type IN {_SALE_MOVEMENTS}")
    pv.stock_restore_rows = await count(
        "SELECT count(*) FROM ("
        "  SELECT 1 FROM stock_movements"
        f"  WHERE movement_type IN {_SALE_MOVEMENTS} AND warehouse_id IS NOT NULL"
        "  GROUP BY product_id, warehouse_id) s")
    pv.sold_marking_codes = await count("SELECT count(*) FROM marking_codes WHERE sale_id IS NOT NULL")
    pv.pending_sync = await count(
        "SELECT count(*) FROM sync_queue WHERE status IN ('PENDING','PROCESSING') AND entity_type IN ('SALE','RETURN')")
    pv.sales_with_cashier = await count("SELECT count(*) FROM sales WHERE cashier_id IS NOT NULL")
    return pv


async def _existing(session: AsyncSession, tables: list[str]) -> list[str]:
    """Bazada haqiqatan bor jadvallar — eski tenantda hali yaratilmagan jadval TRUNCATE ni yiqitmasin."""
    rows = (await session.execute(text(
        "SELECT tablename FROM pg_tables WHERE schemaname = current_schema()"))).scalars().all()
    present = set(rows)
    return [t for t in tables if t in present]


async def _restart_sequences(session: AsyncSession, tables: list[str]) -> None:
    for t in tables:
        await session.execute(text(
            f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), 1, false) "
            f"WHERE pg_get_serial_sequence('{t}', 'id') IS NOT NULL"))


def _audit_counts(before: CompanyResetPreview) -> dict:
    """Audit uchun preview ko'rsatkichlari (JSONB — hammasi primitive)."""
    return {
        "tables": before.counts,
        "sale_movements": before.sale_movements,
        "stock_restore_rows": before.stock_restore_rows,
        "sale_debt_transactions": before.sale_debt_transactions,
        "sold_marking_codes": before.sold_marking_codes,
        "pending_sync": before.pending_sync,
        "sales_with_cashier": before.sales_with_cashier,
    }


async def reset_company(session: AsyncSession, scopes: set[str], actor: str | None = None) -> CompanyResetPreview:
    """Tozalashning o'zi. Chaqiruvchi tranzaksiyani boshqaradi (commit/rollback).
    Tartib FK bog'lanishlariga mos: avval bolalar, keyin otalar.

    `actor` — audit uchun (kim tozaladi). O'chiriladigan sotuvlarning
    external_id'lari `reset_audits` ga yoziladi (resetdan keyin ham qoladi)."""
    scopes = normalize_scopes(scopes)
    if not scopes:
        raise ValueError("Tozalash doirasi tanlanmagan")
    await session.execute(text("SET LOCAL statement_timeout = 0"))  # katta bazada TRUNCATE/DELETE uzoq bo'lishi mumkin
    before = await preview_company_reset(session)
    scope_label = ", ".join(SCOPE_LABELS[x] for x in SCOPES if x in scopes)
    # O'chirishdan OLDIN: sotuvlar snapshoti (audit). Oddiy so'rovlarda ishlamaydi.
    deleted_sales = await capture_sales(session) if "sales" in scopes else []

    if "full" in scopes:
        # KEEP_TABLES dan tashqari hamma jadval — oshxona, kashbek, yaroqlilik, rasm vazifalari ham: bitta TRUNCATE,
        # FK bo'yicha ro'yxatda bo'lmagan bola jadval qolmaydi (modellardan hisoblanadi)
        tables = await _existing(session, full_tables())
        await session.execute(text("TRUNCATE " + ", ".join(tables) + " RESTART IDENTITY"))
        record_reset(session, kind="COMPANY_RESET", scope=scope_label, actor=actor,
                     counts=_audit_counts(before), sales=deleted_sales)
        return before

    if "sales" in scopes:
        steps = [
            # 0) 1C navbati — sotuv/qaytarish/bonus (id'lar hali turganda)
            "DELETE FROM sync_queue WHERE entity_type IN ('SALE','RETURN')",
            "DELETE FROM sync_queue WHERE entity_type = 'BONUS' "
            "AND entity_id IN (SELECT id FROM customer_bonus_transactions WHERE sale_id IS NOT NULL)",
            # 0a) kashbek: sotuvga bog'liq bonus harakatlari ketadi, mijoz bonus balansi teskari qaytariladi
            "UPDATE customers c SET bonus_balance = c.bonus_balance - d.total FROM ("
            "  SELECT customer_id, sum(amount) AS total FROM customer_bonus_transactions WHERE sale_id IS NOT NULL"
            "  GROUP BY customer_id) d WHERE c.id = d.customer_id",
            "DELETE FROM customer_bonus_transactions WHERE sale_id IS NOT NULL",
            # 0b) oshxona: yopilgan stol hisoblari sotuvdan uziladi (FK `kitchen_orders.sale_id`)
            "UPDATE kitchen_orders SET sale_id = NULL WHERE sale_id IS NOT NULL",
            "UPDATE kitchen_order_returns SET sale_return_id = NULL WHERE sale_return_id IS NOT NULL",
            # 1) sotuvdan kelib chiqqan qarz harakatlari — mijoz balansi TESKARI qaytariladi
            #    (SALE: balans -amount edi → +amount; PAYMENT/RETURN/CORRECTION/BONUS: +amount edi → -amount)
            "UPDATE customer_balances cb SET amount = cb.amount + d.rev FROM ("
            "  SELECT customer_id, currency, SUM(CASE WHEN transaction_type = 'SALE' THEN amount ELSE -amount END) AS rev"
            "  FROM customer_transactions WHERE sale_id IS NOT NULL GROUP BY customer_id, currency) d "
            "WHERE cb.customer_id = d.customer_id AND cb.currency = d.currency",
            "UPDATE customers c SET balance = c.balance + d.rev FROM ("
            "  SELECT customer_id, SUM(CASE WHEN transaction_type = 'SALE' THEN amount ELSE -amount END) AS rev"
            "  FROM customer_transactions WHERE sale_id IS NOT NULL AND currency = 'UZS' GROUP BY customer_id) d "
            "WHERE c.id = d.customer_id",
            "DELETE FROM customer_transactions WHERE sale_id IS NOT NULL",
            # 2) markirovka — o'chmaydi, sotuvdan uziladi; sotuv turidagi qoldiq harakatlari
            "UPDATE marking_codes SET sale_id = NULL, status = 'IN_STOCK', sold_at = NULL WHERE sale_id IS NOT NULL",
            f"DELETE FROM stock_movements WHERE movement_type IN {_SALE_MOVEMENTS}",
            # 3) qaytarishlar, fiskal, sotuvning o'zi
            "DELETE FROM return_payments",
            "DELETE FROM sale_return_items",
            "DELETE FROM sale_returns",
            "DELETE FROM fiscal_receipts",
            "DELETE FROM sale_revisions",
            "DELETE FROM payments",
            "DELETE FROM sale_items",
            "DELETE FROM sales",
        ]
        if "products" not in scopes:
            # Qoldiq qatorlari qoladi (tovarlar tozalanmayapti): sotuv harakatlari
            # o'chirilishidan OLDIN sotilgan miqdor omborga qaytariladi.
            steps.insert(
                steps.index(f"DELETE FROM stock_movements WHERE movement_type IN {_SALE_MOVEMENTS}"),
                _RESTORE_SALE_STOCK_SQL,
            )
        for sql in steps:
            await session.execute(text(sql))
        await _restart_sequences(session, SALES_TABLES)

    if "products" in scopes:
        await session.execute(text("DELETE FROM sync_queue WHERE entity_type IN ('MARKING','STOCK_MOVEMENT')"))
        # Bitta TRUNCATE: tovarga FK bilan bog'langan HAMMA jadval ro'yxatda (sale_items/sale_return_items sales
        # doirasida bo'shagan; oshxona buyurtma qatorlari, kun balanslari, taom sozlamalari, yaroqlilik, kashbek
        # qoidalari, rasm vazifalari — modellardan hisoblanadi, aks holda Postgres rad etadi)
        tables = await _existing(session, fk_closure(PRODUCT_TABLES))
        await session.execute(text("TRUNCATE " + ", ".join(tables) + " RESTART IDENTITY"))

    if "users" in scopes:
        steps = [
            "UPDATE sales SET cashier_id = NULL WHERE cashier_id IS NOT NULL",
            "UPDATE sale_returns SET cashier_id = NULL WHERE cashier_id IS NOT NULL",
            "DELETE FROM notification_user_status",
            "DELETE FROM locations",
            "DELETE FROM working_sessions",
            "DELETE FROM access_tokens",
            "DELETE FROM user_warehouses",
            "DELETE FROM shift_reports",
            "DELETE FROM pos_stations",
            "DELETE FROM users",   # devices.user_id → SET NULL (FK)
        ]
        for sql in steps:
            await session.execute(text(sql))
        await _restart_sequences(session, USER_TABLES)

    # Partiya (FIFO, 1C o'chiq kompaniya): sotuvlar tozalanib qoldiq tiklandi — partiyalar qoldiqqa tenglanadi
    # (tovarlar ham tozalangan bo'lsa partiyalar ular bilan birga ketgan)
    if "sales" in scopes and "products" not in scopes:
        from apps.warehouse import lots as lot_svc
        await lot_svc.reconcile_if_enabled(session, note="Kompaniya sotuvlari tozalandi — partiyalar qoldiqqa tenglandi")
    # Audit: nima o'chgani (sotuvlar ID'lari bilan) — resetdan keyin ham qoladi
    record_reset(session, kind="COMPANY_RESET", scope=scope_label, actor=actor,
                 counts=_audit_counts(before), sales=deleted_sales)
    return before


# ---------- Tozalashdan oldin nusxa ----------
def backup_available() -> bool:
    return pg_tools.find_tool("pg_dump") is not None


async def dump_tenant_database(tenant, reason: str = "before_reset") -> str | None:
    """pg_dump -Fc → backups/company_<id>_<reason>_<vaqt>.dump (reason: before_reset | before_delete);
    MinIO'ga ham yuboriladi (fonda). pg_dump yo'q bo'lsa None (nusxa olinmaydi)."""
    from apps.database_backup.routes import BACKUPS_DIR, _parse_db_url, _upload_to_minio

    pg_dump = pg_tools.find_tool("pg_dump")
    if pg_dump is None:
        return None
    os.makedirs(BACKUPS_DIR, exist_ok=True)
    dbname, host, port, user, password = _parse_db_url(tenant.url)
    filename = f"company_{tenant.id}_{reason}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.dump"
    filepath = os.path.join(BACKUPS_DIR, filename)
    env = pg_tools.tool_env(pg_dump)
    if password:
        env["PGPASSWORD"] = password
    cmd = [pg_dump, "-Fc", "-h", host, "-p", port, "-d", dbname, "-f", filepath]
    if user:
        cmd[1:1] = ["-U", user]
    process = await asyncio.create_subprocess_exec(
        *cmd, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    _, stderr = await process.communicate()
    if process.returncode != 0:
        raise RuntimeError(f"pg_dump xato: {(stderr or b'').decode().strip()[:300]}")
    try:
        spawn(_upload_to_minio(filepath, f"database_backups/{filename}"))
    except Exception:  # noqa: BLE001 — MinIO bo'lmasa lokal fayl yetarli
        pass
    return filepath


# ---------- Tozalashdan keyin: kesh va markaziy indeks ----------
async def after_reset_cleanup(tenant_id: int, scopes: set[str]) -> None:
    """O'chirilgan foydalanuvchi/tovar keshda qolmasin; markaziy login indeksi tozalansin."""
    scopes = normalize_scopes(scopes)
    patterns = []
    if "users" in scopes:
        patterns.append(f"user:session:{tenant_id}:*")
    if "products" in scopes:
        patterns.append(f"retail:barcode:{tenant_id}:*")
    if patterns:
        try:
            r = await get_redis()
            if r is not None:
                for pat in patterns:
                    keys = [k async for k in r.scan_iter(match=pat, count=500)]
                    for i in range(0, len(keys), 500):
                        await r.delete(*keys[i:i + 500])
        except Exception as e:  # noqa: BLE001 — Redis bo'lmasa keshsiz ishlaydi
            print(f"[!] company reset: redis cache clear skipped: {e}")
    if "users" in scopes:
        try:
            async with tenancy.control_session() as cs:
                await cs.execute(delete(tenancy.UserIndex).where(tenancy.UserIndex.tenant_id == tenant_id))
                await cs.execute(delete(tenancy.TokenIndex).where(tenancy.TokenIndex.tenant_id == tenant_id))
                await cs.commit()
        except Exception as e:  # noqa: BLE001
            print(f"[!] company reset: control index clear skipped: {e}")


async def after_delete_cleanup(tenant_id: int) -> None:
    """O'chirilgan kompaniyadan keshda hech narsa qolmasin: sessiyalar, shtrix-kod keshi, jonli kanal oqimi.
    Markaziy indekslarni `tenancy.delete_tenant` o'zi tozalaydi."""
    try:
        r = await get_redis()
        if r is not None:
            for pat in (f"user:session:{tenant_id}:*", f"retail:barcode:{tenant_id}:*"):
                keys = [k async for k in r.scan_iter(match=pat, count=500)]
                for i in range(0, len(keys), 500):
                    await r.delete(*keys[i:i + 500])
            await r.delete(f"rt:{tenant_id}")
    except Exception as e:  # noqa: BLE001 — Redis bo'lmasa keshsiz ishlaydi
        print(f"[!] company delete: redis cache clear skipped: {e}")

