"""Mahalliy JSON fayllar bilan thread-safe o'qish/yozish yordamchisi."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any


class JsonDB:
    """JSON ro'yxatlarni fayl bo'yicha qulf (lock) bilan o'qish va yozish."""

    _locks: dict[str, threading.Lock] = {}
    _global_lock = threading.Lock()

    @classmethod
    def _get_lock(cls, file_path: Path) -> threading.Lock:
        key = str(file_path)
        with cls._global_lock:
            if key not in cls._locks:
                cls._locks[key] = threading.Lock()
            return cls._locks[key]

    @classmethod
    def read(cls, file_path: Path) -> list[dict[str, Any]]:
        """JSON ro'yxatni o'qiydi; fayl yo'q yoki buzilgan bo'lsa bo'sh ro'yxat."""
        lock = cls._get_lock(file_path)
        with lock:
            if not file_path.exists():
                return []
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return data if isinstance(data, list) else []
            except (json.JSONDecodeError, ValueError):
                return []

    @classmethod
    def write(cls, file_path: Path, data: list[dict[str, Any]]) -> None:
        """JSON ro'yxatni diskka yozadi (papka bo'lmasa yaratadi)."""
        lock = cls._get_lock(file_path)
        with lock:
            file_path.parent.mkdir(parents=True, exist_ok=True)
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
