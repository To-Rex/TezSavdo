"""Qoldiq ijobiy tomonga o'zgarganda stock tarixini belgilash.

j5 dagi trigger faqat qoldiq noldan yuqoriga o'tganda ishlaydi. Qoldiq
manfiy bo'lib turgan paytda kirim kelib, u hali ham manfiy qolsa (masalan
−5 + 2 = −3), tovar kirim ko'rgan hisoblanishi kerak edi. Bu tarixiy
migration triggerini har qanday musbat o'zgarishga (NEW.quantity >
OLD.quantity) almashtiradi. Hozir `has_stock_history` sotuv shartida
ishlatilmaydi; sotuv faqat narxga bog'liq.

Revision ID: k6f2c0d5e7a8
Revises: j5e1b9c3d4f7
"""
from alembic import op

revision = "k6f2c0d5e7a8"
down_revision = "j5e1b9c3d4f7"
branch_labels = None
depends_on = None

_OLD_WHEN = "NEW.quantity > 0 AND OLD.quantity <= 0"
_NEW_WHEN = "NEW.quantity > OLD.quantity"


def _replace_update_trigger(condition: str) -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute("DROP TRIGGER IF EXISTS trg_stock_history_update ON stocks")
    op.execute(
        f"""
        CREATE TRIGGER trg_stock_history_update
        AFTER UPDATE OF quantity ON stocks
        FOR EACH ROW
        WHEN ({condition})
        EXECUTE FUNCTION mx_mark_stock_history()
        """
    )


def upgrade() -> None:
    _replace_update_trigger(_NEW_WHEN)


def downgrade() -> None:
    _replace_update_trigger(_OLD_WHEN)
