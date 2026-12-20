"""Mahalliy kichik baza — yetkazilmagan hodisalar navbati va oxirgi `serialNo`.

Talablar (docs/FITNESS_FACE_TERMINAL.md):

  * K29 — hodisa avval shu yerga yoziladi, keyin serverga; server «qabul qildi» demaguncha
    navbatdan o'chirilmaydi.
  * K30 — ko'prik o'chiq bo'lgan vaqt: yonganda oxirgi **qabul qilingan** `serialNo` dan keyingi
    hodisalar terminal tarixidan o'qiladi. Oxirgi `serialNo` faqat server tasdig'idan keyin saqlanadi.
  * K1 — diskka doimiy yozmaydi: navbat bo'sh bo'lsa faylga tegilmaydi; yozuv bitta tranzaksiyada.

SQLite ishlatiladi (stdlib), `WAL` rejimida — o'qish yozishni to'smaydi.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS pending_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    terminal    TEXT NOT NULL,           -- seriya raqami
    serial_no   TEXT NOT NULL,           -- terminaldagi hodisa raqami
    happened_at TEXT NOT NULL,           -- terminal vaqti (ISO, mintaqa bilan)
    payload     TEXT NOT NULL,           -- qisqartirilgan xom hodisa (JSON)
    tries       INTEGER NOT NULL DEFAULT 0,
    created_at  REAL NOT NULL,
    UNIQUE (terminal, serial_no)         -- takror hodisa ikki marta yozilmaydi
);
CREATE TABLE IF NOT EXISTS cursors (
    terminal  TEXT PRIMARY KEY,
    serial_no TEXT NOT NULL              -- oxirgi SERVER TASDIQLAGAN hodisa raqami (K30)
);
-- server so'ragan hodisa suratlari (2026-12-03): terminaldan olib yuklanadi; surat o'zi bu yerda SAQLANMAYDI
CREATE TABLE IF NOT EXISTS pending_pictures (
    terminal   TEXT NOT NULL,
    serial_no  TEXT NOT NULL,
    tries      INTEGER NOT NULL DEFAULT 0,
    next_at    REAL NOT NULL,            -- qachon urinish mumkin (oraliq o'sib boradi)
    created_at REAL NOT NULL,
    PRIMARY KEY (terminal, serial_no)
);
"""

#: surat navbati chegarasi — terminal suratni bir necha kun saqlaydi, undan eski so'rovning ma'nosi yo'q
PICTURE_MAX_AGE = 2 * 24 * 3600
PICTURE_MAX_TRIES = 8
PICTURE_QUEUE_LIMIT = 5000


@dataclass
class PendingEvent:
    id: int
    terminal: str
    serial_no: str
    happened_at: str
    payload: dict
    tries: int


class EventStore:
    """Hodisalar navbati. Har metod o'z tranzaksiyasida — yarim yozilgan holat qolmaydi."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.executescript(SCHEMA)

    # -- yozish

    def push(self, terminal: str, serial_no: str, happened_at: str, payload: dict) -> bool:
        """Hodisani navbatga qo'shadi. Takror (terminal, serial_no) — `False` (yozilmaydi)."""
        with self._lock:
            cur = self._db.execute(
                "INSERT OR IGNORE INTO pending_events (terminal, serial_no, happened_at, payload, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (terminal, str(serial_no), happened_at, json.dumps(payload, ensure_ascii=False), time.time()),
            )
            return bool(cur.rowcount)

    def ack(self, terminal: str, serial_nos: list[str]) -> None:
        """Server «qabul qildi» dedi — navbatdan o'chiradi va kursorni suradi (K30)."""
        if not serial_nos:
            return
        with self._lock:
            self._db.execute("BEGIN")
            try:
                self._db.executemany(
                    "DELETE FROM pending_events WHERE terminal = ? AND serial_no = ?",
                    [(terminal, str(s)) for s in serial_nos],
                )
                last = max(serial_nos, key=lambda s: _serial_key(s))
                current = self._db.execute(
                    "SELECT serial_no FROM cursors WHERE terminal = ?", (terminal,)
                ).fetchone()
                if current is None or _serial_key(last) > _serial_key(current[0]):
                    self._db.execute(
                        "INSERT INTO cursors (terminal, serial_no) VALUES (?, ?) "
                        "ON CONFLICT (terminal) DO UPDATE SET serial_no = excluded.serial_no",
                        (terminal, str(last)),
                    )
                self._db.execute("COMMIT")
            except Exception:
                self._db.execute("ROLLBACK")
                raise

    def bump(self, event_ids: list[int]) -> None:
        """Urinishlar sonini oshiradi (oraliq o'sib boradi — K24)."""
        if not event_ids:
            return
        with self._lock:
            self._db.executemany("UPDATE pending_events SET tries = tries + 1 WHERE id = ?",
                                 [(i,) for i in event_ids])

    # -- suratlar navbati

    def queue_pictures(self, items: list[tuple[str, str]]) -> int:
        """Server so'ragan suratlar `(terminal, serial_no)`. Takror qo'shilmaydi. Qaytadi: nechta yangi."""
        if not items:
            return 0
        now = time.time()
        with self._lock:
            if int(self._db.execute("SELECT count(*) FROM pending_pictures").fetchone()[0]) >= PICTURE_QUEUE_LIMIT:
                return 0                      # navbat to'lgan (server uzoq yo'q) — disk o'smasin
            cur = self._db.executemany(
                "INSERT OR IGNORE INTO pending_pictures (terminal, serial_no, next_at, created_at) "
                "VALUES (?, ?, ?, ?)", [(str(t), str(s), now, now) for t, s in items])
            return int(cur.rowcount or 0)

    def pictures_due(self, limit: int = 5, *, now: float | None = None) -> list[tuple[str, str, int]]:
        """Vaqti kelgan suratlar `(terminal, serial_no, tries)`. Eskirganlari shu yerda tashlanadi."""
        now = time.time() if now is None else now
        with self._lock:
            if self._db.execute("SELECT 1 FROM pending_pictures LIMIT 1").fetchone() is None:
                return []                     # bo'sh navbat — diskka tegilmaydi (K1)
            self._db.execute("DELETE FROM pending_pictures WHERE created_at < ? OR tries >= ?",
                             (now - PICTURE_MAX_AGE, PICTURE_MAX_TRIES))
            rows = self._db.execute(
                "SELECT terminal, serial_no, tries FROM pending_pictures WHERE next_at <= ? "
                "ORDER BY next_at LIMIT ?", (now, limit)).fetchall()
        return [(str(t), str(s), int(n)) for t, s, n in rows]

    def picture_done(self, terminal: str, serial_no: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM pending_pictures WHERE terminal = ? AND serial_no = ?",
                             (terminal, str(serial_no)))

    def picture_retry(self, terminal: str, serial_no: str, delay: float) -> None:
        with self._lock:
            self._db.execute("UPDATE pending_pictures SET tries = tries + 1, next_at = ? "
                             "WHERE terminal = ? AND serial_no = ?", (time.time() + delay, terminal, str(serial_no)))

    def pictures_count(self) -> int:
        with self._lock:
            return int(self._db.execute("SELECT count(*) FROM pending_pictures").fetchone()[0])

    # -- o'qish

    def batch(self, limit: int = 200) -> list[PendingEvent]:
        """Eng eski hodisalar (ko'pi bilan 200 — B20 dagi to'plam chegarasi)."""
        with self._lock:
            rows = self._db.execute(
                "SELECT id, terminal, serial_no, happened_at, payload, tries FROM pending_events "
                "ORDER BY id LIMIT ?", (limit,)
            ).fetchall()
        return [PendingEvent(i, t, s, h, json.loads(p), n) for i, t, s, h, p, n in rows]

    def count(self) -> int:
        with self._lock:
            return int(self._db.execute("SELECT count(*) FROM pending_events").fetchone()[0])

    def cursor(self, terminal: str) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT serial_no FROM cursors WHERE terminal = ?", (terminal,)).fetchone()
        return row[0] if row else None

    def close(self) -> None:
        """Qulf ostida yopiladi — boshqa oqim (hodisa oqimi) shu payt yozayotgan bo'lsa, u tugaguncha
        kutiladi. Yopilgandan keyingi chaqiruv xato beradi (C darajasidagi yiqilish emas)."""
        with self._lock:
            try:
                self._db.close()
            except Exception:  # noqa: BLE001
                pass


def _serial_key(value: str) -> int:
    """`serialNo` — butun son yoki satr; taqqoslash uchun sonli kalit (satr bo'lsa 0)."""
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return 0
