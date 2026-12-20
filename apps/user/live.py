"""Xodim huquqi o'zgardi — kassaga jonli xabar.

Admin panel yoki menejer (kassa) kassirning huquqini (sotish `can_sell`, chegirma `can_discount`, asosiy kassir
`is_main_cashier`) o'zgartirsa, kompaniya oqimiga `{"type": "user", "user_id": N}` yoziladi. Kassa o'z hisobi
haqidagi xabarni olsa profilini qayta o'qiydi — huquq dastur qayta ochilishini kutmaydi. Xabarda faqat id: huquq
qiymati profildan (token bilan) olinadi. Xato — jim (huquq baribir keyingi profil yangilanishida yetib boradi).
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Optional

log = logging.getLogger(__name__)


async def announce_rights(tenant_id: Optional[int], user_id: Optional[int]) -> None:
    if user_id is None:
        return
    try:
        from apps.realtime.bus import publish
        await publish(tenant_id, {"type": "user", "user_id": int(user_id), "at": datetime.now().isoformat(timespec="seconds")})
    except Exception as e:  # noqa: BLE001 — jonli xabar ixtiyoriy
        log.warning("user rights event: %s", str(e)[:200])
