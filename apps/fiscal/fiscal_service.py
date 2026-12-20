"""Fiskalizatsiya integratsiyasi — keyingi bosqichda ulanadi.

fiscal_receipts jadvali va statuslar hozirdanoq yuritiladi (TZ 22-bo'lim:
"Фискал API ишламаса ҳам операцияни назорат қилиш учун статус сақланади").
Haqiqiy fiskal API chaqiruvi shu servisga qo'shiladi.
"""

from apps.fiscal.models import FiscalReceipt


class FiscalService:
    def __init__(self, base_url: str | None = None, token: str | None = None):
        self.base_url = base_url
        self.token = token

    async def fiscalize(self, receipt: FiscalReceipt) -> dict:
        """Chekni fiskalizatsiya qilish. Hozircha stub."""
        return {
            "success": False,
            "receipt_id": receipt.id,
            "detail": "Fiscal integration not enabled yet",
        }
