"""1C ayirboshlash bayrog'i: `companies.onec_enabled` (egasining qarori 2026-12-04).

Kompaniya 1C bilan ishlashi yoki ishlamasligi — bitta bayroq. O'chirilganda:

  * sotuv / qaytarish / to'lov / bonus / mijoz CRUD 1C navbatiga YOZILMAYDI
    (navbat cheksiz to'planmaydi — `apps/sync/gate.py`);
  * worker bu kompaniya navbatini O'QIMAYDI (ikkinchi qatlam: ilgari qolgan
    PENDING qatorlar ham yuborilmaydi);
  * 1C dan kelgan so'rovlar 403 `ONEC_DISABLED` bilan rad etiladi;
  * shu kompaniyada partiya (FIFO) hisobi ishlaydi — 1C qoldiqni butun raqam
    bilan yuboradi, partiya bilan emas.

STANDART — YOQILGAN (`true`): mavjud kompaniyalarda hech narsa o'zgarmaydi.
Markaziy `tenants` jadvaliga ham ko'zgu yoziladi (`Tenant.onec_enabled`) —
worker va kesh tenant bazasiga ulanmasdan o'qiydi.

Idempotent: ustun `RUNTIME_COLUMNS` (`config/tenancy.py`) orqali avval qo'shilgan
bo'lishi mumkin — shuning uchun `IF NOT EXISTS`.

Revision ID: fl9a0b1c2d3e
Revises: fk8f9a0b1c2d
"""
from alembic import op
import sqlalchemy as sa

revision = "fl9a0b1c2d3e"
down_revision = "fk8f9a0b1c2d"
branch_labels = None
depends_on = None


def _columns(bind, table: str) -> set[str]:
    inspector = sa.inspect(bind)
    if not inspector.has_table(table):
        return set()
    return {c["name"] for c in inspector.get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()
    # Har tenant bazasida — o'z `companies` qatori
    if "onec_enabled" not in _columns(bind, "companies"):
        op.add_column("companies", sa.Column(
            "onec_enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")))


def downgrade() -> None:
    bind = op.get_bind()
    if "onec_enabled" in _columns(bind, "companies"):
        op.drop_column("companies", "onec_enabled")
