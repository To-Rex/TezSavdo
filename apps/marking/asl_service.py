"""ASL Belgisi (markirovka) integratsiyasi — keyingi bosqichda ulanadi.

Kod bazasi hozirdanoq shu interfeys orqali ishlaydi: marking_codes jadvali
va holatlar to'liq yuritiladi, ASL API chaqiruvi esa shu yerga qo'shiladi.
Company.asl_belgi_token maydoni token uchun allaqachon mavjud.
"""

from apps.marking.models import MarkingCode


class ASLBelgisiService:
    def __init__(self, token: str | None = None, base_url: str | None = None):
        self.token = token
        self.base_url = base_url

    async def check_code(self, code: str) -> dict:
        """Kodni ASL Belgisida tekshirish. Hozircha stub."""
        return {"code": code, "checked": False, "detail": "ASL integration not enabled yet"}

    async def send_sale(self, marking_codes: list[MarkingCode]) -> dict:
        """Sotilgan kodlarni ASL Belgisiga yuborish. Hozircha stub."""
        return {
            "sent": False,
            "count": len(marking_codes),
            "detail": "ASL integration not enabled yet",
        }
