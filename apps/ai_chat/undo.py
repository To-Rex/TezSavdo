"""Orqaga qaytarish: yordamchi bajargan amal xato bo'lsa — o'zgargan yozuvlar avvalgi holatiga qaytadi.

Qanday ishlaydi
  1. Amal bajarilayotganda O'ZGARISHLAR JURNALI yoziladi (`Journal`): har o'zgargan qator uchun jadval, kalit, amal
     (INSERT / UPDATE / DELETE), oldingi va keyingi holati. Holat PostgreSQL'ning o'zidan olinadi
     (`to_jsonb(qator)::text`) — turlar (pul, sana, JSON) aniq saqlanadi, Python'da qayta ishlanmaydi.
       * Panel amali (`admin_action`) — ilovaning o'z yo'li bajaradi, shuning uchun jurnal SQLAlchemy hodisalari orqali
         yig'iladi (`before_flush` / `after_flush` — ORM obyektlari; `do_orm_execute` — ommaviy UPDATE / DELETE).
         Hodisalar hamma sessiyaga ulangan, lekin faqat jurnal yoqilgan paytda (kontekst o'zgaruvchisi) ishlaydi —
         boshqa so'rovlar uchun bitta tekshiruvdan iborat.
       * SQL yozuv (`run_sql_write`) — bitta buyruq: avval qaysi qatorlarga tegishi aniqlanadi (savepoint ichida
         `RETURNING` bilan bajarib, qaytariladi), ularning oldingi holati o'qiladi, keyin buyruq bajariladi.
  2. Jurnal `ai_action_changes` ga saqlanadi; amal kartasida «Orqaga qaytarish» tugmasi chiqadi.
  3. Qaytarish (`revert`) — bitta tranzaksiyada, teskari tartibda, «hammasi yoki hech narsa»:
       * yaratilgan yozuv — o'chirilgan deb belgilanadi (`deleted_at`; loyiha qoidasi: yozuv o'chirilmaydi, kassa
         ham shu belgi orqali biladi); `deleted_at` yo'q jadvalda — o'chiriladi;
       * o'zgartirilgan yozuv — hamma ustunlari avvalgi qiymatga qaytadi, `updated_at` — hozir (kassa va boshqa
         delta sinxronlar qaytgan qiymatni olishi uchun);
       * o'chirilgan yozuv — qayta qo'yiladi.

Qachon qaytarib BO'LMAYDI (tugma chiqmaydi yoki rad etiladi — sababi aytiladi; noto'g'ri qaytarishdan ko'ra rad etish):
  * amal yozuvlarni jurnal ko'rmaydigan yo'l bilan o'zgartirgan (to'g'ridan-to'g'ri SQL, ommaviy INSERT) yoki markaziy
    bazaga yozgan;
  * amaldan keyin o'sha yozuvlardan biri yana o'zgargan (masalan 1C navbatidagi yozuv 1C ga yuborilgan, kimdir
    tovarni qayta tahrirlagan) — holat jurnaldagi «keyingi holat» bilan bayt-bayt solishtiriladi;
  * juda ko'p qator (`MAX_ROWS` dan ortiq).
Bazadan tashqi ta'sirlar (yuborilgan Telegram / SMS, 1C ga ketgan hujjat, fayl) qaytarilmaydi.
"""
from __future__ import annotations

import json
import re
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy import event, select, text
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from apps.ai_chat.models import AiActionChange

MAX_ROWS = 2000
_IDENT = re.compile(r"^[a-z_][a-z0-9_]*$")
_DML = ("INSERT", "UPDATE", "DELETE")
# Jurnalga kirmaydigan jadvallar: yordamchining o'z yozuvlari va jurnal jadvallari (qaytarilsa tarix yo'qolardi)
_SKIP_PREFIX, _SKIP_SUFFIX = ("ai_",), ("_logs", "_log", "_audit")
_TARGET = re.compile(r'^\s*(INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+(?:ONLY\s+)?(?:public\.)?"?([A-Za-z_][A-Za-z0-9_]*)"?', re.I)

_current: ContextVar["Journal | None"] = ContextVar("ai_undo_journal", default=None)


@dataclass
class Change:
    db: str
    table: str
    pk: dict
    op: str                       # INSERT | UPDATE | DELETE
    before: str | None
    after: str | None


@dataclass
class Journal:
    """Bitta amal davomidagi o'zgarishlar."""
    rows: list[Change] = field(default_factory=list)                 # commit bo'lganlari
    pending: dict[int, list[Change]] = field(default_factory=dict)   # sessiya → hali commit bo'lmaganlari
    staged: dict[int, list[tuple]] = field(default_factory=dict)     # sessiya → flush oldidan olingan holatlar
    depth: int = 0                                                   # >0 — jurnal o'zi kuzatayotgan yozuv ketmoqda
    untracked: list[str] = field(default_factory=list)               # jurnal ko'rmagan yozuvlar (buyruq boshi)
    overflow: bool = False

    def add(self, session_key: int, change: Change) -> None:
        bucket = self.pending.setdefault(session_key, [])
        if len(self.rows) + sum(len(b) for b in self.pending.values()) >= MAX_ROWS:
            self.overflow = True
            return
        bucket.append(change)


def start() -> tuple[Journal, Any]:
    """Jurnalni yoqadi. Qaytaradi: (jurnal, `stop` uchun belgi)."""
    journal = Journal()
    return journal, _current.set(journal)


def stop(token: Any) -> None:
    _current.reset(token)


# --------------------------------------------------------------------------- yig'ish (SQLAlchemy hodisalari)

def _skip(table: str) -> bool:
    return table.startswith(_SKIP_PREFIX) or table.endswith(_SKIP_SUFFIX) or not _IDENT.match(table)


def _where(pk: dict) -> tuple[str, dict]:
    return " AND ".join(f'"{name}" = :p{n}' for n, name in enumerate(pk)), {f"p{n}": value for n, value in enumerate(pk.values())}


def _row_text(conn, table: str, pk: dict) -> str | None:
    """Qatorning hozirgi holati PostgreSQL JSON matni ko'rinishida (yo'q bo'lsa None)."""
    cond, params = _where(pk)
    return conn.execute(text(f'SELECT to_jsonb(t)::text FROM "{table}" t WHERE {cond}'), params).scalar()


def _identity(obj) -> tuple[str, dict] | None:
    state = sa_inspect(obj)
    table = state.mapper.local_table
    name = getattr(table, "name", "")
    if not name or _skip(name):
        return None
    pk = {col.name: getattr(obj, state.mapper.get_property_by_column(col).key, None) for col in table.primary_key.columns}
    return name, pk


def _db(session: Session) -> str:
    try:
        return str(session.get_bind().url.database or "")
    except Exception:  # noqa: BLE001
        return ""


def _before_flush(session: Session, _flush_context, _instances) -> None:
    journal = _current.get()
    if journal is None:
        return
    journal.depth += 1
    staged = journal.staged.setdefault(id(session), [])
    try:
        conn = session.connection()
        for obj in list(session.deleted):
            ident = _identity(obj)
            if ident:
                staged.append((obj, "DELETE", ident[0], ident[1], _row_text(conn, *ident)))
        for obj in list(session.dirty):
            if obj in session.deleted or not session.is_modified(obj):
                continue
            ident = _identity(obj)
            if ident:
                staged.append((obj, "UPDATE", ident[0], ident[1], _row_text(conn, *ident)))
        for obj in list(session.new):
            if _identity(obj):
                staged.append((obj, "INSERT", "", {}, None))
    except Exception as e:  # noqa: BLE001 — jurnal amalni buzmaydi; bu amal «qaytarib bo'lmaydi» bo'lib qoladi
        journal.untracked.append(f"jurnal xatosi: {type(e).__name__}")


def _after_flush(session: Session, _flush_context) -> None:
    journal = _current.get()
    if journal is None:
        return
    journal.depth = max(0, journal.depth - 1)
    staged = journal.staged.pop(id(session), [])
    if not staged:
        return
    try:
        conn, db = session.connection(), _db(session)
        for obj, op, table, pk, before in staged:
            if op == "INSERT":
                ident = _identity(obj)
                if not ident or any(v is None for v in ident[1].values()):
                    continue
                table, pk = ident
            if any(v is None for v in pk.values()):
                continue
            after = None if op == "DELETE" else _row_text(conn, table, pk)
            journal.add(id(session), Change(db, table, pk, op, before, after))
    except Exception as e:  # noqa: BLE001
        journal.untracked.append(f"jurnal xatosi: {type(e).__name__}")


def _after_commit(session: Session) -> None:
    journal = _current.get()
    if journal is not None:
        journal.rows.extend(journal.pending.pop(id(session), []))


def _after_rollback(session: Session) -> None:
    journal = _current.get()
    if journal is not None:
        journal.pending.pop(id(session), None)
        journal.staged.pop(id(session), None)
        journal.depth = 0


def _orm_execute(state):
    """Ommaviy UPDATE / DELETE (`update(Model).where(...)`): shart bo'yicha oldingi holatlar olinadi, buyruq bajariladi,
    keyingi holatlar o'qiladi. Tushunilmagan ko'rinish — kuzatilmagan deb belgilanadi (amal odatdagidek bajariladi)."""
    journal = _current.get()
    if journal is None or not (state.is_update or state.is_delete):
        return None
    try:
        table = state.statement.table
        name = table.name
        if _skip(name):
            return None
        pk_cols = list(table.primary_key.columns)
        where = state.statement.whereclause
        if not pk_cols or where is None:
            raise ValueError("kalit yoki shart yo'q")
        conn = state.session.connection()
        from sqlalchemy import literal_column

        image = literal_column(f'to_jsonb("{name}".*)::text')
        found = conn.execute(select(*pk_cols, image).select_from(table).where(where).limit(MAX_ROWS + 1)).all()
        if len(found) > MAX_ROWS:
            journal.overflow = True
            return None
    except Exception as e:  # noqa: BLE001
        journal.untracked.append(f"ommaviy buyruq ({type(e).__name__})")
        return None
    journal.depth += 1
    try:
        result = state.invoke_statement()
    finally:
        journal.depth = max(0, journal.depth - 1)
    try:
        db, op = _db(state.session), "UPDATE" if state.is_update else "DELETE"
        for row in found:
            pk = {col.name: row[n] for n, col in enumerate(pk_cols)}
            after = None if op == "DELETE" else _row_text(conn, name, pk)
            journal.add(id(state.session), Change(db, name, pk, op, row[len(pk_cols)], after))
    except Exception as e:  # noqa: BLE001
        journal.untracked.append(f"ommaviy buyruq ({type(e).__name__})")
    return result


def _cursor_execute(_conn, _cursor, statement, _parameters, _context, _executemany) -> None:
    """Jurnal kuzatmayotgan paytda bajarilgan yozuvchi buyruq — bu amalni to'liq qaytarib bo'lmaydi."""
    journal = _current.get()
    if journal is None or journal.depth > 0:
        return
    head = statement.lstrip()[:7].upper()
    if head.startswith(_DML):
        target = _TARGET.match(statement)
        if target and _skip(target.group(2).lower()):
            return
        journal.untracked.append(" ".join(statement.split())[:80])


_installed = False


def install() -> None:
    """Hodisalarni ulaydi (bir marta). Jurnal yoqilmagan paytda har biri bitta tekshiruvdan iborat."""
    global _installed
    if _installed:
        return
    event.listen(Session, "before_flush", _before_flush)
    event.listen(Session, "after_flush", _after_flush)
    event.listen(Session, "after_commit", _after_commit)
    event.listen(Session, "after_rollback", _after_rollback)
    event.listen(Session, "do_orm_execute", _orm_execute)
    event.listen(Engine, "before_cursor_execute", _cursor_execute)
    _installed = True


# --------------------------------------------------------------------------- SQL yozuv (bitta buyruq)

async def run_sql(session: AsyncSession, checked: str, timeout_ms: int) -> tuple[int | None, Journal]:
    """Tekshirilgan bitta INSERT / UPDATE / DELETE ni bajaradi (commit — chaqiruvchida) va o'zgarishlar jurnalini beradi.
    Jurnal olinmasa (noma'lum jadval, RETURNING bor, juda ko'p qator) — buyruq baribir bajariladi, jurnalda sababi."""
    journal = Journal()
    conn = await session.connection()
    await conn.exec_driver_sql(f"SET LOCAL statement_timeout = {int(timeout_ms)}")
    target = _TARGET.match(checked)
    scan = re.sub(r"'(?:[^']|'')*'", "''", checked)
    op = table = ""
    if target:
        op, table = target.group(1).split()[0].upper(), target.group(2).lower()
    pk_cols: list[str] = []
    if table and _IDENT.match(table):
        rows = await conn.exec_driver_sql(
            "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
            f"WHERE i.indrelid = to_regclass('public.\"{table}\"') AND i.indisprimary ORDER BY a.attnum")
        pk_cols = [r[0] for r in rows.all()]
    trackable = bool(pk_cols) and not re.search(r"\bRETURNING\b", scan, re.I) and not (
        op == "INSERT" and re.search(r"\bON\s+CONFLICT\b", scan, re.I))
    if not trackable:
        journal.untracked.append("bu buyruq ko'rinishi uchun jurnal olinmaydi (RETURNING / ON CONFLICT yoki kalitsiz jadval)")
        res = await conn.exec_driver_sql(checked)
        return _count(res), journal
    returning = " RETURNING " + ", ".join(f'"{c}"' for c in pk_cols)
    db = str(session.get_bind().url.database or "")

    async def image(pk: dict) -> str | None:
        cond, params = _where(pk)
        return (await conn.execute(text(f'SELECT to_jsonb(t)::text FROM "{table}" t WHERE {cond}'), params)).scalar()

    if op == "INSERT":
        res = await conn.exec_driver_sql(checked + returning)
        keys = res.fetchmany(MAX_ROWS + 1)
        affected = len(keys) if len(keys) <= MAX_ROWS else None
        if len(keys) > MAX_ROWS:
            journal.overflow = True
        else:
            for row in keys:
                pk = dict(zip(pk_cols, row))
                journal.rows.append(Change(db, table, pk, "INSERT", None, await image(pk)))
        return affected, journal
    # UPDATE / DELETE: avval qaysi qatorlarga tegishi (savepoint ichida bajarib, qaytariladi), keyin ularning oldingi holati
    await conn.exec_driver_sql("SAVEPOINT mx_undo_probe")
    try:
        keys = (await conn.exec_driver_sql(checked + returning)).fetchmany(MAX_ROWS + 1)
    finally:
        await conn.exec_driver_sql("ROLLBACK TO SAVEPOINT mx_undo_probe")
    if len(keys) > MAX_ROWS:
        journal.overflow = True
        res = await conn.exec_driver_sql(checked)
        return _count(res), journal
    befores = [(dict(zip(pk_cols, row)), None) for row in keys]
    befores = [(pk, await image(pk)) for pk, _ in befores]
    res = await conn.exec_driver_sql(checked)
    for pk, before in befores:
        journal.rows.append(Change(db, table, pk, op, before, None if op == "DELETE" else await image(pk)))
    return _count(res), journal


def _count(res) -> int | None:
    return int(res.rowcount) if res.rowcount is not None and res.rowcount >= 0 else None


# --------------------------------------------------------------------------- saqlash

def _merge(rows: list[Change]) -> list[Change]:
    """Bir qatorga bir necha o'zgarish — bittaga: birinchi «oldin», oxirgi «keyin». Yaratilib shu amalda o'chirilgani tushadi."""
    out: dict[tuple, Change] = {}
    for ch in rows:
        key = (ch.table, json.dumps(ch.pk, sort_keys=True, default=str))
        old = out.get(key)
        if old is None:
            out[key] = Change(ch.db, ch.table, dict(ch.pk), ch.op, ch.before, ch.after)
            continue
        if old.op == "INSERT" and ch.op == "DELETE":
            del out[key]
            continue
        old.after = ch.after
        if old.op != "INSERT":
            old.op = "DELETE" if ch.op == "DELETE" else old.op
    return list(out.values())


async def save(store: AsyncSession, action_id: int, journal: Journal | None) -> dict:
    """Jurnalni amalga bog'lab saqlaydi. Qaytaradi: {available, rows, reason} — amal kartasida ko'rinadi."""
    if journal is None:
        return {"available": False, "rows": 0, "reason": "Bu amal uchun o'zgarishlar jurnali olinmadi"}
    home = str(store.get_bind().url.database or "")
    rows = _merge(journal.rows)
    reason = ""
    if journal.untracked:
        reason = "Amal ba'zi yozuvlarni jurnal ko'rmaydigan yo'l bilan o'zgartirdi — avtomatik qaytarib bo'lmaydi"
    elif journal.overflow:
        reason = f"Juda ko'p yozuv o'zgardi ({MAX_ROWS} dan ortiq) — avtomatik qaytarib bo'lmaydi"
    elif any(ch.db != home for ch in rows):
        reason = "Amal markaziy bazadagi yozuvlarni ham o'zgartirdi — avtomatik qaytarib bo'lmaydi"
    elif not rows:
        reason = "Amal bazada hech narsani o'zgartirmadi"
    if reason:
        return {"available": False, "rows": len(rows), "reason": reason}
    for n, ch in enumerate(rows):
        store.add(AiActionChange(action_id=action_id, seq=n, table_name=ch.table, pk=json.dumps(ch.pk, default=str), op=ch.op,
                                 before=ch.before, after=ch.after))
    await store.commit()
    tables = sorted({ch.table for ch in rows})
    return {"available": True, "rows": len(rows), "tables": tables[:12]}


# --------------------------------------------------------------------------- qaytarish

async def _columns(conn, table: str) -> tuple[list[str], list[str]]:
    """(oddiy ustunlar — kalit va hisoblanadigan ustunlardan tashqari, kalit ustunlari)."""
    cols = (await conn.execute(text(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = :t "
        "AND is_generated = 'NEVER' ORDER BY ordinal_position"), {"t": table})).scalars().all()
    pks = (await conn.execute(text(
        "SELECT a.attname FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
        "WHERE i.indrelid = to_regclass(:r) AND i.indisprimary"), {"r": f'public."{table}"'})).scalars().all()
    return [c for c in cols if c not in pks], list(pks)


async def revert(work: AsyncSession, store: AsyncSession, action_id: int) -> dict:
    """Amalni qaytaradi: bitta tranzaksiyada, teskari tartibda. Biror yozuv amaldan keyin o'zgargan bo'lsa — hech narsa
    qaytarilmaydi va qaysi yozuvlar o'zgargani aytiladi. Qaytaradi: {ok, rows} yoki {ok: False, error, conflicts}."""
    changes = (await store.execute(select(AiActionChange).where(AiActionChange.action_id == action_id)
                                   .order_by(AiActionChange.seq.desc()))).scalars().all()
    if not changes:
        return {"ok": False, "error": "Bu amal uchun o'zgarishlar jurnali yo'q — qaytarib bo'lmaydi"}
    items = [(c.table_name, json.loads(c.pk), c.op, c.before, c.after) for c in changes]
    await work.rollback()
    try:
        conn = await work.connection()
        await conn.exec_driver_sql("SET LOCAL statement_timeout = 30000")
        conflicts, cache = [], {}
        for table, pk, op, before, after in items:           # avval hammasi tekshiriladi (va qulflanadi)
            if not _IDENT.match(table):
                raise ValueError(f"jadval nomi noto'g'ri: {table}")
            cond, params = _where(pk)
            current = (await conn.execute(text(f'SELECT to_jsonb(t)::text FROM "{table}" t WHERE {cond} FOR UPDATE'), params)).scalar()
            expected = None if op == "DELETE" else after
            if current != expected:
                label = ", ".join(f"{k}={v}" for k, v in pk.items())
                conflicts.append(f"{table} ({label}): " + ("yozuv qayta paydo bo'lgan" if op == "DELETE" else
                                                         "yozuv topilmadi" if current is None else "amaldan keyin o'zgargan"))
        if conflicts:
            await work.rollback()
            return {"ok": False, "conflicts": conflicts[:10],
                    "error": "Qaytarib bo'lmadi: amaldan keyin bu yozuvlar o'zgargan — " + "; ".join(conflicts[:5])
                             + (f" (+{len(conflicts) - 5} ta)" if len(conflicts) > 5 else "")}
        for table, pk, op, before, _after in items:
            if table not in cache:
                cache[table] = await _columns(conn, table)
            cols, _pks = cache[table]
            cond, params = _where(pk)
            touch = ', "updated_at" = now()' if "updated_at" in cols else ""
            if op == "INSERT":
                if "deleted_at" in cols:
                    await conn.execute(text(f'UPDATE "{table}" SET "deleted_at" = now(){touch} WHERE {cond}'), params)
                else:
                    await conn.execute(text(f'DELETE FROM "{table}" WHERE {cond}'), params)
            elif op == "UPDATE":
                names = ", ".join(f'"{c}"' for c in cols)
                await conn.execute(text(
                    f'UPDATE "{table}" SET ({names}) = (SELECT {names} FROM jsonb_populate_record(NULL::"{table}", CAST(:row AS jsonb)))'
                    f' WHERE {cond}'), {**params, "row": before})
                if touch:
                    await conn.execute(text(f'UPDATE "{table}" SET "updated_at" = now() WHERE {cond}'), params)
            else:
                await conn.execute(text(f'INSERT INTO "{table}" SELECT * FROM jsonb_populate_record(NULL::"{table}", CAST(:row AS jsonb))'),
                                   {"row": before})
                if touch:
                    await conn.execute(text(f'UPDATE "{table}" SET "updated_at" = now() WHERE {cond}'), params)
        await work.commit()
    except Exception as e:  # noqa: BLE001 — masalan boshqa yozuv bog'lanib qolgan (tashqi kalit): hech narsa qaytarilmaydi
        await work.rollback()
        detail = re.sub(r"\s+", " ", str(getattr(e, "orig", None) or e))[:300]
        return {"ok": False, "error": "Qaytarib bo'lmadi: " + detail}
    return {"ok": True, "rows": len(items), "at": datetime.now().strftime("%d.%m.%Y %H:%M")}
