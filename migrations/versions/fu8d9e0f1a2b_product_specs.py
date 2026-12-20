"""Tovar tavsiflari: o'lcham, material, kafolat, model va boshqalar (2026-12-10).

Egasining talabi: kiyim do'koni, supermarket, zargarlik va elektronika ham bitta katalogda —
tovar kartasiga «bo'yi, eni, rangi, og'irligi, tarkibi, metali, kafolati» va hokazolar qo'shildi.
Hammasi IXTIYORIY (NULL / false): mavjud tovarlar, kassa, 1C va MXManager 100% avvalgidek ishlaydi.

Ro'yxatning yagona manbasi — `apps/product/specs.py` (`FIELDS`); bu migratsiya shu ro'yxatdan
yaratilgan. Yangi tavsif qo'shilsa: specs.py + model + yangi migratsiya.

Revision ID: fu8d9e0f1a2b
Revises: ft7c8d9e0f1a
Create Date: 2026-12-10
"""
from alembic import op

revision = "fu8d9e0f1a2b"
down_revision = "ft7c8d9e0f1a"
branch_labels = None
depends_on = None

# (ustun, SQL turi) — apps/product/specs.py dagi FIELDS bilan bir xil tartibda
COLUMNS = (
    ("height_mm", "NUMERIC(12,2)"),
    ("width_mm", "NUMERIC(12,2)"),
    ("depth_mm", "NUMERIC(12,2)"),
    ("diameter_mm", "NUMERIC(12,2)"),
    ("weight_g", "NUMERIC(12,2)"),
    ("volume_ml", "NUMERIC(12,2)"),
    ("color", "VARCHAR(120)"),
    ("color_code", "VARCHAR(9)"),
    ("colors", "JSONB"),
    ("material", "VARCHAR(120)"),
    ("metal", "VARCHAR(60)"),
    ("metal_purity", "VARCHAR(20)"),
    ("metal_weight_g", "NUMERIC(12,2)"),
    ("composition", "TEXT"),
    ("size_grid", "VARCHAR(200)"),
    ("has_warranty", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("warranty_months", "INTEGER"),
    ("warranty_terms", "TEXT"),
    ("service_life_months", "INTEGER"),
    ("model", "VARCHAR(120)"),
    ("manufacturer", "VARCHAR(120)"),
    ("country_of_origin", "VARCHAR(80)"),
    ("serial_required", "BOOLEAN NOT NULL DEFAULT FALSE"),
    ("certificate", "VARCHAR(120)"),
    ("hs_code", "VARCHAR(40)"),
    ("packaging", "VARCHAR(120)"),
    ("pieces_per_pack", "INTEGER"),
    ("storage_conditions", "VARCHAR(200)"),
    ("storage_life_days", "INTEGER"),
    ("gender", "VARCHAR(20)"),
    ("age_group", "VARCHAR(20)"),
    ("season", "VARCHAR(40)"),
    ("care_instructions", "TEXT"),
    ("warning", "TEXT"),
    ("attributes", "JSONB"),
    ("documents", "JSONB"),
)


def upgrade() -> None:
    for name, ddl in COLUMNS:
        op.execute(f"ALTER TABLE products ADD COLUMN IF NOT EXISTS {name} {ddl}")


def downgrade() -> None:
    for name, _ in COLUMNS:
        op.execute(f"ALTER TABLE products DROP COLUMN IF EXISTS {name}")
