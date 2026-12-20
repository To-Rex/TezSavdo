"""Ish bajarish: rev, CLOSE/DELETE/UPSERT, rasm versiyasi (K21–K24)."""
from __future__ import annotations

from datetime import datetime

from fake_terminal import FakeTerminal
from mxbridge.sync import JobRunner

PHOTO = b"\xff\xd8\xff\xe0jpeg"


def runner(terminal: FakeTerminal, photos: dict[int, bytes] | None = None) -> JobRunner:
    photos = photos or {}

    def fetch(customer_id: int, version: str) -> bytes:
        if customer_id not in photos:
            raise FileNotFoundError(customer_id)
        return photos[customer_id]

    return JobRunner(terminal, fetch_photo=fetch)


def test_upsert_sets_validity_window():
    """B13 — muddat terminalning o'zida yoziladi, ko'prik o'chiq bo'lsa ham ishlaydi."""
    terminal = FakeTerminal()
    result = runner(terminal).run({"type": "UPSERT", "employee_no": "mx1", "rev": 1, "name": "Ali",
                                   "begin": "2026-12-01T00:00:00", "end": "2027-01-01T23:59:59"})
    assert result.ok
    upsert = next(call for call in terminal.calls if call[0] == "upsert")
    assert upsert[2] == datetime(2026, 12, 1)
    assert upsert[3] == datetime(2027, 1, 1, 23, 59, 59)


def test_upsert_uploads_photo_once_per_version():
    terminal = FakeTerminal()
    photos = {1: PHOTO}
    job = {"type": "UPSERT", "employee_no": "mx1", "rev": 1, "name": "Ali", "photo_version": "v7"}
    run = runner(terminal, photos)
    assert run.run(job).ok
    assert run.run({**job, "rev": 2}).ok              # boshqa rev, bir xil rasm versiyasi
    faces = [c for c in terminal.calls if c[0] == "face"]
    assert len(faces) == 1                            # K23 — rasm bir marta
    assert terminal.faces["mx1"] == PHOTO


def test_new_photo_version_uploads_again():
    terminal = FakeTerminal()
    run = runner(terminal, {1: PHOTO})
    run.run({"type": "UPSERT", "employee_no": "mx1", "rev": 1, "photo_version": "v1"})
    run.run({"type": "UPSERT", "employee_no": "mx1", "rev": 2, "photo_version": "v2"})
    assert len([c for c in terminal.calls if c[0] == "face"]) == 2


def test_rejected_photo_is_reported_not_retried():
    """K24 — terminal rasmni rad etsa, qayta urinilmaydi: resepshn yangi rasm oladi."""
    terminal = FakeTerminal(fail_face=True)
    result = runner(terminal, {1: PHOTO}).run(
        {"type": "UPSERT", "employee_no": "mx1", "rev": 1, "photo_version": "v1"})
    assert not result.ok
    assert result.code == "PHOTO_REJECTED"


def test_missing_photo_does_not_fail_the_job():
    """Rasmi yo'q a'zo — muddat baribir qo'llanadi (aks holda kirish butunlay yopilardi)."""
    terminal = FakeTerminal()
    result = runner(terminal, {}).run(
        {"type": "UPSERT", "employee_no": "mx1", "rev": 1, "photo_version": "v1"})
    assert result.ok


def test_close_keeps_the_record_but_expires_it():
    """Q4 — YOPIQ: yozuv va rasm qoladi, muddat o'tgan qilinadi."""
    terminal = FakeTerminal(people={"mx1": {"name": "Ali"}})
    terminal.faces["mx1"] = PHOTO
    result = runner(terminal).run({"type": "CLOSE", "employee_no": "mx1", "rev": 2})
    assert result.ok
    assert "mx1" in terminal.people                   # yozuv qoldi
    assert terminal.faces.get("mx1") == PHOTO         # rasm qoldi
    assert terminal.people["mx1"]["end"] == datetime(2020, 1, 2)


def test_delete_removes_person_and_face():
    terminal = FakeTerminal(people={"mx1": {"name": "Ali"}})
    terminal.faces["mx1"] = PHOTO
    assert runner(terminal).run({"type": "DELETE", "employee_no": "mx1", "rev": 3}).ok
    assert "mx1" not in terminal.people
    assert "mx1" not in terminal.faces


def test_stale_rev_is_ignored():
    """K21 — eski rev kelsa, terminalga tegmaydi."""
    terminal = FakeTerminal()
    run = runner(terminal)
    run.run({"type": "UPSERT", "employee_no": "mx1", "rev": 5, "name": "Yangi"})
    calls_before = len(terminal.calls)
    result = run.run({"type": "UPSERT", "employee_no": "mx1", "rev": 3, "name": "Eski"})
    assert result.ok                                  # eski ish «bajarildi» deb hisoblanadi
    assert len(terminal.calls) == calls_before        # lekin terminalga tegilmadi


def test_foreign_record_is_never_touched_by_photo_upload():
    """Q5 — `mx` bo'lmagan yozuvga ko'prik rasm yuklamaydi."""
    terminal = FakeTerminal()
    runner(terminal, {1: PHOTO}).run(
        {"type": "UPSERT", "employee_no": "director", "rev": 1, "photo_version": "v1"})
    assert [c for c in terminal.calls if c[0] == "face"] == []


def test_unknown_job_type_is_reported():
    result = runner(FakeTerminal()).run({"type": "NOPE", "employee_no": "mx1", "rev": 1})
    assert not result.ok
    assert result.code == "UNKNOWN"
