"""AI chat (admin panel «MX Agent»): provayderlar, suhbatlar, xabarlar, tasdiq kutayotgan amallar, sarf (tokenlar va
narx), sozlamalar, saqlangan so'rovlar, rejali hisobotlar / kuzatuvlar va biriktirilgan fayllar.

Hammasi kompaniya (tenant) bazasida. Provayder kaliti shifrlangan (`apps/apikey/service.encrypt_key` — Fernet).
Suhbat faqat egasiga ko'rinadi. Xabarlar neytral ko'rinishda saqlanadi (user / assistant / tool) — bitta suhbatda
provayderni almashtirish mumkin; provayderning o'z javobi `raw` da turadi va o'sha provayder davom ettirganda
o'zgarmagan holda qaytariladi (Claude fikrlash bloklari, DeepSeek `reasoning_content`, Gemini imzolari).
"""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, LargeBinary, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base

ACTION_PENDING, ACTION_DONE, ACTION_REJECTED, ACTION_FAILED = "PENDING", "DONE", "REJECTED", "FAILED"


class AiProvider(Base):
    """Ulangan AI provayder (kalit + model). Bir kompaniyada bir nechta; bittasi standart."""
    __tablename__ = "ai_providers"

    company_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)             # providers.KINDS kaliti
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    base_url: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)   # faqat `custom` yoki SUPERADMIN o'zgartirgan
    api_key_enc: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(String(160), nullable=False)
    models: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)       # provayderdan yuklangan modellar ro'yxati
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    created_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    # Narx: 1 mln token uchun AQSh dollari (kirish / chiqish). Bo'sh — ma'lum modellar uchun ichki jadval (`usage.PRICES`).
    price_in: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 4), nullable=True)
    price_out: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 4), nullable=True)
    price_cache: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 4), nullable=True)   # keshdan o'qilgan kirish tokenlari


class AiChat(Base):
    """Bitta suhbat — faqat egasiga (user_id) ko'rinadi."""
    __tablename__ = "ai_chats"
    __table_args__ = (Index("ix_ai_chats_user_last", "user_id", "last_message_at"),)

    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    company_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="Yangi suhbat")
    provider_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)   # tanlangan provayder (0 — muhit kaliti)
    model: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    last_message_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    source: Mapped[str] = mapped_column(String(12), default="CHAT", server_default="CHAT", nullable=False)   # CHAT | REPORT | MONITOR
    schedule_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class AiMessage(Base):
    """Suhbat xabari. role: user | assistant | tool."""
    __tablename__ = "ai_chat_messages"

    chat_id: Mapped[int] = mapped_column(ForeignKey("ai_chats.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(12), nullable=False)
    content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)          # matn; tool — modelga qaytgan natija (JSON)
    tool_calls: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)     # assistant: [{id, name, args}]
    tool_call_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    tool_name: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    summary: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)   # tool: sahifadagi bir qatorlik izoh
    detail: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)         # tool: ochiladigan tafsilot (SQL, qatorlar…)
    raw: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)            # assistant: provayderning o'z javobi
    provider_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    provider_kind: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    prefix_sig: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)  # system + vositalar imzosi (Claude: tarix o'zgarmasligi)
    usage: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(String(600), nullable=True)
    files: Mapped[Optional[list]] = mapped_column(JSONB, nullable=True)          # user: [{id, name, kind}] — biriktirilgan fayllar
    # user: javob uslubi (SIMPLE | NORMAL | EXPERT, `modes.py`; ao4a0b1c2d3e). NULL — eski xabar, ko'rsatmasiz
    answer_mode: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    # user: savol qaysi yozuv sahifasidan berilgan ({kind, id, label} — `page_context.py`; ap5b1c2d3e4f). NULL — oddiy savol
    context: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    # user: shu xabar bilan modelga borgan foydalanuvchi profili («[Foydalanuvchi haqida …]», `learning.py`; ar7d3e4f5a6b).
    # Suhbatda profil o'zgarganda (yoki savol qayta berilganda) yoziladi; NULL — profilsiz (avvalgidek)
    profile_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # assistant: foydalanuvchi bahosi va o'rganish belgilari {vote: UP|DOWN, reason, at, rephrased} (`learning.py`)
    feedback: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)


class AiAction(Base):
    """Yozadigan amal — foydalanuvchi tasdiqlaguncha BAJARILMAYDI. Kim, qachon, nimani tasdiqlagani shu yerda qoladi."""
    __tablename__ = "ai_chat_actions"

    chat_id: Mapped[int] = mapped_column(ForeignKey("ai_chats.id", ondelete="CASCADE"), nullable=False, index=True)
    message_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)   # so'ragan assistant xabari
    tool_call_id: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)                 # admin_action | sql_write
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    preview: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)         # tasdiqdan oldingi ma'lumot (necha qator…)
    status: Mapped[str] = mapped_column(String(12), default=ACTION_PENDING, server_default=ACTION_PENDING, nullable=False, index=True)
    result: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    decided_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class AiUsage(Base):
    """Bitta model chaqiruvining sarfi: kim, qaysi provayder va model, nechta token, taxminiy narxi.
    «Xarajatlar» sahifasi va cheklovlar shu jadvaldan hisoblanadi (`apps/ai_chat/usage.py`)."""
    __tablename__ = "ai_usage"
    __table_args__ = (Index("ix_ai_usage_user_created", "user_id", "created_at"),)

    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    username: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    role: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    chat_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(12), default="CHAT", server_default="CHAT", nullable=False)   # CHAT | REPORT | MONITOR
    provider_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    provider_kind: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    provider_title: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    cached_tokens: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)   # kirishning keshdan o'qilgan qismi
    cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 6), nullable=True)   # AQSh dollari; narx noma'lum bo'lsa NULL
    estimated: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)  # provayder token sonini bermadi


class AiSetting(Base):
    """Kompaniya bo'yicha AI sozlamalari (kalit → JSON): cheklovlar (`limits`), maxfiylik (`privacy`)."""
    __tablename__ = "ai_settings"

    key: Mapped[str] = mapped_column(String(40), nullable=False, unique=True)
    value: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)


class AiPrompt(Base):
    """Saqlangan so'rov (tayyor hisobot): egasiniki; `is_shared` — kompaniyadagi hammaga ko'rinadi."""
    __tablename__ = "ai_prompts"

    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    username: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    is_shared: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)


class AiSchedule(Base):
    """Rejali hisobot (REPORT) yoki kuzatuv (MONITOR). Egasi nomidan, uning roli doirasida, FAQAT O'QISH rejimida
    ishlaydi (`apps/ai_chat/schedules.py`); natija egasining suhbatlariga tushadi, ixtiyoriy — Telegramga."""
    __tablename__ = "ai_schedules"
    __table_args__ = (Index("ix_ai_schedules_due", "is_active", "next_run_at"),)

    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    username: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    kind: Mapped[str] = mapped_column(String(10), default="REPORT", server_default="REPORT", nullable=False)   # REPORT | MONITOR
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    frequency: Mapped[str] = mapped_column(String(10), default="DAILY", server_default="DAILY", nullable=False)  # DAILY | WEEKLY | MONTHLY | INTERVAL
    at_time: Mapped[str] = mapped_column(String(5), default="09:00", server_default="09:00", nullable=False)     # HH:MM
    weekday: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)                 # 0 — dushanba
    monthday: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)                # 1…28
    interval_minutes: Mapped[int] = mapped_column(Integer, default=60, server_default="60", nullable=False)      # MONITOR / INTERVAL
    check_sql: Mapped[Optional[str]] = mapped_column(Text, nullable=True)        # MONITOR: bitta son qaytaradigan SELECT ({since} — oxirgi tekshiruv vaqti)
    provider_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    telegram_chat_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    next_run_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_run_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_status: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)   # OK | QUIET | ERROR | RUNNING
    last_note: Mapped[Optional[str]] = mapped_column(String(600), nullable=True)
    last_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(20, 4), nullable=True)   # MONITOR: oxirgi o'lchov
    last_chat_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    runs: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)


class AiFile(Base):
    """Suhbatga biriktirilgan fayl: rasm (kichraytirilgan JPEG, `data`) yoki matnga aylantirilgan hujjat (`text`)."""
    __tablename__ = "ai_chat_files"

    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    message_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)   # yuborilgach to'ldiriladi
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)                 # IMAGE | TEXT
    mime: Mapped[str] = mapped_column(String(80), nullable=False)
    size: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    data: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True)
    text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


ACTION_UNDONE = "UNDONE"       # bajarilgan amal keyin orqaga qaytarilgan (`apps/ai_chat/undo.py`)


class AiMemory(Base):
    """Foydalanuvchining shaxsiy xotirasi (MX Agent uni o'rganadi — `apps/ai_chat/learning.py`): atama, odat, diqqat
    markazi, o'zi haqida. Faqat EGASIGA ko'rinadi va faqat uning savollarini tushunishga ishlatiladi — ruxsat bermaydi.
    `status`: ACTIVE — ishlatiladi; PROPOSED — yordamchi sezgan, egasi tasdiqlashi kerak; REJECTED — egasi rad etgan
    (shu matn qayta taklif qilinmaydi). Unutilgani — `deleted_at`."""
    __tablename__ = "ai_memories"
    __table_args__ = (Index("ix_ai_memories_user_status", "user_id", "status"),)

    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)                # TERM | PREFERENCE | FOCUS | ABOUT | NOTE
    text: Mapped[str] = mapped_column(String(300), nullable=False)
    key: Mapped[str] = mapped_column(String(160), nullable=False, index=True)    # takrorni aniqlash uchun normallashgan matn
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="ACTIVE", server_default="ACTIVE")
    source: Mapped[str] = mapped_column(String(12), nullable=False, default="USER", server_default="USER")   # USER | CORRECTION | AGENT
    chat_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    message_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class AiUserNode(Base):
    """Foydalanuvchi grafi: egasi ↔ u bilan ishlaydigan narsa (bo'lim, filial, tovar, ombor, mijoz, faol vaqti, javob
    shakli…). Og'irlik ishlatilgan sari oshadi va vaqt o'tishi bilan so'nadi (`learning.HALF_LIFE_DAYS`). `label` —
    faqat egasining o'zi ko'radigan nom; modelga mijoz nomi bormaydi."""
    __tablename__ = "ai_user_graph"
    __table_args__ = (Index("ux_ai_user_graph_node", "user_id", "kind", "key", unique=True),)

    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=0, server_default="0")
    hits: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    last_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class AiActionChange(Base):
    """Amal o'zgartirgan bitta qator: oldingi va keyingi holati (PostgreSQL `to_jsonb(qator)::text`) — orqaga qaytarish uchun."""
    __tablename__ = "ai_action_changes"

    action_id: Mapped[int] = mapped_column(ForeignKey("ai_chat_actions.id", ondelete="CASCADE"), nullable=False, index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)                    # amal ichidagi tartib (qaytarish — teskari)
    table_name: Mapped[str] = mapped_column(String(80), nullable=False)
    pk: Mapped[str] = mapped_column(Text, nullable=False)                        # kalit ustunlari (JSON)
    op: Mapped[str] = mapped_column(String(8), nullable=False)                   # INSERT | UPDATE | DELETE
    before: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    after: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
