"""Ishlarni bajarish: tartib, `rev`, qayta urinish (K21–K26).

Qoidalar:

  * Q3 — odam bo'yicha ishlar **navbatda saqlanmaydi**: server har safar `fitness_terminal_people`
    dan `applied_rev < rev` qatorlarini o'qib, odamning HOZIRGI kerakli holatini yuboradi.
    Shuning uchun bu yerda faqat «kelgan ishni bajarish» bor.
  * K22 — tartib: yopish / o'chirish → yangi odam → o'zgartirish. Bitta terminalga ketma-ket,
    turli terminallarga parallel.
  * K23 — rasm faqat versiyasi o'zgarganda yuklanadi.
  * K24 — tarmoq xatosi qayta uriniladi (oraliq o'sadi), terminal rad etgan ish qayta urinilmaydi.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from .driver import TerminalDriver
from .hikvision import TerminalError

log = logging.getLogger(__name__)

#: Ish turlari tartibi (K22) — kichik raqam avval bajariladi
ORDER = {"DELETE": 0, "CLOSE": 1, "UPSERT": 2}

#: Bir martalik buyruqlar (holat emas, `rev` yo'q) — B28
ONE_OFF = {"CAPTURE", "RESYNC", "SET_TIME", "CONFIGURE_TERMINAL", "TEST_TERMINAL",
           "DISCOVER", "RESTART", "UPDATE_NOW", "SEND_LOGS", "UNLINK"}


#: vaqtinchalik xatolar — server ishni «bajarildi» deb belgilamaydi va qayta yuboradi (K24)
RETRY_CODES = frozenset({"TERMINAL_OFFLINE", "AUTH_FAILED", "TERMINAL_NOT_FOUND", "BRIDGE_ERROR",
                         "PHOTO_UNAVAILABLE"})


@dataclass
class JobResult:
    """Bitta ish natijasi — serverga `ack` bo'lib ketadi (B30)."""

    terminal: str
    employee_no: str
    rev: int
    ok: bool
    code: str = ""
    message: str = ""
    request_id: str = ""

    def as_dict(self) -> dict:
        out = {"terminal": self.terminal, "employee_no": self.employee_no, "rev": self.rev,
               "ok": self.ok}
        if self.code:
            out["code"] = self.code
        if self.message:
            out["message"] = self.message[:600]
        if self.request_id:
            out["request_id"] = self.request_id
        if not self.ok and self.code in RETRY_CODES:
            out["retry"] = True
        return out


def sort_jobs(jobs: list[dict]) -> list[dict]:
    """K22 tartibi: o'chirish → yopish → qo'shish/o'zgartirish. Teng turlar orasida `rev` o'sadi."""
    def key(job: dict) -> tuple[int, int]:
        return (ORDER.get(str(job.get("type") or "UPSERT"), 3), int(job.get("rev") or 0))
    return sorted(jobs, key=key)


class JobRunner:
    """Bitta terminal uchun ishlarni bajaradi. Terminal obyekti tashqaridan beriladi."""

    def __init__(self, terminal: TerminalDriver, *, fetch_photo: Callable[[int, str], bytes]) -> None:
        self.terminal = terminal
        self.fetch_photo = fetch_photo
        self._seen_rev: dict[str, int] = {}          # employee_no → oxirgi bajarilgan rev
        self._photo_done: dict[str, str] = {}        # employee_no → qo'llangan rasm versiyasi

    def run(self, job: dict) -> JobResult:
        kind = str(job.get("type") or "UPSERT").upper()
        employee_no = str(job.get("employee_no") or "")
        rev = int(job.get("rev") or 0)
        request_id = str(job.get("request_id") or "")

        if kind == "DELETE":
            return self._delete(employee_no, rev)
        if kind == "CLOSE":
            return self._close(employee_no, job, rev)
        if kind == "UPSERT":
            return self._upsert(employee_no, job, rev)
        return JobResult(self.terminal.serial, employee_no, rev, False, "UNKNOWN",
                         f"noma'lum ish turi: {kind}", request_id)

    # ------------------------------------------------------------------ turlar

    def forget(self) -> None:
        """Hamma eslatma o'chadi — to'liq qayta sinxronlashda (RESYNC) rasm ham qaytadan yuklanadi."""
        self._seen_rev.clear()
        self._photo_done.clear()

    def _stale(self, employee_no: str, rev: int) -> bool:
        """Eski yoki allaqachon bajarilgan `rev` — terminalga tegilmaydi (K21).

        Server shu `rev` ni qayta yuborsa (tasdiq yo'lda yo'qolgan bo'lsa), natija baribir «bajarildi»
        bo'lib qaytadi — terminalga ikkinchi marta yozilmaydi.
        """
        return rev <= self._seen_rev.get(employee_no, -1)

    def _done(self, employee_no: str, rev: int) -> JobResult:
        self._seen_rev[employee_no] = max(rev, self._seen_rev.get(employee_no, -1))
        return JobResult(self.terminal.serial, employee_no, rev, True)

    def _delete(self, employee_no: str, rev: int) -> JobResult:
        if self._stale(employee_no, rev):
            return JobResult(self.terminal.serial, employee_no, rev, True)
        self._photo_done.pop(employee_no, None)       # qaytib kelsa rasm qayta yuklanadi
        try:
            self.terminal.delete_face(employee_no)
        except TerminalError:
            pass                      # rasmsiz yozuv ham bo'ladi
        try:
            self.terminal.delete_person(employee_no)
        except TerminalError as e:
            if e.status == 404:       # yozuv yo'q — natija baribir kerakli holat
                return self._done(employee_no, rev)
            return JobResult(self.terminal.serial, employee_no, rev, False, e.code, e.message)
        return self._done(employee_no, rev)

    def _close(self, employee_no: str, job: dict, rev: int) -> JobResult:
        if self._stale(employee_no, rev):
            return JobResult(self.terminal.serial, employee_no, rev, True)
        try:
            self.terminal.close_person(employee_no, str(job.get("name") or ""))
        except TerminalError as e:
            return JobResult(self.terminal.serial, employee_no, rev, False, e.code, e.message)
        return self._done(employee_no, rev)

    def _upsert(self, employee_no: str, job: dict, rev: int) -> JobResult:
        if self._stale(employee_no, rev):
            return JobResult(self.terminal.serial, employee_no, rev, True)
        begin = parse_time(job.get("begin"))
        end = parse_time(job.get("end"))
        try:
            self.terminal.upsert_person(employee_no, str(job.get("name") or ""), begin=begin, end=end)
        except TerminalError as e:
            return JobResult(self.terminal.serial, employee_no, rev, False, e.code, e.message)
        # rasm — faqat versiyasi o'zgarganda (K23)
        photo_version = str(job.get("photo_version") or "")
        if photo_version and self._photo_done.get(employee_no) != photo_version:
            customer_id = customer_id_of(employee_no)
            if customer_id is not None:
                jpeg = b""
                try:
                    jpeg = self.fetch_photo(customer_id, photo_version)
                except FileNotFoundError:
                    jpeg = b""                       # server: bu odam endi ochiq emas — keyingi ish tuzatadi
                except OSError as e:
                    # server / ombor vaqtincha javob bermadi — odam yuzsiz qolmasin: qayta urinish
                    log.warning("%s: rasm olinmadi — %s", employee_no, e)
                    return JobResult(self.terminal.serial, employee_no, rev, False, "PHOTO_UNAVAILABLE",
                                     f"rasm olinmadi: {str(e)[:200]}")
                if jpeg:
                    try:
                        self.terminal.set_face(employee_no, jpeg)
                    except TerminalError as e:
                        # terminal rasmni rad etdi — qayta urinilmaydi, resepshn yangi rasm oladi (K24)
                        return JobResult(self.terminal.serial, employee_no, rev, False,
                                         "PHOTO_REJECTED", e.message)
                    self._photo_done[employee_no] = photo_version
        return self._done(employee_no, rev)


def parse_time(value) -> datetime | None:
    """ISO satr → `datetime`; bo'sh / buzuq — `None` (terminal o'z standartini qo'yadi)."""
    if not value:
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def customer_id_of(employee_no: str) -> int | None:
    """`mx1532` → 1532. Bizning yozuv emas — `None` (Q5)."""
    from .config import EMPLOYEE_PREFIX, is_ours

    if not is_ours(employee_no):
        return None
    return int(employee_no[len(EMPLOYEE_PREFIX):])
