"""Gibrid rejimdagi kompaniyada partiya (FIFO) hisobi boshlanadi — partiyalar joriy qoldiqqa tenglanadi.

Gibrid rejim (`companies.onec_hybrid`, `lk4b5c6d7e8f`) shu paytgacha faqat saqlanardi: partiyalar yuritilmagan.
Endi gibridda partiya hisobi yoqiladi (`apps/warehouse/lots.enabled`) va 1C qoldiq elementida tannarx / yaroqlilik /
kirim sanasini yuboradi. Rejim bu migratsiyadan OLDIN tanlangan kompaniyada partiyalar eski holatda qolgan —
bir marta joriy qoldiqqa tenglanadi (`apps/warehouse/lots.reconcile` qoidasi: ortiqcha partiya — eng eskisidan
yechiladi, yetmagani — tovar tannarxi bilan yangi partiya). Keyin rejim almashtirilsa — kompaniya formasi o'zi
tenglaydi (`retail_admin.routes.company_update`).

Revision ID: ml5c6d7e8f9a
Revises: lk4b5c6d7e8f
"""
from alembic import op
import sqlalchemy as sa

revision = "ml5c6d7e8f9a"
down_revision = "lk4b5c6d7e8f"
branch_labels = None
depends_on = None

NOTE = "Gibrid rejim — partiyalar joriy qoldiqqa tenglandi"

_TARGET = ("SELECT product_id, warehouse_id, GREATEST(sum(quantity), 0) AS qty FROM stocks "
           "WHERE deleted_at IS NULL GROUP BY product_id, warehouse_id")

#: Tartib muhim: avval ortiqchasi yechiladi (FIFO — eng eski partiyadan), keyin yetmagani qo'shiladi.
LEVEL_SQL = (
    f"""
    WITH target AS ({_TARGET}),
    ranked AS (
        SELECT l.id, l.quantity_left,
               COALESCE(sum(l.quantity_left) OVER (PARTITION BY l.product_id, l.warehouse_id
                                                   ORDER BY l.received_at, l.id
                                                   ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING), 0) AS before,
               sum(l.quantity_left) OVER (PARTITION BY l.product_id, l.warehouse_id) - COALESCE(t.qty, 0) AS excess
          FROM stock_lots l
          LEFT JOIN target t ON t.product_id = l.product_id AND t.warehouse_id = l.warehouse_id
         WHERE l.quantity_left > 0)
    UPDATE stock_lots s
       SET quantity_left = s.quantity_left - LEAST(r.quantity_left, r.excess - r.before),
           is_closed = s.quantity_left - LEAST(r.quantity_left, r.excess - r.before) <= 0,
           updated_at = now()
      FROM ranked r
     WHERE r.id = s.id AND r.excess > r.before
    """,
    f"""
    INSERT INTO stock_lots (product_id, warehouse_id, quantity, quantity_left, cost_price, received_at, source,
                            document_type, note, is_closed, created_at)
    SELECT t.product_id, t.warehouse_id, t.qty - COALESCE(l.left_qty, 0), t.qty - COALESCE(l.left_qty, 0),
           COALESCE(p.cost_price, 0), now(), 'ADJUSTMENT', 'LOT_RECONCILE', :note, false, now()
      FROM ({_TARGET}) t
      JOIN products p ON p.id = t.product_id
      LEFT JOIN (SELECT product_id, warehouse_id, sum(quantity_left) AS left_qty FROM stock_lots
                  WHERE quantity_left > 0 GROUP BY product_id, warehouse_id) l
        ON l.product_id = t.product_id AND l.warehouse_id = t.warehouse_id
     WHERE t.qty > COALESCE(l.left_qty, 0)
    """,
)


def level_hybrid(bind) -> bool:
    """Bazada gibrid rejimdagi kompaniya bo'lsa partiyalarni joriy qoldiqqa tenglaydi. Qaytadi: tenglandimi.
    Test ham shu funksiyani chaqiradi."""
    inspector = sa.inspect(bind)
    if not all(inspector.has_table(name) for name in ("companies", "stocks", "stock_lots", "products")):
        return False
    columns = {c["name"] for c in inspector.get_columns("companies")}
    if not {"onec_enabled", "onec_hybrid"} <= columns:
        return False
    if bind.execute(sa.text("SELECT 1 FROM companies WHERE onec_hybrid AND onec_enabled IS NOT FALSE LIMIT 1")
                    ).first() is None:
        return False
    bind.execute(sa.text(LEVEL_SQL[0]))
    bind.execute(sa.text(LEVEL_SQL[1]), {"note": NOTE})
    return True


def upgrade() -> None:
    level_hybrid(op.get_bind())


def downgrade() -> None:
    pass    # partiyalar tenglangan holda qoladi — orqaga qaytariladigan sxema o'zgarishi yo'q
