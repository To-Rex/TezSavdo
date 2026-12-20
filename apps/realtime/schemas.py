from typing import Any

from pydantic import BaseModel, Field


class RealtimeEventsResponse(BaseModel):
    """GET /api/v1/realtime/events — jonli ulanishsiz (so'rov bilan) hodisalarni olish."""

    cursor: str = Field(description="Keyingi so'rovda `since` sifatida yuboriladigan belgi.", examples=["1726480000000-0"])
    events: list[dict[str, Any]] = Field(
        description="Hodisalar (eskidan yangiga). `type`: changed (tovar/narx/shtrix-kod/qoldiq/mijoz/kassa/aksiya id'lari), label_request (kassadan ro'yxat: id, status, branch_id), no_barcode (1C navbati: added, updated, branch_ids), "
                    "station (sotuv nuqtasi holati), stations (nuqtalar ro'yxati o'zgardi).",
        examples=[[{"id": "1726480000000-0", "type": "changed", "products": [12], "stocks": [12], "at": "2026-09-16T12:00:00"}]],
    )
