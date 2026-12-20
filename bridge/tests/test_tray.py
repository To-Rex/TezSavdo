"""Tray qatlami — paketsiz ham, paket bilan ham (egasining talabi, 2026-12-02).

Tray **ixtiyoriy**: `pystray` / `Pillow` o'rnatilmagan bo'lsa dastur buzilmaydi, faqat
`available()` `False` qaytaradi va `--tray` tushunarli xabar berib chiqadi. Xizmat rejimi
(`--run`) bu paketlarni umuman talab qilmaydi.
"""
from __future__ import annotations

from types import SimpleNamespace

from mxbridge import tray


class _FakeEvents:
    def __init__(self, pending: int = 0) -> None:
        self.pending = pending

    def count(self) -> int:
        return self.pending


def _bridge(*, work_key: str = "", terminals=(), pending: int = 0):
    return SimpleNamespace(settings=SimpleNamespace(work_key=work_key, terminals=list(terminals)),
                           events=_FakeEvents(pending))


def test_available_is_a_bool():
    """Paketlar bor-yo'qligi muhim emas — funksiya hech qachon yiqilmaydi."""
    assert isinstance(tray.available(), bool)


def test_status_before_linking_asks_for_the_site():
    """Bog'lanmagan ko'prik — tray'da «saytda bog'lash kutilmoqda»."""
    assert tray.status_text(_bridge()) == "Saytda bog‘lash kutilmoqda"


def test_status_counts_linked_terminals_and_the_queue():
    terminals = [SimpleNamespace(serial="DS-1"), SimpleNamespace(serial="DS-2"),
                 SimpleNamespace(serial="")]                 # seriyasiz — hali aniqlanmagan
    text = tray.status_text(_bridge(work_key="mxfb_live_x", terminals=terminals, pending=7))
    assert text == "2 terminal · navbatda 7"
    assert "navbatda 7" in text


def test_icon_is_64_and_never_crashes():
    """Ikonka `Pillow` bilan chiziladi; paket bo'lmasa test o'tkazib yuboriladi."""
    if not tray.available():
        return
    image = tray.icon_image()
    assert image.size == (64, 64)
    assert image.mode == "RGBA"


def test_run_tray_survives_missing_packages(monkeypatch, caplog):
    """Paketlar yo'q bo'lsa — jimgina qaytadi, xato ko'tarmaydi (xizmat buzilmaydi)."""
    monkeypatch.setattr(tray, "available", lambda: False)
    tray.run_tray(_bridge())          # xato bo'lmasligi kerak
