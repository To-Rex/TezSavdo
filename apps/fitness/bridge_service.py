"""Ko'prik kalitlari va bog'lash (B57–B60, B65) — markaziy baza.

Naqsh `apps/kitchen/v2/delegation.py`: xom kalit **bir marta** beriladi, bazada faqat SHA-256.
Ikki sir: ro'yxatga olish siri (bog'languncha) va ish kaliti (bog'langach).

Kalit yetkazish (B58): SUPERADMIN bog'laganda kalit YARATILMAYDI va brauzerga ham chiqmaydi.
Ko'prik o'z siri bilan «meni bog'lashdimi?» deb so'raganda kalit o'sha zahoti yaratiladi va
faqat ko'prikka beriladi. Javob yo'lda yo'qolsa ko'prik yana so'raydi — yangi kalit chiqadi,
eskisi bekor bo'ladi. Sir faqat kalit **birinchi ishlatilganda** o'chadi (`confirm_key`), shuning
uchun uzilgan javob ko'prikni abadiy «bog'lanmagan» holatda qoldirmaydi.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.fitness.control_models import (ACTIVE, LIVE_PREFIX, PENDING, PENDING_TTL_HOURS, REVOKED,
                                         FitnessBridge, FitnessTerminalSerial)

#: ko'prik raqami — faqat harf, raqam, `-`, `_` (ko'prik `secrets.token_hex(16)` yaratadi)
UID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
#: ochiq `/enroll` yo'li cheklovlari (B59): bitta manzildan kutayotgan ko'priklar va jami
ENROLL_PER_IP = 5
ENROLL_TOTAL = 300
#: ko'prik bir so'rovda ko'pi bilan shuncha terminal bildiradi
MAX_SEEN = 20
#: seriya raqamini qisqasi bilan solishtirish uchun eng kam uzunlik (yorliqda ko'pincha oxirgi 9 belgi)
SERIAL_TAIL_MIN = 9


class EnrollError(Exception):
    """Ro'yxatga yozilish rad etildi — `code` barqaror xato kodi (docs/API_ERRORS.md)."""

    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def normalize_serial(value) -> str:
    """Seriya raqami: bo'shliqsiz, katta harf. Taqqoslash faqat shu ko'rinishda."""
    return re.sub(r"\s+", "", str(value or "")).upper()[:80]


def same_serial(a: str, b: str) -> bool:
    """Ikki seriya raqami bitta qurilmanikimi.

    Qurilma (SADP / `deviceInfo`) to'liq raqamni beradi (`DS-K1T343EFWX20230815V040800ENAB1234567`),
    yorliqda va hujjatda ko'pincha uning oxiri yoziladi. Shuning uchun: teng, yoki biri ikkinchisining
    OXIRI bo'lsa va kamida `SERIAL_TAIL_MIN` belgi — qisqa bo'lak tasodifan mos kelmasin.
    """
    a, b = normalize_serial(a), normalize_serial(b)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    return len(short) >= SERIAL_TAIL_MIN and long_.endswith(short)


def hash_secret(raw: str) -> str:
    return hashlib.sha256((raw or "").strip().encode()).hexdigest()


def new_uid() -> str:
    return secrets.token_hex(16)


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def new_work_key() -> str:
    return LIVE_PREFIX + secrets.token_urlsafe(32)


def mask_key(raw: str) -> str:
    """Ro'yxatda ko'rsatish uchun: `mxfb_live_…abcd` (kalit o'zi hech qachon qaytmaydi)."""
    return (raw[:14] + "…" + raw[-4:]) if len(raw) > 20 else raw[:10]


async def by_uid(control: AsyncSession, uid: str) -> Optional[FitnessBridge]:
    return (await control.execute(select(FitnessBridge).where(FitnessBridge.uid == uid))).scalar_one_or_none()


async def by_work_key(control: AsyncSession, raw: str) -> Optional[FitnessBridge]:
    """Ish kaliti bo'yicha ko'prik. Faqat `ACTIVE` qaytadi — bekor qilingan kalit 401."""
    if not raw or not raw.startswith(LIVE_PREFIX):
        return None
    row = (await control.execute(
        select(FitnessBridge).where(FitnessBridge.work_key_hash == hash_secret(raw)))).scalar_one_or_none()
    return row if row is not None and row.status == ACTIVE else None


async def tenant_of_key(raw: str) -> Optional[int]:
    """Kalit qaysi kompaniyaniki — `TenantMiddleware` uchun (so'rov o'sha bazaga borsin).

    Topilmasa / bekor bo'lsa `None` — yo'lning o'zi (`get_bridge`) 401 qaytaradi. Kompaniyalarni
    aylanib token qidirish (`lookup_token_tenant`) bu prefiksga HECH QACHON tushmaydi.
    """
    from config import tenancy

    if not raw or not raw.startswith(LIVE_PREFIX):
        return None
    async with tenancy.control_session() as control:
        row = await by_work_key(control, raw)
    return int(row.tenant_id) if row is not None and row.tenant_id is not None else None


async def issue_key(control: AsyncSession, row: FitnessBridge) -> str:
    """Bog'langan ko'prik o'z siri bilan so'raganda — yangi ish kaliti (B58).

    Har chaqiruv yangi kalit beradi va oldingisini bekor qiladi (javob yo'lda yo'qolgan bo'lsa,
    eski kalit hech kimda qolmasin). Qaytadi: xom kalit — faqat ko'prikka, saqlanmaydi.
    """
    raw = new_work_key()
    row.work_key_hash, row.work_key_prefix = hash_secret(raw), mask_key(raw)
    await control.flush()
    return raw


def confirm_key(row: FitnessBridge) -> bool:
    """Kalit birinchi marta ishlatildi — ro'yxatga olish siri endi kerak emas (B58).

    Qaytadi: o'zgarish bo'ldimi (chaqiruvchi commit qiladi).
    """
    if row.enroll_secret_hash is None:
        return False
    row.enroll_secret_hash = None
    return True


async def by_id(control: AsyncSession, bridge_id: int) -> Optional[FitnessBridge]:
    return (await control.execute(select(FitnessBridge).where(FitnessBridge.id == bridge_id))).scalar_one_or_none()


async def pending(control: AsyncSession) -> list[FitnessBridge]:
    """Bog'lanmagan ko'priklar — faqat SUPERADMIN ko'radi (B67)."""
    await expire_pending(control)
    rows = (await control.execute(
        select(FitnessBridge).where(FitnessBridge.status == PENDING).order_by(FitnessBridge.created_at.desc())
    )).scalars().all()
    return list(rows)


async def linked(control: AsyncSession, tenant_id: int) -> list[FitnessBridge]:
    rows = (await control.execute(
        select(FitnessBridge).where(FitnessBridge.tenant_id == tenant_id, FitnessBridge.status == ACTIVE)
        .order_by(FitnessBridge.id)
    )).scalars().all()
    return list(rows)


async def expire_pending(control: AsyncSession, *, now: Optional[datetime] = None) -> int:
    """`PENDING` yozuvlar TTL dan keyin o'chadi (B59) — ro'yxat abadiy yig'ilib qolmasin."""
    now = now or datetime.now()
    rows = (await control.execute(
        select(FitnessBridge).where(FitnessBridge.status == PENDING, FitnessBridge.expires_at.is_not(None),
                                    FitnessBridge.expires_at < now))).scalars().all()
    for row in rows:
        row.status, row.revoked_reason, row.revoked_at = REVOKED, "EXPIRED", now
        row.enroll_secret_hash = None       # ko'prik so'rasa 401 oladi va qaytadan yoziladi
    if rows:
        await control.flush()
    return len(rows)


async def enroll(control: AsyncSession, *, uid: str, secret: str, info: dict,
                 ip: str = "", place: str = "", serials: list | None = None,
                 now: Optional[datetime] = None) -> FitnessBridge:
    """Ko'prikni ro'yxatga yozadi (B57). Qaytadi: qator. Rad etilsa — `EnrollError`.

    Qoidalar (B59):

      * ko'prik raqami o'rnatilgandan beri bitta — ayni `uid` bo'lsa o'sha qator yangilanadi
        (bitta ko'prik — bitta qator);
      * kutayotgan (`PENDING`) qatorning siri **almashmaydi**: boshqa sir bilan kelgan so'rov rad
        etiladi — raqamni bilgan begona odam kutayotgan ko'prikni egallab ololmaydi;
      * bog'langan (`ACTIVE`) ko'prik qayta ro'yxatga yozilmaydi (u kalit bilan ishlaydi);
      * uzilgan / muddati o'tgan (`REVOKED`) ko'prik yangi sir bilan qaytadan `PENDING` bo'ladi;
      * yangi qator uchun cheklov: bitta manzildan `ENROLL_PER_IP`, jami `ENROLL_TOTAL` kutayotgan.
    """
    now = now or datetime.now()
    if not UID_RE.match(uid or ""):
        raise EnrollError("BRIDGE_KEY_INVALID", "Ko'prik raqami noto'g'ri")
    if len(secret or "") < 16 or len(secret) > 200:
        raise EnrollError("BRIDGE_KEY_INVALID", "Ko'prik siri noto'g'ri")
    await expire_pending(control, now=now)
    row = await by_uid(control, uid)
    if row is None:
        await _check_enroll_limits(control, ip)
        row = FitnessBridge(uid=uid, status=PENDING, enroll_secret_hash=hash_secret(secret),
                            first_ip=ip or None, last_ip=ip or None, last_place=place or None,
                            expires_at=now + timedelta(hours=PENDING_TTL_HOURS), created_at=now)
        control.add(row)
    elif row.status == REVOKED:
        if (row.revoked_reason == "REJECTED" and row.revoked_at is not None
                and now - row.revoked_at < timedelta(hours=PENDING_TTL_HOURS)):
            # SUPERADMIN rad etgan — o'sha raqam bilan 72 soat qaytib kelolmaydi (ro'yxat to'lmasin)
            raise EnrollError("BRIDGE_REVOKED", "Bu ko'prik rad etilgan", status=403)
        await _check_enroll_limits(control, ip)
        row.status, row.work_key_hash, row.work_key_prefix = PENDING, None, None
        row.tenant_id = row.branch_id = row.company_name = None
        row.revoked_at = row.revoked_reason = None
        row.linked_by = row.linked_at = None
        row.enroll_secret_hash = hash_secret(secret)
        row.expires_at = now + timedelta(hours=PENDING_TTL_HOURS)
        row.first_ip = ip or row.first_ip
        row.last_ip = ip or row.last_ip
    elif row.status == PENDING and row.enroll_secret_hash == hash_secret(secret):
        row.expires_at = now + timedelta(hours=PENDING_TTL_HOURS)
        row.last_ip = ip or row.last_ip
    else:
        # boshqa sir bilan kutayotgan qator, yoki bog'langan ko'prik — egallab olishga yo'l yo'q
        raise EnrollError("BRIDGE_UID_TAKEN", "Bu ko'prik raqami band — yangi raqam bilan yoziling",
                          status=409)
    _apply_info(row, info, now)
    _apply_serials(row, serials)
    if row.status == PENDING:
        await _match_serial(control, row, now)
    await control.flush()
    return row


async def _check_enroll_limits(control: AsyncSession, ip: str) -> None:
    """Ochiq yo'l cheklovi (B59): markaziy baza begona so'rovlar bilan to'lib ketmasin."""
    total = int((await control.execute(
        select(func.count(FitnessBridge.id)).where(FitnessBridge.status == PENDING))).scalar() or 0)
    if total >= ENROLL_TOTAL:
        raise EnrollError("BRIDGE_ENROLL_LIMIT", "Kutayotgan ko'priklar juda ko'p — keyinroq urinib ko'ring",
                          status=429)
    if ip:
        same = int((await control.execute(
            select(func.count(FitnessBridge.id)).where(FitnessBridge.status == PENDING,
                                                       FitnessBridge.first_ip == ip))).scalar() or 0)
        if same >= ENROLL_PER_IP:
            raise EnrollError("BRIDGE_ENROLL_LIMIT",
                              "Bu manzildan kutayotgan ko'priklar juda ko'p — keyinroq urinib ko'ring", status=429)


def _apply_info(row: FitnessBridge, info: dict, now: datetime) -> None:
    info = info or {}
    if info.get("hostname"):
        row.hostname = str(info["hostname"])[:120]
    if info.get("os"):
        row.os_name = str(info["os"])[:120]
    if info.get("version"):
        row.app_version = str(info["version"])[:40]


def clean_seen(items) -> list[dict]:
    """Ko'prik bildirgan terminallar → `[{serial, host, model, firmware}]` (eski ko'rinish — satrlar ro'yxati)."""
    out: list[dict] = []
    seen: set[str] = set()
    for item in list(items or [])[:MAX_SEEN]:
        if isinstance(item, dict):
            serial = normalize_serial(item.get("serial"))
            entry = {"serial": serial, "host": str(item.get("host") or "")[:64],
                     "model": str(item.get("model") or "")[:80], "firmware": str(item.get("firmware") or "")[:80]}
        else:
            serial = normalize_serial(item)
            entry = {"serial": serial, "host": "", "model": "", "firmware": ""}
        if serial and serial not in seen:
            seen.add(serial)
            out.append(entry)
    return out


def _apply_serials(row: FitnessBridge, serials: list | None) -> None:
    if serials is None:
        return
    row.seen_terminals = json.dumps(clean_seen(serials), ensure_ascii=False)


def seen_terminals(row: FitnessBridge) -> list[dict]:
    try:
        value = json.loads(row.seen_terminals or "[]")
    except (ValueError, TypeError):
        return []
    return clean_seen(value) if isinstance(value, list) else []


def seen_serials(row: FitnessBridge) -> list[str]:
    return [t["serial"] for t in seen_terminals(row)]


async def _expected(control: AsyncSession) -> list[FitnessTerminalSerial]:
    return list((await control.execute(
        select(FitnessTerminalSerial).order_by(FitnessTerminalSerial.id))).scalars().all())


async def _match_serial(control: AsyncSession, row: FitnessBridge, now: datetime) -> None:
    """Ko'prik ko'rgan seriyalardan saytga kiritilganini topadi (Q12) — bog'lash shartining asosi."""
    serials = seen_serials(row)
    if not serials:
        return
    for item in await _expected(control):
        if any(same_serial(item.serial, s) for s in serials):
            item.bridge_id, item.matched_at = row.id, now


async def matching_serial(control: AsyncSession, row: FitnessBridge) -> Optional[FitnessTerminalSerial]:
    """Shu ko'prik uchun mos kutilayotgan seriya (bo'lmasa — bog'lab bo'lmaydi, B60)."""
    serials = seen_serials(row)
    if not serials:
        return None
    for item in await _expected(control):
        if item.tenant_id is not None and any(same_serial(item.serial, s) for s in serials):
            return item
    return None


async def link(control: AsyncSession, row: FitnessBridge, *, tenant_id: int, branch_id: Optional[int],
               company_name: str = "", by: str = "", now: Optional[datetime] = None) -> None:
    """Bog'lash (B60, faqat SUPERADMIN). Kalit bu yerda YARATILMAYDI — ko'prik o'zi oladi (B58).

    Ro'yxatga olish siri saqlanib qoladi: ko'prik shu sir bilan kalitni so'raydi, kalit birinchi
    ishlatilganda sir o'chadi (`confirm_key`). Shu tufayli kalit brauzerga ham, jurnalga ham chiqmaydi.
    """
    now = now or datetime.now()
    row.status = ACTIVE
    row.tenant_id, row.branch_id = tenant_id, branch_id
    row.company_name = (company_name or "")[:200] or None
    row.work_key_hash = row.work_key_prefix = None
    row.linked_by, row.linked_at = by[:150] or None, now
    row.expires_at = None
    row.revoked_at = row.revoked_reason = None
    await control.flush()


async def unlink(control: AsyncSession, row: FitnessBridge, *, reason: str = "BY_USER",
                 now: Optional[datetime] = None) -> None:
    """Uzish (B65): ish kaliti va sir bekor — ko'prik yangi sir bilan qayta ro'yxatga yoziladi."""
    row.status, row.work_key_hash, row.work_key_prefix = REVOKED, None, None
    row.enroll_secret_hash = None
    row.revoked_at, row.revoked_reason = now or datetime.now(), reason[:60]


async def touch(control: AsyncSession, row: FitnessBridge, *, ip: str = "", place: str = "",
                now: Optional[datetime] = None) -> None:
    """Oxirgi aloqa va joylashuv (B61). Joy o'zgargan bo'lsa — belgi (ogohlantirish saytda)."""
    now = now or datetime.now()
    row.last_seen_at = now
    if ip:
        row.last_ip = ip
    if place and row.last_place and place != row.last_place:
        row.place_changed_at = now
    if place:
        row.last_place = place


async def add_serial(control: AsyncSession, *, serial: str, tenant_id: Optional[int] = None,
                     branch_id: Optional[int] = None, name: str = "", model: str = "",
                     by: str = "") -> FitnessTerminalSerial:
    """Kutilayotgan seriya raqamini kiritish (B7a). Raqam butun tizimda noyob."""
    serial = normalize_serial(serial)
    existing = (await control.execute(
        select(FitnessTerminalSerial).where(FitnessTerminalSerial.serial == serial))).scalar_one_or_none()
    if existing is None:
        existing = FitnessTerminalSerial(serial=serial[:80], created_by=by[:150] or None)
        control.add(existing)
    if tenant_id is not None:
        existing.tenant_id, existing.branch_id = tenant_id, branch_id
    if name:
        existing.name = name[:120]
    if model:
        existing.model = model[:80]
    await control.flush()
    return existing


async def serial_for(control: AsyncSession, serial: str) -> Optional[FitnessTerminalSerial]:
    """Aynan shu (yoki shu qurilmaning qisqa / to'liq) seriya raqami kiritilganmi."""
    for item in await _expected(control):
        if same_serial(item.serial, serial):
            return item
    return None


async def serials_for(control: AsyncSession, tenant_id: int) -> list[FitnessTerminalSerial]:
    rows = (await control.execute(
        select(FitnessTerminalSerial).where(FitnessTerminalSerial.tenant_id == tenant_id)
        .order_by(FitnessTerminalSerial.id))).scalars().all()
    return list(rows)


# --------------------------------------------------------------------------- bir martalik buyruqlar (B62)

#: buyruq shuncha soniyada bajarilmasa — «ko'prik javob bermadi» (aloqada bo'lmasa darhol xato)
COMMAND_TTL_SECONDS = 120
#: holatlar: PENDING (yaratildi) → SENT (ko'prikka ketdi) → DONE | ERROR
CMD_PENDING, CMD_SENT, CMD_DONE, CMD_ERROR = "PENDING", "SENT", "DONE", "ERROR"
OPEN_STATES = (CMD_PENDING, CMD_SENT)
#: natijadan saytga hech qachon chiqmaydigan maydonlar
SECRET_RESULT_KEYS = ("password", "work_key", "secret")


def command_expiry(now: Optional[datetime] = None) -> datetime:
    return (now or datetime.now()) + timedelta(seconds=COMMAND_TTL_SECONDS)


def _payload(cmd) -> dict:
    try:
        value = json.loads(cmd.payload or "{}")
        return value if isinstance(value, dict) else {}
    except (ValueError, TypeError):
        return {}


def _fail(cmd, message: str, now: datetime) -> None:
    from apps.fitness import bridge_secrets

    cmd.status, cmd.error, cmd.done_at = CMD_ERROR, message[:500], now
    bridge_secrets.drop(cmd.request_id)


async def expire_commands(control: AsyncSession, *, now: Optional[datetime] = None,
                          bridge_id: Optional[int] = None) -> int:
    """Muddati o'tgan ochiq buyruqlar → ERROR (B62). Qaytadi: nechta."""
    from apps.fitness.control_models import FitnessCommand

    now = now or datetime.now()
    query = select(FitnessCommand).where(FitnessCommand.status.in_(OPEN_STATES),
                                         FitnessCommand.expires_at.is_not(None),
                                         FitnessCommand.expires_at < now)
    if bridge_id is not None:
        query = query.where(FitnessCommand.bridge_id == bridge_id)
    rows = (await control.execute(query)).scalars().all()
    for cmd in rows:
        if cmd.status == CMD_PENDING and _payload(cmd).get("has_password"):
            _fail(cmd, "Ko'prik aloqada emas — parol yetkazilmadi, qayta kiriting", now)
        else:
            _fail(cmd, "Ko'prik javob bermadi — aloqada emas", now)
    if rows:
        await control.flush()
    return len(rows)


async def take_commands(control: AsyncSession, bridge_id: int, *,
                        now: Optional[datetime] = None, limit: int = 50) -> list[dict]:
    """Ko'prikka jo'natiladigan buyruqlar: `PENDING` → `SENT` (bir marta jo'natiladi).

    Parol (`has_password`) shu yerda xotiradan bir marta olinib qo'shiladi va o'chadi (Q6). Chaqiruvchi
    commit qiladi va natijani darhol ko'prikka yuboradi.
    """
    from apps.fitness import bridge_secrets
    from apps.fitness.control_models import FitnessCommand

    now = now or datetime.now()
    await expire_commands(control, now=now, bridge_id=bridge_id)
    rows = (await control.execute(
        select(FitnessCommand).where(FitnessCommand.bridge_id == bridge_id, FitnessCommand.status == CMD_PENDING)
        .order_by(FitnessCommand.id).limit(limit)
        .with_for_update(skip_locked=True))).scalars().all()     # bir buyruqni ikki ulanish olmasin
    bridge = await by_id(control, bridge_id) if rows else None
    out: list[dict] = []
    for cmd in rows:
        payload = _payload(cmd)
        owner = payload.pop("tenant_id", None)
        if owner is not None and (bridge is None or bridge.tenant_id is None or int(owner) != int(bridge.tenant_id)):
            # ko'prik buyruq berilgandan keyin boshqa kompaniyaga o'tgan — buyruq unga bormaydi
            _fail(cmd, "Ko'prik boshqa kompaniyaga o'tgan — buyruq bekor qilindi", now)
            continue
        if payload.pop("has_password", False):
            password = bridge_secrets.take(cmd.request_id)
            if password is None:
                _fail(cmd, "Parol ko'prikka yetkazilmadi — qayta kiriting", now)
                continue
            payload["password"] = password
        cmd.status = CMD_SENT
        out.append({"type": cmd.kind, "request_id": cmd.request_id, "payload": payload})
    if rows:
        await control.flush()
    return out


#: tugagan buyruq shuncha kun saqlanadi; o'qish natijalari (tarix, holat — katta va tez eskiradi) — bir kun
KEEP_COMMANDS_DAYS = 30
READ_ONLY_COMMANDS = ("TERMINAL_HISTORY", "TERMINAL_STRANGERS", "TERMINAL_STATUS", "TERMINAL_CAPS",
                      "TERMINAL_SCHEDULE", "TEST_TERMINAL", "SEND_LOGS", "TERMINAL_ROSTER", "TERMINAL_FACE")
#: terminaldagi odamlar ro'yxati (`TERMINAL_ROSTER`) va bitta yuz rasmi (`TERMINAL_FACE`, base64) chegarasi
ROSTER_MAX = 5000
FACE_MAX_CHARS = 700_000


async def purge_commands(control: AsyncSession, *, now: Optional[datetime] = None) -> int:
    """Eski buyruqlarni o'chiradi: markaziy baza cheksiz o'smasin. Eshik ochish va sozlash yozuvlari
    (audit) 30 kun turadi; o'qish natijalari — bir kun."""
    from sqlalchemy import and_, delete, or_

    from apps.fitness.control_models import FitnessCommand

    now = now or datetime.now()
    result = await control.execute(delete(FitnessCommand).where(
        FitnessCommand.status.in_((CMD_DONE, CMD_ERROR)),
        or_(FitnessCommand.created_at < now - timedelta(days=KEEP_COMMANDS_DAYS),
            and_(FitnessCommand.kind.in_(READ_ONLY_COMMANDS),
                 FitnessCommand.created_at < now - timedelta(days=1)))))
    return int(result.rowcount or 0)


def _clean_result(item: dict) -> dict:
    result = {k: v for k, v in (item or {}).items() if k not in SECRET_RESULT_KEYS and k != "type"}
    terminal = result.get("terminal")
    if isinstance(terminal, dict):
        result["terminal"] = {k: v for k, v in terminal.items() if k not in SECRET_RESULT_KEYS}
    lines = result.get("lines")
    if isinstance(lines, list):                    # SEND_LOGS — oxirgi qatorlar, har biri qisqa
        result["lines"] = [str(line)[:300] for line in lines[-150:]]
    people = result.get("people")
    if isinstance(people, list):                   # TERMINAL_ROSTER — faqat kerakli maydonlar, qisqa
        keep = ("employee_no", "name", "begin", "end", "faces", "fingerprints", "cards", "has_face", "ours")
        result["people"] = [{k: (str(p.get(k))[:64] if isinstance(p.get(k), str) else p.get(k))
                             for k in keep if k in p}
                            for p in people[:ROSTER_MAX] if isinstance(p, dict)]
    face = result.get("face")
    if face is not None and (not isinstance(face, str) or len(face) > FACE_MAX_CHARS):
        result.pop("face", None)                   # TERMINAL_FACE — juda katta / buzuq rasm saqlanmaydi
    for key in ("message", "code"):
        if key in result:
            result[key] = str(result[key])[:500]
    return result


async def apply_command_result(control: AsyncSession, bridge_id: int, item: dict, *,
                               now: Optional[datetime] = None):
    """Ko'prik qaytargan natija (`ack`, WebSocket yoki HTTP). Qaytadi: yangilangan buyruq yoki `None`."""
    from apps.fitness.control_models import FitnessCommand

    request_id = str((item or {}).get("request_id") or "")[:40]
    if not request_id:
        return None
    cmd = (await control.execute(
        select(FitnessCommand).where(FitnessCommand.request_id == request_id,
                                     FitnessCommand.bridge_id == bridge_id))).scalar_one_or_none()
    if cmd is None or cmd.status not in OPEN_STATES:
        return None
    ok = bool(item.get("ok"))
    cmd.status = CMD_DONE if ok else CMD_ERROR
    cmd.result = json.dumps(_clean_result(item), ensure_ascii=False, default=str)
    cmd.error = None if ok else (str(item.get("message") or item.get("code") or "Xato")[:500])
    cmd.done_at = now or datetime.now()
    await control.flush()
    return cmd


def out(row: FitnessBridge, *, now: Optional[datetime] = None) -> dict:
    """Saytga ko'rinadigan ko'rinish — kalit yo'q, faqat niqob (B37)."""
    now = now or datetime.now()
    return {
        "id": row.id, "uid": row.uid, "name": row.name or "", "status": row.status,
        "tenant_id": row.tenant_id, "branch_id": row.branch_id, "company_name": row.company_name or "",
        "hostname": row.hostname or "", "os": row.os_name or "", "version": row.app_version or "",
        "key_prefix": row.work_key_prefix or "",
        "key_waiting": row.status == ACTIVE and not row.work_key_hash,     # ko'prik kalitni hali olmagan
        "seen_terminals": seen_serials(row),
        "seen": seen_terminals(row),
        "ip": row.last_ip or "", "place": row.last_place or "",
        "place_changed": bool(row.place_changed_at),
        "undeclared_events": int(row.undeclared_events or 0),
        "crash_streak": int(row.crash_streak or 0),
        "last_error": row.last_error or "",
        "last_seen_at": row.last_seen_at.isoformat(timespec="seconds") if row.last_seen_at else "",
        "online": bool(row.last_seen_at and (now - row.last_seen_at).total_seconds() < 300),
        "linked_by": row.linked_by or "",
        "linked_at": row.linked_at.isoformat(timespec="seconds") if row.linked_at else "",
        "expires_at": row.expires_at.isoformat(timespec="seconds") if row.expires_at else "",
        # boshqa kompaniyaga o'tkazish (`bridge_move`): qayerga, qachondan
        "move_tenant_id": row.move_tenant_id, "move_branch_id": row.move_branch_id,
        "move_requested_at": row.move_requested_at.isoformat(timespec="seconds") if row.move_requested_at else "",
        "move_by": row.move_by or "",
    }
