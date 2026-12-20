"""`conftest.py` — soxta server fixture, tashqi tarmoq yo'q."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fake_server import FakeServer  # noqa: E402


@pytest.fixture()
def fake_server() -> FakeServer:
    return FakeServer()
