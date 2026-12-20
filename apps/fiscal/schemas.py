from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from apps.fiscal.models import FiscalReceiptStatus


class FiscalReceiptResponse(BaseModel):
    id: int = Field(description="Fiskal chek yozuvi id.", examples=[1])
    sale_id: int = Field(description="Chek tegishli sotuv id.", examples=[8100])
    sale_external_id: Optional[str] = Field(
        None, description="Sotuvning POS raqami (external_id); yo'q bo'lsa null.",
        examples=["S-1788933224242-4"],
    )
    fiscal_number: Optional[str] = Field(
        None,
        description="Fiskal modul bergan chek raqami; fiskalizatsiya muvaffaqiyatli bo'lguncha null.",
        examples=["FR000012345"],
    )
    qr_code: Optional[str] = Field(
        None,
        description="Fiskal chekdagi QR kod matni (soliq tekshiruv havolasi); hali yo'q bo'lsa null.",
        examples=["https://ofd.soliq.uz/check?t=EP000000000001&r=12345"],
    )
    status: FiscalReceiptStatus = Field(
        description="Fiskalizatsiya holati: NOT_REQUIRED — chek kerak emas, PENDING — kutmoqda "
        "(sotuvda shu bilan yaratiladi), SUCCESS — fiskallashtirildi, FAILED — xato.",
        examples=["PENDING"],
    )
    response: Optional[str] = Field(
        None,
        description="Fiskal API'ning oxirgi javobi (matn ko'rinishida) — diagnostika uchun; urinish "
        "bo'lmagan bo'lsa null.",
        examples=["{'success': False, 'receipt_id': 1, 'detail': 'Fiscal integration not enabled yet'}"],
    )
    attempts: int = Field(
        description="Fiskalizatsiya urinishlari soni (har /retry da +1).", examples=[1]
    )
    terminal_id: Optional[str] = Field(None, description="Fiskal modul (terminal) raqami.", examples=["UZ210317222048"])
    receipt_seq: Optional[str] = Field(None, description="Fiskal moduldagi chek tartib raqami.", examples=["2478"])
    fiscal_sign: Optional[str] = Field(None, description="Fiskal belgi (ФП).", examples=["256123630125"])
    fiscal_time: Optional[str] = Field(None, description="Fiskal vaqt, yyyyMMddHHmmss.", examples=["20260305235115"])
    created_at: datetime = Field(
        description="Chek yozuvi yaratilgan vaqt (server).", examples=["2026-09-09T12:30:00"]
    )

    model_config = ConfigDict(from_attributes=True)


class FiscalReceiptBrief(BaseModel):
    """Sotuv javobidagi fiskal chek — kassa chekni qayta chop etganda shu bosiladi."""
    status: FiscalReceiptStatus = Field(examples=["SUCCESS"])
    fiscal_number: Optional[str] = Field(None, examples=["2478"])
    terminal_id: Optional[str] = Field(None, examples=["UZ210317222048"])
    receipt_seq: Optional[str] = Field(None, examples=["2478"])
    fiscal_sign: Optional[str] = Field(None, examples=["256123630125"])
    fiscal_time: Optional[str] = Field(None, examples=["20260305235115"])
    qr_code: Optional[str] = Field(None, examples=["https://ofd.soliq.uz/check?t=UZ210317222048&r=2478&c=20260305235115&s=256123630125"])
    response: Optional[str] = Field(
        None,
        description="Modul javobi: SUCCESS'da «OK», FAILED'da rad etish sababi (masalan «…: IKPU (MXIK) kodi yo'q — "
                    "fiskal chek berilmaydi»), PENDING'da ulanish xatosi — kassa sotuvlar jurnali shu matnni ko'rsatadi.",
        examples=["OK"],
    )

    model_config = ConfigDict(from_attributes=True)


class FiscalResultIn(BaseModel):
    """Kassa fiskal modulining natijasi (`PUT /fiscal/sales/{external_id}` va
    `PUT /fiscal/returns/{external_id}`). Kassa chekni E-POS Communicator orqali
    fiskallashtirgach javobni shu yerga yozadi; muvaffaqiyatsiz bo'lsa — sababini."""
    status: FiscalReceiptStatus = Field(description="SUCCESS — fiskallashtirildi (sotuv fiscal_status → DONE), FAILED (→ FAILED), PENDING (→ PENDING, keyin qayta uriniladi).", examples=["SUCCESS"])
    terminal_id: Optional[str] = Field(None, examples=["UZ210317222048"])
    receipt_seq: Optional[str] = Field(None, description="Fiskal moduldagi chek raqami.", examples=["2478"])
    fiscal_sign: Optional[str] = Field(None, examples=["256123630125"])
    fiscal_time: Optional[str] = Field(None, description="yyyyMMddHHmmss", examples=["20260305235115"])
    qr_code: Optional[str] = Field(None, description="OFD tekshiruv havolasi (chekdagi QR).", examples=["https://ofd.soliq.uz/check?t=UZ210317222048&r=2478&c=20260305235115&s=256123630125"])
    response: Optional[str] = Field(None, description="Modul javobi yoki xato matni (diagnostika).", examples=["OK"])
    attempts: Optional[int] = Field(None, description="Kassadagi urinishlar soni (berilsa yoziladi).", examples=[1])

    model_config = ConfigDict(json_schema_extra={"examples": [{
        "status": "SUCCESS", "terminal_id": "UZ210317222048", "receipt_seq": "2478",
        "fiscal_sign": "256123630125", "fiscal_time": "20260305235115",
        "qr_code": "https://ofd.soliq.uz/check?t=UZ210317222048&r=2478&c=20260305235115&s=256123630125",
        "response": "OK", "attempts": 1}]})


class ReturnFiscalResponse(BaseModel):
    """Qaytarish chekining fiskal holati."""
    return_id: int = Field(examples=[301])
    external_id: str = Field(examples=["R-dev1-1758100000000-1"])
    fiscal_status: str = Field(examples=["DONE"])
    fiscal_number: Optional[str] = Field(None, examples=["2479"])
    terminal_id: Optional[str] = Field(None)
    fiscal_sign: Optional[str] = Field(None)
    fiscal_time: Optional[str] = Field(None)
    qr_code: Optional[str] = Field(None)


class FiscalReceiptManualUpdate(BaseModel):
    """Qo'lda holat kiritish (ADMIN/MANAGER) — masalan kassaning fiskal moduli chekni o'zi bergan bo'lsa.
    Faqat yuborilgan maydonlar o'zgaradi; status SUCCESS → sotuvning fiscal_status DONE,
    FAILED → FAILED."""

    fiscal_number: Optional[str] = Field(
        None, description="Fiskal modul bergan chek raqami; berilmasa o'zgarmaydi.",
        examples=["FR000012345"],
    )
    qr_code: Optional[str] = Field(
        None, description="Chekdagi QR kod matni (havola); berilmasa o'zgarmaydi.",
        examples=["https://ofd.soliq.uz/check?t=EP000000000001&r=12345"],
    )
    status: Optional[FiscalReceiptStatus] = Field(
        None,
        description="Yangi holat: NOT_REQUIRED, PENDING, SUCCESS (sotuv fiscal_status → DONE), "
        "FAILED (sotuv fiscal_status → FAILED). Berilmasa o'zgarmaydi.",
        examples=["SUCCESS"],
    )
    response: Optional[str] = Field(
        None, description="Fiskal modul javobi / izoh (matn); berilmasa o'zgarmaydi.",
        examples=["Chek kassaning fiskal modulida chiqarildi"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "fiscal_number": "FR000012345",
                    "qr_code": "https://ofd.soliq.uz/check?t=EP000000000001&r=12345",
                    "status": "SUCCESS",
                    "response": "Chek kassaning fiskal modulida chiqarildi",
                }
            ]
        }
    )


class OriginalReceipt(BaseModel):
    """Asl sotuv chekining fiskal rekvizitlari — qaytarish chekida modulning `refundInfo`si."""
    terminal_id: Optional[str] = Field(None, examples=["UZ210317222048"])
    receipt_seq: Optional[str] = Field(None, examples=["2478"])
    fiscal_time: Optional[str] = Field(None, examples=["20260305235115"])
    fiscal_sign: Optional[str] = Field(None, examples=["256123630125"])


class PendingReturnLine(BaseModel):
    product_id: int = Field(examples=[101])
    name: str = Field(examples=["NON"])
    quantity: float = Field(examples=[1])
    price: float = Field(examples=[3000])
    amount: float = Field(examples=[3000])
    bundle: Optional[dict] = Field(
        None, description="Qator — to'plam (sovg'a to'plami) bo'lsa sotuvdagi tarkib surati (`sale_items.bundle`): kassa "
                          "fiskal qaytarish chekini ichidagi tovarlar bo'yicha yozadi. Oddiy qatorda null.", examples=[None])


class PendingReturnOut(BaseModel):
    """Kassa uchun: fiskal qaytarish cheki hali kutilayotgan (PENDING) qaytarish — modulga
    `refund` yuborish uchun kerak bo'lgan hamma narsa: asl chek rekvizitlari, qatorlar,
    naqd/karta, markirovka kodlari. Admin panelda rad etilgan qaytarish «qayta yuborishga»
    qaytarilsa shu ro'yxatga tushadi."""
    external_id: str = Field(examples=["R-dev1-1758100000000-1"])
    sale_external_id: Optional[str] = Field(None, examples=["S-dev1-1758100000000-1"])
    sale_receipt: Optional[OriginalReceipt] = Field(None, description="Asl sotuv cheki fiskallashtirilgan bo'lsa; bo'lmasa null — modul bunday qaytarishni bermaydi.")
    items: list[PendingReturnLine] = Field([])
    cash: float = Field(0, description="Naqd qaytarilgan summa (so'm).")
    card: float = Field(0, description="Karta/o'tkazma bilan qaytarilgan summa (so'm).")
    marking_codes: list[str] = Field([], description="Shu sotuvning RETURNED holatidagi markirovka kodlari — kassa tovar GTIN'i bo'yicha qatorlarga taqsimlaydi.")


class FiscalEventIn(BaseModel):
    """Kassa fiskal jurnalining bitta MUAMMOLI yozuvi (`POST /fiscal/events`). Uzun matn serverda kesiladi — rad etilmaydi."""
    key: str = Field(description="Yozuvning kassa bergan kaliti (qurilma + jurnal qatori + vaqt) — qayta kelsa yangilanadi.",
                     examples=["8f1c…:412:1764050000000"])
    at: datetime = Field(description="Almashinuv vaqti (kassa soati).", examples=["2026-11-25T10:15:42"])
    method: str = Field("", description="Communicator amali: fastSale, refund, openZreport …", examples=["fastSale"])
    external_id: Optional[str] = Field(None, description="Sotuv yoki qaytarish raqami (bo'lsa).", examples=["S-1788933224242-4"])
    outcome: str = Field(description="UNREACHABLE — modul javob bermadi, REFUSED — rad etdi, NOT_SENT — kassa yubormadi.",
                         examples=["UNREACHABLE"])
    status: Optional[str] = Field(None, description="Chekning shu almashinuvdan keyingi holati: PENDING / FAILED / NOT_REQUIRED.",
                                  examples=["PENDING"])
    error: Optional[str] = Field(None, description="Modulning (yoki kassaning) o'z so'zlari.", examples=["Communicator javob bermadi"])
    note: Optional[str] = Field(None, description="Qo'shimcha izoh (chekka kirmagan qatorlar, smena ochildi …).")
    duration_ms: int = Field(0, description="Almashinuv qancha davom etgani, ms.", examples=[25012])
    amount: float = Field(0, description="Chek summasi, so'm.", examples=[48000])
    request: Optional[str] = Field(None, description="Modulga ketgan so'rov (token niqoblangan).")
    response: Optional[str] = Field(None, description="Modul javobi.")


class FiscalLinkIn(BaseModel):
    """Kassaning fiskal modul (E-POS Communicator) bilan aloqa holati."""
    state: str = Field("unknown", description="ok — modul javob beryapti, down — javob yo'q, unknown — hali almashinuv bo'lmagan.",
                       examples=["down"])
    message: Optional[str] = Field(None, description="Aloqa xatosi (down bo'lsa).", examples=["Connection refused"])
    at: Optional[datetime] = Field(None, description="Oxirgi almashinuv vaqti (kassa soati).")
    down_since: Optional[datetime] = Field(None, description="Qachondan beri javob yo'q (kassa soati).")
    pending: int = Field(0, description="Modulni kutayotgan cheklar soni.", examples=[3])
    last_problem: Optional[str] = Field(None, description="Oxirgi rad javobi (keyingi imzolangan chekkacha).")
    address: Optional[str] = Field(None, description="Communicator manzili (tokensiz).", examples=["http://127.0.0.1:8347"])


class FiscalEventsIn(BaseModel):
    """Kassa → server: E-POS muammolari va aloqa holati. Fonda yuboriladi, sotuvni kutdirmaydi."""
    device_uuid: str = Field(description="Qurilma identifikatori (`/devices/checkin` dagi bilan bir xil).")
    device_name: Optional[str] = Field(None, examples=["KASSA-1"])
    app_version: Optional[str] = Field(None, examples=["1.6.6"])
    link: Optional[FiscalLinkIn] = None
    events: list[FiscalEventIn] = Field(default_factory=list, description="Ko'pi bilan 200 ta; ortig'i keyingi so'rovda.")


class FiscalEventsOut(BaseModel):
    saved: int = Field(description="Qabul qilingan yozuvlar soni.", examples=[2])
    keys: list[str] = Field(description="Qabul qilingan kalitlar — kassa ularni yuborilgan deb belgilaydi.")
