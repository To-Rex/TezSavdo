"""Yuz terminali (Face ID): terminal qatorlari, «kerakli ↔ qo'llangan» holat, hodisalar, belgilar.

`docs/FITNESS_FACE_TERMINAL.md`, 4.2-bo'lim (B3–B6a). Magazin va oshxonaga tegilmaydi: jadvallar
har tenant bazasida yaratiladi va **bo'sh turadi**; kod faqat FITNES kompaniyasida va faqat
`face_enabled` yoqilganda ishlaydi (Q1 — standart o'chiq).

Ustunlar ham qo'shiladi: `fitness_members.photo_key` / `face_consent_at` / `face_consent_by`,
`fitness_visits.terminal_id` / `terminal_event_id` (standart NULL).

Idempotent: runtime kafolati (`config/tenancy.py`) oldin yaratgan bo'lishi mumkin.

Revision ID: fg4b5c6d7e8f
Revises: ff3a4b5c6d7e
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "fg4b5c6d7e8f"
down_revision = "ff3a4b5c6d7e"
branch_labels = None
depends_on = None

TABLES = ("fitness_terminals", "fitness_terminal_people", "fitness_terminal_events", "fitness_access_marks")

COLUMNS = (
    ("fitness_members", "photo_key", sa.String(300)),
    ("fitness_members", "face_consent_at", sa.DateTime()),
    ("fitness_members", "face_consent_by", sa.String(150)),
    ("fitness_visits", "terminal_id", sa.Integer()),
    ("fitness_visits", "terminal_event_id", sa.Integer()),
)


def _has_table(bind, name: str) -> bool:
    return sa.inspect(bind).has_table(name)


def _has_column(bind, table: str, column: str) -> bool:
    return column in {c["name"] for c in sa.inspect(bind).get_columns(table)}


def upgrade() -> None:
    bind = op.get_bind()

    if not _has_table(bind, "fitness_terminals"):
        op.create_table(
            "fitness_terminals",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("bridge_id", sa.Integer(), nullable=False),
            sa.Column("serial", sa.String(80), nullable=False),
            sa.Column("name", sa.String(120)),
            sa.Column("branch_id", sa.Integer(), sa.ForeignKey("branches.id")),
            sa.Column("direction", sa.String(6), nullable=False, server_default="IN"),
            sa.Column("model", sa.String(80)),
            sa.Column("firmware", sa.String(80)),
            sa.Column("host", sa.String(80)),
            sa.Column("capacity", sa.Integer()),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default="true"),
            sa.Column("people_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("online", sa.Boolean(), nullable=False, server_default="false"),
            sa.Column("last_seen_at", sa.DateTime()),
            sa.Column("resync_requested_at", sa.DateTime()),
            sa.Column("last_resync_at", sa.DateTime()),
            sa.Column("last_error", sa.String(500)),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime()),
            sa.Column("deleted_at", sa.DateTime()),
        )
        op.create_index("ix_fitness_terminals_bridge_id", "fitness_terminals", ["bridge_id"])
        op.create_index("ix_fitness_terminals_serial", "fitness_terminals", ["serial"], unique=True)
        op.create_index("ix_fitness_terminals_branch_id", "fitness_terminals", ["branch_id"])

    if not _has_table(bind, "fitness_terminal_people"):
        op.create_table(
            "fitness_terminal_people",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("terminal_id", sa.Integer(), sa.ForeignKey("fitness_terminals.id", ondelete="CASCADE"),
                      nullable=False),
            sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id", ondelete="CASCADE"),
                      nullable=False),
            sa.Column("employee_no", sa.String(40), nullable=False),
            sa.Column("state", sa.String(10), nullable=False, server_default="ABSENT"),
            sa.Column("name", sa.String(120)),
            sa.Column("valid_from", sa.DateTime()),
            sa.Column("valid_to", sa.DateTime()),
            sa.Column("photo_version", sa.String(40)),
            sa.Column("reason", sa.String(60)),
            sa.Column("rev", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("next_check_at", sa.DateTime()),
            sa.Column("closed_since", sa.Date()),
            sa.Column("applied_rev", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("applied_at", sa.DateTime()),
            sa.Column("sync_state", sa.String(10), nullable=False, server_default="PENDING"),
            sa.Column("error_code", sa.String(40)),
            sa.Column("error_text", sa.String(500)),
            sa.Column("tries", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime()),
            sa.Column("deleted_at", sa.DateTime()),
            sa.UniqueConstraint("terminal_id", "customer_id", name="uq_terminal_person"),
        )
        op.create_index("ix_fitness_terminal_people_terminal_id", "fitness_terminal_people", ["terminal_id"])
        op.create_index("ix_fitness_terminal_people_customer_id", "fitness_terminal_people", ["customer_id"])
        op.create_index("ix_fitness_terminal_people_employee_no", "fitness_terminal_people", ["employee_no"])
        op.create_index("ix_fitness_terminal_people_next_check_at", "fitness_terminal_people", ["next_check_at"])

    if not _has_table(bind, "fitness_terminal_events"):
        op.create_table(
            "fitness_terminal_events",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("terminal_id", sa.Integer(), sa.ForeignKey("fitness_terminals.id", ondelete="SET NULL")),
            sa.Column("serial_no", sa.String(40), nullable=False),
            sa.Column("happened_at", sa.DateTime(), nullable=False),
            sa.Column("received_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
            sa.Column("kind", sa.String(20), nullable=False),
            sa.Column("direction", sa.String(6), nullable=False, server_default="IN"),
            sa.Column("employee_no", sa.String(40)),
            sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customers.id", ondelete="SET NULL")),
            sa.Column("visit_id", sa.Integer(), sa.ForeignKey("fitness_visits.id", ondelete="SET NULL")),
            sa.Column("result", sa.String(10)),
            sa.Column("reason", sa.String(60)),
            sa.Column("raw", postgresql.JSONB()),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime()),
            sa.Column("deleted_at", sa.DateTime()),
            sa.UniqueConstraint("terminal_id", "serial_no", name="uq_terminal_event"),
        )
        op.create_index("ix_fitness_terminal_events_terminal_id", "fitness_terminal_events", ["terminal_id"])
        op.create_index("ix_fitness_terminal_events_kind", "fitness_terminal_events", ["kind"])
        op.create_index("ix_fitness_terminal_events_happened_at", "fitness_terminal_events", ["happened_at"])
        op.create_index("ix_fitness_terminal_events_employee_no", "fitness_terminal_events", ["employee_no"])
        op.create_index("ix_fitness_terminal_events_customer_id", "fitness_terminal_events", ["customer_id"])

    if not _has_table(bind, "fitness_access_marks"):
        op.create_table(
            "fitness_access_marks",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("customer_id", sa.Integer()),
            sa.Column("reason", sa.String(60), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("now()")),
            sa.Column("updated_at", sa.DateTime()),
            sa.Column("deleted_at", sa.DateTime()),
        )
        op.create_index("ix_fitness_access_marks_customer_id", "fitness_access_marks", ["customer_id"])
        op.create_index("ix_fitness_access_marks_created_at", "fitness_access_marks", ["created_at"])

    for table, name, kind in COLUMNS:
        if _has_table(bind, table) and not _has_column(bind, table, name):
            op.add_column(table, sa.Column(name, kind, nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    for table, name, _ in reversed(COLUMNS):
        if _has_table(bind, table) and _has_column(bind, table, name):
            op.drop_column(table, name)
    for table in reversed(TABLES):
        if _has_table(bind, table):
            op.drop_table(table)
