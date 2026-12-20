"""Partiya (FIFO) tuzatishlari + mavjud FITNES kompaniyalarida 1C o'chiriladi.

1. `stock_lot_moves.source_document_id` — qaysi sotuvning (qaytarishning) yechimi qaytarilmoqda: bitta sotuvdan bir
   necha qaytarish olinganda partiyaga sotuvda olinganidan ko'p qaytmaydi (`apps/warehouse/lots.restore`).
2. `stock_lot_moves.lot_id` — bo'sh bo'lishi mumkin (partiyasiz yechim — minusga sotuv). Runtime kafolati bilan
   yaratilgan jadvalda ustun majburiy bo'lib qolgan bo'lishi mumkin edi — bo'shatiladi.
3. FITNES kompaniyalari 1C ga ulanmagan (egasining so'zi, 2026-12-04): `onec_enabled` standart yoqilgan holda
   qolgan edi — sotuvlari 1C navbatiga yozilib, server bo'yicha yagona 1C manziliga ketishi mumkin edi. Bir marta
   o'chiriladi; partiya hisobi shu paytdan boshlanadi — partiyalar joriy qoldiqdan qayta quriladi (1C yoqiq paytda
   partiyalar yuritilmagan). Keyin SUPERADMIN 1C ni qayta yoqsa — migratsiya unga tegmaydi (bir martalik).

Revision ID: fn1c2d3e4f5a
Revises: fm0b1c2d3e4f
"""
from alembic import op
import sqlalchemy as sa

revision = "fn1c2d3e4f5a"
down_revision = "fm0b1c2d3e4f"
branch_labels = None
depends_on = None

NOTE = "1C o'chirildi (fitnes) — partiyalar joriy qoldiqdan qayta qurildi"

#: Fitnes kompaniyalarida 1C ni o'chirib, partiyalarni joriy qoldiqdan qayta quradi. Tartib muhim.
FITNESS_SQL = (
    "UPDATE stock_lots SET quantity_left = 0, is_closed = true, updated_at = now() WHERE quantity_left <> 0",
    "INSERT INTO stock_lots (product_id, warehouse_id, quantity, quantity_left, cost_price, received_at, source, "
    "note, is_closed, created_at) "
    "SELECT s.product_id, s.warehouse_id, s.quantity, s.quantity, COALESCE(p.cost_price, 0), now(), 'OPENING', "
    ":note, false, now() FROM stocks s JOIN products p ON p.id = s.product_id "
    "WHERE s.quantity > 0 AND s.deleted_at IS NULL",
)


def _columns(bind, table: str) -> dict:
    return {c["name"]: c for c in sa.inspect(bind).get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("stock_lot_moves"):
        cols = _columns(bind, "stock_lot_moves")
        if "source_document_id" not in cols:
            op.add_column("stock_lot_moves", sa.Column("source_document_id", sa.String(100), nullable=True))
        existing = {ix["name"] for ix in sa.inspect(bind).get_indexes("stock_lot_moves")}
        if "ix_stock_lot_moves_source_document_id" not in existing:
            op.create_index("ix_stock_lot_moves_source_document_id", "stock_lot_moves", ["source_document_id"])
        if "lot_id" in cols and not cols["lot_id"].get("nullable", True):
            op.alter_column("stock_lot_moves", "lot_id", existing_type=sa.Integer(), nullable=True)

    fitness_off(bind)


def fitness_off(bind) -> bool:
    """FITNES kompaniyasida (1C hali yoqiq bo'lsa) 1C ni o'chirib, partiyalarni joriy qoldiqdan quradi.
    Qaytadi: o'chirildimi. Test ham shu funksiyani chaqiradi."""
    inspector = sa.inspect(bind)
    if not (inspector.has_table("companies") and inspector.has_table("stock_lots")):
        return False
    company_cols = _columns(bind, "companies")
    if "onec_enabled" not in company_cols or "business_type" not in company_cols:
        return False
    switched = bind.execute(sa.text(
        "UPDATE companies SET onec_enabled = false WHERE business_type = 'FITNESS' AND onec_enabled RETURNING id"
    )).fetchall()
    if switched:
        bind.execute(sa.text(FITNESS_SQL[0]))
        bind.execute(sa.text(FITNESS_SQL[1]), {"note": NOTE})
    return bool(switched)


def downgrade() -> None:
    bind = op.get_bind()
    if sa.inspect(bind).has_table("stock_lot_moves") and "source_document_id" in _columns(bind, "stock_lot_moves"):
        op.drop_index("ix_stock_lot_moves_source_document_id", table_name="stock_lot_moves")
        op.drop_column("stock_lot_moves", "source_document_id")
