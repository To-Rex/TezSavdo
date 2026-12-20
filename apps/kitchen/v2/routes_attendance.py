"""Kitchen v2 — GPS va xodim davomati (E51–E58).

Policy: filial uchun platform (SUPERADMIN) belgilagan qoida (`kitchen_attendance_policies`); yo'q bo'lsa
filialning xaritadagi nuqtasi (`branches.latitude/longitude`) standart radius/aniqlik bilan ishlatiladi
(version 0). Hech biri yo'q — 409 ATTENDANCE_POLICY_MISSING.

Ish boshlash/yakunlash: bir martalik challenge (user+filial+qurilma+amal, TTL 60 s) + joylashuv.
Server tekshiradi: mock belgisi, aniqlik, fix yangiligi, qurilma soati (kelajak skew), geofence (haversine).
Bitta OPEN sessiya (DB qisman unikal indeks). Vaqt serverdan. Tuzatish (correction) asl GPS/vaqtni
o'zgartirmaydi — `effective_*` yoziladi, sessiya CORRECTED va GPS-verified hisoblanmaydi.
"""
from __future__ import annotations

import math
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2.models import (
    KitchenAttendanceChallenge, KitchenAttendanceCorrection, KitchenAttendancePolicy, KitchenAttendanceSession,
)
from apps.kitchen.v2.schemas import AttendanceCorrectionIn, AttendanceEndIn, AttendancePolicyPut, AttendanceStartIn, ChallengeIn, Page
from apps.kitchen.v2.transport import (
    Ctx, bump, check_version, company_branch, decode_cursor, emit, idem_header_dep, idempotent, iso, now_utc, page, parse_dt,
    resolve_ctx, tz,
)
from apps.user.di import get_current_user_by_token
from apps.user.models import User
from config.database import get_async_session

router = APIRouter(dependencies=[Depends(idem_header_dep)])

CHALLENGE_TTL = timedelta(seconds=60)
DEFAULTS = {"radius_m": 150, "max_accuracy_m": 50, "max_fix_age_seconds": 60, "max_future_skew_seconds": 5, "require_gps_at_end": True}


# ---------- policy ----------
class Policy:
    def __init__(self, branch_id: int, latitude: Decimal, longitude: Decimal, radius_m: int, max_accuracy_m: int,
                 max_fix_age_seconds: int, max_future_skew_seconds: int, require_gps_at_end: bool, version: int):
        self.branch_id, self.latitude, self.longitude, self.radius_m = branch_id, latitude, longitude, radius_m
        self.max_accuracy_m, self.max_fix_age_seconds = max_accuracy_m, max_fix_age_seconds
        self.max_future_skew_seconds, self.require_gps_at_end, self.version = max_future_skew_seconds, require_gps_at_end, version

    def out(self) -> dict:
        return {"branch_id": self.branch_id,
                "geofence": {"latitude": str(self.latitude), "longitude": str(self.longitude), "radius_m": self.radius_m},
                "max_accuracy_m": self.max_accuracy_m, "max_fix_age_seconds": self.max_fix_age_seconds,
                "max_future_skew_seconds": self.max_future_skew_seconds, "require_gps_at_end": self.require_gps_at_end,
                "version": self.version}


async def effective_policy(session: AsyncSession, branch_id: int) -> Policy:
    row = (await session.execute(select(KitchenAttendancePolicy).where(KitchenAttendancePolicy.branch_id == branch_id))).scalar_one_or_none()
    if row is not None:
        return Policy(branch_id, row.latitude, row.longitude, row.radius_m, row.max_accuracy_m, row.max_fix_age_seconds,
                      row.max_future_skew_seconds, row.require_gps_at_end, row.version)
    b = (await session.execute(select(Branch).where(Branch.id == branch_id))).scalar_one_or_none()
    if b is not None and b.latitude is not None and b.longitude is not None:
        return Policy(branch_id, Decimal(str(b.latitude)), Decimal(str(b.longitude)), DEFAULTS["radius_m"], DEFAULTS["max_accuracy_m"],
                      DEFAULTS["max_fix_age_seconds"], DEFAULTS["max_future_skew_seconds"], DEFAULTS["require_gps_at_end"], 0)
    raise E.conflict("ATTENDANCE_POLICY_MISSING", "Filial GPS qoidasi belgilanmagan — filial joylashuvini xaritadan belgilang yoki platform policy kiriting")


@router.get("/attendance/policy", summary="Filial GPS qoidasi (E51)")
async def get_policy(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("attendance.self")
    return (await effective_policy(session, ctx.branch_id)).out()


@router.put("/platform/branches/{branch_id}/attendance-policy", summary="GPS hududini belgilash (E52, platform)")
async def put_policy(
    branch_id: int, body: AttendancePolicyPut, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    """Faqat platform (SUPERADMIN) hisobi; kompaniya tokeni 403 PLATFORM_ONLY. Birinchi yozuv `expected_version: 0`."""
    ctx = await resolve_ctx(session, user, branch_id)
    if not ctx.is_platform:
        raise E.forbidden("PLATFORM_ONLY", "Bu amal faqat platform hisobi uchun")
    await company_branch(session, user, branch_id)

    async def run(op):
        row = (await session.execute(select(KitchenAttendancePolicy).where(KitchenAttendancePolicy.branch_id == branch_id).with_for_update())).scalar_one_or_none()
        if row is None:
            if body.expected_version != 0:
                raise E.conflict("VERSION_CONFLICT", "Policy hali yo'q — expected_version 0 bo'lsin", {"current_version": 0})
            row = KitchenAttendancePolicy(branch_id=branch_id, latitude=body.geofence.latitude, longitude=body.geofence.longitude,
                                          radius_m=body.geofence.radius_m, max_accuracy_m=body.max_accuracy_m,
                                          max_fix_age_seconds=body.max_fix_age_seconds, max_future_skew_seconds=body.max_future_skew_seconds,
                                          require_gps_at_end=body.require_gps_at_end, version=1)
            session.add(row)
        else:
            check_version(row, body.expected_version, "policy")
            row.latitude, row.longitude, row.radius_m = body.geofence.latitude, body.geofence.longitude, body.geofence.radius_m
            row.max_accuracy_m, row.max_fix_age_seconds = body.max_accuracy_m, body.max_fix_age_seconds
            row.max_future_skew_seconds, row.require_gps_at_end = body.max_future_skew_seconds, body.require_gps_at_end
            bump(row)
        await session.flush()
        emit(ctx, session, "attendance.changed", branch_id=branch_id, payload={"policy_version": row.version})
        return 200, {"branch_id": branch_id, "version": row.version}
    return await idempotent(request, session, ctx, body, run)


# ---------- GPS tekshiruvi ----------
def haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
    dphi, dl = p2 - p1, math.radians(float(lon2) - float(lon1))
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def verify_location(policy: Policy, loc) -> tuple[datetime, int]:
    """Qoidaga mos joylashuv — aks holda 409 GPS_* (sabab bilan). Natija: (fix vaqti UTC, masofa m)."""
    if loc is None:
        raise E.conflict("GPS_UNKNOWN", "Joylashuv kelmadi — GPS yoqilganini tekshiring")
    if loc.is_mocked:
        raise E.conflict("GPS_MOCKED", "Qurilma soxta (mock) joylashuv bermoqda")
    if Decimal(loc.accuracy_m) > policy.max_accuracy_m:
        raise E.conflict("GPS_LOW_ACCURACY", f"GPS aniqligi past ({loc.accuracy_m} m, ruxsat {policy.max_accuracy_m} m) — ochiq joyga chiqib qayta urinib ko'ring",
                         {"accuracy_m": str(loc.accuracy_m), "max_accuracy_m": policy.max_accuracy_m})
    fix_at = parse_dt(loc.captured_at, "captured_at")
    now = now_utc()
    skew = (fix_at - now).total_seconds()
    if skew > policy.max_future_skew_seconds:
        raise E.conflict("GPS_CLOCK_SKEW", "Qurilma soati noto'g'ri (kelajak vaqt) — vaqtni avtomatik qiling",
                         {"skew_seconds": int(skew), "server_time": iso(now)})
    age = -skew
    if age > policy.max_fix_age_seconds:
        raise E.conflict("GPS_STALE", "Joylashuv eskirgan — GPS'ni yangilab qayta yuboring",
                         {"age_seconds": int(age), "max_fix_age_seconds": policy.max_fix_age_seconds})
    dist = haversine_m(loc.latitude, loc.longitude, policy.latitude, policy.longitude)
    if dist > policy.radius_m:
        raise E.conflict("GPS_OUTSIDE", f"Siz filial hududidan tashqaridasiz ({int(dist)} m, ruxsat {policy.radius_m} m)",
                         {"distance_m": int(dist), "radius_m": policy.radius_m})
    return fix_at, int(dist)


# ---------- challenge ----------
@router.post("/attendance/challenges", status_code=201, summary="Bir martalik GPS challenge (E53)")
async def create_challenge(
    body: ChallengeIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    """Xodim + filial + qurilma + amalga bog'langan, 60 soniya yashaydi, bir marta ishlatiladi."""
    ctx = await resolve_ctx(session, user, body.branch_id)
    ctx.require("attendance.self")

    async def run(op):
        now = now_utc()
        ch = KitchenAttendanceChallenge(challenge_id=f"ch-{secrets.token_urlsafe(18)}", user_id=ctx.user_id, branch_id=ctx.branch_id,
                                        device_id=body.device_id, action=body.action, expires_at=now + CHALLENGE_TTL)
        session.add(ch)
        await session.flush()
        return 201, {"challenge_id": ch.challenge_id, "action": ch.action, "server_time": iso(now), "expires_at": iso(ch.expires_at)}
    return await idempotent(request, session, ctx, body, run)


async def consume_challenge(session: AsyncSession, ctx: Ctx, challenge_id: str, device_id: str, action: str) -> KitchenAttendanceChallenge:
    ch = (await session.execute(select(KitchenAttendanceChallenge).where(KitchenAttendanceChallenge.challenge_id == challenge_id).with_for_update())).scalar_one_or_none()
    if ch is None or ch.user_id != ctx.user_id or ch.branch_id != ctx.branch_id or ch.device_id != device_id or ch.action != action:
        raise E.conflict("CHALLENGE_INVALID", "Challenge topilmadi yoki boshqa xodim/qurilma/amal uchun")
    if ch.consumed_at is not None:
        raise E.conflict("CHALLENGE_CONSUMED", "Challenge allaqachon ishlatilgan — yangisini oling")
    if ch.expires_at <= now_utc():
        raise E.conflict("CHALLENGE_EXPIRED", "Challenge muddati tugadi — yangisini oling")
    ch.consumed_at = now_utc()
    return ch


# ---------- sessiyalar ----------
def session_out(s: KitchenAttendanceSession) -> dict:
    return {"id": s.id, "user_id": s.user_id, "branch_id": s.branch_id, "status": s.status, "device_id": s.device_id,
            "started_at": iso(s.started_at), "ended_at": iso(s.ended_at),
            "effective_started_at": iso(s.effective_started_at), "effective_ended_at": iso(s.effective_ended_at),
            "worked_seconds": s.worked_seconds, "gps_verified": s.gps_verified, "requires_review": s.requires_review, "version": s.version}


async def open_session_of(session: AsyncSession, user_id: int, *, lock: bool = False) -> Optional[KitchenAttendanceSession]:
    q = select(KitchenAttendanceSession).where(KitchenAttendanceSession.user_id == user_id, KitchenAttendanceSession.status == "OPEN")
    if lock:
        q = q.with_for_update()
    return (await session.execute(q)).scalar_one_or_none()


@router.post("/attendance/start", status_code=201, summary="Ish boshlash (E54)")
async def start_session(
    body: AttendanceStartIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """409: GPS_MOCKED | GPS_LOW_ACCURACY | GPS_CLOCK_SKEW | GPS_STALE | GPS_OUTSIDE | CHALLENGE_* | ATTENDANCE_ALREADY_OPEN."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("attendance.self")

    async def run(op):
        policy = await effective_policy(session, ctx.branch_id)
        ch = await consume_challenge(session, ctx, body.challenge_id, body.device_id, "START")
        fix_at, _dist = verify_location(policy, body.location)
        if await open_session_of(session, ctx.user_id) is not None:
            raise E.conflict("ATTENDANCE_ALREADY_OPEN", "Sizda ochiq davomat sessiyasi bor — avval uni yakunlang")
        now = now_utc()
        s = KitchenAttendanceSession(user_id=ctx.user_id, branch_id=ctx.branch_id, device_id=body.device_id, status="OPEN", started_at=now,
                                     start_lat=body.location.latitude, start_lng=body.location.longitude,
                                     start_accuracy_m=int(Decimal(body.location.accuracy_m)), gps_verified=True, requires_review=False, version=1)
        try:
            async with session.begin_nested():
                session.add(s)
                await session.flush()
        except IntegrityError:
            raise E.conflict("ATTENDANCE_ALREADY_OPEN", "Sizda ochiq davomat sessiyasi bor — avval uni yakunlang")
        ch.consumed_by_session = s.id
        emit(ctx, session, "attendance.changed", target_user_id=ctx.user_id, payload={"session_id": s.id, "status": "OPEN"})
        return 201, {"session_id": s.id, "user_id": s.user_id, "branch_id": s.branch_id, "status": s.status, "started_at": iso(s.started_at),
                     "gps_verified": s.gps_verified, "version": s.version}
    return await idempotent(request, session, ctx, body, run, resource=("attendance_session", lambda p: p["session_id"]))


@router.post("/attendance/end", summary="Ish yakunlash (E55)")
async def end_session(
    body: AttendanceEndIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Faqat sessiya egasi. END challenge + joylashuv (policy `require_gps_at_end=true` bo'lsa majburiy; aks holda
    joylashuvsiz yopiladi, lekin `gps_verified=false`, `requires_review=true`)."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("attendance.self")

    async def run(op):
        s = (await session.execute(select(KitchenAttendanceSession).where(KitchenAttendanceSession.id == body.session_id).with_for_update())).scalar_one_or_none()
        if s is None or s.branch_id != ctx.branch_id:
            raise E.not_found("Davomat sessiyasi topilmadi")
        if s.user_id != ctx.user_id:
            raise E.forbidden("PERMISSION_DENIED", "Faqat sessiya egasi yakunlaydi")
        if s.status != "OPEN":
            raise E.conflict("ATTENDANCE_NOT_OPEN", f"Sessiya ochiq emas ({s.status})")
        check_version(s, body.expected_version, "sessiya")
        policy = await effective_policy(session, ctx.branch_id)
        ch = await consume_challenge(session, ctx, body.challenge_id, body.device_id, "END")
        verified_end = False
        if body.location is not None or policy.require_gps_at_end:
            verify_location(policy, body.location)
            s.end_lat, s.end_lng, s.end_accuracy_m = body.location.latitude, body.location.longitude, int(Decimal(body.location.accuracy_m))
            verified_end = True
        s.ended_at = now_utc()
        s.status = "CLOSED"
        s.gps_verified = bool(s.gps_verified and verified_end)
        s.requires_review = not verified_end
        bump(s)
        ch.consumed_by_session = s.id
        emit(ctx, session, "attendance.changed", target_user_id=ctx.user_id, payload={"session_id": s.id, "status": "CLOSED"})
        return 200, {"session_id": s.id, "status": s.status, "started_at": iso(s.started_at), "ended_at": iso(s.ended_at),
                     "worked_seconds": s.worked_seconds, "gps_verified": s.gps_verified, "requires_review": s.requires_review, "version": s.version}
    return await idempotent(request, session, ctx, body, run)


def _date_bounds(date_from: Optional[date], date_to: Optional[date]) -> tuple[Optional[datetime], Optional[datetime]]:
    """Filial kuni bo'yicha [from 00:00, to+1 00:00) — UTC."""
    z = tz()
    lo = datetime.combine(date_from, datetime.min.time(), tzinfo=z).astimezone(timezone.utc) if date_from else None
    hi = datetime.combine(date_to + timedelta(days=1), datetime.min.time(), tzinfo=z).astimezone(timezone.utc) if date_to else None
    return lo, hi


def _sessions_q(branch_id: int, date_from, date_to, user_id: Optional[int], status: Optional[str]):
    q = select(KitchenAttendanceSession).where(KitchenAttendanceSession.branch_id == branch_id)
    lo, hi = _date_bounds(date_from, date_to)
    if lo is not None:
        q = q.where(KitchenAttendanceSession.started_at >= lo)
    if hi is not None:
        q = q.where(KitchenAttendanceSession.started_at < hi)
    if user_id is not None:
        q = q.where(KitchenAttendanceSession.user_id == user_id)
    if status:
        q = q.where(KitchenAttendanceSession.status == status.upper())
    return q


@router.get("/attendance/me", summary="O'z davomati (E56)")
async def my_attendance(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), date_from: Optional[date] = Query(None), date_to: Optional[date] = Query(None),
    cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("attendance.self")
    cur = await open_session_of(session, ctx.user_id)
    q = _sessions_q(ctx.branch_id, date_from, date_to, ctx.user_id, None)
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenAttendanceSession.id > after)
    rows, nxt = page((await session.execute(q.order_by(KitchenAttendanceSession.id).limit(limit + 1))).scalars().all(), limit)
    return {"current_session": session_out(cur) if cur else None, "items": [session_out(s) for s in rows], "next_cursor": nxt}


@router.get("/attendance/sessions", response_model=Page, summary="Davomat hisoboti (E57)")
async def sessions_report(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), date_from: Optional[date] = Query(None), date_to: Optional[date] = Query(None),
    user_id: Optional[int] = Query(None), status: Optional[str] = Query(None),
    cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    """OWNER/MANAGER. OPEN sessiyaning `worked_seconds` null — yakuniy emas."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("attendance.report")
    q = _sessions_q(ctx.branch_id, date_from, date_to, user_id, status)
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenAttendanceSession.id > after)
    rows, nxt = page((await session.execute(q.order_by(KitchenAttendanceSession.id).limit(limit + 1))).scalars().all(), limit)
    return Page(items=[session_out(s) for s in rows], next_cursor=nxt)


@router.post("/attendance/sessions/{session_id}/corrections", status_code=201, summary="Sababli davomat tuzatishi (E58)")
async def correct_session(
    session_id: int, body: AttendanceCorrectionIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Asl vaqt/GPS saqlanadi, `effective_*` yoziladi; sessiya CORRECTED (GPS-verified emas). end >= start,
    xodimning boshqa sessiyasi bilan kesishsa 409 ATTENDANCE_OVERLAP. Ochiq sessiyani ham yopadi."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("attendance.correct")

    async def run(op):
        s = (await session.execute(select(KitchenAttendanceSession).where(KitchenAttendanceSession.id == session_id).with_for_update())).scalar_one_or_none()
        if s is None or s.branch_id != ctx.branch_id:
            raise E.not_found("Davomat sessiyasi topilmadi")
        check_version(s, body.expected_version, "sessiya")
        start, end = parse_dt(body.started_at, "started_at"), parse_dt(body.ended_at, "ended_at")
        if end < start:
            raise E.bad("INTERVAL_INVALID", "ended_at started_at dan oldin bo'lmasin")
        if end > now_utc() + timedelta(minutes=1):
            raise E.bad("INTERVAL_INVALID", "ended_at kelajakda bo'lmasin")
        eff_start = func.coalesce(KitchenAttendanceSession.effective_started_at, KitchenAttendanceSession.started_at)
        eff_end = func.coalesce(KitchenAttendanceSession.effective_ended_at, KitchenAttendanceSession.ended_at)
        other = (await session.execute(select(KitchenAttendanceSession.id).where(
            KitchenAttendanceSession.user_id == s.user_id, KitchenAttendanceSession.id != s.id,
            and_(eff_start < end, or_(eff_end > start, eff_end.is_(None))),
        ).limit(1))).scalar_one_or_none()
        if other is not None:
            raise E.conflict("ATTENDANCE_OVERLAP", "Xodimning boshqa sessiyasi bu vaqt bilan kesishadi", {"session_id": other})
        corr = KitchenAttendanceCorrection(session_id=s.id, started_at=start, ended_at=end, reason=body.reason.strip(), actor_id=ctx.user_id)
        session.add(corr)
        s.effective_started_at, s.effective_ended_at = start, end
        if s.ended_at is None:
            s.ended_at = end
        s.status = "CORRECTED"
        s.gps_verified = False
        s.requires_review = False
        bump(s)
        await session.flush()
        emit(ctx, session, "attendance.changed", target_user_id=s.user_id, payload={"session_id": s.id, "status": "CORRECTED", "correction_id": corr.id})
        return 201, {"correction_id": corr.id, "session_id": s.id, "status": s.status, "effective_started_at": iso(s.effective_started_at),
                     "effective_ended_at": iso(s.effective_ended_at), "worked_seconds": s.worked_seconds, "version": s.version}
    return await idempotent(request, session, ctx, body, run)
