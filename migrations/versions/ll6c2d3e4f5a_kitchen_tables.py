"""Oshxona (KITCHEN): xonalar (zallar), stollar, stol buyurtmalari va qatorlari.

`kitchen_halls` → `kitchen_tables` → `kitchen_orders` → `kitchen_order_items`.
Buyurtma yopilganda oddiy sotuv yaratiladi (`kitchen_orders.sale_id`); buyurtma
o'zi 1C'ga chiqmaydi. Magazin (RETAIL) kompaniyalarida jadvallar bo'sh turadi —
mavjud ish o'zgarmaydi.

Idempotent (CREATE … IF NOT EXISTS): runtime kafolati (`_runtime_tables`)
jadvallarni oldin yaratib qo'ygan bo'lishi mumkin. Ma'lumotga tegilmaydi.

Revision ID: ll6c2d3e4f5a
Revises: kk5b1c2d3e4f
"""
from alembic import op

revision = "ll6c2d3e4f5a"
down_revision = "kk5b1c2d3e4f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS kitchen_halls (
            id SERIAL PRIMARY KEY,
            created_at TIMESTAMP NOT NULL DEFAULT now(),
            updated_at TIMESTAMP NULL,
            deleted_at TIMESTAMP NULL,
            name VARCHAR(100) NOT NULL,
            company_id INTEGER NULL REFERENCES companies(id),
            branch_id INTEGER NULL REFERENCES branches(id),
            is_active BOOLEAN NOT NULL DEFAULT true,
            sort_order INTEGER NOT NULL DEFAULT 0,
            note VARCHAR(300) NULL
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_kitchen_halls_name ON kitchen_halls (name)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_kitchen_halls_company_id ON kitchen_halls (company_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_kitchen_halls_branch_id ON kitchen_halls (branch_id)")

    op.execute("""
        CREATE TABLE IF NOT EXISTS kitchen_tables (
            id SERIAL PRIMARY KEY,
            created_at TIMESTAMP NOT NULL DEFAULT now(),
            updated_at TIMESTAMP NULL,
            deleted_at TIMESTAMP NULL,
            hall_id INTEGER NOT NULL REFERENCES kitchen_halls(id),
            company_id INTEGER NULL REFERENCES companies(id),
            name VARCHAR(50) NOT NULL,
            seats INTEGER NOT NULL DEFAULT 4,
            is_active BOOLEAN NOT NULL DEFAULT true,
            sort_order INTEGER NOT NULL DEFAULT 0,
            pos_x INTEGER NULL,
            pos_y INTEGER NULL
        )
    """)
    op.execute("CREATE INDEX IF NOT EXISTS ix_kitchen_tables_hall_id ON kitchen_tables (hall_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_kitchen_tables_company_id ON kitchen_tables (company_id)")

    op.execute("""
        CREATE TABLE IF NOT EXISTS kitchen_orders (
            id SERIAL PRIMARY KEY,
            created_at TIMESTAMP NOT NULL DEFAULT now(),
            updated_at TIMESTAMP NULL,
            deleted_at TIMESTAMP NULL,
            external_id VARCHAR(100) NOT NULL,
            company_id INTEGER NULL REFERENCES companies(id),
            branch_id INTEGER NULL REFERENCES branches(id),
            table_id INTEGER NULL REFERENCES kitchen_tables(id),
            status VARCHAR(20) NOT NULL DEFAULT 'OPEN',
            guests INTEGER NOT NULL DEFAULT 0,
            customer_id INTEGER NULL REFERENCES customers(id),
            waiter_id INTEGER NULL REFERENCES users(id),
            waiter_name VARCHAR(150) NULL,
            note VARCHAR(500) NULL,
            total_amount NUMERIC(16, 2) NOT NULL DEFAULT 0,
            discount_amount NUMERIC(16, 2) NOT NULL DEFAULT 0,
            opened_at TIMESTAMP NOT NULL DEFAULT now(),
            closed_at TIMESTAMP NULL,
            closed_by INTEGER NULL REFERENCES users(id),
            closed_by_name VARCHAR(150) NULL,
            cancel_reason VARCHAR(500) NULL,
            sale_id INTEGER NULL REFERENCES sales(id)
        )
    """)
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_kitchen_orders_external_id ON kitchen_orders (external_id)")
    for col in ("company_id", "branch_id", "table_id", "status", "customer_id", "sale_id"):
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_kitchen_orders_{col} ON kitchen_orders ({col})")

    op.execute("""
        CREATE TABLE IF NOT EXISTS kitchen_order_items (
            id SERIAL PRIMARY KEY,
            created_at TIMESTAMP NOT NULL DEFAULT now(),
            updated_at TIMESTAMP NULL,
            deleted_at TIMESTAMP NULL,
            order_id INTEGER NOT NULL REFERENCES kitchen_orders(id) ON DELETE CASCADE,
            product_id INTEGER NOT NULL REFERENCES products(id),
            product_name VARCHAR(200) NOT NULL DEFAULT '',
            quantity NUMERIC(14, 3) NOT NULL,
            price NUMERIC(16, 2) NOT NULL,
            discount NUMERIC(16, 2) NOT NULL DEFAULT 0,
            amount NUMERIC(16, 2) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'NEW',
            note VARCHAR(300) NULL,
            course INTEGER NOT NULL DEFAULT 1,
            added_by INTEGER NULL REFERENCES users(id),
            ready_at TIMESTAMP NULL,
            served_at TIMESTAMP NULL
        )
    """)
    for col in ("order_id", "product_id", "status"):
        op.execute(f"CREATE INDEX IF NOT EXISTS ix_kitchen_order_items_{col} ON kitchen_order_items ({col})")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS kitchen_order_items")
    op.execute("DROP TABLE IF EXISTS kitchen_orders")
    op.execute("DROP TABLE IF EXISTS kitchen_tables")
    op.execute("DROP TABLE IF EXISTS kitchen_halls")
