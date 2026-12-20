"""Tozalangan sotuvlar qoldig'ini zaxira nusxadan qaytarish.

Filial tozalashning «Sotuvlar» doirasi endi sotilgan miqdorni qoldiqqa
o'zi qaytaradi. Undan OLDIN tozalangan filiallarda esa sotuv turidagi
harakatlar (SALE/RETURN/SALE_CANCEL/RETURN_CANCEL/SALE_EDIT) o'chib ketgan, qoldiq
kamaygan holda qolgan. Tozalashdan oldin olingan pg_dump nusxasida o'sha
harakatlar turibdi — shu yerdan tiklanadi:

1. nusxadan faqat ``stock_movements`` jadvali o'qiladi (``pg_restore
   --data-only --table``, COPY matni tahlil qilinadi — vaqtinchalik baza kerak emas);
2. filial omborlari + sotuv turlari + BAZADA HOZIR YO'Q id'lar (o'chirilganlar)
   qoladi — hali turgan harakatlar ikki marta hisoblanmaydi, shuning uchun
   nusxa tozalashdan ancha oldin/keyin olingan bo'lsa ham xavfsiz;
3. tovar×ombor bo'yicha yig'indining teskarisi qoldiqqa qo'shiladi (qator yo'q
   bo'lsa yaratiladi) va har biri uchun ADJUSTMENT harakati yoziladi —
   ``document_type = BRANCH_RESTOCK``, ``document_id = <nusxa>#<filial>`` —
   o'sha nusxa o'sha filialga ikkinchi marta qo'llanmaydi.

Nusxalar: ``backups/company_<id>_*.dump`` (server) va MinIO
``database_backups/`` (bo'lsa yuklab olinadi). Faqat SUPERADMIN, filial
nomi bilan tasdiqlanadi. 1C ga hech narsa yuborilmaydi — qoldiqning
egasi 1C, kerak bo'lsa STOCK suratini qayta yuboradi.
"""
from __future__ import annotations

import asyncio
import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from apps.database_backup import pg_tools
from apps.product.models import Product
from apps.warehouse.models import StockMovement, Warehouse

SALE_TYPES = ("SALE", "RETURN", "SALE_CANCEL", "RETURN_CANCEL", "SALE_EDIT")
RESTOCK_DOC_TYPE = "BRANCH_RESTOCK"
_NAME_RE = re.compile(r"^company_(\d+)_[A-Za-z0-9_.-]+\.dump$")


@dataclass
class DumpInfo:
    name: str
    local: bool = False
    minio: bool = False
    size: int = 0
    mtime: datetime | None = None

    @property
    def source(self) -> str:
        return "server + MinIO" if self.local and self.minio else ("server" if self.local else "MinIO")


@dataclass
class RestockLine:
    product_id: int
    warehouse_id: int
    product_name: str = ""
    warehouse_name: str = ""
    movements: int = 0
    units: Decimal = Decimal("0")       # qoldiqqa qo'shiladi (sotilgan − qaytarilgan)
    current: Decimal | None = None      # hozirgi qoldiq (qator yo'q — None)

    @property
    def after(self) -> Decimal:
        return (self.current or Decimal("0")) + self.units


@dataclass
class RestockPreview:
    dump: str
    lines: list[RestockLine] = field(default_factory=list)
    rows_in_dump: int = 0        # nusxadagi hamma harakatlar
    branch_rows: int = 0         # filial omborlari, sotuv turlari
    missing_rows: int = 0        # shulardan bazada yo'q (tiklanadi)
    applied_before: bool = False

    @property
    def total_units(self) -> Decimal:
        return sum((l.units for l in self.lines), Decimal("0"))


def backups_dir() -> str:
    from apps.database_backup.routes import BACKUPS_DIR
    return BACKUPS_DIR


def valid_name(name: str, tenant_id: int | None) -> bool:
    m = _NAME_RE.match(name or "")
    return bool(m) and (tenant_id is None or int(m.group(1)) == tenant_id)


def _list_local(tenant_id: int | None) -> dict[str, DumpInfo]:
    out: dict[str, DumpInfo] = {}
    d = backups_dir()
    if not os.path.isdir(d):
        return out
    for name in os.listdir(d):
        if not valid_name(name, tenant_id):
            continue
        p = os.path.join(d, name)
        try:
            st = os.stat(p)
        except OSError:
            continue
        out[name] = DumpInfo(name=name, local=True, size=st.st_size, mtime=datetime.fromtimestamp(st.st_mtime))
    return out


def _list_minio(tenant_id: int | None) -> dict[str, DumpInfo]:
    out: dict[str, DumpInfo] = {}
    try:
        from services.minio_storage import list_keys
        for key in list_keys("database_backups/"):
            name = key.rsplit("/", 1)[-1]
            if valid_name(name, tenant_id):
                out[name] = DumpInfo(name=name, minio=True)
    except Exception:  # noqa: BLE001 — MinIO yo'q/ulanmadi: faqat server nusxalari
        pass
    return out


async def list_dumps(tenant_id: int | None) -> list[DumpInfo]:
    """Server + MinIO nusxalari, yangisi birinchi (nomidagi vaqt bo'yicha)."""
    local = _list_local(tenant_id)
    remote = await asyncio.to_thread(_list_minio, tenant_id)
    for name, info in remote.items():
        if name in local:
            local[name].minio = True
        else:
            local[name] = info
    return sorted(local.values(), key=lambda d: d.name, reverse=True)


async def ensure_local(name: str, tenant_id: int | None) -> str:
    """Nusxa faylining yo'li; serverda bo'lmasa MinIO dan yuklab olinadi."""
    if not valid_name(name, tenant_id):
        raise ValueError("Nusxa nomi noto'g'ri")
    path = os.path.join(backups_dir(), name)
    if os.path.isfile(path):
        return path

    def _download() -> None:
        from services.minio_storage import stream_object
        os.makedirs(backups_dir(), exist_ok=True)
        tmp = path + ".part"
        with open(tmp, "wb") as f:
            for chunk in stream_object(f"database_backups/{name}"):
                f.write(chunk)
        os.replace(tmp, path)

    try:
        await asyncio.to_thread(_download)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"Nusxa topilmadi (server va MinIO): {str(e)[:120]}") from e
    return path


async def extract_sale_movements(path: str) -> list[tuple[int, int, int, Decimal, str]]:
    """Nusxadagi stock_movements qatorlari: (id, product_id, warehouse_id, quantity, type).
    pg_restore ning COPY matni tahlil qilinadi — jadval ustunlari sarlavhadan."""
    pg_restore = pg_tools.find_tool("pg_restore")
    if pg_restore is None:
        raise RuntimeError("Serverda pg_restore yo'q")
    proc = await asyncio.create_subprocess_exec(
        pg_restore, "--data-only", "--table=stock_movements", "-f", "-", path,
        env=pg_tools.tool_env(pg_restore),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, limit=1 << 24,
    )
    rows: list[tuple[int, int, int, Decimal, str]] = []
    cols: list[str] | None = None
    idx: dict[str, int] = {}
    assert proc.stdout is not None
    while True:
        raw = await proc.stdout.readline()
        if not raw:
            break
        line = raw.decode("utf-8", "replace").rstrip("\n")
        if cols is None:
            m = re.match(r"^COPY\s+(?:\w+\.)?stock_movements\s*\((.*)\)\s+FROM\s+stdin;", line)
            if m:
                cols = [c.strip().strip('"') for c in m.group(1).split(",")]
                idx = {c: i for i, c in enumerate(cols)}
            continue
        if line == "\\.":
            cols = None
            continue
        parts = line.split("\t")
        try:
            rows.append((
                int(parts[idx["id"]]), int(parts[idx["product_id"]]), int(parts[idx["warehouse_id"]]),
                Decimal(parts[idx["quantity"]]), parts[idx["movement_type"]],
            ))
        except (KeyError, IndexError, ValueError, InvalidOperation):
            continue
    _, err = await proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(f"pg_restore xato: {(err or b'').decode().strip()[:300]}")
    return rows


async def preview_restock(session: AsyncSession, branch_id: int, name: str, tenant_id: int | None) -> RestockPreview:
    """Nusxadan nima tiklanishini hisoblaydi — hech narsani o'zgartirmaydi."""
    path = await ensure_local(name, tenant_id)
    rows = await extract_sale_movements(path)
    pv = RestockPreview(dump=name, rows_in_dump=len(rows))
    wh = dict((await session.execute(
        select(Warehouse.id, Warehouse.name).where(Warehouse.branch_id == branch_id))).all())
    picked = [r for r in rows if r[2] in wh and r[4] in SALE_TYPES]
    pv.branch_rows = len(picked)
    # Bazada hali turgan harakatlar — tiklanmaydi (ikki marta bo'lmasin)
    alive: set[int] = set()
    ids = [r[0] for r in picked]
    for i in range(0, len(ids), 1000):
        alive.update((await session.execute(
            select(StockMovement.id).where(StockMovement.id.in_(ids[i:i + 1000])))).scalars().all())
    missing = [r for r in picked if r[0] not in alive]
    pv.missing_rows = len(missing)
    agg: dict[tuple[int, int], RestockLine] = {}
    for _id, pid, wid, qty, _t in missing:
        line = agg.setdefault((pid, wid), RestockLine(product_id=pid, warehouse_id=wid, warehouse_name=wh.get(wid, "")))
        line.movements += 1
        line.units -= qty
    if agg:
        pids = list({k[0] for k in agg})
        names = dict((await session.execute(select(Product.id, Product.name).where(Product.id.in_(pids)))).all())
        cur = {}
        for i in range(0, len(pids), 1000):
            for pid, wid, q in (await session.execute(text(
                    "SELECT product_id, warehouse_id, quantity FROM stocks WHERE product_id = ANY(:p) AND warehouse_id = ANY(:w)"
            ), {"p": pids[i:i + 1000], "w": list(wh)})).all():
                cur[(pid, wid)] = Decimal(q)
        for key, line in agg.items():
            line.product_name = names.get(key[0], f"#{key[0]}")
            line.current = cur.get(key)
    pv.lines = sorted(agg.values(), key=lambda l: (l.warehouse_name, l.product_name))
    pv.applied_before = bool((await session.execute(text(
        "SELECT 1 FROM stock_movements WHERE document_type = :t AND document_id = :d LIMIT 1"
    ), {"t": RESTOCK_DOC_TYPE, "d": f"{name}#{branch_id}"})).scalar())
    return pv


async def apply_restock(session: AsyncSession, branch_id: int, pv: RestockPreview) -> int:
    """Tiklashning o'zi. Chaqiruvchi commit qiladi. Qaytadi: tovar×ombor qatorlari soni."""
    if pv.applied_before:
        raise ValueError("Bu nusxa shu filialga allaqachon qo'llangan")
    if not pv.lines:
        raise ValueError("Tiklanadigan harakat yo'q")
    await session.execute(text("SET LOCAL statement_timeout = 0"))
    now = datetime.now()
    doc = f"{pv.dump}#{branch_id}"
    for line in pv.lines:
        if line.units == 0:
            continue
        await session.execute(text(
            "INSERT INTO stocks (product_id, warehouse_id, quantity, created_at) VALUES (:p, :w, :q, :now) "
            "ON CONFLICT (product_id, warehouse_id) DO UPDATE "
            "SET quantity = stocks.quantity + EXCLUDED.quantity, updated_at = :now"
        ), {"p": line.product_id, "w": line.warehouse_id, "q": line.units, "now": now})
        await session.execute(text(
            "INSERT INTO stock_movements (product_id, warehouse_id, quantity, movement_type, document_type, document_id, note, created_at) "
            "VALUES (:p, :w, :q, 'ADJUSTMENT', :t, :d, :n, :now)"
        ), {"p": line.product_id, "w": line.warehouse_id, "q": line.units, "t": RESTOCK_DOC_TYPE, "d": doc,
            "n": f"Tozalangan sotuvlar qoldig'i nusxadan qaytarildi ({pv.dump}, {line.movements} ta harakat)", "now": now})
    # Partiya (FIFO, 1C o'chiq kompaniya): tiklangan qoldiq partiyalarga ham tushsin
    from apps.warehouse import lots as lot_svc
    await lot_svc.reconcile_if_enabled(session, warehouse_ids={l.warehouse_id for l in pv.lines if l.units != 0},
                                       note="Filial qoldig'i nusxadan tiklandi — partiyalar qoldiqqa tenglandi")
    # Jonli kanal: text() bayonotlarini emitter ko'rmaydi
    from apps.realtime.emitter import UNKNOWN
    info = getattr(session, "sync_session", session).info
    info.setdefault("rt_pending", {}).setdefault("stocks", set()).add(UNKNOWN)
    return sum(1 for l in pv.lines if l.units != 0)
