"""Sozlama: shifrlash, atomar yozish, parol faylga ochiq tushmasligi (K10)."""
from __future__ import annotations

import json
import os

from mxbridge.config import ConfigStore, Settings, TerminalConfig, protect, unprotect


def test_secrets_are_not_written_in_plain_text(tmp_path):
    """K10 — parol / kalit / sir faylda ochiq turmaydi."""
    path = tmp_path / "config.json"
    settings = Settings(enroll_secret="sir-123", work_key="mxfb_live_secret",
                        terminals=[TerminalConfig(serial="DS-1", password="parol-456")])
    ConfigStore(path).save(settings)
    raw = path.read_text(encoding="utf-8")
    assert "sir-123" not in raw
    assert "mxfb_live_secret" not in raw
    assert "parol-456" not in raw
    # lekin qayta o'qilganda hammasi joyida
    back = ConfigStore(path).load()
    assert (back.enroll_secret, back.work_key, back.terminals[0].password) == (
        "sir-123", "mxfb_live_secret", "parol-456")


def test_protect_unprotect_roundtrip():
    for value in ("", "a", "sk-очень-длинный-ключ-1234567890", "line\nbreak"):
        assert unprotect(protect(value)) == value


def test_corrupted_secret_does_not_crash():
    assert unprotect("dpapi:not-base64!!!") == ""
    assert unprotect("nonsense") == ""


def test_file_permissions_are_private(tmp_path):
    path = tmp_path / "config.json"
    ConfigStore(path).save(Settings(work_key="mxfb_live_x"))
    mode = os.stat(path).st_mode & 0o777
    assert mode == 0o600, f"ruxsat juda ochiq: {oct(mode)}"


def test_atomic_write_leaves_no_temp_file(tmp_path):
    path = tmp_path / "config.json"
    store = ConfigStore(path)
    store.save(Settings(work_key="a"))
    store.save(Settings(work_key="b"))
    assert not (tmp_path / "config.tmp").exists()
    assert json.loads(path.read_text())["work_key"]          # shifrlangan qiymat bor


def test_missing_file_returns_defaults(tmp_path):
    settings = ConfigStore(tmp_path / "nope.json").load()
    assert settings.server_url == "https://market.mxsoft.uz"
    assert settings.terminals == []
    assert settings.work_key == ""


def test_broken_file_returns_defaults(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{not json", encoding="utf-8")
    assert ConfigStore(path).load().server_url == "https://market.mxsoft.uz"


def test_unknown_keys_are_ignored(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"server_url": "https://x.local", "future_field": 1, "schema": 2}),
                    encoding="utf-8")
    settings = ConfigStore(path).load()
    assert settings.server_url == "https://x.local"
    assert settings.schema == 2


def test_terminal_lookup_by_serial():
    settings = Settings(terminals=[TerminalConfig(serial="DS-1", host="1.1.1.1"),
                                   TerminalConfig(serial="DS-2", host="2.2.2.2")])
    assert settings.terminal("DS-2").host == "2.2.2.2"
    assert settings.terminal("DS-9") is None


def test_terminal_out_never_includes_the_password():
    terminal = TerminalConfig(serial="DS-1", username="admin", password="topsecret")
    out = terminal.out()
    assert "password" not in out
    assert out["has_password"] is True
    assert "topsecret" not in json.dumps(out)


def test_base_url_uses_host_and_port():
    assert TerminalConfig(host="192.168.1.64").base_url() == "http://192.168.1.64:80"
    assert TerminalConfig(host="10.0.0.5", port=8080).base_url() == "http://10.0.0.5:8080"
