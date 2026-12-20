"""Terminal holatini hisoblash — SOF funksiya (bazasiz, `docs/FITNESS_FACE_TERMINAL.md` B12–B15).

**Asosiy qoida (Q2):** terminal uchun alohida ruxsat qoidasi YOZILMAYDI. Bu modul
`rules.evaluate_checkin` (16 pog'ona) natijasini terminal holatiga **o'giradi**, xolos. Shu sabab
check-in bilan terminal hech qachon ajralib ketmaydi — buni `test_fitness_access` qo'riqlaydi.

Uch holat (Q4):

    OPEN    — hozir kira oladi; muddat = eng yaqin ma'lum to'siq
    CLOSED  — yozuv va rasm terminalda qoladi, muddati o'tgan qilib qo'yiladi (tez qaytariladi)
    ABSENT  — terminalda umuman bo'lmasligi kerak (o'chirilgan / rasmi yo'q)

**Muddat oldindan yoziladi (B13).** `OPEN` odamning terminaldagi oxirgi vaqti — eng erta to'siq:
abonement oxirgi kuni, qarz muddati, muzlatish boshlanishi, «birinchi tashrifdan» kutish muddati,
tarif vaqt oynasining bugungi oxiri. Shu tufayli ko'prik o'chiq bo'lsa ham terminal muddati o'tgan
odamni o'tkazmaydi.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Optional

from apps.fitness import rules as rl

OPEN, CLOSED, ABSENT = "OPEN", "CLOSED", "ABSENT"

#: Uzoq muddatli to'siqlar — `face_keep_days` dan keyin ABSENT (sig'im bo'shaydi)
LONG_TERM = frozenset({"no_active_subscription", "cancelled", "visits", "expired", "member_inactive"})

#: Vaqtinchalik to'siqlar — CLOSED, lekin yozuv qoladi (tez qaytariladi)
SHORT_TERM = frozenset({"frozen", "not_started", "time", "debt",
                        "first_visit_expired", "member_inactive"})


@dataclass(frozen=True)
class TerminalState:
    """Bitta a'zo uchun kerakli terminal holati."""

    state: str                          # OPEN | CLOSED | ABSENT
    valid_from: Optional[datetime] = None
    valid_to: Optional[datetime] = None  # OPEN — eng yaqin to'siq; CLOSED — o'tgan vaqt
    reason: str = ""                    # sabab kodi (saytda ko'rsatiladi)
    rev_reason: str = ""                # nega o'zgardi (jurnal uchun)
    #: yopiq odam qachon qayta baholanadi (terminalga yuborilmaydi): boshlanish kuni, vaqt oynasi
    #: ochilishi yoki ertangi kun — aks holda yopiq odam hech qachon qayta ochilmasdi
    check_at: Optional[datetime] = None


def day_end(day: date) -> datetime:
    return datetime.combine(day, time(23, 59, 59))


def day_start(day: date) -> datetime:
    return datetime.combine(day, time(0, 0, 0))


def _earliest(candidates: list[Optional[datetime]]) -> Optional[datetime]:
    values = [c for c in candidates if c is not None]
    return min(values) if values else None


def _latest(candidates: list[Optional[datetime]]) -> Optional[datetime]:
    values = [c for c in candidates if c is not None]
    return max(values) if values else None


def forget_date(today: date, keep_days: int) -> date:
    """`face_keep_days` — shu kundan eski yopiq yozuv terminaldan o'chiriladi (B18)."""
    return today - timedelta(days=max(0, int(keep_days)))


def keep_or_absent(state: TerminalState, *, today: date, closed_since: Optional[date],
                   keep_days: int) -> TerminalState:
    """CLOSED yozuv `face_keep_days` dan uzoq turgan bo'lsa — ABSENT (sig'im bo'shaydi, B18).

    `state_for` ichida ham, terminal qatorini yangilashda ham **bitta qoida** ishlatilishi uchun
    alohida funksiya: qatorning `closed_since` i `state_for` ga har doim yetib bormaydi.
    """
    if state.state == CLOSED and closed_since is not None and closed_since <= forget_date(today, keep_days):
        return TerminalState(ABSENT, reason=state.reason, rev_reason="kept_too_long")
    return state


def state_for(facts: rl.CheckInFacts, evaluation: rl.CheckInEvaluation, *, now: datetime, today: date,
              rules: rl.FitnessRules, has_photo: bool, consent: bool, enabled: bool,
              closed_since: Optional[date] = None, keep_days: int = 30) -> TerminalState:
    """Check-in bahosi → terminal holati.

    `closed_since` — qachondan beri yopiq (ABSENT ga o'tish uchun); `has_photo` / `consent` /
    `enabled` — rasm va sozlama shartlari.
    """
    # 1. Umuman bo'lmasligi kerak: sozlama o'chiq, rasmi yoki roziligi yo'q
    if not enabled:
        return TerminalState(ABSENT, reason="face_disabled", rev_reason="face_disabled")
    if not has_photo:
        return TerminalState(ABSENT, reason="no_photo", rev_reason="no_photo")
    if not consent:
        return TerminalState(ABSENT, reason="no_consent", rev_reason="no_consent")

    raw = evaluation.reason_code or ""
    tomorrow = day_start(today + timedelta(days=1))
    # 2. Kirish mumkin (yashil / sariq / takroriy) — OPEN, muddat eng yaqin to'siqqa
    if not evaluation.blocks_entry:
        repeat_end = None
        if facts.visits_left is not None and facts.visits_left <= 0:
            # tashriflar tugagan — takroriy kirish oynasi OXIRGI TASHRIFDAN sanaladi (hozirdan emas:
            # aks holda har qayta hisoblashda muddat siljib, terminalga bekorga ish ketardi)
            repeat_end = (facts.last_visit_at or now) + timedelta(hours=rules.repeat_visit_hours)
        end = _earliest([
            day_end(facts.end_date) if facts.end_date else None,
            day_end(facts.debt_due_date) if facts.debt_due_date else None,
            repeat_end,
            _window_end(now, facts.allowed_from, facts.allowed_to),   # tarif vaqt oynasi oxiri
        ])
        start = _latest([
            day_start(facts.start_date) if facts.start_date else None,
            _window_start(now, facts.allowed_from, facts.allowed_to),
        ])
        if end is None:
            # to'siq noma'lum (cheksiz abonement) — o'n yil: server baribir qayta hisoblaydi
            end = day_end(today + timedelta(days=3650))
        if end <= now:
            end = now + timedelta(hours=max(1, rules.repeat_visit_hours))
        return TerminalState(OPEN, valid_from=start or day_start(today), valid_to=end,
                             reason=raw or "ok", rev_reason="open")

    closed_to = now - timedelta(minutes=1)
    # 3. Uzoq muddatli to'siq — CLOSED, keyin ABSENT. Har kuni qayta baholanadi: yangi abonement
    # belgisiz kelsa ham ochiladi va `face_keep_days` o'tganda o'chiriladi.
    if raw in LONG_TERM or evaluation.reason_code in LONG_TERM:
        if closed_since is not None and closed_since <= forget_date(today, keep_days):
            return TerminalState(ABSENT, reason=raw, rev_reason="kept_too_long")
        return TerminalState(CLOSED, valid_to=closed_to, reason=raw, rev_reason="long_term", check_at=tomorrow)

    # 4. Vaqtinchalik to'siq — CLOSED (tez qaytariladi, rasm qayta yuklanmaydi)
    check_at = tomorrow
    if raw == "not_started" and facts.start_date:
        check_at = day_start(facts.start_date)        # boshlanish kunida qayta hisoblanadi
    elif raw == "time":
        check_at = _next_window_start(now, facts.allowed_from) or tomorrow   # oyna ochilganda
    return TerminalState(CLOSED, valid_to=closed_to, reason=raw or "blocked",
                         rev_reason="short_term", check_at=check_at)


#: xodim qatori sabablari (`staff_state`) — `roster.REASON_LABELS` da odam tilida
STAFF_OK, STAFF_OFF, STAFF_BLOCKED, STAFF_DELETED = "staff", "staff_off", "staff_blocked", "staff_deleted"


def staff_state(*, enabled: bool, exists: bool, active: bool, on_terminal: bool, has_photo: bool,
                consent: bool, now: datetime, today: date, closed_since: Optional[date] = None,
                keep_days: int = 30) -> TerminalState:
    """Xodim (`users`) uchun terminal holati — egasining talabi (2026-12-04). SOF qoida.

    Xodimda abonement yo'q: administrator «Terminalga biriktirish» ni yoqqan, rasmi va roziligi bor, o'zi faol
    bo'lsa — OCHIQ (muddatsiz, a'zoning cheksiz abonementi kabi o'n yil; server baribir qayta hisoblaydi).
    Bloklangan / nofaol xodim — YOPIQ (yozuv va rasm qoladi, qayta faollashtirilsa tez ochiladi; `face_keep_days`
    dan keyin olib tashlanadi). Biriktirish olib tashlangan, xodim o'chirilgan, rasm / rozilik yo'q, yuz
    terminali o'chiq — terminalda umuman bo'lmasligi kerak (ABSENT).
    """
    if not enabled:
        return TerminalState(ABSENT, reason="face_disabled", rev_reason="face_disabled")
    if not exists:
        return TerminalState(ABSENT, reason=STAFF_DELETED, rev_reason=STAFF_DELETED)
    if not on_terminal:
        return TerminalState(ABSENT, reason=STAFF_OFF, rev_reason=STAFF_OFF)
    if not has_photo:
        return TerminalState(ABSENT, reason="no_photo", rev_reason="no_photo")
    if not consent:
        return TerminalState(ABSENT, reason="no_consent", rev_reason="no_consent")
    if not active:
        closed = TerminalState(CLOSED, valid_to=now - timedelta(minutes=1), reason=STAFF_BLOCKED,
                               rev_reason=STAFF_BLOCKED)
        return keep_or_absent(closed, today=today, closed_since=closed_since, keep_days=keep_days)
    return TerminalState(OPEN, valid_from=day_start(today), valid_to=day_end(today + timedelta(days=3650)),
                         reason=STAFF_OK, rev_reason="open")


def exit_open(state: TerminalState, *, inside_until: Optional[datetime], now: datetime,
              today: date) -> TerminalState:
    """«Kirish va chiqish» terminali (`passage.py`): zalda turgan odam shu terminaldan CHIQA olsin.

    Bitta terminal faqat ruxsati bor odamga eshik ochadi. Odam zalda turganida abonementi tugasa
    (oxirgi tashrif ayirildi, kun / vaqt oynasi tugadi, qarz muddati o'tdi) u yopilib, CHIQOLMAY qolardi.
    Shu sabab zalda turgan odam (`inside_until` — avtomatik chiqish vaqti) shu terminalda OCHIQ qoladi:
    chiqqanda tashrif yopiladi va holat qayta hisoblanadi (`access_hooks`). Kirish va chiqish alohida
    terminallarda bo'lsa bu qoida ishlatilmaydi — u yerda hammasi avvalgidek.

    ABSENT (yuz terminali o'chiq, rasm / rozilik yo'q, o'chirilgan) — o'zgarmaydi.
    """
    if inside_until is None or inside_until <= now or state.state == ABSENT:
        return state
    if state.state == OPEN:
        if state.valid_to is not None and state.valid_to >= inside_until:
            return state
        return TerminalState(OPEN, valid_from=state.valid_from, valid_to=inside_until,
                             reason=state.reason, rev_reason="inside", check_at=state.check_at)
    return TerminalState(OPEN, valid_from=day_start(today), valid_to=inside_until, reason="inside",
                         rev_reason="inside")


def _window_end(now: datetime, allowed_from: Optional[time], allowed_to: Optional[time]) -> Optional[datetime]:
    """Hozir ochiq vaqt oynasining oxiri. Tungi oyna (22:00–06:00) ertangi kunga o'tadi."""
    if allowed_to is None:
        return None
    today = now.date()
    if allowed_from is not None and allowed_from > allowed_to and now.time() >= allowed_from:
        return datetime.combine(today + timedelta(days=1), allowed_to)
    return datetime.combine(today, allowed_to)


def _window_start(now: datetime, allowed_from: Optional[time], allowed_to: Optional[time]) -> Optional[datetime]:
    """Hozir ochiq vaqt oynasining boshi (tungi oynada — kechagi kun)."""
    if allowed_from is None:
        return None
    today = now.date()
    if allowed_to is not None and allowed_from > allowed_to and now.time() < allowed_from:
        return datetime.combine(today - timedelta(days=1), allowed_from)
    return datetime.combine(today, allowed_from)


def _next_window_start(now: datetime, allowed_from: Optional[time]) -> Optional[datetime]:
    """Oyna yana qachon ochiladi: bugun (hali vaqti kelmagan bo'lsa) yoki ertaga."""
    if allowed_from is None:
        return None
    candidate = datetime.combine(now.date(), allowed_from)
    return candidate if candidate > now else candidate + timedelta(days=1)


def next_check(state: TerminalState, *, now: datetime) -> Optional[datetime]:
    """Qachon qayta hisoblash kerak. **Faqat kelajakdagi** vaqt qaytadi — o'tmishdagi qiymat
    cheksiz tsiklga olib kelardi (fon ishchi har daqiqada qayta hisoblardi)."""
    candidates = [
        state.valid_to if state.valid_to and state.valid_to > now else None,
        state.valid_from if state.valid_from and state.valid_from > now else None,
        state.check_at if state.check_at and state.check_at > now else None,
    ]
    future = [c for c in candidates if c is not None]
    return min(future) if future else None


def same_moment(old: Optional[datetime], new: Optional[datetime], *, now: datetime) -> bool:
    """Terminal uchun bir xil vaqtmi (`rev` oshirish kerakmi).

    Ikkalasi ham o'tmishda — terminalga farqi yo'q (yopiq odamning «o'tgan vaqti» har hisobda bir
    daqiqa siljiydi); ikkalasi ham juda uzoq kelajakda (cheksiz abonement) — ham farqi yo'q.
    """
    if old == new:
        return True
    if old is None or new is None:
        return False
    if old <= now and new <= now:
        return True
    far = now + timedelta(days=3000)
    return old >= far and new >= far
