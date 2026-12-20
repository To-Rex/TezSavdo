from datetime import date, datetime
from decimal import Decimal
from typing import ClassVar, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from apps.fiscal.schemas import FiscalReceiptBrief
from apps.sale.models import FiscalStatus, PaymentStatus, PaymentType, SaleStatus, normalize_cashbox_type


# ---------- Cashbox ----------
def _cashbox_currency(value) -> str | None:
    """Kassa valyutasi kiritmasi: bo'sh / UZS → None (so'm); noto'g'ri kod → ValueError (422)."""
    from apps.currency import money
    code = money.normalize(value)          # CurrencyError — ValueError
    return None if code == money.BASE else code


# Valyuta maydonlari (docs/MULTI_CURRENCY.md) — hammasi ixtiyoriy: yubormagan kassa uchun hech narsa o'zgarmaydi.
_CUR_NOTE = "Valyutada savdo (docs/MULTI_CURRENCY.md); so'mdagi sotuvda yuborilmaydi."


class CashboxBase(BaseModel):
    """Kassa — pul tushadigan joy (naqd kassa, terminal, Click va h.k.); filialga biriktiriladi."""

    name: str = Field(
        description="Kassa nomi; admin panel, hisobotlar va kassa dasturida ko'rinadi.",
        examples=["Kassa 1"],
    )
    external_id: Optional[str] = Field(
        None,
        description="1C'dagi kassa kodi (tashqi id), ≤100 belgi, tizim bo'ylab unikal. Sotuv/qaytarish 1C'ga cashbox_external_id sifatida shu kod bilan qaytadi. Berilmasa — 1C bilan bog'lanmagan kassa (null).",
        examples=["K-01"],
    )
    branch_id: Optional[int] = Field(
        None,
        description="Filial id (GET /api/v1/branches/). Faqat o'z kompaniyasi filiali — begona filial 404. Berilmasa (null) — filialsiz kassa: hamma filial uchun ochiq. 0 degan filial yo'q.",
        examples=[5],
    )
    device_id: Optional[int] = Field(
        None,
        description="Kassaga biriktirilgan POS qurilma id (GET /api/v1/devices/). Berilmasa — qurilmasiz kassa.",
        examples=[3],
    )
    is_active: bool = Field(
        True,
        description="Kassa ishlayaptimi. false — vaqtincha o'chirilgan (ro'yxatda is_active filtri bilan ajratiladi). Berilmasa true.",
        examples=[True],
    )
    sort_order: int = Field(
        0,
        ge=0,
        description="Ro'yxatdagi o'rni (0 — birinchi). GET /cashboxes/ shu bo'yicha, teng bo'lsa id bo'yicha tartiblanadi; kassa dasturi to'lov maydonlarini shu tartibda ko'rsatadi. Butun ro'yxatni bir yo'la joylash uchun POST /cashboxes/reorder. Berilmasa 0.",
        examples=[0],
    )
    type: Optional[str] = Field(
        None,
        description=(
            "To'lov hisobi turi — pul qanday kanaldan tushadi: CASH (naqd), CARD (terminal/karta), TRANSFER (o'tkazma: "
            "Click, Payme, hisob raqam), OTHER. Smena/X hisobotidagi `by_cashbox[].type` bilan bir xil lug'at. "
            "null — tur belgilanmagan (eski/legacy kassa): klient nomidan taxmin qilmasin, admin panelda belgilash kerak. "
            "Boshqa qiymat — 422."
        ),
        examples=["CASH"],
    )
    currency: Optional[str] = Field(
        None,
        description="Kassa valyutasi (USD, EUR …) — shu valyutadagi pul uchun kassa (valyutada savdo yoqilgan filialda "
                    "kassa dasturi valyutadagi to'lovga shu kassani taklif qiladi). null / bo'sh / UZS — belgilanmagan "
                    "(so'm, avvalgidek). Noto'g'ri kod — 422.",
        examples=[None],
    )

    @field_validator("type", mode="before")
    @classmethod
    def _norm_type(cls, v):
        return normalize_cashbox_type(v)

    @field_validator("currency", mode="before")
    @classmethod
    def _norm_currency(cls, v):
        return _cashbox_currency(v)


class CashboxCreate(CashboxBase):
    """Yangi kassa (POST /api/v1/cashboxes/). Huquq: SUPERADMIN, ADMIN, MANAGER."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Kassa 1",
                    "external_id": "K-01",
                    "branch_id": 5,
                    "device_id": 3,
                    "is_active": True,
                }
            ]
        }
    )


class CashboxUpdate(BaseModel):
    """Kassani tahrirlash (PUT /api/v1/cashboxes/{id}). Faqat yuborilgan maydonlar o'zgaradi."""

    name: Optional[str] = Field(
        None,
        description="Yangi kassa nomi. Berilmasa o'zgarmaydi.",
        examples=["Kassa 1"],
    )
    external_id: Optional[str] = Field(
        None,
        description="1C'dagi kassa kodi (≤100 belgi, unikal). Berilmasa o'zgarmaydi.",
        examples=["K-01"],
    )
    branch_id: Optional[int] = Field(
        None,
        description="Filial id (GET /api/v1/branches/); faqat o'z kompaniyasi filiali, aks holda 404. null yuborilsa kassa filialsiz bo'ladi. Berilmasa o'zgarmaydi.",
        examples=[5],
    )
    device_id: Optional[int] = Field(
        None,
        description="POS qurilma id (GET /api/v1/devices/). Berilmasa o'zgarmaydi.",
        examples=[3],
    )
    is_active: Optional[bool] = Field(
        None,
        description="true — kassani yoqish, false — o'chirish. Berilmasa o'zgarmaydi.",
        examples=[True],
    )
    sort_order: Optional[int] = Field(
        None,
        ge=0,
        description="Ro'yxatdagi o'rni (0 — birinchi). Berilmasa o'zgarmaydi. Bir nechtasini bir yo'la joylash uchun POST /cashboxes/reorder qulayroq.",
        examples=[0],
    )
    type: Optional[str] = Field(
        None,
        description="To'lov hisobi turi: CASH, CARD, TRANSFER, OTHER. Berilmasa o'zgarmaydi; bo'sh matn — tur olib tashlanadi (null).",
        examples=["CARD"],
    )
    currency: Optional[str] = Field(
        None,
        description="Kassa valyutasi (USD, EUR …). Berilmasa o'zgarmaydi; bo'sh matn yoki UZS — olib tashlanadi (null, so'm).",
        examples=["USD"],
    )

    @field_validator("type", mode="before")
    @classmethod
    def _norm_type(cls, v):
        return normalize_cashbox_type(v)

    @field_validator("currency", mode="before")
    @classmethod
    def _norm_currency(cls, v):
        return _cashbox_currency(v)

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Kassa 1",
                    "external_id": "K-01",
                    "branch_id": 5,
                    "device_id": 3,
                    "is_active": True,
                }
            ]
        }
    )


class CashboxReorder(BaseModel):
    """Kassalar tartibi (POST /api/v1/cashboxes/reorder). Huquq: SUPERADMIN, ADMIN, MANAGER.

    ids — kassalar kerakli tartibda (birinchi element birinchi o'rin). Ro'yxatda
    bo'lmagan, lekin ko'rinadigan kassalar avvalgi tartibda oxiriga qo'shiladi.
    Begona yoki yo'q id → 400. Javob — yangi tartibdagi to'liq ro'yxat."""

    ids: list[int] = Field(
        min_length=1,
        description="Kassa id lari kerakli tartibda; takrorlangani bir marta hisoblanadi.",
        examples=[[3, 1, 2]],
    )

    model_config = ConfigDict(json_schema_extra={"examples": [{"ids": [3, 1, 2]}]})


class CashboxResponse(CashboxBase):
    """Kassa yozuvi (javob) — ichki id yonida filialning 1C kodi."""

    id: int = Field(description="Kassaning TezSavdo ichki id si.", examples=[1])
    branch_external_id: Optional[str] = Field(
        None,
        description="Kassa filialining 1C kodi (branches.external_id); filialsiz yoki kod biriktirilmagan bo'lsa null. Server to'ldiradi.",
        examples=["1"],
    )
    created_at: datetime = Field(
        description="Yaratilgan vaqt (server vaqti).",
        examples=["2026-09-09T12:30:00"],
    )

    model_config = ConfigDict(from_attributes=True)


# ---------- Sale ----------
class SaleItemCreate(BaseModel):
    """Sotuv qatori — bitta tovar."""

    product_id: int = Field(
        description="Tovar id (GET /api/v1/products/). Topilmasa butun sotuv 400 PRODUCT_NOT_FOUND bilan rad etiladi.",
        examples=[1],
    )
    quantity: Decimal = Field(
        gt=0,
        description="Miqdor (0 dan katta); tarozili tovarda kasrli, 3 xonagacha (kg). Ombordan shuncha yechiladi.",
        examples=[1.5],
    )
    price: Decimal = Field(
        ge=0,
        description="Bir birlik sotuv narxi (so'm), chegirmasiz. 0 — narx yuklanmagan hisoblanadi va butun sotuv rad etiladi.",
        examples=[50000],
    )
    discount: Decimal = Field(
        Decimal("0"),
        description="Shu qatorga berilgan chegirma summasi (so'm), aksiya va kassir chegirmasi birga. Berilmasa 0.",
        examples=[0],
    )
    amount: Decimal = Field(
        ge=0,
        description="Qator summasi (so'm), odatda quantity × price. Server tekshiradi: Σ items[].amount − discount_amount = total_amount (±0.01), aks holda 400 TOTAL_MISMATCH.",
        examples=[75000],
    )
    promotion_id: Optional[int] = Field(
        None, description="Qatorga qo'llangan aksiya id (GET /api/v1/promotions/); aksiyasiz qatorda berilmaydi. Faqat ma'lumot — 1C ga qaytadi.",
        examples=[None],
    )
    promotion_name: Optional[str] = Field(
        None, max_length=200, description="Aksiya nomi / chekdagi matni (masalan «Ichimlik 2+1»).", examples=[None],
    )
    promo_discount: Decimal = Field(
        Decimal("0"), ge=0, description="discount ning aksiyadan kelgan qismi (so'm); qolgani kassir chegirmasi. Berilmasa 0.",
        examples=[0],
    )
    price_cur: Optional[Decimal] = Field(
        None, ge=0, description="Bir birlik narxi SOTUV VALYUTASIDA (valyutadagi sotuvda). `price` — o'sha narx so'mda. " + _CUR_NOTE,
        examples=[None],
    )
    amount_cur: Optional[Decimal] = Field(
        None, ge=0, description="Qator summasi SOTUV VALYUTASIDA (valyutadagi sotuvda). `amount` — o'sha summa so'mda. " + _CUR_NOTE,
        examples=[None],
    )
    bundle_items: Optional[list[dict]] = Field(
        None, validate_default=False,
        description="FAQAT to'plam (sovg'a to'plami) qatorida: kassa fiskal chekda to'plam narxini ichidagi tovarlarga "
        "qanday bo'lgani — `[{\"product_id\": 12, \"unit_price\": 10000, \"price\": 19047.62, \"discount\": 0}]` "
        "(`price` — shu tovarning fiskal QATOR summasi, so'm — bir dona narxi emas; `unit_price` — shu tovarning kassadagi "
        "bir dona narxi, ixtiyoriy: yuborilmasa server sotuv paytidagi do'kon narxini yozadi). Faqat ma'lumot: sotuv "
        "qatoridagi `bundle` suratiga yoziladi, boshqa kassa fiskal qaytarishni shu bo'yicha qiladi. Tarkib va ombor "
        "harakati serverdagi to'plam tarkibidan olinadi; noto'g'ri qiymat sotuvni rad etmaydi. Oddiy qatorda berilmaydi.",
        examples=[None],
    )

    @field_validator("bundle_items", mode="before")
    @classmethod
    def _bundle_items(cls, value):
        # Faqat ma'lumot: buzuq qiymat sotuvni RAD ETMAYDI (offline sotuv yo'qolmasin) — obyekt bo'lmaganlari tashlanadi
        if not isinstance(value, list):
            return None
        rows = [row for row in value if isinstance(row, dict)]
        return rows[:200] or None


class PaymentCreate(BaseModel):
    """Sotuv to'lovi qatori. Aralash to'lovda bir nechta qator (naqd + karta + nasiya)."""

    payment_type: PaymentType = Field(
        description="To'lov turi: CASH (naqd), CARD (karta/terminal), TRANSFER (o'tkazma), BONUS (mijoz kashbek bonusidan — customer_id majburiy, bonus_balance shuncha kamayadi; kompaniyada yoqilgan bo'lishi va foiz chegarasidan oshmasligi kerak, aks holda 400 BONUS_*; balans yetmasa 409 BONUS_INSUFFICIENT), DEBT (nasiya — customer_id majburiy, mijoz qarzi shuncha oshadi), OTHER.",
        examples=["CASH"],
    )
    amount: Decimal = Field(
        gt=0,
        description="Shu tur bilan to'langan summa (so'm), 0 dan katta. Yaratishda payments[] yig'indisi tekshirilmaydi; tahrirda (PATCH) total_amount ga teng bo'lishi shart.",
        examples=[50000],
    )
    # Aralash to'lovda har qator o'z kassasiga tushishi mumkin.
    # Berilmasa — sotuv kassasi ishlatiladi.
    cashbox_id: Optional[int] = Field(
        None,
        description="Pul tushgan kassa id (GET /api/v1/cashboxes/). Aralash to'lovda har qator o'z kassasiga tushishi mumkin (naqd — bir kassa, karta — boshqasi). Berilmasa — sotuvning cashbox_id si. Topilmasa 400 CASHBOX_NOT_FOUND; sotuv filialiga tegishli bo'lmasa 400 CASHBOX_BRANCH_MISMATCH.",
        examples=[1],
    )
    currency: Optional[str] = Field(
        None,
        description="Shu qator qaysi valyutada to'landi (USD, EUR …). Berilmasa — so'm (DEBT qatorida — sotuv valyutasi). "
                    "`amount` har doim so'mda; valyutadagi summa — `amount_cur`. " + _CUR_NOTE,
        examples=[None],
    )
    currency_rate: Optional[Decimal] = Field(
        None, gt=0, description="Shu qator kursi: 1 birlik valyuta necha so'm. So'mdan boshqa valyutada majburiy "
                               "(sotuv valyutasidagi DEBT qatorida berilmasa — sotuv kursi).", examples=[None],
    )
    amount_cur: Optional[Decimal] = Field(
        None, gt=0, description="To'langan summa qatorning O'Z valyutasida. Berilmasa `amount` / `currency_rate`.", examples=[None],
    )


class ChangeCreate(BaseModel):
    """Boshqa valyutada berilgan qaytim (docs/MULTI_CURRENCY.md): mijoz dollar berdi — qaytim so'mda qaytarildi.

    O'sha valyutadagi qaytim avvalgidek to'lov qatoridan ayirib yuboriladi (payments[] sof summa) — bu ro'yxat faqat
    pul BOSHQA valyutada (boshqa kassadan) qaytarilganda kerak. Server uni manfiy to'lov qatori qilib saqlaydi
    (`is_change: true`) — kassa qoldig'i har valyutada to'g'ri chiqadi."""

    amount: Decimal = Field(gt=0, description="Qaytim summasi SO'MDA (musbat son).", examples=[167050])
    currency: Optional[str] = Field(None, description="Qaytim berilgan valyuta; berilmasa — so'm.", examples=["UZS"])
    currency_rate: Optional[Decimal] = Field(None, gt=0, description="Shu valyuta kursi (so'mdan boshqa valyutada majburiy).",
                                             examples=[None])
    amount_cur: Optional[Decimal] = Field(None, gt=0, description="Qaytim summasi o'z valyutasida. Berilmasa `amount` / kurs.",
                                          examples=[None])
    cashbox_id: Optional[int] = Field(None, description="Pul chiqqan kassa id. Berilmasa — sotuv kassasi.", examples=[1])
    payment_type: PaymentType = Field(PaymentType.CASH, description="Odatda CASH (qaytim naqd beriladi).", examples=["CASH"])


class SaleCreate(BaseModel):
    """Yangi sotuv (POST /api/v1/sales/ yoki POST /api/v1/sync/pos ichidagi sales[]).

    external_id bo'yicha idempotent: o'sha kod qayta kelsa mavjud sotuv qaytadi,
    dublikat yaratilmaydi. Qoldiq ombordan yechiladi, mijozning to'lanmagan qismi
    qarz bo'lib yoziladi, sotuv 1C navbatiga CREATE bo'lib tushadi.

    Har bir qatorda `price > 0` bo'lishi shart. Narx yuklanmagan (0 yoki
    bo'sh) tovar butun sotuvni rad etadi. Joriy qoldiq miqdori ham, kirim
    tarixi ham tekshirilmaydi — narxi belgilangan tovar qoldiq 0 bo'lsa ham
    sotilaveradi.
    """

    external_id: str = Field(
        min_length=1,
        max_length=100,
        description="POS bergan unikal sotuv raqami (1–100 belgi) — idempotentlik kaliti. Qayta yuborilsa mavjud sotuv qaytadi, dublikat yaratilmaydi. 1C hujjatida saqlanadi.",
        examples=["S-1788933224242-4"],
    )
    branch_id: Optional[int] = Field(
        None,
        description="Filial id (GET /api/v1/branches/). Berilmasa — kassir tokenidagi filial avtomatik olinadi. Yuborilgan qiymat har doim ustun.",
        examples=[5],
    )
    warehouse_id: Optional[int] = Field(
        None,
        description="Qoldiq yechiladigan ombor id (GET /api/v1/warehouses/). Berilmasa — filialda (filial bo'lmasa kompaniyada) YAGONA ombor bo'lsa avtomatik olinadi; bir nechta bo'lsa taxmin qilinmaydi va qoldiq yechilmaydi.",
        examples=[4],
    )
    cashbox_id: Optional[int] = Field(
        None,
        description="Sotuv kassasi id (GET /api/v1/cashboxes/). To'lov qatori o'z kassasini ko'rsatmasa shu kassa olinadi. Sotuv filialiga tegishli bo'lishi shart (filialsiz kassa hamma uchun ochiq) — aks holda 400 CASHBOX_BRANCH_MISMATCH; topilmasa 400 CASHBOX_NOT_FOUND.",
        examples=[1],
    )
    customer_id: Optional[int] = Field(
        None,
        description="Mijoz id (GET /api/v1/customers/). Berilsa sotuv mijoz tarixiga yoziladi va to'lanmagan qismi (DEBT) qarz bo'ladi; topilmasa 400. DEBT to'lovi bo'lsa majburiy; oddiy mijozsiz sotuvda berilmaydi.",
        examples=[1],
    )
    total_amount: Decimal = Field(
        ge=0,
        description="Jami to'lanadigan summa (so'm) = Σ items[].amount − discount_amount (±0.01, aks holda 400 TOTAL_MISMATCH).",
        examples=[75000],
    )
    discount_amount: Decimal = Field(
        Decimal("0"),
        description="Sotuv bo'yicha umumiy chegirma (so'm) — aksiyalar va kassir chegirmasi birga. Berilmasa 0.",
        examples=[0],
    )
    promo_discount: Decimal = Field(
        Decimal("0"), ge=0,
        description="discount_amount ning aksiyalardan kelgan qismi (so'm) = Σ items[].promo_discount. Faqat ma'lumot; berilmasa 0.",
        examples=[0],
    )
    sold_at: Optional[datetime] = Field(
        None,
        description="POS'dagi haqiqiy sotuv vaqti (ISO 8601, server/Toshkent vaqti). Berilmasa — server qabul qilgan vaqt. Offline sotuvda yetib kelgan vaqtdan oldinroq bo'lishi normal.",
        examples=["2026-09-09T12:30:00"],
    )
    station_id: Optional[int] = Field(
        None,
        description="Sotuv nuqtasi id (GET /api/v1/stations/) — kassa dasturida tanlangan kassa stansiyasi. Hisobot uchun; 1C'ga chiqmaydi. Yo'q/nofaol/begona filial nuqtasi → 400 STATION_INVALID.",
        examples=[1],
    )
    cash_received: Decimal = Field(
        Decimal("0"),
        ge=0,
        description="Mijozdan olingan naqd (so'm) — faqat ma'lumot uchun (chekda «To'landi»). Kassa jamidan ko'p naqd olib qaytim berganda yuboradi; payments[] esa sof summani (qaytim ayirilgan) ko'rsatadi. Hisob-kitobga, qarzga, 1C'ga ta'sir qilmaydi. Berilmasa 0.",
        examples=[100000],
    )
    change_amount: Decimal = Field(
        Decimal("0"),
        ge=0,
        description="Qaytim (so'm) — mijozga qaytarilgan naqd, faqat ma'lumot uchun (chekda «Qaytim»). Hisob-kitobga ta'sir qilmaydi. Berilmasa 0.",
        examples=[10000],
    )
    debt_due_date: Optional[date] = Field(
        None,
        description="Qarz muddati (YYYY-MM-DD) — qarzga sotuvda mijoz qarzni qachon qaytarishi. Faqat qarz qolgan "
                    "sotuvda saqlanadi (to'liq to'langan sotuvda e'tiborsiz qoldiriladi). O'tgan sana rad etilmaydi — "
                    "offline sotuv kechikib kelishi mumkin. Kassa qarzga sotuvda sanani majburiy so'raydi (kompaniya "
                    "sozlamasi `debt_due_required`, standart yoqilgan), server esa sanasiz sotuvni rad etmaydi — eski "
                    "yoki offline kassaning sotuvi yo'qolmasin; berilmasa — muddatsiz.",
        examples=["2026-11-22"],
    )
    comment: Optional[str] = Field(
        None,
        description="Kassir izohi, masalan «oyligidan keyin beradi». 500 belgidan uzuni qisqartiriladi (sotuv rad "
                    "etilmaydi). Admin panelda sotuvda va mijoz tarixida ko'rinadi, 1C ga `comment` bo'lib boradi.",
        examples=["Oyligidan keyin beradi"],
    )
    currency: Optional[str] = Field(
        None,
        description="Sotuv valyutasi (USD, EUR …) — kassir savatni shu valyutaga o'tkazgan. Berilmasa — so'm. Valyutadagi "
                    "sotuvda ham `total_amount`, `price`, `amount` va to'lov `amount` SO'MDA yuboriladi (kassa o'z kursi "
                    "bilan o'giradi), yoniga valyutadagi qiymatlar: `total_amount_cur`, `price_cur`, `amount_cur`. Mijoz "
                    "qarzi (DEBT) shu valyutada yuradi. Server kursni qayta hisoblamaydi — offline sotuv rad etilmaydi. "
                    "Noto'g'ri kod — 400 CURRENCY_INVALID.",
        examples=[None],
    )
    currency_rate: Optional[Decimal] = Field(
        None, gt=0,
        description="Sotuv kursi: 1 birlik valyuta necha so'm (kassa ishlatgan kurs). So'mdan boshqa valyutada majburiy — "
                    "aks holda 400 CURRENCY_RATE_REQUIRED.",
        examples=[None],
    )
    total_amount_cur: Optional[Decimal] = Field(
        None, ge=0, description="Jami summa SOTUV VALYUTASIDA. Berilmasa `total_amount` / `currency_rate`.", examples=[None],
    )
    change: list[ChangeCreate] = Field(
        [], description="Boshqa valyutada berilgan qaytim qatorlari (masalan dollar olindi — qaytim so'mda). Odatda bo'sh.",
        examples=[[]],
    )
    items: list[SaleItemCreate] = Field(
        min_length=1,
        description="Sotuv qatorlari (kamida 1 ta). Har qator uchun ombordan miqdor yechiladi.",
        examples=[[{"product_id": 1, "quantity": 1.5, "price": 50000, "discount": 0, "amount": 75000}]],
    )
    payments: list[PaymentCreate] = Field(
        [],
        description="To'lovlar; aralash to'lovda bir nechta qator, har biri o'z kassasi bilan. Bo'sh bo'lsa to'lov yozilmaydi (mijozli sotuvda butun summa qarz bo'ladi).",
        examples=[[
            {"payment_type": "CASH", "amount": 50000, "cashbox_id": 1},
            {"payment_type": "DEBT", "amount": 25000, "cashbox_id": 1},
        ]],
    )
    marking_codes: list[str] = Field(
        [],
        description="Sotilgan markirovkali tovarlarning DataMatrix kodlari (ASL Belgisi); har kod SOLD holatiga o'tadi. Markirovkasiz sotuvda bo'sh ro'yxat.",
        examples=[["010478900000001321qWx7abc123DEF"]],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "external_id": "S-1788933224242-4",
                    "branch_id": 5,
                    "warehouse_id": 4,
                    "cashbox_id": 1,
                    "customer_id": 1,
                    "total_amount": 75000,
                    "discount_amount": 0,
                    "sold_at": "2026-09-09T12:30:00",
                    "items": [
                        {"product_id": 1, "quantity": 1.5, "price": 50000, "discount": 0, "amount": 75000}
                    ],
                    "payments": [
                        {"payment_type": "CASH", "amount": 50000, "cashbox_id": 1},
                        {"payment_type": "DEBT", "amount": 25000, "cashbox_id": 1},
                    ],
                    "marking_codes": [],
                }
            ]
        }
    )


def _is_bundle_always(schema: dict) -> None:
    """`is_bundle` javobda HAR DOIM bor va `bundle` dan olinadi — API sxemasida avvalgidek: majburiy, standart qiymatsiz
    (hisoblangan maydon bo'lgan paytdagi ko'rinishi; o'zgargani faqat joyi — `bundle` dan oldin)."""
    if "is_bundle" not in schema.setdefault("required", []):
        schema["required"].append("is_bundle")
    schema.get("properties", {}).get("is_bundle", {}).pop("default", None)


class SaleItemResponse(BaseModel):
    """Sotuv qatori (javob)."""

    id: int = Field(description="Qator id.", examples=[1])
    product_id: int = Field(description="Tovar id.", examples=[1])
    product_external_id: Optional[str] = Field(
        None,
        description="Tovarning 1C kodi (products.external_id); 1C'dan kelmagan tovarda null.",
        examples=["76315"],
    )
    product_name: Optional[str] = Field(
        None,
        description=(
            "Tovar nomi — sotuv paytidagi snapshot (tovar keyin qayta nomlansa/o'chirilsa chek o'zgarmaydi). "
            "Snapshotsiz eski qatorda joriy tovar nomi qaytadi; tovar ham yo'q bo'lsa null."
        ),
        examples=["Non"],
    )
    unit: Optional[str] = Field(
        None, description="O'lchov birligi snapshoti (dona, kg, l …); noma'lum bo'lsa null.", examples=["dona"]
    )
    quantity: Decimal = Field(description="Miqdor (3 xona kasr): `unit` birligida.", examples=[1.5])
    price: Decimal = Field(description="Bir birlik narxi (so'm, 2 xona), chegirmasiz.", examples=[50000])
    discount: Decimal = Field(description="Qator chegirmasi (so'm): qatorning jami chegirmasi (aksiya + kassir).", examples=[0])
    amount: Decimal = Field(description="Qator summasi (so'm), chegirmasiz: odatda quantity × price. To'langani = amount − discount.", examples=[75000])
    promotion_id: Optional[int] = Field(None, description="Qatorga qo'llangan aksiya id; aksiyasiz null.", examples=[None])
    promotion_name: Optional[str] = Field(None, description="Aksiya nomi / chekdagi matni.", examples=[None])
    promo_discount: Decimal = Field(Decimal(0), description="discount ning aksiyadan kelgan qismi (so'm).", examples=[0])
    price_cur: Optional[Decimal] = Field(None, description="Narx sotuv valyutasida; so'mdagi sotuvda null.", examples=[None])
    amount_cur: Optional[Decimal] = Field(None, description="Qator summasi sotuv valyutasida; so'mdagi sotuvda null.", examples=[None])
    returned_quantity: Decimal = Field(Decimal(0), description="Shu qatordan allaqachon qaytarilgan miqdor (qaytarish hujjatlari bo'yicha); qolgan qaytarish = quantity − returned_quantity.", examples=[0])
    # 1C o'qiydigan ko'rinishmi (`SaleItem1CResponse`): to'plam ichidagi `price` — bir dona narxi. Bu yerda (kassa
    # o'qiydigan javob) — qator summasi.
    _for_1c: ClassVar[bool] = False
    # Javobda `is_bundle` `bundle` dan OLDIN turadi (egasining talabi 2026-12-07) — shuning uchun oddiy maydon; qiymati
    # pastdagi `_is_bundle` da doim `bundle` dan olinadi, bazada saqlanmaydi.
    is_bundle: bool = Field(
        False,
        description="Qator to'plam (sovg'a to'plami) mi: `true` — `bundle` da tarkibi bor, `false` — oddiy "
        "tovar. `bundle` dan hisoblanadi (egasining talabi 2026-12-05: 1C qatorni `bundle` ni "
        "tekshirmasdan ajratsin). 1C ga yuboriladigan hujjatdagi `is_bundle` bilan bir xil ma'noda.",
        examples=[False], json_schema_extra={"readOnly": True})
    bundle: Optional[dict] = Field(
        None,
        description="«To'plam sotuvi» tamg'asi: qator to'plam (sovg'a to'plami) bo'lsa — sotuv paytidagi tarkibi "
        "`{\"v\": 1, \"items\": [{\"product_id\", \"external_id\", \"name\", \"unit\", \"quantity\" (bitta to'plamdagi), "
        "\"total_quantity\" (shu sotuv qatoridagi jami: `quantity` × qator miqdori), \"mode\": SUBTRACT|ADD, "
        "\"unit_price\"?, \"price\"?, \"discount\"?, \"amount\"?}]}`. Oddiy qatorda null. Ichidagi tovar oddiy sotuv "
        "qatoridagidek o'qiladi: `total_quantity` — miqdor, `unit_price` — tovarning sotuv paytidagi O'Z narxi (bir dona, "
        "so'm; oddiy qatordagi `price`), `amount` — qator summasi, chegirmasiz, `discount` — chegirma; shu tovar uchun "
        "to'langani = `amount` − `discount`, hammasining yig'indisi = to'plam qatorining `amount` − `discount`. To'plam "
        "narxi ichidagi tovarlarga bir xil foizda bo'linadi: to'plam arzon bo'lsa `amount` = `total_quantity` × "
        "`unit_price` va farq `discount` da; qimmat bo'lsa ustama `amount` ichida (`amount` > `total_quantity` × "
        "`unit_price`, `discount` 0). DIQQAT: bu yerdagi `price` — bir dona narxi EMAS, `amount` bilan bir xil son "
        "(o'rnatilgan kassalar o'qiydigan eski nom) — bir dona narxi uchun `unit_price` ni o'qing. Bo'linishni kassa "
        "yuboradi, yubormasa (veb-kassa) server hisoblaydi. 2026-12-07 gacha yozilgan sotuvda `unit_price` yo'q (o'sha "
        "paytdagi narx saqlanmagan), kassa bo'linishni yubormaganida pul kalitlari ham yo'q. "
        "To'plam faqat butunligicha qaytariladi (qator miqdori — butun son).",
        examples=[None],
    )

    @model_validator(mode="after")
    def _is_bundle(self):
        from apps.product.bundles import for_response

        # + `total_quantity`, eski suratga `amount`; 1C ko'rinishida `price` — bir dona narxi
        self.bundle = for_response(self.bundle, self.quantity, onec=self._for_1c)
        self.is_bundle = self.bundle is not None        # HAR DOIM `bundle` dan — kelgan qiymatga ishonilmaydi
        return self

    model_config = ConfigDict(from_attributes=True, json_schema_extra=_is_bundle_always)


class PaymentResponse(BaseModel):
    """Sotuv to'lovi (javob)."""

    id: int = Field(description="To'lov qatori id.", examples=[1])
    payment_type: PaymentType = Field(
        description="To'lov turi: CASH, CARD, TRANSFER, BONUS, DEBT (nasiya), OTHER.",
        examples=["CASH"],
    )
    amount: Decimal = Field(description="Summa (so'm).", examples=[50000])
    status: PaymentStatus = Field(
        description="COMPLETED — amalda; CANCELLED — sotuv bekor qilinganda (qator o'chirilmaydi).",
        examples=["COMPLETED"],
    )
    cashbox_id: Optional[int] = Field(
        None,
        description="Pul tushgan kassa id; POS ko'rsatmagan bo'lsa sotuv kassasi yozilgan.",
        examples=[1],
    )
    cashbox_external_id: Optional[str] = Field(
        None,
        description="Shu kassaning 1C kodi; kod biriktirilmagan bo'lsa null.",
        examples=["K-01"],
    )
    currency: str = Field("UZS", description="Qator valyutasi (UZS — so'm).", examples=["UZS"])
    currency_rate: Decimal = Field(Decimal("1"), description="Qator kursi: 1 birlik valyuta necha so'm (so'mda 1).", examples=[1])
    amount_cur: Optional[Decimal] = Field(
        None, description="Summa qatorning o'z valyutasida; so'm qatorida null (`amount` ning o'zi).", examples=[None])
    is_change: bool = Field(
        False, description="true — boshqa valyutada berilgan QAYTIM: kassadan chiqqan pul, `amount` / `amount_cur` manfiy.",
        examples=[False])

    model_config = ConfigDict(from_attributes=True)


class SaleResponse(BaseModel):
    """Sotuv (javob): ichki id'lar yonida 1C kodlari, qarz/to'lov bo'linishi, bekor qilish va tahrir belgilari."""

    id: int = Field(description="Sotuvning TezSavdo ichki id si.", examples=[8100])
    external_id: str = Field(description="POS bergan unikal sotuv raqami.", examples=["S-1788933224242-4"])
    branch_id: Optional[int] = Field(
        None,
        description="Filial id (POS yubormagan bo'lsa kassir filialidan to'ldirilgan).",
        examples=[5],
    )
    warehouse_id: Optional[int] = Field(
        None,
        description="Qoldiq yechilgan ombor id; aniqlanmagan bo'lsa null.",
        examples=[4],
    )
    cashbox_id: Optional[int] = Field(None, description="Sotuv kassasi id.", examples=[1])
    # 1C kodlari — 1C sotuvni o'z filial/ombor/kassasiga bog'lashi uchun
    branch_external_id: Optional[str] = Field(
        None,
        description="Filialning 1C kodi; kod biriktirilmagan bo'lsa null.",
        examples=["1"],
    )
    warehouse_external_id: Optional[str] = Field(
        None, description="Omborning 1C kodi.", examples=["003"]
    )
    cashbox_external_id: Optional[str] = Field(
        None, description="Kassaning 1C kodi.", examples=["K-01"]
    )
    customer_external_id: Optional[str] = Field(
        None,
        description="Mijozning 1C kodi; mijozsiz sotuvda null.",
        examples=["K-0001"],
    )
    # Sotuvchi: 1C kodi (users.user_1c_id) va ismi
    cashier_1c_id: Optional[int] = Field(
        None,
        description="Sotuvchining 1C kodi (users.user_1c_id); biriktirilmagan bo'lsa null.",
        examples=[4242],
    )
    cashier_name: Optional[str] = Field(
        None,
        description="Sotuvchining ismi (ism familiya, bo'lmasa username).",
        examples=["Vali Aliyev"],
    )
    cashier_id: Optional[int] = Field(
        None, description="Sotuvchi foydalanuvchi id (token egasi).", examples=[193]
    )
    customer_id: Optional[int] = Field(
        None, description="Mijoz id; mijozsiz sotuvda null.", examples=[1]
    )
    total_amount: Decimal = Field(description="Jami summa (so'm).", examples=[75000])
    discount_amount: Decimal = Field(description="Umumiy chegirma (so'm).", examples=[0])
    station_id: Optional[int] = Field(None, description="Sotuv nuqtasi (kassa stansiyasi) id; eski sotuvlarda null. 1C'ga chiqmaydi.", examples=[1])
    order_id: Optional[int] = Field(
        None, description="Sotuv qaysi oshxona buyurtmasidan yopilgani (`kitchen_orders.sale_id`); oddiy sotuvda null. "
                          "1C'ga chiqmaydi.", examples=[153])
    sale_receipt_job_id: Optional[int] = Field(
        None, description="Sotuvning oxirgi `SALE_RECEIPT` chop ishi id si (buyurtma bog'lanmagan bo'lsa ham chekni "
                          "topish uchun); hali chek ishi yo'q bo'lsa null. 1C'ga chiqmaydi.", examples=[42])
    # Qaytim — chek uchun ma'lumot; payments[] sof summani saqlaydi
    cash_received: Decimal = Field(
        Decimal("0"),
        description="Mijozdan olingan naqd (so'm), kassa yuborgan bo'lsa — chekdagi «To'landi». Faqat ma'lumot: payments[] va paid_amount sof summani (qaytim ayirilgan) ko'rsatadi.",
        examples=[100000],
    )
    change_amount: Decimal = Field(
        Decimal("0"),
        description="Qaytim (so'm) — mijozga qaytarilgan naqd, chekdagi «Qaytim». Faqat ma'lumot, hisobga kirmaydi. 0 — qaytim bo'lmagan.",
        examples=[10000],
    )
    # Qarzga ketgan va to'langan qismlar (payments[] yig'indisi)
    debt_amount: Decimal = Field(
        Decimal("0"),
        description="Qarzga (nasiya) qolgan summa — payments[] dagi DEBT qatorlari yig'indisi. Server hisoblaydi.",
        examples=[25000],
    )
    paid_amount: Decimal = Field(
        Decimal("0"),
        description="To'langan summa — DEBT bo'lmagan (naqd/karta/...) qatorlar yig'indisi. Server hisoblaydi.",
        examples=[50000],
    )
    # Valyutada savdo (docs/MULTI_CURRENCY.md): yuqoridagi summalar har doim so'mda
    currency: str = Field("UZS", description="Sotuv valyutasi: UZS — so'm (oddiy sotuv); USD, EUR … — valyutadagi sotuv "
                                             "(mijoz qarzi shu valyutada yuradi).", examples=["UZS"])
    currency_rate: Decimal = Field(Decimal("1"), description="Sotuv paytidagi kurs: 1 birlik valyuta necha so'm (so'mda 1).",
                                   examples=[1])
    total_amount_cur: Optional[Decimal] = Field(
        None, description="Jami summa sotuv valyutasida; so'mdagi sotuvda null.", examples=[None])
    debt_due_date: Optional[date] = Field(
        None, description="Qarz muddati (YYYY-MM-DD) — qarzga sotuvda kassir kiritgan; qarzsiz yoki muddatsiz sotuvda null.",
        examples=["2026-11-22"],
    )
    comment: Optional[str] = Field(None, description="Kassir izohi; bo'lmasa null.", examples=["Oyligidan keyin beradi"])
    status: SaleStatus = Field(
        description="Sotuv holati: COMPLETED, RETURNED (to'liq qaytarilgan), PARTIAL_RETURN (qisman qaytarilgan), CANCELLED (bekor qilingan / storno).",
        examples=["COMPLETED"],
    )
    fiscal_status: FiscalStatus = Field(
        description="Fiskal chek holati: NOT_REQUIRED (filialda fiskal modul sozlanmagan), PENDING (kassa natijasini kutmoqda), DONE, FAILED.",
        examples=["NOT_REQUIRED"],
    )
    fiscal_receipt: Optional[FiscalReceiptBrief] = Field(
        None, description="Fiskal chek (kassa fiskal modulidan): terminal, chek raqami, fiskal belgi, vaqt, QR havola; fiskallashtirilmagan bo'lsa null.",
    )
    marking_codes: list[str] = Field(
        [], description="Shu sotuvda sotilgan markirovkali donalarning DataMatrix kodlari (sotuvda yuborilganlari); kassa qaytarishda shulardan oladi. Markirovkasiz sotuvda bo'sh.",
        examples=[["0104780042470509217<FWUP!8HP8k5\u001d93GAyC"]],
    )
    sold_at: Optional[datetime] = Field(
        None,
        description="Sotuv vaqti (POS yuborgan yoki server qabul qilgan).",
        examples=["2026-09-09T12:30:00"],
    )
    synced_to_1c: bool = Field(
        description="1C'ga yetkazilganmi — worker muvaffaqiyatli yuborgach true.",
        examples=[False],
    )
    onec_document_id: Optional[str] = Field(
        None,
        description="1C hujjat raqami (1C javobidan yoki storno/tahrirda yuborilgan); yo'q bo'lsa null.",
        examples=["РТ-000123"],
    )
    # Bekor qilingan sotuv: qachon, kim ("1C" yoki foydalanuvchi) va nega
    cancelled_at: Optional[datetime] = Field(
        None,
        description="Bekor qilingan vaqt; bekor qilinmagan sotuvda null.",
        examples=["2026-09-09T12:45:00"],
    )
    cancelled_by: Optional[str] = Field(
        None,
        description="Kim bekor qildi: «1C» yoki foydalanuvchi username'i.",
        examples=["oqtepa_sotuvchi"],
    )
    cancel_reason: Optional[str] = Field(
        None, description="Bekor qilish sababi.", examples=["Kassir xato urgan"]
    )
    # O'chirilgan sotuv (stornodan alohida amal): holati CANCELLED bo'lib qoladi, shu maydonlar to'ladi
    removed_at: Optional[datetime] = Field(
        None,
        description="Sotuv O'CHIRILGAN vaqt; o'chirilmagan sotuvda null. To'lgan bo'lsa sotuv «O'chirilgan» "
                    "(status baribir CANCELLED — yangi holat qo'shilmagan); oddiy bekor qilingan sotuvda null.",
        examples=[None],
    )
    removed_by: Optional[str] = Field(
        None, description="Kim o'chirdi: «1C» yoki foydalanuvchi username'i.", examples=[None]
    )
    remove_reason: Optional[str] = Field(None, description="O'chirish sababi.", examples=[None])
    # Tahrir: nechinchi versiya (0 — asl), oxirgi tahrir qachon va kim
    revision: int = Field(
        0,
        description="Tahrir versiyasi: 0 — asl, har tahrirda +1. PATCH da revision sifatida yuboriladi (parallel tahrirdan himoya).",
        examples=[0],
    )
    edited_at: Optional[datetime] = Field(
        None,
        description="Oxirgi tahrir vaqti; tahrirlanmagan bo'lsa null.",
        examples=["2026-09-09T13:00:00"],
    )
    edited_by: Optional[str] = Field(
        None,
        description="Oxirgi tahrirni kim qildi: «1C» yoki username.",
        examples=["oqtepa_sotuvchi"],
    )
    created_at: datetime = Field(
        description="Serverga yozilgan vaqt.", examples=["2026-09-09T12:30:05"]
    )
    items: list[SaleItemResponse] = Field(
        [],
        description="Sotuv qatorlari.",
        examples=[[{"id": 1, "product_id": 1, "product_external_id": "76315", "quantity": 1.5, "price": 50000, "discount": 0, "amount": 75000}]],
    )
    payments: list[PaymentResponse] = Field(
        [],
        description="To'lovlar (har biri o'z kassasi bilan).",
        examples=[[
            {"id": 1, "payment_type": "CASH", "amount": 50000, "status": "COMPLETED", "cashbox_id": 1, "cashbox_external_id": "K-01"},
            {"id": 2, "payment_type": "DEBT", "amount": 25000, "status": "COMPLETED", "cashbox_id": 1, "cashbox_external_id": "K-01"},
        ]],
    )

    model_config = ConfigDict(from_attributes=True)


class SalePage(BaseModel):
    """Sotuvlar sahifasi (GET /api/v1/sales/page) — kursorli sahifalash: takror va tushib qolgan yozuvsiz.

    Tartib: sotuv vaqti (`sold_at`, bo'lmasa `created_at`) kamayish, teng vaqtda `id` kamayish — bir xil
    vaqtli cheklar ham barqaror. `next_cursor` shu tartibdagi oxirgi yozuvni ko'rsatadi; keyingi sahifa
    `?cursor=<next_cursor>` bilan, qolgan filtrlar o'zgarmasdan. Birinchi so'rovdan keyin yangi savdo kelsa
    u keyingi sahifalarga «sirg'alib» kirmaydi (vaqti yangiroq) — ro'yxat buzilmaydi.
    """

    items: list[SaleResponse] = Field(description="Shu sahifa cheklari (`GET /sales/` elementi bilan bir xil).")
    has_more: bool = Field(description="Keyingi sahifa bormi (`next_cursor` null bo'lmaydi).", examples=[True])
    next_cursor: Optional[str] = Field(
        None, description="Keyingi sahifa kursori (o'zgartirmasdan yuboriladi); oxirgi sahifada null.",
        examples=["MjAyNi0xMS0wMVQxNToyMDowMHw4MTAw"],
    )
    total: Optional[int] = Field(
        None,
        description="Filtrga mos cheklarning umumiy soni — faqat `with_total=true` da hisoblanadi (aks holda null); "
                    "sahifalar orasida yangi savdo bo'lsa o'zgarishi mumkin, sanash uchun `has_more` ga tayaning.",
        examples=[1240],
    )
    limit: int = Field(description="Amalda qo'llangan sahifa hajmi (so'ralgani, server chegarasi bilan).", examples=[50])

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "items": [{"id": 8100, "external_id": "S-1788933224242-4", "total_amount": "30000.00",
                               "sold_at": "2026-11-01T15:20:00", "items": [], "payments": []}],
                    "has_more": True,
                    "next_cursor": "MjAyNi0xMS0wMVQxNToyMDowMHw4MTAw",
                    "total": None,
                    "limit": 50,
                }
            ]
        }
    )


_BUNDLE_1C = (
    " Ichidagi tovar oddiy sotuv qatoridagidek o'qiladi: `total_quantity` — miqdor, `price` — BIR DONA narxi to'plam "
    "qoidasi bilan (to'plam ichidagilar yig'indisidan QIMMAT bo'lsa ustama narx ichida, ARZON bo'lsa narx do'kon "
    "narxida va farq `discount` da), `discount` — chegirma, `amount` — summa (chegirmasiz); `total_quantity` × `price` "
    "= `amount` (bir dona narxi 2 xonagacha yaxlitlanadi — aniq pul `amount` da), to'langani = `amount` − `discount`. "
    "`unit_price` — tovarning do'kondagi o'z narxi (ustamasiz; 2026-12-07 dan). Pul bo'linmagan eski sotuvda pul "
    "kalitlari yo'q. DIQQAT: `GET /sales/` va `GET /returns/` javobida `bundle.items[].price` boshqa ma'noda — qator "
    "summasi (kassa kontrakti); 1C shu yo'ldan (`/branch-data/…`) o'qisin."
)


class SaleItem1CResponse(SaleItemResponse):
    """1C o'qiydigan sotuv qatori (`GET /branch-data/{code}/sales`) — `SaleItemResponse` ning o'zi, bitta farq bilan:
    to'plam ichidagi tovarda `price` — BIR DONA narxi (egasining talabi 2026-12-07). Kassa o'qiydigan `/sales/` da u
    qator summasi bo'lib qoladi — o'rnatilgan kassalar fiskal qaytarishni shundan bo'ladi."""

    _for_1c: ClassVar[bool] = True
    bundle: Optional[dict] = Field(
        None,
        description="«To'plam sotuvi» tamg'asi: qator to'plam (sovg'a to'plami) bo'lsa — sotuv paytidagi tarkibi "
        "`{\"v\": 1, \"items\": [{\"product_id\", \"external_id\", \"name\", \"unit\", \"quantity\" (bitta to'plamdagi), "
        "\"total_quantity\", \"mode\": SUBTRACT|ADD, \"unit_price\"?, \"price\"?, \"discount\"?, \"amount\"?}]}`. "
        "Oddiy qatorda null." + _BUNDLE_1C,
        examples=[None],
    )


class Sale1CResponse(SaleResponse):
    """1C uchun sotuv (`GET /branch-data/{code}/sales`) — SaleResponse'ning o'zi,
    faqat chek uchun yozib qo'yiladigan qaytim maydonlarisiz: 1C avvalgidek
    payments[] dagi sof summalarni oladi, `cash_received` va `change_amount`
    unga yuborilmaydi. To'plam ichidagi tovarda `price` — bir dona narxi (`SaleItem1CResponse`)."""

    cash_received: Decimal = Field(Decimal("0"), exclude=True)
    change_amount: Decimal = Field(Decimal("0"), exclude=True)
    station_id: Optional[int] = Field(None, exclude=True)
    order_id: Optional[int] = Field(None, exclude=True)
    sale_receipt_job_id: Optional[int] = Field(None, exclude=True)
    items: list[SaleItem1CResponse] = Field(
        [],
        description="Sotuv qatorlari.",
        examples=[[{"id": 1, "product_id": 1, "product_external_id": "76315", "quantity": 1.5, "price": 50000, "discount": 0, "amount": 75000}]],
    )


# ---------- Sotuvni bekor qilish (storno) ----------
class SaleCancelRequest(BaseModel):
    """Sotuvni bekor qilish tanasi (POST /api/v1/sales/{id}/cancel). Tana ixtiyoriy —
    bo'sh yuborilsa sabab bo'sh, vaqt server vaqti. Sotuv o'chirilmaydi: status
    CANCELLED, tovar omborga qaytadi, mijoz qarzi yopiladi, 1C'ga CANCEL boradi."""

    reason: str = Field(
        default="",
        max_length=500,
        description="Bekor qilish sababi (≤500 belgi); admin panel, sinxronizatsiya jurnali va kassada ko'rinadi. Berilmasa bo'sh.",
        examples=["Kassir xato urgan"],
    )
    cancelled_at: Optional[datetime] = Field(
        None,
        description="Bekor qilingan vaqt (ISO 8601). Berilmasa — server vaqti.",
        examples=["2026-09-09T12:45:00"],
    )
    # 1C dagi storno hujjati raqami (ixtiyoriy)
    onec_document_id: Optional[str] = Field(
        default=None,
        max_length=100,
        description="1C'dagi storno hujjati raqami (≤100 belgi) — sotuvning onec_document_id siga yoziladi. Berilmasa o'zgarmaydi.",
        examples=["СТ-000012"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "reason": "Kassir xato urgan",
                    "cancelled_at": "2026-09-09T12:45:00",
                    "onec_document_id": "СТ-000012",
                }
            ]
        }
    )


class RestoredStock(BaseModel):
    """Bekor qilishda omborga qaytgan tovar."""

    product_id: int = Field(description="Tovar id.", examples=[1])
    product_external_id: Optional[str] = Field(
        None, description="Tovarning 1C kodi.", examples=["76315"]
    )
    warehouse_id: Optional[int] = Field(
        None, description="Tovar qaytgan ombor id.", examples=[4]
    )
    warehouse_external_id: Optional[str] = Field(
        None, description="Omborning 1C kodi.", examples=["003"]
    )
    quantity: Decimal = Field(
        description="Omborga qaytgan miqdor (sotuvdagi miqdor).", examples=[1.5]
    )
    # Qaytarishdan keyingi ombor qoldig'i
    new_quantity: Optional[Decimal] = Field(
        None, description="Qaytgandan keyingi ombor qoldig'i.", examples=[14.37]
    )


class ReversedPayment(BaseModel):
    """Bekor qilishda kassir mijozga qaytarishi kerak bo'lgan to'lov (DEBT bo'lmagan qatorlar)."""

    payment_type: PaymentType = Field(
        description="To'lov turi: CASH, CARD, TRANSFER, BONUS, OTHER (DEBT bu ro'yxatga kirmaydi — u qarz sifatida yopiladi).",
        examples=["CASH"],
    )
    amount: Decimal = Field(description="Qaytariladigan summa (so'm).", examples=[50000])
    cashbox_id: Optional[int] = Field(
        None, description="Pul qaysi kassaga tushgan edi.", examples=[1]
    )
    cashbox_external_id: Optional[str] = Field(
        None, description="Shu kassaning 1C kodi.", examples=["K-01"]
    )
    currency: str = Field("UZS", description="Qator valyutasi (pul shu valyutada olingan edi).", examples=["UZS"])
    amount_cur: Optional[Decimal] = Field(None, description="Summa o'z valyutasida; so'm qatorida null.", examples=[None])
    is_change: bool = Field(False, description="true — boshqa valyutada berilgan qaytim edi (summa manfiy: pul kassaga "
                                               "QAYTIB kiradi).", examples=[False])


class SaleCancelResponse(BaseModel):
    """Bekor qilish natijasi: sotuv holati, omborga qaytgan tovar, qaytariladigan to'lovlar, yopilgan qarz."""

    id: int = Field(description="Sotuv id.", examples=[8100])
    external_id: str = Field(
        description="Sotuvning POS raqami.", examples=["S-1788933224242-4"]
    )
    status: SaleStatus = Field(
        description="Bekor qilingandan keyingi holat — CANCELLED.", examples=["CANCELLED"]
    )
    cancelled_at: Optional[datetime] = Field(
        None, description="Bekor qilingan vaqt.", examples=["2026-09-09T12:45:00"]
    )
    cancelled_by: Optional[str] = Field(
        None,
        description="Kim bekor qildi: «1C» yoki username.",
        examples=["oqtepa_sotuvchi"],
    )
    cancel_reason: Optional[str] = Field(
        None, description="Sabab.", examples=["Kassir xato urgan"]
    )
    fiscal_status: FiscalStatus = Field(
        description="Fiskal chek holati (NOT_REQUIRED, PENDING, DONE, FAILED); DONE bo'lsa chekni TezSavdo emas, 1C/kassa fiskal moduli bekor qiladi.",
        examples=["NOT_REQUIRED"],
    )
    onec_document_id: Optional[str] = Field(
        None,
        description="1C storno hujjati raqami (yuborilgan bo'lsa).",
        examples=["СТ-000012"],
    )
    # Xuddi shu bekor qilish qayta kelganda: hech narsa o'zgarmaydi, True
    already_cancelled: bool = Field(
        False,
        description="true — sotuv allaqachon bekor qilingan edi, hech narsa o'zgarmadi (idempotent); ro'yxatlar bo'sh keladi.",
        examples=[False],
    )
    restored_stocks: list[RestoredStock] = Field(
        [],
        description="Omborga qaytgan tovarlar (sotuv ombori aniqlangan bo'lsa).",
        examples=[[{"product_id": 1, "product_external_id": "76315", "warehouse_id": 4, "warehouse_external_id": "003", "quantity": 1.5, "new_quantity": 14.37}]],
    )
    reversed_payments: list[ReversedPayment] = Field(
        [],
        description="Kassir mijozga qaytaradigan naqd/karta to'lovlar.",
        examples=[[{"payment_type": "CASH", "amount": 50000, "cashbox_id": 1, "cashbox_external_id": "K-01"}]],
    )
    customer_debt_reversed: Decimal = Field(
        Decimal("0"),
        description="Mijozning shu sotuvdan yopilgan qarzi (so'm, CORRECTION qatori); mijozsiz yoki qarzsiz sotuvda 0.",
        examples=[25000],
    )
    currency: str = Field("UZS", description="Sotuv valyutasi (UZS — so'm).", examples=["UZS"])
    customer_debt_reversed_cur: Optional[Decimal] = Field(
        None, description="Valyutadagi sotuvda: yopilgan qarz sotuv valyutasida (qarz shu valyutada yuradi); so'mda null.",
        examples=[None])
    bonus_refunded: Decimal = Field(
        Decimal("0"),
        description="Shu sotuvda bonus bilan to'langan summa — mijoz bonus balansiga avtomatik qaytdi (kassir qaytarmaydi). reversed_payments[] dagi BONUS qatori shu.",
        examples=[15000],
    )
    bonus_revoked: Decimal = Field(
        Decimal("0"),
        description="Shu sotuvdan hisoblangan kashbek — mijoz balansidan qaytarib olindi (balansda yetmasa — qolgan qismi).",
        examples=[2500],
    )


class SaleDeleteRequest(BaseModel):
    """Sotuvni o'chirish tanasi (POST /api/v1/sales/{id}/delete). Tana ixtiyoriy. O'chirish = storno + «O'chirilgan»
    belgisi: sotuv bazada qoladi, tovar omborga qaytadi, 1C'ga CANCEL va DELETE boradi."""

    reason: str = Field(
        default="", max_length=500,
        description="O'chirish sababi (≤500 belgi); admin panel va tarixda ko'rinadi. Berilmasa bo'sh.",
        examples=["Sinov sotuvi"],
    )
    removed_at: Optional[datetime] = Field(
        None, description="O'chirilgan vaqt (ISO 8601). Berilmasa — server vaqti.", examples=["2026-12-08T12:45:00"]
    )
    onec_document_id: Optional[str] = Field(
        default=None, max_length=100,
        description="1C'dagi hujjat raqami (≤100 belgi) — sotuvning onec_document_id siga yoziladi. Berilmasa o'zgarmaydi.",
        examples=[None],
    )


class SaleDeleteResponse(SaleCancelResponse):
    """O'chirish natijasi — bekor qilish natijasi (`SaleCancelResponse`) + o'chirish belgisi. Sotuv hali bekor
    qilinmagan bo'lsa shu amalning o'zi bekor ham qiladi (`already_cancelled: false`, `restored_stocks` to'la);
    avval bekor qilingan bo'lsa ombor ikkinchi marta qaytmaydi (`already_cancelled: true`, ro'yxatlar bo'sh)."""

    removed_at: Optional[datetime] = Field(None, description="O'chirilgan vaqt.", examples=["2026-12-08T12:45:00"])
    removed_by: Optional[str] = Field(None, description="Kim o'chirdi: «1C» yoki username.", examples=["admin"])
    remove_reason: Optional[str] = Field(None, description="Sabab.", examples=["Sinov sotuvi"])
    already_deleted: bool = Field(
        False,
        description="true — sotuv allaqachon o'chirilgan edi, hech narsa o'zgarmadi (idempotent).",
        examples=[False],
    )
    cancelled_returns: list["ReturnCancelResponse"] = Field(
        [],
        description="Shu o'chirish bilan birga bekor qilingan qaytarishlar (faqat 1C yo'llarida — `SALE_DELETE` / "
                    "`DELETE` + `SALE`: qaytarish hujjati bor sotuvda faol qaytarishlar avval bekor qilinadi). "
                    "Qaytarishi bo'lmagan sotuvda bo'sh.",
    )


# ---------- Return ----------
class ReturnItemCreate(BaseModel):
    """Qaytarish qatori — asl sotuvda bo'lgan tovar."""

    product_id: int = Field(
        description="Tovar id; asl sotuv qatorlarida bo'lishi shart, aks holda 400.",
        examples=[1],
    )
    quantity: Decimal = Field(
        gt=0,
        description="Qaytarilayotgan miqdor (0 dan katta, kasr mumkin). Sotuv omboriga shuncha qaytadi.",
        examples=[0.5],
    )
    price: Decimal = Field(
        ge=0, description="Bir birlik narxi (so'm) — sotuvdagi narx.", examples=[50000]
    )
    # Sotuvdagi kabi ixtiyoriy: berilmasa 0
    discount: Decimal = Field(
        Decimal("0"),
        description="Qaytarilgan tovardagi chegirma (so'm). Berilmasa 0.",
        examples=[0],
    )
    amount: Decimal = Field(
        ge=0,
        description="Qator summasi (so'm), brutto — chegirma alohida discount da.",
        examples=[25000],
    )
    price_cur: Optional[Decimal] = Field(None, ge=0, description="Narx sotuv valyutasida (valyutadagi sotuv qaytarishida).",
                                         examples=[None])
    amount_cur: Optional[Decimal] = Field(None, ge=0, description="Qator summasi sotuv valyutasida.", examples=[None])


class ReturnPaymentCreate(BaseModel):
    """Pul qaysi kassadan qaytarildi. Ixtiyoriy — POS yubormasa
    qaytarish avvalgidek to'lovsiz yoziladi."""

    payment_type: PaymentType = Field(
        description="Qaytarish turi: CASH, CARD, TRANSFER, OTHER — pul shu yo'l bilan qaytarildi; BONUS — pul berilmay mijoz bonus balansiga qaytarildi (sotuvda bonus bilan to'langan qism); DEBT — pul berilmay mijoz qarzi kamaytirildi.",
        examples=["CASH"],
    )
    amount: Decimal = Field(
        gt=0, description="Qaytarilgan summa (so'm), 0 dan katta.", examples=[25000]
    )
    cashbox_id: Optional[int] = Field(
        None,
        description="Pul chiqqan kassa id. Berilmasa — asl sotuv kassasi. Topilmasa 400 CASHBOX_NOT_FOUND; sotuv filialiga tegishli bo'lmasa 400 CASHBOX_BRANCH_MISMATCH.",
        examples=[1],
    )
    currency: Optional[str] = Field(
        None, description="Pul qaysi valyutada qaytarildi (USD, EUR …). Berilmasa — so'm (DEBT qatorida — sotuv valyutasi). "
                          "`amount` har doim so'mda. " + _CUR_NOTE, examples=[None])
    currency_rate: Optional[Decimal] = Field(None, gt=0, description="Shu qator kursi (so'mdan boshqa valyutada majburiy).",
                                             examples=[None])
    amount_cur: Optional[Decimal] = Field(None, gt=0, description="Summa qatorning o'z valyutasida.", examples=[None])


class ReturnCreate(BaseModel):
    """Qaytarish (POST /api/v1/returns/ yoki POST /api/v1/sync/pos ichidagi returns[]).

    external_id bo'yicha idempotent. Asl sotuv sale_id YOKI sale_external_id bilan
    ko'rsatiladi (biri shart, topilmasa 404). Tovar sotuv omboriga qaytadi,
    mijozning shu sotuvdan qolgan qarzi kamayadi, sotuv holati RETURNED /
    PARTIAL_RETURN bo'ladi, qaytarish 1C navbatiga RETURN bo'lib tushadi.
    """

    external_id: str = Field(
        min_length=1,
        max_length=100,
        description="POS bergan unikal qaytarish raqami (1–100 belgi) — idempotentlik kaliti; qayta yuborilsa mavjud qaytarish qaytadi.",
        examples=["R-1788933224242-4"],
    )
    sale_id: Optional[int] = Field(
        None,
        description="Asl sotuvning TezSavdo id si. sale_external_id o'rniga; ikkalasi ham bo'lsa sale_id ustun.",
        examples=[8100],
    )
    sale_external_id: Optional[str] = Field(
        None,
        description="Asl sotuvning POS raqami (sale_id berilmaganda ishlatiladi).",
        examples=["S-1788933224242-4"],
    )
    total_amount: Decimal = Field(
        ge=0,
        description="Mijozga qaytarilgan jami summa (so'm). Mijozning shu sotuvdan qolgan qarzi shu summagacha yopiladi.",
        examples=[25000],
    )
    discount_amount: Decimal = Field(
        Decimal("0"),
        description="Qaytarilgan tovarlardagi umumiy chegirma (so'm). Berilmasa 0.",
        examples=[0],
    )
    debt_amount: Optional[Decimal] = Field(
        None,
        ge=0,
        description=(
            "Kassir tanlovi: qaytarish summasining mijoz QARZIDAN ayiriladigan qismi (so'm) — bu qism pul bilan "
            "berilmaydi, qolgani (`total_amount − debt_amount`) pul bilan qaytariladi. `0` — hammasi pul bilan "
            "qaytarildi (qarzga tegilmaydi). Mijozning joriy qarzidan va `total_amount` dan oshmasin, mijozsiz "
            "sotuvda `0` dan boshqa bo'lmasin (400). `payments[]` da `DEBT` qatori bo'lsa u ham shu ma'noda "
            "(ikkalasi berilsa teng bo'lishi shart). BERILMASA (eski kassa) — avtomatik rejim: avvalgidek faqat shu "
            "sotuvdan qolgan qarz yopiladi (ko'pi bilan total_amount), to'langan qism naqd qaytariladi."
        ),
        examples=[25000],
    )
    # Valyutadagi sotuv qaytarishi (docs/MULTI_CURRENCY.md): valyuta va kurs — sotuvniki
    currency: Optional[str] = Field(
        None, description="Qaytarish valyutasi — asl SOTUV valyutasi bilan bir xil bo'lishi shart (server sotuvdan oladi; "
                          "boshqasi yuborilsa 400 CURRENCY_INVALID). Berilmasa — sotuvniki. " + _CUR_NOTE, examples=[None])
    total_amount_cur: Optional[Decimal] = Field(
        None, ge=0, description="Qaytarilgan jami summa sotuv valyutasida. Berilmasa `total_amount` / sotuv kursi.", examples=[None])
    debt_amount_cur: Optional[Decimal] = Field(
        None, ge=0, description="Valyutadagi sotuvda: qaytarishning mijoz QARZIDAN ayiriladigan qismi SOTUV VALYUTASIDA "
                               "(`debt_amount` ning valyutadagi aniq qiymati; berilmasa undan hisoblanadi).", examples=[None])
    reason: Optional[str] = Field(
        None, description="Qaytarish sababi (erkin matn).", examples=["Sifatsiz mahsulot"]
    )
    returned_at: Optional[datetime] = Field(
        None,
        description="POS'dagi qaytarish vaqti (ISO 8601). Berilmasa — server vaqti.",
        examples=["2026-09-09T13:10:00"],
    )
    marking_codes: list[str] = Field(
        [],
        description="Qaytarilayotgan markirovkali donalarning DataMatrix kodlari — sotuvga bog'langan kodlar RETURNED holatiga o'tadi (boshqa sotuvniki e'tiborsiz qoladi). Markirovkasiz qaytarishda bo'sh.",
        examples=[["0104780042470509217<FWUP!8HP8k5\u001d93GAyC"]],
    )
    items: list[ReturnItemCreate] = Field(
        min_length=1,
        description="Qaytarilayotgan tovarlar (kamida 1 ta); har biri asl sotuvda bo'lishi shart.",
        examples=[[{"product_id": 1, "quantity": 0.5, "price": 50000, "discount": 0, "amount": 25000}]],
    )
    payments: list[ReturnPaymentCreate] = Field(
        [],
        description="Pul qaysi kassadan qaytarilgani; aralash qaytarishda bir nechta qator. Bo'sh bo'lsa qaytarish to'lovsiz yoziladi.",
        examples=[[{"payment_type": "CASH", "amount": 25000, "cashbox_id": 1}]],
    )
    supervisor_grant: Optional[str] = Field(
        None,
        description="Oddiy kassirning qaytarishi uchun bir martalik tasdiq: `POST /authentication/verify-supervisor` "
                    "(`action: \"return\"`) bergan `grant_token` — asosiy kassir, supervayzer, menejer, admin yoki "
                    "superadmin login-paroli bilan. Faqat shu qaytarish uchun bir marta ishlaydi. Asosiy kassir va "
                    "rahbarlar o'zi qaytarganda kerak emas. (`POST /returns/` da `X-Supervisor-Grant` sarlavhasi ham bo'ladi.)",
        examples=[None],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "external_id": "R-1788933224242-4",
                    "sale_id": 8100,
                    "sale_external_id": "S-1788933224242-4",
                    "total_amount": 25000,
                    "discount_amount": 0,
                    "reason": "Sifatsiz mahsulot",
                    "returned_at": "2026-09-09T13:10:00",
                    "items": [
                        {"product_id": 1, "quantity": 0.5, "price": 50000, "discount": 0, "amount": 25000}
                    ],
                    "payments": [
                        {"payment_type": "CASH", "amount": 25000, "cashbox_id": 1}
                    ],
                }
            ]
        }
    )


class ReturnPaymentResponse(BaseModel):
    """Qaytarish to'lovi (javob) — pul qaysi kassadan chiqqani."""

    id: int = Field(description="To'lov qatori id.", examples=[1])
    payment_type: PaymentType = Field(
        description="Tur: CASH, CARD, TRANSFER, BONUS, OTHER; DEBT — pul berilmay mijoz qarzi kamaytirilgan.",
        examples=["CASH"],
    )
    amount: Decimal = Field(description="Qaytarilgan summa (so'm).", examples=[25000])
    status: PaymentStatus = Field(
        description="COMPLETED — amalda; CANCELLED — bekor qilingan.",
        examples=["COMPLETED"],
    )
    cashbox_id: Optional[int] = Field(
        None,
        description="Pul chiqqan kassa id; POS ko'rsatmagan bo'lsa asl sotuv kassasi.",
        examples=[1],
    )
    cashbox_external_id: Optional[str] = Field(
        None, description="Shu kassaning 1C kodi.", examples=["K-01"]
    )
    currency: str = Field("UZS", description="Qator valyutasi (UZS — so'm).", examples=["UZS"])
    currency_rate: Decimal = Field(Decimal("1"), description="Qator kursi (so'mda 1).", examples=[1])
    amount_cur: Optional[Decimal] = Field(None, description="Summa o'z valyutasida; so'm qatorida null.", examples=[None])

    model_config = ConfigDict(from_attributes=True)


class ReturnItemResponse(BaseModel):
    """Qaytarish qatori (javob)."""

    id: int = Field(description="Qator id.", examples=[1])
    product_id: int = Field(description="Tovar id.", examples=[1])
    product_external_id: Optional[str] = Field(
        None, description="Tovarning 1C kodi.", examples=["76315"]
    )
    quantity: Decimal = Field(description="Qaytarilgan miqdor (3 xona kasr).", examples=[0.5])
    price: Decimal = Field(description="Bir birlik narxi (so'm).", examples=[50000])
    discount: Decimal = Field(
        Decimal("0"), description="Qator chegirmasi (so'm).", examples=[0]
    )
    amount: Decimal = Field(description="Qator summasi (so'm), brutto.", examples=[25000])
    price_cur: Optional[Decimal] = Field(None, description="Narx sotuv valyutasida; so'mda null.", examples=[None])
    amount_cur: Optional[Decimal] = Field(None, description="Qator summasi sotuv valyutasida; so'mda null.", examples=[None])
    _for_1c: ClassVar[bool] = False             # `ReturnItem1CResponse` da True — `SaleItemResponse` dagi kabi
    # `is_bundle` `bundle` dan OLDIN (sotuv qatoridagi kabi); qiymati `_is_bundle` da doim `bundle` dan
    is_bundle: bool = Field(
        False,
        description="Qator to'plam (sovg'a to'plami) mi: `true` — `bundle` da tarkibi bor, `false` — oddiy "
        "tovar. `bundle` dan hisoblanadi — 1C qatorni `bundle` ni tekshirmasdan ajratsin "
        "(sotuv qatoridagi `is_bundle` bilan bir xil ma'no; 1C ga yuboriladigan qaytarish "
        "hujjatidagi `is_bundle` ham shu).",
        examples=[False], json_schema_extra={"readOnly": True})
    bundle: Optional[dict] = Field(
        None,
        description="«To'plam qaytarish» tamg'asi: qator to'plam (sovg'a to'plami) bo'lsa — SOTUV paytidagi tarkibi "
        "(`SaleReturnItem.bundle`, `sale_items.bundle` suratidan) `{\"v\": 1, \"items\": [{\"product_id\", "
        "\"external_id\", \"name\", \"unit\", \"quantity\" (bitta to'plamdagi), \"total_quantity\" (shu qaytarish "
        "qatoridagi jami: `quantity` × qator miqdori), \"mode\": SUBTRACT|ADD, \"unit_price\"?, \"price\"?, "
        "\"discount\"?, \"amount\"?}]}`. Oddiy qatorda null. `unit_price` — tovarning SOTUV paytidagi o'z narxi (bir "
        "dona, so'm). `amount` — SHU qaytarish qatorida shu tovarga qaytgan summa (so'm): qaytarish qatorining `amount` − "
        "`discount` ichidagi tovarlarga sotuvda to'langan ulushda bo'lingan, yig'indisi aynan teng; `discount` 0, `price` "
        "= `amount` (bir dona narxi EMAS). `amount` yo'q qatorda (2026-12-07 gacha yozilgan qaytarish) `price` / "
        "`discount` — butun SOTUV qatoriniki. To'plam faqat butunligicha qaytarilgani uchun `quantity` — butun son.",
        examples=[None],
    )

    @model_validator(mode="after")
    def _is_bundle(self):
        from apps.product.bundles import for_response

        # + `total_quantity`; 1C ko'rinishida `price` — bir dona narxi
        self.bundle = for_response(self.bundle, self.quantity, old_amount=False, onec=self._for_1c)
        self.is_bundle = self.bundle is not None        # HAR DOIM `bundle` dan — kelgan qiymatga ishonilmaydi
        return self

    model_config = ConfigDict(from_attributes=True, json_schema_extra=_is_bundle_always)


class ReturnResponse(BaseModel):
    """Qaytarish (javob): asl sotuv va filial/ombor/kassa/mijozning 1C kodlari bilan."""

    id: int = Field(description="Qaytarishning TezSavdo ichki id si.", examples=[301])
    external_id: str = Field(
        description="POS bergan unikal qaytarish raqami.", examples=["R-1788933224242-4"]
    )
    sale_id: int = Field(description="Asl sotuv id.", examples=[8100])
    # 1C kodlari — qaytarishni sotuv va filialga bog'lash uchun
    sale_external_id: Optional[str] = Field(
        None, description="Asl sotuvning POS raqami.", examples=["S-1788933224242-4"]
    )
    branch_external_id: Optional[str] = Field(
        None, description="Filialning 1C kodi (asl sotuvdan).", examples=["1"]
    )
    warehouse_external_id: Optional[str] = Field(
        None, description="Tovar qaytgan omborning 1C kodi.", examples=["003"]
    )
    cashbox_external_id: Optional[str] = Field(
        None, description="Asl sotuv kassasining 1C kodi.", examples=["K-01"]
    )
    cashier_1c_id: Optional[int] = Field(
        None,
        description="Qaytarishni rasmiylashtirgan xodimning 1C kodi; biriktirilmagan bo'lsa null.",
        examples=[4242],
    )
    cashier_name: Optional[str] = Field(
        None, description="Xodimning ismi (bo'lmasa username).", examples=["Vali Aliyev"]
    )
    # Sotuvdagi kabi ichki id'lar va mijoz (asl sotuvdan)
    branch_id: Optional[int] = Field(
        None, description="Filial id (asl sotuvdan).", examples=[5]
    )
    warehouse_id: Optional[int] = Field(
        None, description="Ombor id (asl sotuvdan).", examples=[4]
    )
    cashbox_id: Optional[int] = Field(
        None, description="Kassa id (asl sotuvdan).", examples=[1]
    )
    customer_id: Optional[int] = Field(
        None, description="Mijoz id (asl sotuvdan); mijozsiz bo'lsa null.", examples=[1]
    )
    customer_external_id: Optional[str] = Field(
        None, description="Mijozning 1C kodi.", examples=["K-0001"]
    )
    total_amount: Decimal = Field(description="Qaytarilgan jami summa (so'm) = debt_amount + paid_amount.", examples=[25000])
    debt_amount: Decimal = Field(
        Decimal("0"),
        description=(
            "Qaytarish summasining mijoz QARZIDAN ayirilgan qismi — pul berilmagan. Server hisoblaydi: kassir aniq "
            "ko'rsatgan (`debt_amount` / `payments[]` DEBT) yoki avtomatik (eski kassa — shu sotuvdan qolgan qarzgacha). "
            "1C: `customer_external_id` mijoz qarzini shuncha kamaytiradi, kassa harakati yo'q."
        ),
        examples=[0],
    )
    paid_amount: Decimal = Field(
        Decimal("0"),
        description=(
            "Mijozga PUL bilan qaytarilgan qism = total_amount − debt_amount. 1C: `payments[]` dagi DEBT bo'lmagan "
            "qatorlar bo'yicha kassadan chiqim (qator bo'lmasa — asl sotuv kassasidan)."
        ),
        examples=[25000],
    )
    # Valyutadagi sotuv qaytarishi: yuqoridagi summalar so'mda (sotuv kursi bilan)
    currency: str = Field("UZS", description="Qaytarish valyutasi = asl sotuv valyutasi (UZS — so'm).", examples=["UZS"])
    currency_rate: Decimal = Field(Decimal("1"), description="Asl sotuv kursi (so'mda 1).", examples=[1])
    total_amount_cur: Optional[Decimal] = Field(None, description="Jami summa sotuv valyutasida; so'mda null.", examples=[None])
    debt_amount_cur: Optional[Decimal] = Field(
        None, description="Qarzdan ayirilgan qism sotuv valyutasida (mijozning shu valyutadagi qarzi shuncha kamaygan); "
                          "so'mda null.", examples=[None])
    discount_amount: Decimal = Field(
        Decimal("0"), description="Qaytarilgan tovarlardagi umumiy chegirma (so'm).", examples=[0]
    )
    reason: Optional[str] = Field(
        None, description="Qaytarish sababi.", examples=["Sifatsiz mahsulot"]
    )
    cashier_id: Optional[int] = Field(
        None, description="Rasmiylashtirgan foydalanuvchi id.", examples=[193]
    )
    approved_by: Optional[int] = Field(
        None, description="Oddiy kassirning qaytarishini tasdiqlagan xodim id si (o'zi qaytarganda null).", examples=[7]
    )
    approved_by_name: Optional[str] = Field(
        None, description="Tasdiqlagan xodimning ismi (asosiy kassir, supervayzer, menejer, admin…).", examples=["Bobur Karimov"]
    )
    returned_at: Optional[datetime] = Field(
        None, description="Qaytarish vaqti.", examples=["2026-09-09T13:10:00"]
    )
    synced_to_1c: bool = Field(
        description="1C'ga yetkazilganmi — worker muvaffaqiyatli yuborgach true.",
        examples=[False],
    )
    onec_document_id: Optional[str] = Field(
        None, description="1C hujjat raqami (1C javobidan); yo'q bo'lsa null.", examples=["РТ-000124"]
    )
    # Bekor qilish (storno): yozuv o'chirilmaydi, status CANCELLED — hisobotlarga kirmaydi
    status: str = Field(
        "COMPLETED",
        description="Qaytarish holati: COMPLETED — amalda; CANCELLED — bekor qilingan (adashib qaytarilgan: tovar "
                    "ombordan qayta chiqqan, qarz tiklangan, hisobotlarga kirmaydi). 1C: CANCELLED qaytarishni storno qiladi.",
        examples=["COMPLETED"],
    )
    cancelled_at: Optional[datetime] = Field(None, description="Bekor qilingan vaqt (CANCELLED bo'lsa).", examples=[None])
    cancelled_by: Optional[str] = Field(None, description="Kim bekor qildi: «1C» yoki username.", examples=[None])
    cancel_reason: Optional[str] = Field(None, description="Bekor qilish sababi.", examples=[None])
    fiscal_status: str = Field("NOT_REQUIRED", description="Qaytarish chekining fiskal holati: NOT_REQUIRED, PENDING, DONE, FAILED.", examples=["DONE"])
    fiscal_number: Optional[str] = Field(None, description="Fiskal moduldagi qaytarish cheki raqami.", examples=["2479"])
    fiscal_sign: Optional[str] = Field(None, examples=["256123630126"])
    terminal_id: Optional[str] = Field(None, examples=["UZ210317222048"])
    fiscal_time: Optional[str] = Field(None, examples=["20260305235900"])
    qr_code: Optional[str] = Field(None, description="OFD havolasi (QR).")
    created_at: datetime = Field(
        description="Serverga yozilgan vaqt.", examples=["2026-09-09T13:10:05"]
    )
    items: list[ReturnItemResponse] = Field(
        [],
        description="Qaytarilgan tovarlar.",
        examples=[[{"id": 1, "product_id": 1, "product_external_id": "76315", "quantity": 0.5, "price": 50000, "discount": 0, "amount": 25000}]],
    )
    payments: list[ReturnPaymentResponse] = Field(
        [],
        description="Pul qaysi kassadan qaytarilgani.",
        examples=[[{"id": 1, "payment_type": "CASH", "amount": 25000, "status": "COMPLETED", "cashbox_id": 1, "cashbox_external_id": "K-01"}]],
    )

    model_config = ConfigDict(from_attributes=True)


class ReturnItem1CResponse(ReturnItemResponse):
    """1C o'qiydigan qaytarish qatori (`GET /branch-data/{code}/returns`) — `ReturnItemResponse` ning o'zi, bitta farq
    bilan: to'plam ichidagi tovarda `price` — BIR DONA uchun qaytgan summa (`SaleItem1CResponse` dagi kabi)."""

    _for_1c: ClassVar[bool] = True
    bundle: Optional[dict] = Field(
        None,
        description="«To'plam qaytarish» tamg'asi: qator to'plam (sovg'a to'plami) bo'lsa — SOTUV paytidagi tarkibi "
        "`{\"v\": 1, \"items\": [{\"product_id\", \"external_id\", \"name\", \"unit\", \"quantity\" (bitta to'plamdagi), "
        "\"total_quantity\", \"mode\": SUBTRACT|ADD, \"unit_price\"?, \"price\"?, \"discount\"?, \"amount\"?}]}`. "
        "Oddiy qatorda null. `total_quantity` — SHU qaytarishdagi jami miqdor, `amount` — shu qaytarishda shu tovarga "
        "qaytgan summa (yig'indisi = qaytarish qatorining `amount` − `discount`), `discount` 0, `price` — BIR DONA uchun "
        "qaytgan summa (`amount` ÷ `total_quantity`, 2 xonagacha yaxlitlangan — aniq pul `amount` da), `unit_price` — "
        "tovarning sotuv paytidagi do'kon narxi. `amount` yo'q qatorda (2026-12-07 gacha yozilgan qaytarish) `price` / "
        "`discount` — butun SOTUV qatoriniki, o'zgartirilmaydi. `GET /returns/` javobida `price` boshqa ma'noda — "
        "`amount` bilan bir xil son (kassa kontrakti).",
        examples=[None],
    )


class Return1CResponse(ReturnResponse):
    """1C uchun qaytarish (`GET /branch-data/{code}/returns`) — `ReturnResponse` ning o'zi; to'plam ichidagi tovarda
    `price` — bir dona uchun qaytgan summa (`ReturnItem1CResponse`)."""

    items: list[ReturnItem1CResponse] = Field(
        [],
        description="Qaytarilgan tovarlar.",
        examples=[[{"id": 1, "product_id": 1, "product_external_id": "76315", "quantity": 0.5, "price": 50000, "discount": 0, "amount": 25000}]],
    )


# ---------- Qaytarishni bekor qilish (storno) ----------
class ReturnCancelRequest(BaseModel):
    """Qaytarishni bekor qilish tanasi (POST /api/v1/returns/{id}/cancel). Tana ixtiyoriy.
    Adashib qaytarilgan chek uchun: qaytarish o'chirilmaydi, status CANCELLED, tovar ombordan qayta
    chiqadi, mijoz qarzi tiklanadi, 1C'ga RETURN/CANCEL boradi."""

    reason: str = Field(
        default="",
        max_length=500,
        description="Bekor qilish sababi (≤500 belgi); admin panel, sinxronizatsiya jurnali va kassada ko'rinadi.",
        examples=["Kassir adashib qaytargan"],
    )
    cancelled_at: Optional[datetime] = Field(
        None, description="Bekor qilingan vaqt (ISO 8601). Berilmasa — server vaqti.", examples=["2026-11-07T12:45:00"],
    )
    onec_document_id: Optional[str] = Field(
        default=None, max_length=100,
        description="1C'dagi storno hujjati raqami (≤100 belgi) — qaytarishning onec_document_id siga yoziladi.",
        examples=["СТВ-000012"],
    )
    supervisor_grant: Optional[str] = Field(
        None,
        description="Oddiy kassir uchun bir martalik rahbar tasdig'i (verify-supervisor, `action: \"return\"`) — "
                    "qaytarish yaratishdagi kabi; `X-Supervisor-Grant` sarlavhasi ham bo'ladi.",
    )


class RemovedStock(BaseModel):
    """Qaytarish bekor qilinganda ombordan qayta chiqqan tovar."""

    product_id: int = Field(description="Tovar id.", examples=[1])
    product_external_id: Optional[str] = Field(None, description="Tovarning 1C kodi.", examples=["76315"])
    warehouse_id: Optional[int] = Field(None, description="Ombor id.", examples=[4])
    warehouse_external_id: Optional[str] = Field(None, description="Omborning 1C kodi.", examples=["003"])
    quantity: Decimal = Field(description="Ombordan chiqqan miqdor (qaytarishda kirgani).", examples=[1.5])
    new_quantity: Optional[Decimal] = Field(None, description="Chiqqandan keyingi ombor qoldig'i.", examples=[12.87])


class ReturnCancelResponse(BaseModel):
    """Qaytarishni bekor qilish natijasi: holat, ombordan chiqqan tovar, mijozdan qaytarib olinadigan pul, tiklangan qarz."""

    id: int = Field(description="Qaytarish id.", examples=[301])
    external_id: str = Field(description="Qaytarish raqami.", examples=["R-1788933224242-4"])
    sale_id: int = Field(description="Asl sotuv id.", examples=[8100])
    sale_external_id: Optional[str] = Field(None, description="Asl sotuvning POS raqami.", examples=["S-1788933224242-4"])
    sale_status: SaleStatus = Field(
        description="Sotuvning bekor qilishdan keyingi holati: faol qaytarish qolmasa COMPLETED, aks holda PARTIAL_RETURN/RETURNED.",
        examples=["COMPLETED"],
    )
    status: str = Field(description="Qaytarish holati — CANCELLED.", examples=["CANCELLED"])
    cancelled_at: Optional[datetime] = Field(None, examples=["2026-11-07T12:45:00"])
    cancelled_by: Optional[str] = Field(None, description="Kim bekor qildi: «1C» yoki username.", examples=["oqtepa_kassir"])
    cancel_reason: Optional[str] = Field(None, examples=["Kassir adashib qaytargan"])
    fiscal_status: str = Field("NOT_REQUIRED", description="Qaytarish chekining fiskal holati (DONE bo'lsa bekor qilinmaydi).")
    onec_document_id: Optional[str] = Field(None, examples=["СТВ-000012"])
    already_cancelled: bool = Field(
        False, description="true — allaqachon bekor qilingan edi, hech narsa o'zgarmadi (idempotent); ro'yxatlar bo'sh.",
    )
    total_amount: Decimal = Field(description="Qaytarish summasi.", examples=[25000])
    removed_stocks: list[RemovedStock] = Field([], description="Ombordan qayta chiqqan tovarlar.")
    reclaimed_payments: list[ReversedPayment] = Field(
        [], description="Kassir mijozdan qaytarib oladigan pul (qaytarishda naqd/karta bilan berilgani).",
        examples=[[{"payment_type": "CASH", "amount": 25000, "cashbox_id": 1, "cashbox_external_id": "K-01"}]],
    )
    bonus_reclaimed: Decimal = Field(
        Decimal("0"),
        description="Qaytarishda mijoz bonus balansiga qaytarilgan summa (BONUS qatori) — yana yechildi. Balans yetmasa qaytarish bekor qilinmaydi (400).",
        examples=[0],
    )
    customer_debt_restored: Decimal = Field(
        Decimal("0"), description="Mijozga qayta yozilgan qarz (qaytarishda qarzdan ayirilgan qism); 0 — bo'lmagan.",
        examples=[0],
    )
    currency: str = Field("UZS", description="Qaytarish (asl sotuv) valyutasi.", examples=["UZS"])
    customer_debt_restored_cur: Optional[Decimal] = Field(
        None, description="Valyutadagi sotuvda: qayta yozilgan qarz sotuv valyutasida; so'mda null.", examples=[None])


SaleDeleteResponse.model_rebuild()      # `cancelled_returns` — pastroqda e'lon qilingan sinfga ishora


# ---------- Sotuvni tahrirlash (tarix bilan) ----------
class SaleUpdateItem(BaseModel):
    """Tahrirdagi yangi sotuv qatori. Tovar product_external_id (1C kodi) YOKI
    product_id bilan ko'rsatiladi — biri shart, external_id ustun."""

    product_id: Optional[int] = Field(
        None,
        description="Tovar id (product_external_id berilmaganda ishlatiladi). Topilmasa 400.",
        examples=[1],
    )
    product_external_id: Optional[str] = Field(
        None,
        description="Tovarning 1C kodi; berilsa product_id dan ustun. Topilmasa 400.",
        examples=["76315"],
    )
    quantity: Decimal = Field(
        gt=0,
        description="Yangi miqdor (0 dan katta, 3 xona kasr). Eski miqdor bilan farqi omborga qo'llanadi (SALE_EDIT). "
                    "To'plam (sovg'a to'plami) qatorida — butun son; ichidagi tovarlar yuborilmaydi: server ularni sotuv "
                    "paytidagi tarkibdan hisoblab, omborda shu farqqa o'zi qaytaradi / chiqaradi.",
        examples=[2],
    )
    price: Decimal = Field(ge=0, description="Bir birlik narxi (so'm).", examples=[50000])
    discount: Decimal = Field(
        Decimal("0"), description="Qator chegirmasi (so'm). Berilmasa 0.", examples=[0]
    )
    # Berilmasa: quantity * price - discount
    amount: Optional[Decimal] = Field(
        None,
        description="Qator summasi (so'm). Berilmasa server hisoblaydi: quantity × price − discount.",
        examples=[100000],
    )
    promotion_id: Optional[int] = Field(None, description="Qatorga qo'llangan aksiya id (ixtiyoriy, ma'lumot).", examples=[None])
    promotion_name: Optional[str] = Field(None, max_length=200, description="Aksiya nomi / chekdagi matni.", examples=[None])
    promo_discount: Decimal = Field(Decimal("0"), ge=0, description="discount ning aksiyadan kelgan qismi (so'm).", examples=[0])


class SaleUpdatePayment(BaseModel):
    """Tahrirdagi yangi to'lov qatori. Kassa cashbox_external_id (1C kodi) yoki
    cashbox_id bilan; ikkalasi ham berilmasa sotuv kassasi."""

    payment_type: PaymentType = Field(
        description="To'lov turi: CASH, CARD, TRANSFER, BONUS, DEBT (nasiya), OTHER.",
        examples=["CASH"],
    )
    amount: Decimal = Field(
        gt=0,
        description="Summa (so'm), 0 dan katta. payments[] yig'indisi yangi total_amount ga teng bo'lishi kerak "
                    "(±0.01); 1 so'mgacha farq naqd yaxlitlash deb qabul qilinadi — server qatorni tuzatib, qaytimni yozadi.",
        examples=[100000],
    )
    cashbox_id: Optional[int] = Field(
        None,
        description="Kassa id (cashbox_external_id berilmaganda). Berilmasa — sotuv kassasi. Sotuv filialiga tegishli bo'lishi shart.",
        examples=[1],
    )
    cashbox_external_id: Optional[str] = Field(
        None,
        description="Kassaning 1C kodi; berilsa cashbox_id dan ustun. Topilmasa 400.",
        examples=["K-01"],
    )


class SaleUpdateRequest(BaseModel):
    """Faqat yuborilgan maydonlar o'zgaradi. items/payments berilsa — to'liq
    almashtiriladi (farq qoldiq va qarzga qo'llanadi).

    PATCH /api/v1/sales/{id}. Oldingi holat sale_revisions da saqlanadi
    (GET /api/v1/sales/{id}/history), sotuvda revision +1. Bekor qilingan yoki
    qaytarish hujjati bor sotuv tahrirlanmaydi (400). Hech narsa o'zgarmasa —
    yozilmaydi, javobda no_change=true."""

    reason: str = Field(
        default="",
        max_length=500,
        description="Tahrir sababi (≤500 belgi); tarixda (history) va panelda ko'rinadi. Berilmasa bo'sh.",
        examples=["Kassir 1.5 kg deb urgan, aslida 2 kg"],
    )
    # Kutilgan joriy versiya — berilsa va mos kelmasa, tahrir rad etiladi
    revision: Optional[int] = Field(
        None,
        description="Kutilgan joriy versiya (GET sotuvdagi revision). Berilsa va mos kelmasa tahrir 400 bilan rad etiladi — parallel tahrirdan himoya. Berilmasa tekshirilmaydi.",
        examples=[0],
    )
    customer_id: Optional[int] = Field(
        None,
        description="Yangi mijoz id (mijozni almashtirish); eski mijozning shu sotuvdan qarzi yopilib, yangisiga ochiladi. customer_external_id berilsa u ustun; boshqa kompaniya mijozi — 400. Berilmasa o'zgarmaydi.",
        examples=[1],
    )
    customer_external_id: Optional[str] = Field(
        None,
        description="Yangi mijozning 1C kodi (o'z kompaniyasida qidiriladi); customer_id dan ustun. Topilmasa 400.",
        examples=["K-0001"],
    )
    clear_customer: bool = Field(
        False,
        description="true — sotuvdan mijozni olib tashlash (eski mijozning shu sotuvdan qolgan qarzi yopiladi); customer_id/customer_external_id e'tiborga olinmaydi. Berilmasa false.",
        examples=[False],
    )
    sold_at: Optional[datetime] = Field(
        None,
        description="Yangi sotuv vaqti (ISO 8601). Berilmasa o'zgarmaydi.",
        examples=["2026-09-09T12:30:00"],
    )
    discount_amount: Optional[Decimal] = Field(
        default=None,
        ge=0,
        description="Yangi umumiy chegirma (so'm, ≥0). Berilmasa o'zgarmaydi.",
        examples=[0],
    )
    total_amount: Optional[Decimal] = Field(
        default=None,
        ge=0,
        description="Yangi jami summa (so'm). Berilsa Σ items[].amount − discount_amount ga teng bo'lishi shart (±0.01); berilmasa server o'zi hisoblaydi. Jami o'zgarib payments[] yuborilmasa: to'lov bitta bo'lsa u moslashadi, bir nechta bo'lsa 400.",
        examples=[100000],
    )
    items: Optional[list[SaleUpdateItem]] = Field(
        default=None,
        min_length=1,
        description="Yangi TO'LIQ qatorlar ro'yxati (kamida 1 ta) — eski qatorlar almashadi; har tovar bo'yicha miqdor farqi omborga qo'llanadi. Berilmasa qatorlar o'zgarmaydi.",
        examples=[[{"product_id": 1, "product_external_id": "76315", "quantity": 2, "price": 50000, "discount": 0, "amount": 100000}]],
    )
    payments: Optional[list[SaleUpdatePayment]] = Field(
        None,
        description="Yangi TO'LIQ to'lovlar ro'yxati — eskilari almashadi; yig'indi yangi total_amount ga teng bo'lishi shart. Berilmasa o'zgarmaydi (jami o'zgarganda total_amount dagi qoida).",
        examples=[[
            {"payment_type": "CASH", "amount": 50000, "cashbox_id": 1, "cashbox_external_id": "K-01"},
            {"payment_type": "DEBT", "amount": 50000, "cashbox_id": 1, "cashbox_external_id": "K-01"},
        ]],
    )
    onec_document_id: Optional[str] = Field(
        default=None,
        max_length=100,
        description="1C hujjat raqami (≤100 belgi) — sotuvga yoziladi. Berilmasa o'zgarmaydi.",
        examples=["РТ-000123"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "reason": "Kassir 1.5 kg deb urgan, aslida 2 kg",
                    "revision": 0,
                    "customer_id": 1,
                    "customer_external_id": "K-0001",
                    "clear_customer": False,
                    "sold_at": "2026-09-09T12:30:00",
                    "discount_amount": 0,
                    "total_amount": 100000,
                    "items": [
                        {
                            "product_id": 1,
                            "product_external_id": "76315",
                            "quantity": 2,
                            "price": 50000,
                            "discount": 0,
                            "amount": 100000,
                        }
                    ],
                    "payments": [
                        {"payment_type": "CASH", "amount": 50000, "cashbox_id": 1, "cashbox_external_id": "K-01"},
                        {"payment_type": "DEBT", "amount": 50000, "cashbox_id": 1, "cashbox_external_id": "K-01"},
                    ],
                    "onec_document_id": "РТ-000123",
                }
            ]
        }
    )


class SaleStockChange(BaseModel):
    """Tahrirdan keyin ombor qoldig'ining o'zgarishi (bitta tovar)."""

    product_id: int = Field(description="Tovar id.", examples=[1])
    product_external_id: Optional[str] = Field(
        None, description="Tovarning 1C kodi.", examples=["76315"]
    )
    warehouse_id: Optional[int] = Field(None, description="Ombor id.", examples=[4])
    warehouse_external_id: Optional[str] = Field(
        None, description="Omborning 1C kodi.", examples=["003"]
    )
    # Ombor qoldig'i qancha o'zgardi: minus — qo'shimcha sotildi, plus — qaytdi
    delta: Decimal = Field(
        description="Qoldiq o'zgarishi: manfiy — qo'shimcha sotildi (miqdor oshdi), musbat — omborga qaytdi (miqdor kamaydi yoki tovar olib tashlandi).",
        examples=[-0.5],
    )
    new_quantity: Optional[Decimal] = Field(
        None, description="Tahrirdan keyingi ombor qoldig'i.", examples=[13.87]
    )


class SaleUpdateResponse(BaseModel):
    """Tahrir natijasi: yangi versiya, nima o'zgargani, summalar, qoldiq va qarz o'zgarishi."""

    id: int = Field(description="Sotuv id.", examples=[8100])
    external_id: str = Field(
        description="Sotuvning POS raqami.", examples=["S-1788933224242-4"]
    )
    revision: int = Field(
        description="Tahrirdan KEYINGI versiya raqami (no_change bo'lsa — joriy).",
        examples=[1],
    )
    # Yuborilgan o'zgarishlar joriy holat bilan bir xil — hech narsa yozilmadi
    no_change: bool = Field(
        False,
        description="true — yuborilgan holat joriy holat bilan bir xil, hech narsa yozilmadi (idempotent), tarixga yozuv qo'shilmadi.",
        examples=[False],
    )
    changed: list[str] = Field(
        [],
        description="O'zgargan maydonlar: customer, sold_at, discount_amount, total_amount, items, payments, onec_document_id.",
        examples=[["items", "total_amount", "payments"]],
    )
    edited_at: Optional[datetime] = Field(
        None, description="Tahrir vaqti.", examples=["2026-09-09T13:00:00"]
    )
    edited_by: Optional[str] = Field(
        None, description="Kim tahrirladi: «1C» yoki username.", examples=["oqtepa_sotuvchi"]
    )
    total_amount: Decimal = Field(description="Yangi jami summa (so'm).", examples=[100000])
    discount_amount: Decimal = Field(description="Yangi umumiy chegirma (so'm).", examples=[0])
    debt_amount: Decimal = Field(
        Decimal("0"),
        description="Tahrirdan keyin qarzga qolgan summa: total − DEBT bo'lmagan to'lovlar.",
        examples=[50000],
    )
    paid_amount: Decimal = Field(
        Decimal("0"),
        description="Tahrirdan keyin to'langan summa (DEBT bo'lmagan to'lovlar yig'indisi).",
        examples=[50000],
    )
    customer_id: Optional[int] = Field(
        None, description="Tahrirdan keyingi mijoz id; olib tashlangan bo'lsa null.", examples=[1]
    )
    customer_external_id: Optional[str] = Field(
        None, description="Shu mijozning 1C kodi.", examples=["K-0001"]
    )
    stock_changes: list[SaleStockChange] = Field(
        [],
        description="Har tovar bo'yicha ombor qoldig'i o'zgarishi (miqdor o'zgargan qatorlar uchun).",
        examples=[[{"product_id": 1, "product_external_id": "76315", "warehouse_id": 4, "warehouse_external_id": "003", "delta": -0.5, "new_quantity": 13.87}]],
    )
    # Mijoz qarzi qancha o'zgardi (+ oshdi, − kamaydi); mijoz almashsa — yangisiniki
    customer_debt_delta: Decimal = Field(
        Decimal("0"),
        description="Mijoz qarzi qancha o'zgardi (so'm): + oshdi, − kamaydi; mijoz almashsa — yangi mijozga ochilgan qarz.",
        examples=[25000],
    )
    # Mijoz almashganda eski mijozning shu sotuvdan yopilgan qarzi
    previous_customer_debt_closed: Decimal = Field(
        Decimal("0"),
        description="Mijoz almashganda eski mijozning shu sotuvdan yopilgan qarzi (so'm); almashmasa 0.",
        examples=[0],
    )


class SaleImportResponse(BaseModel):
    """SALE import natijasi (POST /api/v1/sync/from-1c): sotuv yozildi yoki allaqachon bor edi — idempotent."""

    external_id: str = Field(
        description="Sotuvning 1C/POS raqami (idempotentlik kaliti).", examples=["1C-SALE-000123"]
    )
    sale_id: int = Field(
        description="Bazadagi sotuv id.", examples=[8100]
    )
    created: bool = Field(
        False,
        description="true — sotuv yangi yozildi; false — yozilmadi (duplicate).",
        examples=[True],
    )
    duplicate: bool = Field(
        False,
        description="true — shu external_id bazada bor edi, hech narsa o'zgarmadi (idempotent).",
        examples=[False],
    )
    apply_stock: Optional[bool] = Field(
        None,
        description="So'rovdagi `apply_stock` qiymati: true — qoldiq shu sotuv bilan kamaytirildi (faqat yangi yozilganda keladi).",
        examples=[False],
    )
    total_amount: Optional[float] = Field(
        None,
        description="Sotuv jami summasi, so'm (faqat yangi yozilganda keladi).",
        examples=[250000],
    )
    cashier_id: Optional[int] = Field(
        None,
        description="Biriktirilgan kassir id (`cashier_1c_id`/`cashier_id` yuborilgan bo'lsa; faqat yangi yozilganda keladi). Berilmasa — kassir biriktirilmagan.",
        examples=[6],
    )


class SaleRevisionResponse(BaseModel):
    """Sotuv tahrir tarixining bir yozuvi (GET /api/v1/sales/{id}/history): kim, qachon, nega, nima o'zgargani va oldingi/keyingi to'liq holat."""

    id: int = Field(description="Tarix yozuvi id.", examples=[1])
    revision: int = Field(
        description="Tahrirdan keyingi versiya raqami (sales.revision bilan bir xil).",
        examples=[1],
    )
    changed_at: datetime = Field(
        description="Tahrir vaqti.", examples=["2026-09-09T13:00:00"]
    )
    changed_by: Optional[str] = Field(
        None, description="Kim tahrirladi: «1C» yoki username.", examples=["oqtepa_sotuvchi"]
    )
    source: str = Field(
        description="Tahrir manbai: 1C (from-1c SALE_UPDATE), api (PATCH /sales/{id}), admin (admin panel).",
        examples=["api"],
    )
    reason: Optional[str] = Field(
        None, description="Tahrir sababi.", examples=["Kassir 1.5 kg deb urgan, aslida 2 kg"]
    )
    diff: dict = Field(
        description="Nima o'zgargani: changed[], fields{from,to}, items[] (tovar farqlari), payments{from,to}, stock_changes[], customer_debt_delta.",
        examples=[{
            "changed": ["items", "total_amount"],
            "fields": {"total_amount": {"from": "75000.00", "to": "100000.00"}},
            "items": [{"product_id": 1, "product_external_id": "76315", "from": {"quantity": "1.500", "price": "50000.00", "discount": "0.00", "amount": "75000.00"}, "to": {"quantity": "2.000", "price": "50000.00", "discount": "0.00", "amount": "100000.00"}}],
            "payments": None,
            "stock_changes": [{"product_id": 1, "product_external_id": "76315", "warehouse_id": 4, "warehouse_external_id": "003", "delta": "-0.500", "new_quantity": "13.870"}],
            "customer_debt_delta": "0.00",
            "previous_customer_debt_closed": "0.00",
        }],
    )
    before: dict = Field(
        description="Tahrirdan OLDINGI to'liq holat: sarlavha, items[], payments[] (JSON surati).",
        examples=[{
            "external_id": "S-1788933224242-4", "branch_id": 5, "warehouse_id": 4, "cashbox_id": 1, "cashbox_external_id": "K-01",
            "customer_id": 1, "customer_external_id": "K-0001", "total_amount": "75000.00", "discount_amount": "0.00",
            "sold_at": "2026-09-09T12:30:00", "status": "COMPLETED", "revision": 0,
            "items": [{"product_id": 1, "product_external_id": "76315", "quantity": "1.500", "price": "50000.00", "discount": "0.00", "amount": "75000.00"}],
            "payments": [{"payment_type": "CASH", "amount": "75000.00", "cashbox_id": 1, "cashbox_external_id": "K-01"}],
        }],
    )
    after: dict = Field(
        description="Tahrirdan KEYINGI to'liq holat (before bilan bir xil tuzilishda).",
        examples=[{
            "external_id": "S-1788933224242-4", "branch_id": 5, "warehouse_id": 4, "cashbox_id": 1, "cashbox_external_id": "K-01",
            "customer_id": 1, "customer_external_id": "K-0001", "total_amount": "100000.00", "discount_amount": "0.00",
            "sold_at": "2026-09-09T12:30:00", "status": "COMPLETED", "revision": 1,
            "items": [{"product_id": 1, "product_external_id": "76315", "quantity": "2.000", "price": "50000.00", "discount": "0.00", "amount": "100000.00"}],
            "payments": [{"payment_type": "CASH", "amount": "100000.00", "cashbox_id": 1, "cashbox_external_id": "K-01"}],
        }],
    )

    model_config = ConfigDict(from_attributes=True)
