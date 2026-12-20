from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from apps.customer.demographics import normalize_gender, parse_birth_date
from apps.customer.models import CustomerTransactionType


class CustomerBase(BaseModel):
    """Mijoz (kontragent) — nasiya va loyallik kartasi uchun. Balans manfiy bo'lsa mijoz qarzdor."""

    name: str = Field(
        description="Mijoz nomi / F.I.Sh. (yoki tashkilot nomi).",
        examples=["Aliyev Vali"],
    )
    external_id: Optional[str] = Field(
        None,
        description="1C'dagi kontragent kodi (tashqi id), ≤100 belgi, tizim bo'ylab unikal; sotuv 1C'ga customer_external_id sifatida shu kod bilan qaytadi. Yaratishda berilmasa va kompaniyada 1C sozlangan bo'lsa server mijozni avval 1C'da ochib, 1C bergan kodni yozadi; aks holda null qoladi.",
        examples=["K-0001"],
    )
    phone_number: Optional[str] = Field(
        None,
        description="Telefon (+998...), ≤50 belgi — POS'da mijozni qidirish uchun. Bo'sh satr null ga aylanadi.",
        examples=["+998901234567"],
    )
    phone_number1: Optional[str] = Field(
        None,
        description="Qo'shimcha (ikkinchi) telefon — faqat aloqa uchun, ≤50 belgi; mobil hisobga bog'lanmaydi, qidiruvda ishlatilmaydi. 1C `add_client` ga `phone_number1` bo'lib yuboriladi. Bo'sh satr null ga aylanadi.",
        examples=["+998901237567"],
    )
    card_number: Optional[str] = Field(
        None,
        description="Chegirma/loyallik kartasi raqami (≤100 belgi, unikal) — POS'da karta skanerlashda qidiriladi. Bo'sh satr null ga aylanadi.",
        examples=["CARD-0001"],
    )
    address: Optional[str] = Field(
        None,
        description="Manzil (erkin matn); mijoz 1C'da ochilganda u yerga ham yuboriladi.",
        examples=["Toshkent, Amir Temur ko'chasi 15"],
    )
    company_id: Optional[int] = Field(
        None,
        description="Kompaniya id. ADMIN uchun berilmaydi — o'z kompaniyasi avtomatik; boshqa kompaniya ko'rsatilsa 403 COMPANY_MISMATCH. Faqat SUPERADMIN erkin beradi.",
        examples=[17],
    )
    is_supplier: Optional[bool] = Field(
        None,
        description="Ta'minotchi: mijoz kompaniyaga mahsulot ham yetkazib beradi (shu kompaniyada). Xaridor sifatida hamma narsa avvalgidek; balansni 1C boshqaradi. Yaratishda berilmasa false; 1C `add_client` ga `is_supplier` bo'lib yuboriladi.",
        examples=[False],
    )

    gender: Optional[str] = Field(
        None,
        description="Jinsi: MALE (erkak) yoki FEMALE (ayol); null — ko'rsatilmagan. Sinonimlar qabul qilinadi (erkak/ayol, m/f), boshqa qiymat — 422.",
        examples=["MALE"],
    )
    birth_date: Optional[date] = Field(
        None,
        description="Tug'ilgan sana (YYYY-MM-DD); null — ko'rsatilmagan. Yosh shundan hisoblanadi (`age`). Kelajak sana — 422.",
        examples=["1990-05-14"],
    )
    age: Optional[int] = Field(
        None, ge=0, le=150,
        description="Yosh (yil). KIRITMADA: `birth_date` berilmasa yoshdan taxminiy tug'ilgan sana yoziladi (bugundan N yil oldin); ikkalasi kelsa sana ustun. JAVOBDA: tug'ilgan sanadan hisoblangan yosh (null — sana yo'q).",
        examples=[36],
    )

    @field_validator("gender", mode="before")
    @classmethod
    def _norm_gender(cls, v):
        return normalize_gender(v)

    @field_validator("birth_date", mode="before")
    @classmethod
    def _norm_birth(cls, v):
        return parse_birth_date(v)


class CustomerVia1CCreate(BaseModel):
    """Mijozni avval 1C da ochib, keyin TezSavdo ga yozish uchun.

    Maydonlar 1C ning `add_client` interfeysi bilan bir xil nomlanadi.
    """

    client_name: str = Field(
        min_length=1,
        max_length=255,
        description="Mijoz nomi / F.I.Sh. (1–255 belgi) — so'rovda shu nom bilan keladi; 1C `add_client` ga `name` bo'lib yuboriladi, TezSavdo'da name bo'ladi.",
        examples=["Aliyev Vali"],
    )
    address: Optional[str] = Field(
        None,
        description="Manzil — 1C'ga ham, TezSavdo'ga ham yoziladi. Berilmasa bo'sh.",
        examples=["Toshkent, Amir Temur ko'chasi 15"],
    )
    phone: Optional[str] = Field(
        None,
        description="Telefon (+998...) — 1C `add_client` ga `phone_number` bo'lib yuboriladi, TezSavdo'da phone_number sifatida saqlanadi.",
        examples=["+998901234567"],
    )
    phone_number1: Optional[str] = Field(
        None,
        description="Qo'shimcha (ikkinchi) telefon — faqat aloqa uchun; 1C `add_client` ga `phone_number1` bo'lib yuboriladi.",
        examples=["+998901237567"],
    )
    kind: Optional[str] = Field(
        None,
        description="Mijoz turi: `INDIVIDUAL` yoki `CORPORATE`. Berilmasa `INDIVIDUAL`.",
        examples=["CORPORATE"],
    )
    comment: Optional[str] = Field(
        None,
        description="1C'dagi kontragent izohi — faqat 1C'ga boradi, TezSavdo'da saqlanmaydi.",
        examples=["Kassadan yaratildi"],
    )
    card_number: Optional[str] = Field(
        None,
        description="Loyallik kartasi raqami (unikal) — TezSavdo'da saqlanadi va 1C `add_client` so'roviga `card_number` bo'lib qo'shiladi.",
        examples=["CARD-0001"],
    )
    is_supplier: Optional[bool] = Field(
        None,
        description="Ta'minotchi (kompaniyaga mahsulot ham yetkazib beradi). Berilmasa false; 1C `add_client` ga `is_supplier` bo'lib yuboriladi.",
        examples=[False],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "client_name": "Aliyev Vali",
                    "address": "Toshkent, Amir Temur ko'chasi 15",
                    "phone": "+998901234567",
                    "comment": "Kassadan yaratildi",
                    "card_number": "CARD-0001",
                }
            ]
        }
    )


class CustomerCreate(CustomerBase):
    """Yangi mijoz (POST /api/v1/customers/). Kompaniyada 1C sozlangan va external_id
    berilmagan bo'lsa mijoz avval 1C'da ochiladi va 1C bergan kod bilan yoziladi."""

    comment: Optional[str] = Field(
        None,
        description="Mijoz izohi (ixtiyoriy) — kompaniyada 1C sozlangan bo'lsa 1C'dagi mijoz kartasiga `comment` bo'lib yoziladi; TezSavdo bazasida saqlanmaydi (ustuni yo'q).",
        examples=["Doimiy xaridorimiz"],
    )
    kind: Optional[str] = Field(
        None,
        description="Mijoz turi: `INDIVIDUAL` (oddiy) yoki `CORPORATE` (korporativ). Berilmasa `INDIVIDUAL`. 1C `add_client` ga `kind` bo'lib yuboriladi; global mobil hisob turi ham shu.",
        examples=["CORPORATE"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Aliyev Vali",
                    "external_id": "K-0001",
                    "phone_number": "+998901234567",
                    "card_number": "CARD-0001",
                    "address": "Toshkent, Amir Temur ko'chasi 15",
                    "kind": "INDIVIDUAL",
                    "company_id": 17,
                }
            ]
        }
    )


class CustomerUpdate(BaseModel):
    """Mijozni tahrirlash (PUT /api/v1/customers/{id}). Faqat yuborilgan maydonlar o'zgaradi."""

    name: Optional[str] = Field(
        None, description="Yangi nom / F.I.Sh. Berilmasa o'zgarmaydi.", examples=["Aliyev Vali"]
    )
    external_id: Optional[str] = Field(
        None,
        description="1C'dagi kontragent kodi (≤100 belgi, unikal). Berilmasa o'zgarmaydi.",
        examples=["K-0001"],
    )
    phone_number: Optional[str] = Field(
        None, description="Telefon (+998...). Berilmasa o'zgarmaydi.", examples=["+998901234567"]
    )
    phone_number1: Optional[str] = Field(
        None, description="Qo'shimcha telefon (faqat aloqa uchun). Berilmasa o'zgarmaydi; `\"\"` — tozalaydi.",
        examples=["+998901237567"],
    )
    card_number: Optional[str] = Field(
        None,
        description="Loyallik kartasi raqami (unikal). Berilmasa o'zgarmaydi.",
        examples=["CARD-0001"],
    )
    company_id: Optional[int] = Field(
        None,
        description="Kompaniya id. Boshqa kompaniyaga ko'chirish taqiqlanadi — 403 COMPANY_MISMATCH (faqat SUPERADMIN). Berilmasa o'zgarmaydi.",
        examples=[17],
    )
    is_supplier: Optional[bool] = Field(
        None,
        description="Ta'minotchi bayrog'i (shu kompaniyada). Berilmasa o'zgarmaydi.",
        examples=[True],
    )

    gender: Optional[str] = Field(
        None,
        description="Jinsi: MALE (erkak) yoki FEMALE (ayol); bo'sh/null — tozalanadi, berilmasa o'zgarmaydi. Sinonimlar qabul qilinadi (erkak/ayol, m/f), boshqa qiymat — 422.",
        examples=["MALE"],
    )
    birth_date: Optional[date] = Field(
        None,
        description="Tug'ilgan sana (YYYY-MM-DD); bo'sh/null — tozalanadi, berilmasa o'zgarmaydi. Yosh shundan hisoblanadi (`age`). Kelajak sana — 422.",
        examples=["1990-05-14"],
    )
    age: Optional[int] = Field(
        None, ge=0, le=150,
        description="Yosh (yil). KIRITMADA: `birth_date` berilmasa yoshdan taxminiy tug'ilgan sana yoziladi (bugundan N yil oldin); ikkalasi kelsa sana ustun. JAVOBDA: tug'ilgan sanadan hisoblangan yosh (null — sana yo'q).",
        examples=[36],
    )

    @field_validator("gender", mode="before")
    @classmethod
    def _norm_gender(cls, v):
        return normalize_gender(v)

    @field_validator("birth_date", mode="before")
    @classmethod
    def _norm_birth(cls, v):
        return parse_birth_date(v)

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Aliyev Vali",
                    "external_id": "K-0001",
                    "phone_number": "+998901234567",
                    "card_number": "CARD-0001",
                    "company_id": 17,
                }
            ]
        }
    )


class CustomerBalanceResponse(BaseModel):
    """Mijozning bitta valyutadagi balansi."""

    currency: str = Field(
        description="Valyuta kodi (UZS, USD, EUR, ...).", examples=["UZS"]
    )
    amount: Decimal = Field(
        description="Balans shu valyutada; manfiy — mijoz qarzdor, musbat — avans/bonus.",
        examples=[-60000],
    )

    model_config = ConfigDict(from_attributes=True)


class CustomerResponse(CustomerBase):
    """Mijoz (javob) — UZS balans va valyutalar kesimidagi balanslar bilan."""

    id: int = Field(description="Mijozning TezSavdo ichki id si.", examples=[1])
    balance: Decimal = Field(
        description="UZS balans (moslik uchun; balances[] dagi UZS bilan bir xil). Manfiy — qarz.",
        examples=[-60000],
    )
    created_at: datetime = Field(
        description="Yaratilgan vaqt.", examples=["2026-09-09T12:30:00"]
    )
    updated_at: Optional[datetime] = Field(
        None, description="Oxirgi o'zgarish vaqti.", examples=["2026-09-09T12:30:00"]
    )
    deleted_at: Optional[datetime] = Field(
        None,
        description="Soft-delete vaqti; o'chirilmagan mijozda null. Delta katalogda (updated_after) tombstone sifatida keladi.",
        examples=[None],
    )
    balances: list[CustomerBalanceResponse] = Field(
        [],
        description="Valyutalar kesimidagi balanslar (UZS, USD, ...); manfiy — qarz.",
        examples=[[{"currency": "UZS", "amount": -60000}]],
    )
    bonus_balance: Decimal = Field(
        Decimal("0"),
        description="Kashbek bonusi (so'm) — qarzdan alohida; kassa shuncha summani BONUS to'lovi sifatida qabul qila oladi.",
        examples=[12500],
    )
    is_supplier: bool = Field(
        False,
        description="Ta'minotchi: mijoz kompaniyaga mahsulot ham yetkazib beradi (shu kompaniyada). Xaridor sifatida hamma narsa avvalgidek.",
        examples=[False],
    )
    # Korporativ belgilar (control bazadan; kassaga katalog bilan boradi)
    is_corporate: bool = Field(
        False,
        description="Korporativ hisobga bog'langan mijoz yoki korporativ xodim.",
        examples=[False],
    )
    role: Optional[str] = Field(
        None,
        description="Korporativ roli: HEAD, MANAGER, STAFF; oddiy mijozda null.",
        examples=[None],
    )
    corporate_customer_id: Optional[int] = Field(
        None,
        description="Bog'langan korporativ mijoz id'si (tenant customers.id) — xodim uchun.",
        examples=[None],
    )
    corporate_name: Optional[str] = Field(
        None,
        description="Bog'langan korporativ mijoz nomi.",
        examples=[None],
    )

    model_config = ConfigDict(from_attributes=True)


class CustomerTransactionCreate(BaseModel):
    """Mijoz balansi bo'yicha harakat (POST /api/v1/customers/transactions) — odatda qarz to'lovi (PAYMENT).
    PAYMENT turi 1C'ga ham avtomatik yuboriladi (entity_type PAYMENT, external_id TX-{id})."""

    customer_id: int = Field(
        description="Mijoz id (GET /api/v1/customers/); o'z kompaniyasi mijozi, aks holda 404.",
        examples=[1],
    )
    transaction_type: CustomerTransactionType = Field(
        description="Harakat turi: SALE (qarz oshadi — balans kamayadi), PAYMENT (qarz to'lovi — balans oshadi, 1C'ga yuboriladi), RETURN (qaytarish — balans oshadi), BONUS (balans oshadi), CORRECTION (ishorasi bilan: musbat — balans oshadi, manfiy — kamayadi).",
        examples=["PAYMENT"],
    )
    amount: Decimal = Field(
        description="Summa (currency valyutasida). SALE/PAYMENT/RETURN/BONUS uchun musbat; CORRECTION uchun ishorali farq.",
        examples=[40000],
    )
    # Qarz to'lovi qaysi kassaga tushdi va qanday to'landi (ixtiyoriy —
    # berilmasa kassirning filialidagi yagona kassa olinadi)
    cashbox_id: Optional[int] = Field(
        None,
        description="Qarz to'lovi tushgan kassa id (GET /api/v1/cashboxes/). Berilmasa — kassir filialidagi YAGONA kassa olinadi (bir nechta bo'lsa null qoladi). Topilmasa yoki begona kompaniya kassasi — 400 CASHBOX_NOT_FOUND.",
        examples=[1],
    )
    payment_type: Optional[str] = Field(
        None,
        description="Qanday to'landi: CASH, CARD, TRANSFER (matn, ≤20 belgi). 1C'ga yuboriladigan PAYMENT payload'iga o'tadi. Berilmasa null.",
        examples=["CASH"],
    )
    currency: Optional[str] = Field(
        None,
        description="Valyuta kodi (≤10 belgi); berilmasa UZS. Balans shu valyuta bo'yicha yuritiladi (balances[]).",
        examples=["UZS"],
    )
    sale_id: Optional[int] = Field(
        None,
        description="Bog'liq sotuv id (ixtiyoriy) — aynan shu sotuvning qarzi to'lansa; qaytarish/bekor qilishda shu sotuvdan qolgan qarz hisobida ishtirok etadi.",
        examples=[8100],
    )
    note: Optional[str] = Field(
        None, description="Izoh (erkin matn); 1C payload'iga ham o'tadi.", examples=["Qisman to'lov"]
    )
    received_currency: Optional[str] = Field(
        None, description="Qarz BOSHQA valyutada to'langanda (docs/MULTI_CURRENCY.md): kassaga amalda tushgan pul. `amount` / `currency` — qarz qancha kamaygani (qarz valyutasida). Pul olingan valyuta (masalan dollar qarzi so'mda to'landi — `UZS`). "
                          "Berilmasa — qarz valyutasining o'zi (avvalgidek).", examples=[None])
    received_amount: Optional[Decimal] = Field(
        None, gt=0, description="Olingan summa `received_currency` da (masalan 257000).", examples=[None])
    received_rate: Optional[Decimal] = Field(
        None, gt=0, description="Ishlatilgan kurs: 1 birlik chet el valyutasi necha so'm (masalan 12850).", examples=[None])
    idempotency_key: Optional[str] = Field(
        None,
        max_length=100,
        description=(
            "Idempotentlik kaliti (`Idempotency-Key` sarlavhasi bilan teng kuchli; ikkalasi ham kelsa bir xil bo'lsin). "
            "Klient har to'lov uchun yangi UUID yaratadi va timeoutda XUDDI SHU kalit bilan qayta yuboradi: bir kalit + bir xil "
            "tana → avvalgi tranzaksiya qaytadi (200, `operation: REPLAYED`, ikkinchi pul yozuvi yo'q); bir kalit + boshqa tana → "
            "409 IDEMPOTENCY_CONFLICT. Kalit tranzaksiya bilan birga cheksiz saqlanadi; natijani "
            "GET /customers/transactions/by-key/{key} bilan ham olish mumkin. Berilmasa — avvalgidek (himoyasiz)."
        ),
        examples=["b7e9d0d4-3f2a-4c1e-9b7a-6f1d2c3e4a5b"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "customer_id": 1,
                    "transaction_type": "PAYMENT",
                    "amount": 40000,
                    "cashbox_id": 1,
                    "payment_type": "CASH",
                    "currency": "UZS",
                    "sale_id": 8100,
                    "note": "Qisman to'lov",
                }
            ]
        }
    )


class CustomerTransactionResponse(BaseModel):
    """Mijoz balansi harakati (javob) — mijoz, sotuv va kassaning 1C kodlari bilan."""

    id: int = Field(description="Harakat id; 1C'ga TX-{id} sifatida boradi.", examples=[318])
    external_id: Optional[str] = Field(
        None,
        description="1C hujjat raqami / idempotentlik kaliti — `TX-{id}` (navbatdagi PAYMENT bilan bir xil).",
        examples=["TX-318"],
    )
    customer_id: int = Field(description="Mijoz id.", examples=[1])
    customer_external_id: Optional[str] = Field(
        None, description="Mijozning 1C kodi.", examples=["K-0001"]
    )
    sale_external_id: Optional[str] = Field(
        None,
        description="Bog'liq sotuvning POS raqami; sotuvsiz harakatda null.",
        examples=["S-1788933224242-4"],
    )
    currency: str = Field(
        "UZS", description="Valyuta kodi.", examples=["UZS"]
    )
    cashbox_id: Optional[int] = Field(
        None, description="Pul tushgan kassa id (PAYMENT uchun).", examples=[1]
    )
    cashbox_external_id: Optional[str] = Field(
        None, description="Shu kassaning 1C kodi.", examples=["K-01"]
    )
    payment_type: Optional[str] = Field(
        None, description="Qanday to'langan: CASH, CARD, TRANSFER; yo'q bo'lsa null.", examples=["CASH"]
    )
    transaction_type: CustomerTransactionType = Field(
        description="Harakat turi: SALE, RETURN, PAYMENT, BONUS, CORRECTION.",
        examples=["PAYMENT"],
    )
    amount: Decimal = Field(description="Summa (currency valyutasida).", examples=[40000])
    received_currency: Optional[str] = Field(
        None, description="Qarz boshqa valyutada to'langan bo'lsa — pul olingan valyuta; aks holda null.", examples=[None])
    received_amount: Optional[Decimal] = Field(None, description="Olingan summa (`received_currency` da); aks holda null.",
                                               examples=[None])
    received_rate: Optional[Decimal] = Field(None, description="Ishlatilgan kurs; aks holda null.", examples=[None])
    sale_id: Optional[int] = Field(
        None, description="Bog'liq sotuv id; yo'q bo'lsa null.", examples=[8100]
    )
    note: Optional[str] = Field(None, description="Izoh.", examples=["Qisman to'lov"])
    created_at: datetime = Field(
        description="Harakat vaqti.", examples=["2026-09-09T15:20:00"]
    )
    synced_to_1c: bool = Field(
        False,
        description=(
            "1C olganmi (faqat PAYMENT uchun): worker yuborgan yoki 1C `GET /branch-data/{kod}/payments` bilan "
            "tortib olgan. Pull javobida tortib olingan holat (false) qaytadi — 1C uchun «yangi» belgisi."
        ),
        examples=[False],
    )
    onec_document_id: Optional[str] = Field(
        None, description="1C qaytargan hujjat raqami (worker yuborganda).", examples=["РТ-000123"]
    )
    # MX Food kontrakti: operator, filial, idempotentlik va yangilangan balans
    cashier_id: Optional[int] = Field(
        None, description="Operator (token egasi) id — server belgilaydi; eski yozuvlarda null.", examples=[191]
    )
    cashier_name: Optional[str] = Field(
        None, description="Operator ismi ('Ism Familiya', bo'lmasa username).", examples=["Vali Aliyev"]
    )
    branch_id: Optional[int] = Field(
        None, description="To'lov tushgan kassaning filiali; kassasiz yoki umumiy (filialsiz) kassada null.", examples=[5]
    )
    idempotency_key: Optional[str] = Field(
        None, description="Klient yuborgan idempotentlik kaliti; kalitsiz yozuvda null.",
        examples=["b7e9d0d4-3f2a-4c1e-9b7a-6f1d2c3e4a5b"],
    )
    operation: Optional[str] = Field(
        None,
        description=(
            "Faqat POST javobida: CREATED — yangi yozuv (HTTP 201); REPLAYED — bu kalit bilan avval yozilgan "
            "tranzaksiya qaytdi, pul ikkinchi marta yozilmadi (HTTP 200). Ro'yxatlarda null."
        ),
        examples=["CREATED"],
    )
    balance_after: Optional[Decimal] = Field(
        None,
        description=(
            "Faqat POST javobida: mijozning shu `currency` bo'yicha yangilangan balansi. Ishora qoidasi: "
            "musbat — mijoz haqdor (avans/haqdorlik), manfiy — mijoz qarzdor (qarz = −balance). "
            "PAYMENT/RETURN/BONUS balansni oshiradi, SALE kamaytiradi, CORRECTION ishorasi bilan. "
            "Bu butun mijoz balansi — bitta buyurtma/sotuv qarzi emas (sotuv qarzi `GET /sales/{id}`.debt_amount)."
        ),
        examples=["-60000.00"],
    )
    server_time: Optional[datetime] = Field(
        None, description="Faqat POST javobida: server vaqti (javob yasalgan payt).", examples=["2026-11-01T15:20:00"]
    )

    model_config = ConfigDict(from_attributes=True)
