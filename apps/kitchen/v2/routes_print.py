"""Kitchen v2 — Windows print agent va oshxona printerlari (E59–E77 + filial hujjat yo'nalishi).

Telefon printer drayveri yuritmaydi: server job yaratadi (`printing.enqueue`), filialdagi Windows agent
uni oladi (lease), LAN/USB/Windows queue'ga chiqaradi va natijani qaytaradi.

Agent autentifikatsiyasi: pairing kodi (8 raqam, 5 daqiqa, bir martalik) evaziga filialga bog'langan
token (`X-Print-Agent-Token`; sarlavhada `X-Tenant-Id` ham — TenantMiddleware shundan bazani topadi).
Token faqat print endpointlarida ishlaydi, hech qanday moliyaviy huquq bermaydi, bazada SHA-256 saqlanadi.

Job holatlari: PENDING → LEASED → SENDING → SENT | FAILED | UNKNOWN; BLOCKED (printer nofaol); DISMISSED (menejer
sababli yopdi). Lease fencing token bilan: eskirgan claim 409 LEASE_LOST. FAILED (aniq jo'natilmagan) 3 urinishgacha
avtomatik PENDING; UNKNOWN avtomatik qayta yuborilmaydi — menejer resolve (CONFIRM_PRINTED / AUTHORIZE_RETRY / DISMISS)
yoki sababli COPY.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import timedelta
from types import SimpleNamespace
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from apps.kitchen.v2 import days as D
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2 import printing as PR
from apps.kitchen.v2.models import (
    KitchenIdempotencyKey, KitchenPrintAgent, KitchenPrintJob, KitchenPrintPairingCode, KitchenPrintRoute, KitchenPrinter,
)
from apps.kitchen.v2.schemas import (
    AgentPairIn, AgentRenewIn, AgentRevokeIn, BeginIn, ClaimIn, CopyIn, HeartbeatIn, LeaseIn, Page, PairingCodeIn, PrinterIn,
    PrinterPatch, ResolveIn, ResultIn, RoutingPut,
)
from apps.kitchen.v2.transport import (
    Ctx, Role, bump, canonical, check_version, decode_cursor, emit, idem_header_dep, idempotent, iso, now_utc, page,
    publish_pending, resolve_ctx,
)
from apps.user.di import get_current_user_by_token
from apps.user.models import User
from config import tenancy
from config.database import get_async_session

router = APIRouter(dependencies=[Depends(idem_header_dep)])

AGENT_HEADER = "X-Print-Agent-Token"
LEASE_HEADER = "X-Print-Lease"
PAIRING_TTL = timedelta(minutes=5)
TOKEN_TTL = timedelta(days=7)
LEASE_TTL = timedelta(seconds=30)
MAX_AUTO_ATTEMPTS = 3
# Token rotatsiyasi: eski token 10 daqiqa yana ishlaydi (yangi token yetib bormasa); shu muddatda
# bir xil Idempotency-Key bilan qayta so'rov o'sha yangi tokenni qaytaradi.
PREV_TOKEN_GRACE = timedelta(minutes=10)
RENEW_REPLAY_TTL = timedelta(minutes=10)
# Agentning yuklanmagan (navbatdagi) cheklari: PENDING/LEASED/SENDING/BLOCKED.
QUEUE_STATUSES = ("PENDING", "LEASED", "SENDING", "BLOCKED")
BRANCH_DOCS = (PR.DOC_PREBILL, PR.DOC_RECEIPT, PR.DOC_TICKET, PR.DOC_CANCEL)   # KITCHEN_TICKET — bo'limsiz taom ticketi (CR3)


def _h(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


# ---------- agent auth ----------
async def agent_auth(request: Request, session: AsyncSession = Depends(get_async_session)) -> KitchenPrintAgent:
    token = (request.headers.get(AGENT_HEADER) or "").strip()
    if not token:
        raise E.V2Error(401, "AGENT_TOKEN_REQUIRED", f"`{AGENT_HEADER}` sarlavhasi kerak")
    now = now_utc()
    h = _h(token)
    agent = (await session.execute(select(KitchenPrintAgent).where(or_(
        KitchenPrintAgent.token_hash == h,
        and_(KitchenPrintAgent.prev_token_hash == h,
             KitchenPrintAgent.prev_token_expires_at.is_not(None),
             KitchenPrintAgent.prev_token_expires_at > now),
    )))).scalar_one_or_none()
    if agent is None or agent.status != "ACTIVE":
        raise E.V2Error(401, "AGENT_TOKEN_INVALID", "Agent tokeni yaroqsiz yoki agent uzilgan — qayta ulang (pairing)")
    if agent.token_hash == h:
        if agent.token_expires_at <= now:
            raise E.V2Error(401, "AGENT_TOKEN_EXPIRED", "Agent tokeni muddati tugadi — qayta ulang (pairing)")
    elif agent.prev_token_expires_at is None or agent.prev_token_expires_at <= now:
        raise E.V2Error(401, "AGENT_TOKEN_EXPIRED", "Agent tokeni muddati tugadi — qayta ulang (pairing)")
    agent._presented_hash = h
    return agent


def _agent_live(agent: Optional[KitchenPrintAgent]) -> bool:
    """Agent haqiqatan ishlay oladimi: faol va token muddati tugamagan."""
    return bool(agent is not None and agent.status == "ACTIVE" and agent.token_expires_at > now_utc())


async def _require_printer_agent(session: AsyncSession, branch_id: int, agent_id: int) -> KitchenPrintAgent:
    agent = (await session.execute(select(KitchenPrintAgent).where(
        KitchenPrintAgent.id == agent_id, KitchenPrintAgent.branch_id == branch_id,
    ))).scalar_one_or_none()
    if agent is None or not _agent_live(agent):
        raise E.bad("AGENT_INVALID", "Agent topilmadi, boshqa filialda, uzilgan yoki tokeni muddati tugagan",
                    {"agent_id": agent_id})
    return agent


def _agent_ctx(agent: KitchenPrintAgent) -> Ctx:
    return Ctx(user=SimpleNamespace(id=None), role=Role.CASHIER, company_id=None, branch_id=agent.branch_id, tenant_id=tenancy.current_tenant_id())


def _same_agent(agent: KitchenPrintAgent, agent_id: int) -> None:
    if agent.id != agent_id:
        raise E.not_found("Agent topilmadi")


def _agent_out(agent: KitchenPrintAgent, *, pending_jobs: int = 0) -> dict:
    status = agent.status
    if status == "ACTIVE" and agent.token_expires_at <= now_utc():
        status = "EXPIRED"
    return {"id": agent.id, "branch_id": agent.branch_id, "device_id": agent.device_id, "device_name": agent.device_name,
            "status": status, "last_seen_at": iso(agent.last_seen_at), "token_expires_at": iso(agent.token_expires_at),
            "pending_jobs": int(pending_jobs or 0), "printer_status": agent.printer_status or {}}


def _printer_out(p: KitchenPrinter) -> dict:
    return {"id": p.id, "branch_id": p.branch_id, "agent_id": p.agent_id, "name": p.name, "connection_kind": p.connection_kind,
            "address": p.address, "port": p.port, "queue_name": p.queue_name, "paper_width_mm": p.paper_width_mm,
            "is_active": p.is_active, "version": p.version}


def _issue_token(agent: KitchenPrintAgent) -> tuple[str, object]:
    token = f"pa_{secrets.token_urlsafe(32)}"
    agent.token_hash = _h(token)
    agent.token_expires_at = now_utc() + TOKEN_TTL
    return token, agent.token_expires_at


# ---------- E59 / E60 / E61 / E62 / E63 ----------
@router.post("/print/pairing-codes", status_code=201, summary="Print agent ulash kodi (E59)")
async def create_pairing_code(
    body: PairingCodeIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
):
    """8 raqamli bir martalik kod, 5 daqiqa; filial va so'rovchiga bog'lanadi. Hech qanday moliyaviy huquq bermaydi."""
    ctx = await resolve_ctx(session, user, body.branch_id)
    ctx.require("print.manage")

    async def run(op):
        for _ in range(5):
            code = f"{secrets.randbelow(10**8):08d}"
            row = KitchenPrintPairingCode(code_hash=_h(f"{ctx.tenant_id}:{code}"), pairing_id=f"pair-{secrets.token_hex(8)}", branch_id=ctx.branch_id,
                                          device_name=body.device_name.strip(), requested_by=ctx.user_id, expires_at=now_utc() + PAIRING_TTL)
            try:
                async with session.begin_nested():
                    session.add(row)
                    await session.flush()
                return 201, {"pairing_id": row.pairing_id, "pairing_code": code, "expires_at": iso(row.expires_at), "branch_id": ctx.branch_id}
            except IntegrityError:
                continue
        raise E.unavailable("PAIRING_CODE_UNAVAILABLE", "Kod yaratilmadi — qayta urinib ko'ring")
    return await idempotent(request, session, ctx, body, run)


@router.post("/print/agents/pair", status_code=201, summary="Agent pairing (E60)")
async def pair_agent(body: AgentPairIn, session: AsyncSession = Depends(get_async_session)):
    """Kod + `X-Tenant-Id` sarlavhasi (kompaniya id). Kod ishlatilishi va token berilishi bitta tranzaksiya.
    Token faqat bir marta ko'rsatiladi — OS xavfsiz omborida saqlang. Qayta urinish (tarmoq uzilsa): o'sha
    qurilma 2 daqiqa ichida qayta so'rasa token almashtirib qaytariladi; boshqa qurilma — 409 PAIRING_CODE_USED."""
    tid = tenancy.current_tenant_id()
    row = (await session.execute(select(KitchenPrintPairingCode).where(KitchenPrintPairingCode.code_hash == _h(f"{tid}:{body.pairing_code}")).with_for_update())).scalar_one_or_none()
    if row is None:
        raise E.not_found("Pairing kodi noto'g'ri", "PAIRING_CODE_INVALID")
    now = now_utc()
    if row.used_at is not None:
        agent = (await session.execute(select(KitchenPrintAgent).where(KitchenPrintAgent.id == row.agent_id))).scalar_one_or_none()
        if agent is not None and agent.status == "ACTIVE" and agent.device_id == body.device_id and now - row.used_at <= timedelta(minutes=2):
            agent.prev_token_hash = None
            agent.prev_token_expires_at = None
            token, exp = _issue_token(agent)
            await session.commit()
            return {"agent_id": agent.id, "branch_id": agent.branch_id, "agent_token": token, "expires_at": iso(exp)}
        raise E.conflict("PAIRING_CODE_USED", "Bu kod allaqachon ishlatilgan — yangi kod oling")
    if row.expires_at <= now:
        raise E.conflict("PAIRING_CODE_EXPIRED", "Kod muddati tugadi — yangi kod oling")
    # Bir filialda shu device_id bilan faol agent bo'lsa — pair o'sha agentga yangi token beradi:
    # agent id o'zgarmaydi, printerlar va yo'nalishlar joyida qoladi.
    agent = (await session.execute(select(KitchenPrintAgent).where(
        KitchenPrintAgent.branch_id == row.branch_id, KitchenPrintAgent.device_id == body.device_id,
        KitchenPrintAgent.status == "ACTIVE",
    ).order_by(KitchenPrintAgent.token_expires_at.desc(), KitchenPrintAgent.id.desc()).limit(1).with_for_update())).scalar_one_or_none()
    if agent is None:
        agent = KitchenPrintAgent(branch_id=row.branch_id, device_id=body.device_id, device_name=row.device_name,
                                  token_hash="", token_expires_at=now, status="ACTIVE")
        session.add(agent)
        await session.flush()
    else:
        if row.device_name:
            agent.device_name = row.device_name
        agent.prev_token_hash = None
        agent.prev_token_expires_at = None
    token, exp = _issue_token(agent)
    row.used_at, row.agent_id = now, agent.id
    await session.commit()
    return {"agent_id": agent.id, "branch_id": agent.branch_id, "agent_token": token, "expires_at": iso(exp)}


@router.post("/print/agents/{agent_id}/renew", summary="Agent token rotatsiyasi (E61)")
async def renew_agent(agent_id: int, body: AgentRenewIn, request: Request,
                      session: AsyncSession = Depends(get_async_session),
                      agent: KitchenPrintAgent = Depends(agent_auth)):
    """Yangi token beradi. Xavfsiz takror: bir xil `Idempotency-Key` bilan 10 daqiqa ichida qayta kelsa —
    o'sha yangi token qaytadi; kalitsiz ham eski token 10 daqiqa yana ishlaydi (javob yo'lda yo'qolsa)."""
    _same_agent(agent, agent_id)
    if agent.device_id != body.device_id:
        raise E.forbidden("DEVICE_MISMATCH", "Qurilma mos emas")
    now = now_utc()
    key = (request.headers.get("Idempotency-Key") or "").strip() or None
    row: Optional[KitchenIdempotencyKey] = None
    payload_hash = hashlib.sha256(canonical(body).encode()).hexdigest()
    if key:
        if not re.match(r"^[A-Za-z0-9._:-]{8,100}$", key):
            raise E.bad("IDEMPOTENCY_KEY_INVALID", "`Idempotency-Key` 8–100 belgi: harf, raqam, . _ : -")
        scope = f"print_renew|{tenancy.current_tenant_id()}|{agent.branch_id}|{agent.id}|POST|{request.url.path}|{key}"
        scope_hash = hashlib.sha256(scope.encode()).hexdigest()
        row = (await session.execute(select(KitchenIdempotencyKey).where(
            KitchenIdempotencyKey.scope_hash == scope_hash))).scalar_one_or_none()
        if row is not None:
            if row.payload_hash != payload_hash:
                raise E.conflict("IDEMPOTENCY_PAYLOAD_MISMATCH", "Bu Idempotency-Key boshqa so'rov tanasida ishlatilgan")
            if row.status == "IN_PROGRESS":
                raise E.conflict("OPERATION_IN_PROGRESS", "Shu amal hali bajarilmoqda — biroz kutib qayta yuboring",
                                 retryable=True, headers={"Retry-After": "2"})
            if (row.status == "SUCCEEDED" and row.response and row.finished_at is not None
                    and now - row.finished_at <= RENEW_REPLAY_TTL):
                return dict(row.response)
            await session.delete(row)
            await session.flush()
            row = None
        row = KitchenIdempotencyKey(
            scope_hash=scope_hash, branch_id=agent.branch_id, actor_id=agent.id, method="POST",
            path=request.url.path, idem_key=key, payload_hash=payload_hash, operation_id=f"op-{secrets.token_hex(10)}",
            status="IN_PROGRESS",
        )
        session.add(row)
        try:
            await session.flush()
        except IntegrityError:
            await session.rollback()
            raise E.conflict("OPERATION_IN_PROGRESS", "Shu amal hali bajarilmoqda — biroz kutib qayta yuboring",
                             retryable=True, headers={"Retry-After": "2"})
    # Eski token (so'rovda kelgani) qisqa muddat amal qiladi — yangi token yetib bormasa kassa ishlashda davom etadi.
    presented = getattr(agent, "_presented_hash", None)
    agent.prev_token_hash = presented if presented and presented != agent.token_hash else agent.token_hash
    agent.prev_token_expires_at = now + PREV_TOKEN_GRACE
    token, exp = _issue_token(agent)
    agent.last_seen_at = now
    result = {"agent_id": agent.id, "agent_token": token, "expires_at": iso(exp)}
    if row is not None:
        row.status, row.http_status, row.response, row.finished_at = "SUCCEEDED", 200, result, now
    await session.commit()
    return result


@router.post("/print/agents/{agent_id}/revoke", summary="Agentni uzish (E62)")
async def revoke_agent(
    agent_id: int, body: AgentRevokeIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Faol SENDING joblari UNKNOWN (avtomatik qayta chop yo'q), LEASED — qayta navbatga."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("print.manage")

    async def run(op):
        agent = (await session.execute(select(KitchenPrintAgent).where(KitchenPrintAgent.id == agent_id, KitchenPrintAgent.branch_id == ctx.branch_id).with_for_update())).scalar_one_or_none()
        if agent is None:
            raise E.not_found("Agent topilmadi")
        if agent.status != "REVOKED":
            agent.status, agent.revoked_at, agent.revoke_reason = "REVOKED", now_utc(), body.reason.strip()
            jobs = (await session.execute(select(KitchenPrintJob).where(KitchenPrintJob.leased_by_agent == agent.id,
                                                                       KitchenPrintJob.status.in_(("LEASED", "SENDING"))))).scalars().all()
            for j in jobs:
                j.status = "UNKNOWN" if j.status == "SENDING" else "PENDING"
                j.lease_token, j.lease_expires_at, j.leased_by_agent = None, None, None
                bump(j)
                emit(ctx, session, "print.job.changed", order_id=j.order_id, payload={"job_id": j.id, "status": j.status})
        return 200, {"agent_id": agent.id, "status": agent.status}
    return await idempotent(request, session, ctx, body, run)


@router.get("/print/agents", response_model=Page, summary="Filial print agentlari")
async def list_agents(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("print.manage")
    q = select(KitchenPrintAgent).where(KitchenPrintAgent.branch_id == ctx.branch_id)
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenPrintAgent.id > after)
    rows, nxt = page((await session.execute(q.order_by(KitchenPrintAgent.id).limit(limit + 1))).scalars().all(), limit)
    counts: dict[int, int] = {}
    if rows:
        counts = dict((await session.execute(
            select(KitchenPrinter.agent_id, func.count(KitchenPrintJob.id))
            .join(KitchenPrintJob, KitchenPrintJob.printer_id == KitchenPrinter.id)
            .where(KitchenPrinter.agent_id.in_([a.id for a in rows]), KitchenPrinter.deleted_at.is_(None),
                   KitchenPrintJob.status.in_(QUEUE_STATUSES))
            .group_by(KitchenPrinter.agent_id)
        )).all())
    return Page(items=[_agent_out(a, pending_jobs=counts.get(a.id, 0)) for a in rows], next_cursor=nxt)


@router.post("/print/agents/{agent_id}/heartbeat", summary="Agent heartbeat (E63)")
async def heartbeat(agent_id: int, body: HeartbeatIn, session: AsyncSession = Depends(get_async_session), agent: KitchenPrintAgent = Depends(agent_auth)):
    """ONLINE — fizik chop kafolati emas. `next_poll_after_ms` — keyingi claim/heartbeat oralig'i."""
    _same_agent(agent, agent_id)
    if agent.device_id != body.device_id:
        raise E.forbidden("DEVICE_MISMATCH", "Qurilma mos emas")
    now = now_utc()
    agent.last_seen_at = now
    agent.printer_status = {str(p.printer_id): {"status": p.status, "message": p.message, "at": iso(now)} for p in body.printers}
    await session.commit()
    return {"agent_id": agent.id, "server_time": iso(now), "next_poll_after_ms": 2000}


# ---------- printerlar (E64–E66) ----------
@router.get("/print/printers", response_model=Page, summary="Printerlar (E64)")
async def list_printers(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), include_inactive: bool = Query(True),
    cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("print.jobs.read")
    q = select(KitchenPrinter).where(KitchenPrinter.branch_id == ctx.branch_id, KitchenPrinter.deleted_at.is_(None))
    if not include_inactive:
        q = q.where(KitchenPrinter.is_active.is_(True))
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenPrinter.id > after)
    rows, nxt = page((await session.execute(q.order_by(KitchenPrinter.id).limit(limit + 1))).scalars().all(), limit)
    return Page(items=[_printer_out(p) for p in rows], next_cursor=nxt)


@router.post("/print/printers", status_code=201, summary="Printer yaratish (E65)")
async def create_printer(
    body: PrinterIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("print.manage")

    async def run(op):
        agent = await _require_printer_agent(session, ctx.branch_id, body.agent_id)
        p = KitchenPrinter(branch_id=ctx.branch_id, agent_id=agent.id, name=body.name.strip(), connection_kind=body.connection_kind,
                           address=body.address, port=body.port, queue_name=body.queue_name, paper_width_mm=body.paper_width_mm, is_active=True, version=1)
        session.add(p)
        await session.flush()
        return 201, _printer_out(p)
    return await idempotent(request, session, ctx, body, run, resource=("kitchen_printer", lambda p: p["id"]))


@router.patch("/print/printers/{printer_id}", summary="Printer tahriri (E66)")
async def patch_printer(
    printer_id: int, body: PrinterPatch, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Nofaol qilinsa PENDING joblar o'chmaydi — BLOCKED; qayta faollashsa PENDING.

    `agent_id` — printerni shu filialning boshqa faol agentiga ko'chirish (printer id va yo'nalishlar joyida;
    PENDING cheklar yangi agentga o'tadi, LEASED bo'shatiladi, SENDING — UNKNOWN tekshiruvga, UNKNOWN/FAILED/
    BLOCKED joyida qoladi). `paper_width_mm` o'zgarsa PENDING/BLOCKED cheklar hujjati yangi kenglik bilan
    qayta yaratiladi (SHA-256 va versiya yangilanadi)."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("print.manage")

    async def run(op):
        p = (await session.execute(select(KitchenPrinter).where(KitchenPrinter.id == printer_id, KitchenPrinter.branch_id == ctx.branch_id,
                                                                KitchenPrinter.deleted_at.is_(None)).with_for_update())).scalar_one_or_none()
        if p is None:
            raise E.not_found("Printer topilmadi")
        check_version(p, body.expected_version, "printer")
        old_agent_id = p.agent_id
        old_width = int(p.paper_width_mm)
        if body.agent_id is not None:
            new_agent = await _require_printer_agent(session, ctx.branch_id, body.agent_id)
            if new_agent.id != p.agent_id:
                p.agent_id = new_agent.id
                # Eski agentning shu printerdagi ochiq ishlari: LEASED -> PENDING (yangi agentga),
                # SENDING -> UNKNOWN (tekshiruv talab qiladi, avtomatik qayta chop etilmaydi).
                # UNKNOWN / FAILED / BLOCKED joyida qoladi.
                jobs = (await session.execute(select(KitchenPrintJob).where(
                    KitchenPrintJob.printer_id == p.id, KitchenPrintJob.leased_by_agent == old_agent_id,
                    KitchenPrintJob.status.in_(("LEASED", "SENDING")),
                ))).scalars().all()
                for j in jobs:
                    j.status = "UNKNOWN" if j.status == "SENDING" else "PENDING"
                    j.lease_token, j.lease_expires_at, j.leased_by_agent = None, None, None
                    bump(j)
                    emit(ctx, session, "print.job.changed", order_id=j.order_id,
                         payload={"job_id": j.id, "status": j.status, "agent_id": p.agent_id})
        for f in ("name", "connection_kind", "address", "port", "queue_name", "paper_width_mm"):
            v = getattr(body, f)
            if v is not None:
                setattr(p, f, v.strip() if isinstance(v, str) else v)
        if p.connection_kind == "NETWORK" and (not p.address or p.port is None):
            raise E.bad("PRINTER_CONFIG_INVALID", "NETWORK printer uchun address va port shart")
        if p.connection_kind == "WINDOWS_QUEUE" and not p.queue_name:
            raise E.bad("PRINTER_CONFIG_INVALID", "WINDOWS_QUEUE printer uchun queue_name shart")
        if int(p.paper_width_mm) != old_width:
            # Kenglik o'zgardi — navbatdagi (PENDING/BLOCKED) cheklar yangi kenglik bilan qayta yaratiladi.
            queued = (await session.execute(select(KitchenPrintJob).where(
                KitchenPrintJob.printer_id == p.id, KitchenPrintJob.status.in_(("PENDING", "BLOCKED")),
            ))).scalars().all()
            for j in queued:
                doc = {**(j.document or {}), "paper_width_mm": int(p.paper_width_mm)}
                j.document = doc
                j.document_sha256 = PR.sha256_of(doc)
                bump(j)
                emit(ctx, session, "print.job.changed", order_id=j.order_id,
                     payload={"job_id": j.id, "status": j.status, "paper_width_mm": int(p.paper_width_mm)})
        if body.is_active is not None and body.is_active != p.is_active:
            p.is_active = body.is_active
            src, dst = ("PENDING", "BLOCKED") if not p.is_active else ("BLOCKED", "PENDING")
            for j in (await session.execute(select(KitchenPrintJob).where(KitchenPrintJob.printer_id == p.id, KitchenPrintJob.status == src))).scalars().all():
                j.status = dst
                bump(j)
                emit(ctx, session, "print.job.changed", order_id=j.order_id, payload={"job_id": j.id, "status": j.status})
        bump(p)
        return 200, _printer_out(p)
    return await idempotent(request, session, ctx, body, run)


# ---------- yo'nalishlar (E67, E68 + filial hujjatlari) ----------
def _route_out(r: Optional[KitchenPrintRoute], *, branch_id: int, document_type: str, station_id: Optional[int]) -> dict:
    out = {"branch_id": branch_id, "document_type": document_type, "enabled": bool(r and r.enabled),
           "printer_id": r.printer_id if r else None, "copies": r.copies if r else 1, "version": r.version if r else 0}
    if station_id is not None:
        out["station_id"] = station_id
    return out


async def _put_route(session: AsyncSession, ctx: Ctx, body: RoutingPut, *, document_type: str, station_id: Optional[int]) -> dict:
    q = select(KitchenPrintRoute).where(KitchenPrintRoute.branch_id == ctx.branch_id, KitchenPrintRoute.document_type == document_type)
    q = q.where(KitchenPrintRoute.station_id == station_id) if station_id is not None else q.where(KitchenPrintRoute.station_id.is_(None))
    r = (await session.execute(q.with_for_update())).scalar_one_or_none()
    current = r.version if r else 0
    if int(body.expected_version) != current:
        raise E.conflict("VERSION_CONFLICT", "Yo'nalish yangilangan. Qayta yuklang.", {"current_version": current})
    if body.enabled:
        if body.printer_id is None:
            raise E.bad("PRINTER_REQUIRED", "enabled=true uchun printer_id shart")
        if await PR.active_printer(session, ctx.branch_id, body.printer_id) is None:
            raise E.bad("PRINTER_INVALID", "Printer topilmadi, nofaol yoki boshqa filialda", {"printer_id": body.printer_id})
    if r is None:
        r = KitchenPrintRoute(branch_id=ctx.branch_id, document_type=document_type, station_id=station_id, version=0)
        session.add(r)
    r.enabled, r.printer_id, r.copies = body.enabled, body.printer_id, body.copies
    bump(r)
    await session.flush()
    return _route_out(r, branch_id=ctx.branch_id, document_type=document_type, station_id=station_id)


@router.put("/stations/{station_id}/print-routing", summary="Bo'lim chop yo'nalishi (E67)")
async def put_station_routing(
    station_id: int, body: RoutingPut, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """enabled=false → faqat telefon (job yaratilmaydi). copies 1..3. Birinchi yozuv `expected_version: 0`."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("print.manage")

    async def run(op):
        await D.get_station(session, ctx, station_id)
        return 200, await _put_route(session, ctx, body, document_type=PR.DOC_TICKET, station_id=station_id)
    return await idempotent(request, session, ctx, body, run)


@router.get("/stations/{station_id}/print-routing", summary="Bo'lim chop sozlamasi (E68)")
async def get_station_routing(
    station_id: int,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("print.jobs.read")
    await D.get_station(session, ctx, station_id)
    r = await PR.route_for(session, ctx.branch_id, PR.DOC_TICKET, station_id)
    return _route_out(r, branch_id=ctx.branch_id, document_type=PR.DOC_TICKET, station_id=station_id)


def _branch_doc(document_type: str) -> str:
    d = document_type.upper()
    if d not in BRANCH_DOCS:
        raise E.bad("DOCUMENT_TYPE_INVALID", "document_type: PREBILL, SALE_RECEIPT, KITCHEN_TICKET yoki KITCHEN_CANCEL")
    return d


@router.put("/print/routing/{document_type}", summary="Filial hujjat yo'nalishi: PREBILL / SALE_RECEIPT / KITCHEN_TICKET")
async def put_branch_routing(
    document_type: str, body: RoutingPut, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Oldindan hisob (E48) va chek (E46) qaysi printerga chiqishi. Yo'q bo'lsa prebill 409 PRINT_ROUTING_MISSING, chek chop qilinmaydi.
    `KITCHEN_TICKET` (CR3) — bo'limi yo'q taomlar ticketi (`station_id = null`) chiqadigan printer; bo'limlarning
    o'z yo'nalishi (`/stations/{id}/print-routing`) bunga tegmaydi."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("print.manage")
    doc = _branch_doc(document_type)

    async def run(op):
        return 200, await _put_route(session, ctx, body, document_type=doc, station_id=None)
    return await idempotent(request, session, ctx, body, run)


@router.get("/print/routing/{document_type}", summary="Filial hujjat yo'nalishini o'qish")
async def get_branch_routing(
    document_type: str,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("print.jobs.read")
    doc = _branch_doc(document_type)
    return _route_out(await PR.route_for(session, ctx.branch_id, doc), branch_id=ctx.branch_id, document_type=doc, station_id=None)


# ---------- joblar: ko'rish (E69, E70) ----------
def _jobs_scope(ctx: Ctx, q):
    q = q.where(KitchenPrintJob.branch_id == ctx.branch_id)
    if ctx.role == Role.WAITER:
        q = q.where(KitchenPrintJob.requested_by == ctx.user_id)
    return q


@router.get("/print/jobs", response_model=Page, summary="Print navbati (E69)")
async def list_jobs(
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None), status: Optional[str] = Query(None), order_id: Optional[int] = Query(None),
    printer_id: Optional[int] = Query(None), document_type: Optional[str] = Query(None),
    cursor: Optional[str] = Query(None), limit: int = Query(50, ge=1, le=100),
):
    """CASHIER/OWNER/MANAGER — filial; WAITER — o'z so'rovlari. Holatlar: PENDING|LEASED|SENDING|SENT|FAILED|UNKNOWN|BLOCKED."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("print.jobs.read")
    q = _jobs_scope(ctx, select(KitchenPrintJob))
    if status:
        q = q.where(KitchenPrintJob.status.in_([s.strip().upper() for s in status.split(",") if s.strip()]))
    if order_id is not None:
        q = q.where(KitchenPrintJob.order_id == order_id)
    if printer_id is not None:
        q = q.where(KitchenPrintJob.printer_id == printer_id)
    if document_type:
        q = q.where(KitchenPrintJob.document_type == document_type.upper())
    after = decode_cursor(cursor)
    if after is not None:
        q = q.where(KitchenPrintJob.id > after)
    rows, nxt = page((await session.execute(q.order_by(KitchenPrintJob.id).limit(limit + 1))).scalars().all(), limit)
    return Page(items=[PR.job_out(j) for j in rows], next_cursor=nxt)


async def _job_for_user(session: AsyncSession, ctx: Ctx, job_id: int, *, lock: bool = False) -> KitchenPrintJob:
    q = _jobs_scope(ctx, select(KitchenPrintJob).where(KitchenPrintJob.id == job_id))
    if lock:
        q = q.with_for_update()
    j = (await session.execute(q)).scalar_one_or_none()
    if j is None:
        raise E.not_found("Print job topilmadi")
    return j


@router.get("/print/jobs/{job_id}", summary="Print job holati (E70)")
async def get_job(
    job_id: int,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("print.jobs.read")
    j = await _job_for_user(session, ctx, job_id)
    out = PR.job_out(j)
    out.update({"physically_verified": j.physically_verified, "result_outcome": j.result_outcome, "result_error": j.result_error,
                "lease_expires_at": iso(j.lease_expires_at), "leased_by_agent": j.leased_by_agent, "copy_reason": j.copy_reason,
                "resolve_reason": j.resolve_reason, "document_sha256": j.document_sha256})
    return out


# ---------- agent: claim / document / lease / begin / result (E71–E75) ----------
async def _agent_job(session: AsyncSession, agent: KitchenPrintAgent, job_id: int, lease_token: str) -> KitchenPrintJob:
    j = (await session.execute(select(KitchenPrintJob).where(KitchenPrintJob.id == job_id, KitchenPrintJob.branch_id == agent.branch_id).with_for_update())).scalar_one_or_none()
    if j is None:
        raise E.not_found("Print job topilmadi")
    if j.lease_token != lease_token or j.leased_by_agent != agent.id:
        raise E.conflict("LEASE_LOST", "Lease eskirgan yoki boshqa agentniki — jobni qayta claim qiling", {"status": j.status})
    return j


@router.post("/print/agents/{agent_id}/claims", summary="Agent atomar job claim (E71)")
async def claim_jobs(agent_id: int, body: ClaimIn, session: AsyncSession = Depends(get_async_session), agent: KitchenPrintAgent = Depends(agent_auth)):
    """FIFO (printer bo'yicha), bitta g'olib (FOR UPDATE SKIP LOCKED). PENDING va muddati o'tgan LEASED olinadi;
    SENDING/UNKNOWN avtomatik qayta navbatga tushmaydi. Bo'sh `jobs: []` — normal."""
    _same_agent(agent, agent_id)
    printer = (await session.execute(select(KitchenPrinter).where(KitchenPrinter.id == body.printer_id, KitchenPrinter.agent_id == agent.id,
                                                                  KitchenPrinter.deleted_at.is_(None)))).scalar_one_or_none()
    if printer is None:
        raise E.not_found("Printer topilmadi yoki bu agentniki emas")
    now = now_utc()
    agent.last_seen_at = now
    if not printer.is_active:
        await session.commit()
        return {"jobs": []}
    rows = (await session.execute(select(KitchenPrintJob).where(
        KitchenPrintJob.printer_id == printer.id,
        or_(KitchenPrintJob.status == "PENDING", and_(KitchenPrintJob.status == "LEASED", KitchenPrintJob.lease_expires_at < now)),
    ).order_by(KitchenPrintJob.id).limit(body.max_jobs).with_for_update(skip_locked=True))).scalars().all()
    ctx = _agent_ctx(agent)
    out = []
    for j in rows:
        j.status, j.lease_token, j.lease_expires_at, j.leased_by_agent = "LEASED", f"lease_{secrets.token_urlsafe(24)}", now + LEASE_TTL, agent.id
        j.attempt = int(j.attempt or 0) + 1
        bump(j)
        emit(ctx, session, "print.job.changed", order_id=j.order_id, payload={"job_id": j.id, "status": j.status})
        d = PR.job_out(j)
        d.update({"lease_token": j.lease_token, "lease_expires_at": iso(j.lease_expires_at),
                  "document_url": f"/api/v1/kitchen/v2/print/jobs/{j.id}/document", "document_sha256": j.document_sha256})
        out.append(d)
    await session.commit()
    await publish_pending(ctx)
    return {"jobs": out}


@router.get("/print/jobs/{job_id}/document", summary="Immutable chop payload (E72)")
async def job_document(job_id: int, request: Request, session: AsyncSession = Depends(get_async_session), agent: KitchenPrintAgent = Depends(agent_auth)):
    """Sarlavha `X-Print-Lease` — claimdagi lease_token. JSON o'zgarmas; SHA-256 server kanonik baytlaridan."""
    lease = (request.headers.get(LEASE_HEADER) or "").strip()
    if not lease:
        raise E.bad("LEASE_REQUIRED", f"`{LEASE_HEADER}` sarlavhasi kerak")
    j = (await session.execute(select(KitchenPrintJob).where(KitchenPrintJob.id == job_id, KitchenPrintJob.branch_id == agent.branch_id))).scalar_one_or_none()
    if j is None:
        raise E.not_found("Print job topilmadi")
    if j.lease_token != lease or j.leased_by_agent != agent.id:
        raise E.conflict("LEASE_LOST", "Lease eskirgan yoki boshqa agentniki")
    return j.document


@router.post("/print/jobs/{job_id}/lease-renew", summary="Lease uzaytirish (E73)")
async def lease_renew(job_id: int, body: LeaseIn, session: AsyncSession = Depends(get_async_session), agent: KitchenPrintAgent = Depends(agent_auth)):
    j = await _agent_job(session, agent, job_id, body.lease_token)
    if j.status not in ("LEASED", "SENDING"):
        raise E.conflict("LEASE_LOST", f"Job holati {j.status} — lease uzaytirilmaydi")
    j.lease_expires_at = now_utc() + LEASE_TTL
    await session.commit()
    return {"job_id": j.id, "lease_expires_at": iso(j.lease_expires_at)}


@router.post("/print/jobs/{job_id}/begin", summary="Yuborishni boshlash (E74)")
async def begin_job(job_id: int, body: BeginIn, session: AsyncSession = Depends(get_async_session), agent: KitchenPrintAgent = Depends(agent_auth)):
    """Birinchi bayt/spooldan OLDIN. SHA mos kelmasa 409 DOCUMENT_SHA_MISMATCH. Takror (allaqachon SENDING) — o'sha javob."""
    j = await _agent_job(session, agent, job_id, body.lease_token)
    if j.document_sha256 != body.document_sha256:
        raise E.conflict("DOCUMENT_SHA_MISMATCH", "Hujjat SHA-256 mos emas — hujjatni qayta oling")
    if j.status == "LEASED":
        j.status = "SENDING"
        j.lease_expires_at = now_utc() + LEASE_TTL
        bump(j)
        ctx = _agent_ctx(agent)
        emit(ctx, session, "print.job.changed", order_id=j.order_id, payload={"job_id": j.id, "status": j.status})
        await session.commit()
        await publish_pending(ctx)
    elif j.status != "SENDING":
        raise E.conflict("JOB_STATE_INVALID", f"Job holati {j.status} — begin mumkin emas")
    return {"job_id": j.id, "status": j.status, "attempt": j.attempt, "version": j.version}


@router.post("/print/jobs/{job_id}/result", summary="Agent chop natijasi (E75)")
async def job_result(job_id: int, body: ResultIn, session: AsyncSession = Depends(get_async_session), agent: KitchenPrintAgent = Depends(agent_auth)):
    """SENT — spool/transport qabul qildi (fizik kafolat emas); FAILED — aniq jo'natilmagan (bytes_sent 0),
    3 urinishgacha avtomatik PENDING; UNKNOWN — qisman/timeout, menejer resolve qiladi. ACK replay — no-op."""
    j = await _agent_job(session, agent, job_id, body.lease_token)
    if j.status in ("SENT", "FAILED", "UNKNOWN"):
        if j.result_outcome == body.outcome:
            return {"job_id": j.id, "status": j.status, "attempt": j.attempt, "physically_verified": j.physically_verified, "version": j.version}
        raise E.conflict("JOB_STATE_INVALID", f"Job allaqachon {j.status}")
    if j.status not in ("LEASED", "SENDING"):
        raise E.conflict("JOB_STATE_INVALID", f"Job holati {j.status}")
    if body.outcome == "FAILED" and body.bytes_sent > 0:
        raise E.bad("RESULT_INVALID", "FAILED faqat hech narsa jo'natilmaganda (bytes_sent=0); qisman — UNKNOWN")
    error_text = body.error_code if body.error_code is not None else body.error
    j.result_outcome, j.result_error, j.bytes_sent, j.transport_receipt = body.outcome, error_text, body.bytes_sent, body.transport_receipt
    j.lease_expires_at = None
    if body.outcome == "SENT":
        j.status = "SENT"
    elif body.outcome == "UNKNOWN":
        j.status = "UNKNOWN"
    else:
        if j.attempt < MAX_AUTO_ATTEMPTS:
            j.status = "PENDING"
            j.lease_token, j.leased_by_agent = None, None
        else:
            j.status = "FAILED"
    bump(j)
    ctx = _agent_ctx(agent)
    emit(ctx, session, "print.job.changed", order_id=j.order_id, payload={"job_id": j.id, "status": j.status, "outcome": body.outcome})
    await session.commit()
    await publish_pending(ctx)
    return {"job_id": j.id, "status": j.status, "attempt": j.attempt, "physically_verified": j.physically_verified, "version": j.version}


# ---------- menejer: resolve / copies (E76, E77) ----------
@router.post("/print/jobs/{job_id}/resolve", summary="Noaniq chopni tekshirgach qaror (E76)")
async def resolve_job(
    job_id: int, body: ResolveIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """CONFIRM_PRINTED — chek chiqqani tasdiqlandi (SENT, physically_verified). AUTHORIZE_RETRY — faqat UNKNOWN/FAILED/BLOCKED
    jobni tekshirib chiqmaganini bilgach PENDING (eski lease bekor). DISMISS — chop etilmadi/kerak emas (majburiy sabab;
    PENDING/BLOCKED/UNKNOWN jobni yopadi, `DISMISSED`; tarix va sabab saqlanadi, chek o'chirilmaydi)."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("print.manage")

    async def run(op):
        j = await _job_for_user(session, ctx, job_id, lock=True)
        check_version(j, body.expected_version, "job")
        if body.resolution == "CONFIRM_PRINTED":
            if j.status not in ("UNKNOWN", "FAILED", "SENDING", "SENT", "LEASED"):
                raise E.conflict("JOB_STATE_INVALID", f"Job holati {j.status}")
            j.status, j.physically_verified = "SENT", True
        elif body.resolution == "DISMISS":
            if j.status not in ("PENDING", "BLOCKED", "UNKNOWN"):
                raise E.conflict("JOB_STATE_INVALID", f"Bekor qilish faqat PENDING/BLOCKED/UNKNOWN jobga ({j.status})")
            j.status = "DISMISSED"
            j.physically_verified = False
        else:
            if j.status not in ("UNKNOWN", "FAILED", "BLOCKED"):
                raise E.conflict("JOB_STATE_INVALID", f"Qayta yuborish faqat UNKNOWN/FAILED/BLOCKED jobga ({j.status})")
            printer = await PR.active_printer(session, ctx.branch_id, j.printer_id)
            if printer is None:
                raise E.conflict("PRINTER_INACTIVE", "Printer nofaol — avval yoqing")
            j.status = "PENDING"
        j.lease_token, j.lease_expires_at, j.leased_by_agent = None, None, None
        j.resolve_reason = body.reason.strip()
        bump(j)
        emit(ctx, session, "print.job.changed", order_id=j.order_id, payload={"job_id": j.id, "status": j.status, "resolution": body.resolution})
        return 200, {"job_id": j.id, "status": j.status, "physically_verified": j.physically_verified, "version": j.version}
    return await idempotent(request, session, ctx, body, run)


@router.post("/print/jobs/{job_id}/copies", status_code=201, summary="Sababli COPY (E77)")
async def copy_job(
    job_id: int, body: CopyIn, request: Request,
    session: AsyncSession = Depends(get_async_session), user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None),
):
    """Asl snapshot, `copy: true` belgisi, sabab/aktor. Yangi job; original o'zgarmaydi."""
    ctx = await resolve_ctx(session, user, branch_id)
    ctx.require("print.manage")

    async def run(op):
        orig = await _job_for_user(session, ctx, job_id)
        printer = await PR.active_printer(session, ctx.branch_id, orig.printer_id)
        if printer is None:
            raise E.conflict("PRINTER_INACTIVE", "Printer nofaol — nusxa navbatga qo'yilmaydi")
        # Nusxa printerning HOZIRGI qog'oz kengligida chiqadi (kenglik o'zgargan eski chek ham yangi kenglikda).
        doc = {**(orig.document or {}), "copy": True, "paper_width_mm": int(printer.paper_width_mm)}
        j = KitchenPrintJob(branch_id=orig.branch_id, printer_id=orig.printer_id, document_type=orig.document_type, source_id=orig.source_id,
                            document_version=orig.document_version, document=doc, document_sha256=PR.sha256_of(doc), status="PENDING", attempt=0,
                            requested_by=ctx.user_id, order_id=orig.order_id, copy_of=orig.id, copy_reason=body.reason.strip(), version=1)
        session.add(j)
        await session.flush()
        emit(ctx, session, "print.job.changed", order_id=j.order_id, payload={"job_id": j.id, "status": j.status, "copy_of": orig.id})
        return 201, PR.job_out(j)
    return await idempotent(request, session, ctx, body, run, resource=("kitchen_print_job", lambda p: p["id"]))
