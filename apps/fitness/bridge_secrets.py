"""Terminal paroli — faqat jarayon xotirasida, bir marta (Q6, B63).

Egasining qarori: parol saytda yoziladi, server orqali ko'prikka **bir marta** o'tadi va serverda
SAQLANMAYDI — bazada ham, jurnalda ham yo'q. Shuning uchun `CONFIGURE_TERMINAL` buyrug'ining
`payload` ida parol yo'q (faqat `has_password` belgisi); parolning o'zi shu yerda, buyruq raqami
bilan, qisqa muddat turadi va ko'prikka jo'natilgan zahoti o'chadi.

Cheklov: sayt so'rovi va ko'prik ulanishi bitta jarayonda bo'lishi kerak (standart
`WEB_CONCURRENCY=1`, docs/DEPLOY.md). Ko'prik muddat ichida olmasa (aloqada emas yoki boshqa
jarayonda) — buyruq «parol yetkazilmadi» xatosi bilan tugaydi va administrator qayta yozadi.
Parol hech qachon diskka tushmaydi.
"""
from __future__ import annotations

import threading
import time

#: parol shuncha soniya kutadi — buyruq muddati bilan bir xil
TTL = 120.0

_lock = threading.Lock()
_store: dict[str, tuple[float, str]] = {}


def put(request_id: str, password: str, *, ttl: float = TTL) -> None:
    """Buyruq uchun parolni xotiraga qo'yadi (eskilarini tozalab)."""
    now = time.monotonic()
    with _lock:
        for key in [k for k, (until, _) in _store.items() if until < now]:
            _store.pop(key, None)
        _store[str(request_id)] = (now + ttl, password)


def take(request_id: str) -> str | None:
    """Parolni bir marta oladi va o'chiradi. Muddati o'tgan / yo'q — `None`."""
    with _lock:
        item = _store.pop(str(request_id), None)
    if item is None:
        return None
    until, password = item
    return password if until >= time.monotonic() else None


def has(request_id: str) -> bool:
    with _lock:
        item = _store.get(str(request_id))
    return item is not None and item[0] >= time.monotonic()


def drop(request_id: str) -> None:
    with _lock:
        _store.pop(str(request_id), None)
