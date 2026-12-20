"""Fitnes: chegirma tasdiqlash BUTUNLAY olib tashlandi — kutib qolgan eski yozuvlar yopiladi.

Egasining qarori (2026-12-04): chegirmali abonement darhol sotiladi, tasdiq so'ralmaydi. Kod endi
`fitness_approvals` ga yozmaydi va `fitness_subscriptions.awaiting_discount_approval` ni o'qimaydi. Bu migratsiya
o'tmishdan qolganlarni tartibga keltiradi:

  * kutayotgan CHEGIRMA so'rovlari — «tasdiqlandi» (sotuv allaqachon chegirmali narx bilan yozilgan; rad etish
    yo'li yo'q, a'zo to'lagan narxi o'zgarmaydi);
  * kutayotgan boshqa so'rovlar (bekor qilish / qaytarish — kod ularni hech qachon yaratmagan) — «rad etildi»,
    to'lovga tegilmaydi (storno kerak bo'lsa — kassadagi «Bekor qilish»);
  * tasdiq kutgan abonementlar ochiladi: belgi o'chadi, holat sanalardan qayta hisoblanadi (CANCELLED tegilmaydi);
  * yuz terminali uchun «qayta hisoblash» belgisi — shu a'zolar terminalda o'zi ochiladi.

Ustun va jadval O'CHIRILMAYDI (tarix qoladi). Takror ishga tushsa ham zarari yo'q (faqat kutayotganlarga tegadi).

Revision ID: fj7e8f9a0b1c
Revises: fi6d7e8f9a0b
"""
from alembic import op
import sqlalchemy as sa

revision = "fj7e8f9a0b1c"
down_revision = "fi6d7e8f9a0b"
branch_labels = None
depends_on = None

NOTE_APPROVED = "Tasdiqlash olib tashlandi (2026-12-04) — avtomatik tasdiqlandi"
NOTE_CLOSED = "Tasdiqlash olib tashlandi (2026-12-04) — to'lov o'zgarmadi"

#: tartib muhim: belgi abonement ochilishidan OLDIN yoziladi (ochilgandan keyin kim kutganini bilib bo'lmaydi)
STATEMENTS = (
    sa.text(
        "UPDATE fitness_approvals SET status = 'APPROVED', decided_by_name = 'tizim', decided_at = now(), "
        "decision_note = :approved WHERE status = 'PENDING' AND type = 'DISCOUNT'"
    ).bindparams(approved=NOTE_APPROVED),
    sa.text(
        "UPDATE fitness_approvals SET status = 'REJECTED', decided_by_name = 'tizim', decided_at = now(), "
        "decision_note = :closed WHERE status = 'PENDING'"
    ).bindparams(closed=NOTE_CLOSED),
    sa.text(
        "INSERT INTO fitness_access_marks (customer_id, reason, created_at) "
        "SELECT DISTINCT customer_id, 'approvals_removed', now() FROM fitness_subscriptions "
        "WHERE awaiting_discount_approval AND customer_id IS NOT NULL"
    ),
    sa.text(
        "UPDATE fitness_subscriptions SET awaiting_discount_approval = false, updated_at = now(), status = CASE "
        "WHEN status = 'CANCELLED' THEN 'CANCELLED' "
        "WHEN start_date IS NULL THEN 'PENDING' "
        "WHEN visits_left IS NOT NULL AND visits_left <= 0 THEN 'EXHAUSTED' "
        "WHEN end_date IS NOT NULL AND end_date < CURRENT_DATE THEN 'EXPIRED' "
        "ELSE 'ACTIVE' END "
        "WHERE awaiting_discount_approval"
    ),
)

_TABLES = ("fitness_approvals", "fitness_access_marks", "fitness_subscriptions")


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not all(inspector.has_table(name) for name in _TABLES):
        return
    for statement in STATEMENTS:
        bind.execute(statement)


def downgrade() -> None:
    # Ma'lumot migratsiyasi: qaytarib bo'lmaydi va kerak emas (eski kod tasdiqlangan yozuv bilan ishlaydi).
    pass
