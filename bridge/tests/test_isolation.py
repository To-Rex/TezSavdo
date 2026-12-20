"""Ko'prik backendga ZARRACHA ta'sir qilmasligi kerak (egasining talabi).

Bu testlar repo darajasida tekshiradi: ko'prik backendning modullarini import qilmaydi,
backend esa ko'prikni import qilmaydi, deploy filtri bor.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent        # repo ildizi
BRIDGE = ROOT / "bridge"


def bridge_sources() -> list[Path]:
    return [p for p in BRIDGE.rglob("*.py") if ".venv" not in p.parts]


def test_bridge_never_imports_backend_modules():
    """`import app`, `from apps...`, `config.*` — ko'prikda bo'lmasin."""
    forbidden = {"app", "apps", "config", "migrations", "tests"}
    offenders = []
    for path in bridge_sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module]
            for name in names:
                top = name.split(".")[0]
                if top in forbidden:
                    offenders.append(f"{path.relative_to(ROOT)}: {name}")
    assert offenders == [], offenders


def test_bridge_has_its_own_project_file():
    """O'z `pyproject.toml` — backendning bog'liqliklariga qo'shilmaydi."""
    assert (BRIDGE / "pyproject.toml").is_file()
    text = (BRIDGE / "pyproject.toml").read_text(encoding="utf-8")
    assert 'name = "mxbridge"' in text
    root = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "mxbridge" not in root                  # ildiz loyihasida ko'prik yo'q


def test_backend_never_imports_the_bridge():
    """Backend kodi `bridge/` loyihasini import qilmaydi — faqat HTTP/WSS orqali gaplashadi.

    Diqqat: backendning O'Z modullari `apps/fitness/bridge_*.py` deb ataladi (bu ko'prikning
    server tomoni) — ular taqiqlanmaydi. Taqiq faqat `mxbridge` paketi va `bridge/` papkasiga.
    """
    offenders = []
    for path in (ROOT / "apps").rglob("*.py"):
        text = path.read_text(encoding="utf-8", errors="ignore")
        for needle in ("import mxbridge", "from mxbridge", "from bridge.mxbridge"):
            if needle in text:
                offenders.append(f"{path.relative_to(ROOT)}: {needle}")
    assert offenders == [], offenders


def test_bridge_is_not_in_the_docker_image():
    """`.dockerignore` va `Dockerfile` ko'prikni obrazga qo'shmaydi."""
    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    assert "bridge" in dockerignore
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "bridge/" not in dockerfile


def test_deploy_workflow_skips_bridge_only_changes():
    """Faqat `bridge/**` o'zgarsa backend deploy ishlamaydi."""
    workflow = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    assert "paths-ignore" in workflow
    assert "bridge/**" in workflow


def test_bridge_tests_do_not_touch_the_network():
    """Testlar tashqi tarmoqqa chiqmasligi kerak (K36, K37)."""
    forbidden = ("requests.get(", "requests.post(", "httpx.get(", "httpx.post(", "socket.create_connection")
    offenders = []
    for path in (BRIDGE / "tests").rglob("test_*.py"):
        text = path.read_text(encoding="utf-8")
        for needle in forbidden:
            if needle in text and "MockTransport" not in text:
                offenders.append(f"{path.name}: {needle}")
    assert offenders == [], offenders
