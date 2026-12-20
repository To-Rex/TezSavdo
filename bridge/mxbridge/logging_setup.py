"""Jurnal sozlamasi (K33): aylanadigan fayl, parol / kalit / rasm yozilmaydi.

5 MB × 3 fayl. A'zo ismi o'rniga raqami yoziladi (xodim raqami allaqachon raqam).
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys

from .config import app_dir

MAX_BYTES = 5 * 1024 * 1024
BACKUPS = 3
FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


class RedactFilter(logging.Filter):
    """Maxfiy qiymatlar jurnalga tushmasin (K10, K33).

    Parol / kalit / sir hech qachon log qilinmasligi kerak — lekin himoya sifatida bu yerda
    baribir niqoblanadi (kod xato bilan yozib qo'ysa ham).
    """

    SECRETS = ("password", "secret", "work_key", "mxfb_live_", "authorization")

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001
            return True
        lowered = message.lower()
        if any(marker in lowered for marker in self.SECRETS) and "***" not in message:
            record.msg = _mask(message)
            record.args = ()
        return True


def _mask(message: str) -> str:
    """`password=abc` / `Bearer xyz` kabi qiymatlarni yashiradi."""
    import re

    out = re.sub(r"(?i)(password|secret|work_key)\s*[=:]\s*\S+", r"\1=***", message)
    out = re.sub(r"(?i)bearer\s+\S+", "Bearer ***", out)
    out = re.sub(r"mxfb_live_\S+", "mxfb_live_***", out)
    return out


def setup_logging(level: int = logging.INFO) -> None:
    """Fayl + (konsolda) stdout. `--run` bo'lsa konsolga ham yozadi."""
    folder = app_dir()
    folder.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(level)
    # takroriy chaqiruvda ikki marta yozilmasin
    for handler in list(root.handlers):
        root.removeHandler(handler)

    redact = RedactFilter()
    file_handler = logging.handlers.RotatingFileHandler(
        folder / "mxbridge.log", maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter(FORMAT))
    file_handler.addFilter(redact)
    root.addHandler(file_handler)

    if (sys.stdout is not None and sys.stdout.isatty()) or os.environ.get("MXBRIDGE_CONSOLE"):
        console = logging.StreamHandler(sys.stdout or sys.__stdout__)
        console.setFormatter(logging.Formatter(FORMAT))
        console.addFilter(redact)
        root.addHandler(console)

    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
