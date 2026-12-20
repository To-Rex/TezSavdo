"""Resurs byudjeti (K1) — **majburiy chegara**, keyin yumshatilmaydi.

    jim turganda  CPU < 1 %, xotira < 60 MB, diskka doimiy yozmaydi, so'rab turish yo'q.

Bu testlar qo'pol o'lchov: import hajmi va bo'sh turgan sikl. Haqiqiy o'lchov 24 soatlik sinovda
(K38) — bu yerda «tsikl bekorga ishlamayotganini» qo'riqlaymiz.
"""
from __future__ import annotations

import gc
import sys
import time

import pytest

MEMORY_LIMIT_MB = 60
IDLE_CPU_SECONDS = 0.05          # 1 soniyalik jim turishda shundan ko'p CPU sarflanmasin


def rss_mb() -> float:
    """Joriy jarayonning xotirasi (MB). `psutil` o'rnatilmagan — stdlib bilan."""
    try:
        import resource

        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # macOS: bayt, Linux: KB
        return value / (1024 * 1024) if sys.platform == "darwin" else value / 1024
    except Exception:  # noqa: BLE001
        return 0.0


def test_idle_cycle_does_not_burn_cpu():
    """Jim turish: navbat bo'sh bo'lsa hech narsa yuborilmaydi va CPU yonmaydi."""
    from mxbridge.events import EventSender
    from mxbridge.store import EventStore
    import tempfile
    from pathlib import Path

    folder = Path(tempfile.mkdtemp())
    store = EventStore(folder / "e.db")

    class NoClient:
        def push_events(self, events):
            raise AssertionError("bo'sh navbatda serverga so'rov ketmasligi kerak")

    sender = EventSender(store, NoClient())
    started = time.process_time()
    for _ in range(200):
        assert sender.send_once() == 0
    elapsed = time.process_time() - started
    store.close()
    assert elapsed < IDLE_CPU_SECONDS, f"bo'sh sikl juda ko'p CPU sarfladi: {elapsed:.3f}s"


def test_import_does_not_pull_the_world():
    """Ko'prik yengil bo'lishi kerak: og'ir kutubxonalar (fastapi, sqlalchemy) yuklanmaydi."""
    for module in ("mxbridge.runtime", "mxbridge.hikvision", "mxbridge.events"):
        __import__(module)
    heavy = [name for name in ("fastapi", "sqlalchemy", "alembic", "pandas", "numpy")
             if name in sys.modules]
    assert heavy == [], f"ko'prik ortiqcha kutubxonani yukladi: {heavy}"


def test_memory_stays_under_the_limit():
    from mxbridge.config import Settings
    from mxbridge.runtime import Bridge   # noqa: F401 — import qilinadigan eng og'ir modul

    gc.collect()
    assert rss_mb() < MEMORY_LIMIT_MB, f"xotira chegaradan oshdi: {rss_mb():.1f} MB"


#: Oyna ochilganda ruxsat etilgan o'sish. OS veb-hovuzasi (WebView2 / WKWebView) **alohida
#: jarayon** — uning xotirasi bu jarayonda ko'rinmaydi; bu yerda faqat Python tomonining
#: qo'shimcha sarfi o'lchanadi (egasining talabi: oyna bor, lekin xizmat chegarasi buzilmasin).
WINDOW_OVERHEAD_MB = 25


def test_desktop_mode_stays_within_reach():
    """`--desktop` qo'shimcha og'ir paket tortmaydi; oyna xotirasi OS jarayonida qoladi."""
    import subprocess

    code = (
        "import resource, sys;"
        "sys.path.insert(0, '.');"
        "from mxbridge import desktop;"
        "assert desktop.available() is True or sys.platform not in ('win32', 'darwin');"
        "print(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120,
                         cwd=str(__import__("pathlib").Path(__file__).resolve().parent.parent))
    assert out.returncode == 0, out.stderr[-400:]
    raw = int((out.stdout or "0").strip() or 0)
    mb = raw / (1024 * 1024) if sys.platform == "darwin" else raw / 1024
    assert mb < MEMORY_LIMIT_MB + WINDOW_OVERHEAD_MB, f"desktop rejimda xotira {mb:.1f} MB"


def test_event_store_does_not_touch_disk_when_idle():
    """K1 — navbat bo'sh bo'lsa faylga yozilmaydi (mtime o'zgarmaydi)."""
    from mxbridge.store import EventStore
    import tempfile
    from pathlib import Path

    folder = Path(tempfile.mkdtemp())
    path = folder / "e.db"
    store = EventStore(path)
    store.push("DS-1", "1", "t", {})
    store.ack("DS-1", ["1"])
    before = path.stat().st_mtime_ns
    for _ in range(50):
        assert store.batch() == []          # faqat o'qish
        store.count()
    assert path.stat().st_mtime_ns == before, "bo'sh navbatda fayl yozildi"
    store.close()
