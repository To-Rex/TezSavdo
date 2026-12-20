"""Fitnes: xodimlar yuz terminalida + bir martalik (kunlik) mijozlar.

Egasining talabi (2026-12-04):

1. **Xodimlar terminalda** — «Xodimlar» (`users`) ham yuz terminalidan o'tsin. `fitness_staff_faces` (xodimning
   rasmi, roziligi, «terminalga biriktirilgan» belgisi); `fitness_terminal_people` endi a'zo YOKI xodim
   qatori: `customer_id` bo'sh bo'lishi mumkin, yangi `user_id` (FK ATAYLAB yo'q — xodim o'chirilsa qator
   qolib, odam terminaldan olib tashlansin) + noyob `(terminal_id, user_id)`; hodisada ham `user_id`.
2. **Bir martalik mijoz** — `fitness_guest_visits`: ro'yxatdan o'tmagan, abonementsiz mehmon to'lovi (sotuv
   orqali) va terminal olgan notanish surati bilan bog'lanishi.

Magazin va oshxonada jadvallar bo'sh turadi. Idempotent (runtime kafolati oldin yaratgan bo'lishi mumkin).

Revision ID: fo2d3e4f5a6b
Revises: fn1c2d3e4f5a
"""
from alembic import op
import sqlalchemy as sa

revision = "fo2d3e4f5a6b"
down_revision = "fn1c2d3e4f5a"
branch_labels = None
depends_on = None


def _inspector(bind):
    return sa.inspect(bind)


def _columns(bind, table: str) -> dict:
    return {c["name"]: c for c in _inspector(bind).get_columns(table)}


def _indexes(bind, table: str) -> set:
    return {ix["name"] for ix in _inspector(bind).get_indexes(table)}


def _uniques(bind, table: str) -> set:
    return {u["name"] for u in _inspector(bind).get_unique_constraints(table)}


def _base_columns():
    return [sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime()),
            sa.Column("deleted_at", sa.DateTime())]


def upgrade() -> None:
    bind = op.get_bind()
    insp = _inspector(bind)

    # 1a. terminal qatori: a'zo YOKI xodim
    if insp.has_table("fitness_terminal_people"):
        cols = _columns(bind, "fitness_terminal_people")
        if "customer_id" in cols and not cols["customer_id"].get("nullable", True):
            op.alter_column("fitness_terminal_people", "customer_id", existing_type=sa.Integer(), nullable=True)
        if "user_id" not in cols:
            op.add_column("fitness_terminal_people", sa.Column("user_id", sa.Integer(), nullable=True))
        if "ix_fitness_terminal_people_user_id" not in _indexes(bind, "fitness_terminal_people"):
            op.create_index("ix_fitness_terminal_people_user_id", "fitness_terminal_people", ["user_id"])
        if "uq_terminal_staff" not in _uniques(bind, "fitness_terminal_people"):
            op.create_unique_constraint("uq_terminal_staff", "fitness_terminal_people", ["terminal_id", "user_id"])

    # 1b. hodisa — xodim o'tishi
    if insp.has_table("fitness_terminal_events"):
        if "user_id" not in _columns(bind, "fitness_terminal_events"):
            op.add_column("fitness_terminal_events", sa.Column("user_id", sa.Integer(), nullable=True))
        if "ix_fitness_terminal_events_user_id" not in _indexes(bind, "fitness_terminal_events"):
            op.create_index("ix_fitness_terminal_events_user_id", "fitness_terminal_events", ["user_id"])

    # 1c. xodimning yuz kartasi
    if not _inspector(bind).has_table("fitness_staff_faces"):
        op.create_table(
            "fitness_staff_faces",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("on_terminal", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("photo_key", sa.String(300)),
            sa.Column("photo_updated_at", sa.DateTime()),
            sa.Column("face_consent_at", sa.DateTime()),
            sa.Column("face_consent_by", sa.String(150)),
            sa.Column("note", sa.String(300)),
            *_base_columns(),
        )
        op.create_index("ix_fitness_staff_faces_user_id", "fitness_staff_faces", ["user_id"], unique=True)

    # 2. bir martalik mijoz
    if not _inspector(bind).has_table("fitness_guest_visits"):
        op.create_table(
            "fitness_guest_visits",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("visited_at", sa.DateTime(), nullable=False),
            sa.Column("checked_out_at", sa.DateTime()),
            sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id")),
            sa.Column("price_name", sa.String(80), nullable=False),
            sa.Column("amount", sa.Numeric(16, 2), nullable=False),
            sa.Column("payment_type", sa.String(20), nullable=False),
            sa.Column("sale_id", sa.Integer(), sa.ForeignKey("sales.id", ondelete="SET NULL")),
            sa.Column("shift_id", sa.Integer(), sa.ForeignKey("fitness_shifts.id", ondelete="SET NULL")),
            sa.Column("name", sa.String(120)),
            sa.Column("phone", sa.String(30)),
            sa.Column("note", sa.String(300)),
            sa.Column("sold_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
            sa.Column("sold_by_name", sa.String(100)),
            sa.Column("terminal_event_id", sa.Integer()),
            sa.Column("photo_linked", sa.String(10)),
            sa.Column("door_opened_at", sa.DateTime()),
            sa.Column("is_cancelled", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("cancelled_at", sa.DateTime()),
            sa.Column("cancelled_by_name", sa.String(100)),
            sa.Column("cancel_reason", sa.String(300)),
            *_base_columns(),
        )
        for column in ("visited_at", "branch_id", "sale_id", "shift_id", "terminal_event_id"):
            op.create_index(f"ix_fitness_guest_visits_{column}", "fitness_guest_visits", [column])


def downgrade() -> None:
    bind = op.get_bind()
    insp = _inspector(bind)
    for table in ("fitness_guest_visits", "fitness_staff_faces"):
        if insp.has_table(table):
            op.drop_table(table)
    if insp.has_table("fitness_terminal_events") and "user_id" in _columns(bind, "fitness_terminal_events"):
        op.drop_index("ix_fitness_terminal_events_user_id", table_name="fitness_terminal_events")
        op.drop_column("fitness_terminal_events", "user_id")
    if insp.has_table("fitness_terminal_people") and "user_id" in _columns(bind, "fitness_terminal_people"):
        # xodim qatorlari a'zo qatori emas — `customer_id` ni qayta majburiy qilishdan oldin olib tashlanadi
        op.execute("DELETE FROM fitness_terminal_people WHERE customer_id IS NULL")
        if "uq_terminal_staff" in _uniques(bind, "fitness_terminal_people"):
            op.drop_constraint("uq_terminal_staff", "fitness_terminal_people", type_="unique")
        op.drop_index("ix_fitness_terminal_people_user_id", table_name="fitness_terminal_people")
        op.drop_column("fitness_terminal_people", "user_id")
        op.alter_column("fitness_terminal_people", "customer_id", existing_type=sa.Integer(), nullable=False)
