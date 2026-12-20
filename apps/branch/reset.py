"""Filialni "yangidek" qilish — sotuvlari, narxlari va qoldig'ini tozalash.

docs/DATABASE_MAP.md §5.2 dagi skriptning kod ko'rinishi: bitta
tranzaksiya, faqat shu filialga tegishli yozuvlar. Filialning o'zi,
omborlari, kassalari, foydalanuvchilari, tovarlar va mijozlar qoladi.
Markirovka kodlari o'chmaydi — sotuvdan uzilib "omborda" holatiga qaytadi.

Bu qaytarib bo'lmaydigan amal — panelda faqat SUPERADMIN, filial nomini
qo'lda yozib tasdiqlagandan keyin.
"""

from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# Filial bo'yicha sotuv va ombor id'lari — hamma so'rov shulardan boshlanadi
_SALES = "SELECT id FROM sales WHERE branch_id = :b"
_WH = "SELECT id FROM warehouses WHERE branch_id = :b"
_RETURNS = f"SELECT id FROM sale_returns WHERE sale_id IN ({_SALES})"


@dataclass
class BranchResetPreview:
    sales: int = 0
    sale_items: int = 0
    payments: int = 0
    returns: int = 0
    prices: int = 0
    stocks: int = 0
    movements: int = 0
    debt_transactions: int = 0
    marking_codes: int = 0
    pending_sync: int = 0          # 1C ga hali yetib bormagan sotuv/qaytarish
    warehouses: list = field(default_factory=list)   # (id, name) — CSV havolalari uchun


async def preview_branch_reset(session: AsyncSession, branch_id: int) -> BranchResetPreview:
    """Nima o'chishini sanab beradi — hech narsani o'zgartirmaydi."""
    p = {"b": branch_id}

    async def count(sql: str) -> int:
        return int((await session.execute(text(sql), p)).scalar() or 0)

    pv = BranchResetPreview(
        sales=await count(f"SELECT count(*) FROM sales WHERE branch_id = :b"),
        sale_items=await count(f"SELECT count(*) FROM sale_items WHERE sale_id IN ({_SALES})"),
        payments=await count(f"SELECT count(*) FROM payments WHERE sale_id IN ({_SALES})"),
        returns=await count(f"SELECT count(*) FROM sale_returns WHERE sale_id IN ({_SALES})"),
        prices=await count("SELECT count(*) FROM prices WHERE branch_id = :b"),
        stocks=await count(f"SELECT count(*) FROM stocks WHERE warehouse_id IN ({_WH})"),
        movements=await count(f"SELECT count(*) FROM stock_movements WHERE warehouse_id IN ({_WH})"),
        debt_transactions=await count(
            f"SELECT count(*) FROM customer_transactions WHERE sale_id IN ({_SALES})"),
        marking_codes=await count(f"SELECT count(*) FROM marking_codes WHERE sale_id IN ({_SALES})"),
        pending_sync=await count(
            "SELECT count(*) FROM sync_queue WHERE status IN ('PENDING','PROCESSING') AND ("
            f"(entity_type = 'SALE' AND entity_id IN ({_SALES})) OR "
            f"(entity_type = 'RETURN' AND entity_id IN ({_RETURNS})))"),
    )
    pv.warehouses = [(r[0], r[1]) for r in (await session.execute(
        text("SELECT id, name FROM warehouses WHERE branch_id = :b AND deleted_at IS NULL ORDER BY id"),
        p)).all()]
    return pv


async def reset_branch(session: AsyncSession, branch_id: int) -> BranchResetPreview:
    """Tozalashning o'zi. Chaqiruvchi tranzaksiyani boshqaradi (commit/rollback).
    Tartib FK bog'lanishlariga mos: avval bolalar, keyin otalar."""
    before = await preview_branch_reset(session, branch_id)
    p = {"b": branch_id}
    steps = [
        # 0) 1C navbati — sotuv/qaytarish id'lari hali turganda, ENG AVVAL
        f"DELETE FROM sync_queue WHERE (entity_type = 'SALE' AND entity_id IN ({_SALES})) "
        f"OR (entity_type = 'RETURN' AND entity_id IN ({_RETURNS}))",
        # 1) qaytarishlar
        f"DELETE FROM return_payments WHERE return_id IN ({_RETURNS})",
        f"DELETE FROM sale_return_items WHERE return_id IN ({_RETURNS})",
        f"DELETE FROM sale_returns WHERE sale_id IN ({_SALES})",
        # 2) sotuvdan kelib chiqqan qarz harakatlari
        f"DELETE FROM customer_transactions WHERE sale_id IN ({_SALES})",
        # 3) fiskal; markirovka — o'chmaydi, sotuvdan uziladi
        f"DELETE FROM fiscal_receipts WHERE sale_id IN ({_SALES})",
        f"UPDATE marking_codes SET sale_id = NULL, status = 'IN_STOCK', sold_at = NULL "
        f"WHERE sale_id IN ({_SALES})",
        # 4) sotuvning o'zi (tahrir tarixi bilan)
        f"DELETE FROM sale_revisions WHERE sale_id IN ({_SALES})",
        f"DELETE FROM payments WHERE sale_id IN ({_SALES})",
        f"DELETE FROM sale_items WHERE sale_id IN ({_SALES})",
        "DELETE FROM sales WHERE branch_id = :b",
        # 5) qoldiq va tarixi
        f"DELETE FROM stock_movements WHERE warehouse_id IN ({_WH})",
        f"DELETE FROM stocks WHERE warehouse_id IN ({_WH})",
        # 6) narxlar
        "DELETE FROM prices WHERE branch_id = :b",
    ]
    for sql in steps:
        await session.execute(text(sql), p)
    return before
