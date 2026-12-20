from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from apps.warehouse.models import MovementType


class WarehouseBase(BaseModel):
    name: str = Field(
        description="Ombor nomi (admin panel, hisobotlar va kassada ko'rinadi).",
        examples=["Asosiy ombor"],
    )
    external_id: Optional[str] = Field(
        None,
        description="1C'dagi ombor kodi (tashqi id). Tizim bo'ylab unikal; sotuv 1C'ga qaytganda "
        "warehouse_external_id sifatida shu qaytadi. Berilmasa null.",
        examples=["003"],
    )
    branch_id: Optional[int] = Field(
        None,
        description="Ombor tegishli filial id (GET /api/v1/branches/). Berilmasa ombor filialsiz — "
        "kompaniya darajasida, hamma filialga ko'rinadi.",
        examples=[5],
    )
    company_id: Optional[int] = Field(
        None,
        description="Kompaniya id. ADMIN uchun berilmaydi — o'z kompaniyasi avtomatik; boshqa kompaniya "
        "ko'rsatilsa 403 COMPANY_MISMATCH. Faqat SUPERADMIN tanlaydi.",
        examples=[17],
    )
    is_main: bool = Field(
        False,
        description="Filialning asosiy ombori. Kassa dasturi sukut bo'yicha shu omborni tanlaydi "
        "(foydalanuvchiga biriktirilgan «asosiy» ombor bo'lmasa). Filialda bittagina: true qilinsa "
        "o'sha filialdagi boshqalari false bo'ladi.",
        examples=[True],
    )


class WarehouseCreate(WarehouseBase):
    """Yangi ombor yaratish (ADMIN/MANAGER/WAREHOUSE). Kompaniya token egasidan olinadi."""

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Asosiy ombor",
                    "external_id": "003",
                    "branch_id": 5,
                    "company_id": 17,
                }
            ]
        }
    )


class WarehouseUpdate(BaseModel):
    """Omborni tahrirlash — faqat yuborilgan maydonlar o'zgaradi."""

    name: Optional[str] = Field(
        None, description="Yangi ombor nomi; berilmasa o'zgarmaydi.", examples=["Asosiy ombor"]
    )
    external_id: Optional[str] = Field(
        None,
        description="1C'dagi ombor kodi (tashqi id); tizim bo'ylab unikal. Berilmasa o'zgarmaydi.",
        examples=["003"],
    )
    branch_id: Optional[int] = Field(
        None,
        description="Filial id (GET /api/v1/branches/); berilmasa o'zgarmaydi.",
        examples=[5],
    )
    is_main: Optional[bool] = Field(
        None,
        description="true — shu omborni filialning asosiysi qilish (boshqalari false bo'ladi); "
        "false — asosiylikni olib tashlash; berilmasa o'zgarmaydi.",
        examples=[True],
    )
    company_id: Optional[int] = Field(
        None,
        description="Kompaniya id. ADMIN o'z kompaniyasidan boshqasini ko'rsata olmaydi (403); "
        "berilmasa o'zgarmaydi.",
        examples=[17],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Asosiy ombor",
                    "external_id": "003",
                    "branch_id": 5,
                    "company_id": 17,
                }
            ]
        }
    )


class WarehouseResponse(WarehouseBase):
    id: int = Field(description="Ombor id (TezSavdo ichki kodi).", examples=[4])
    branch_external_id: Optional[str] = Field(
        None,
        description="Ombor filialining 1C kodi (branch_id bo'yicha); filial yoki kodi bo'lmasa null.",
        examples=["1"],
    )
    created_at: datetime = Field(
        description="Yaratilgan vaqt (server, Toshkent).", examples=["2026-09-09T12:30:00"]
    )
    updated_at: Optional[datetime] = Field(
        None, description="Oxirgi o'zgartirilgan vaqt; hech o'zgarmagan bo'lsa null.",
        examples=["2026-09-09T12:30:00"],
    )
    deleted_at: Optional[datetime] = Field(
        None,
        description="O'chirilgan vaqt (soft delete). null — faol; to'ldirilgan bo'lsa POS delta sync'da "
        "tombstone sifatida keladi.",
        examples=["2026-09-09T12:30:00"],
    )

    model_config = ConfigDict(from_attributes=True)


class StockResponse(BaseModel):
    id: int = Field(description="Qoldiq yozuvi id.", examples=[1])
    product_id: int = Field(description="Tovar id (TezSavdo ichki kodi).", examples=[1])
    warehouse_id: int = Field(description="Ombor id.", examples=[4])
    product_external_id: Optional[str] = Field(
        None, description="Tovarning 1C kodi; kod biriktirilmagan bo'lsa null.", examples=["76315"]
    )
    warehouse_external_id: Optional[str] = Field(
        None, description="Omborning 1C kodi; kod biriktirilmagan bo'lsa null.", examples=["003"]
    )
    quantity: Decimal = Field(
        description="Joriy qoldiq (3 kasrgacha; tarozili tovarda kg). Manfiy bo'lishi mumkin — "
        "ortiqcha sotilgan bo'lsa.",
        examples=[1.5],
    )
    updated_at: Optional[datetime] = Field(
        None, description="Qoldiq oxirgi o'zgargan vaqt.", examples=["2026-09-09T12:30:00"]
    )
    reserved: Optional[Decimal] = Field(
        None,
        description="FAQAT `GET /sync/catalog` da: shu tovarning to'plamlar (sovg'a to'plami) ichida BAND turgan miqdori. "
        "Katalogdagi `quantity` dan ALLAQACHON ayirilgan (kassa «qoldiq − band» ni ko'radi: 100 ta, 2 tasi to'plamda → "
        "`quantity` 98, `reserved` 2). Band yo'q — null. `GET /warehouses/stocks` haqiqiy (to'liq) qoldiqni beradi.",
        examples=[None],
    )
    min_price: Optional[Decimal] = Field(
        None,
        description="FAQAT `GET /sync/catalog` da: shu ombordagi tovarning ENG PAST ruxsat etilgan sotuv narxi (so'mda, "
        "bir birlik uchun) — tannarxidan past sotish taqiqlangan kirim (1C `STOCK` → `allow_below_cost: false`) bor "
        "bo'lsa, o'sha ochiq partiyalarning eng qimmat tannarxi. Kassa chegirma va aksiyadan keyingi narx bundan past "
        "bo'lsa sotmaydi. Taqiq yo'q — null.",
        examples=[None],
    )

    model_config = ConfigDict(from_attributes=True)


class StockAdjust(BaseModel):
    """Qoldiqni tuzatish (POST /api/v1/warehouses/stocks/adjust) — 1C va integratsiyalar uchun.

    Tovar/ombor: server id (`product_id`, `warehouse_id`) YOKI 1C kodi (`product_external_id`,
    `warehouse_external_id`). Miqdor: `quantity` — FARQ (+/−), yoki `absolute_quantity` — qoldiq
    aynan shu songa tenglanadi. `document_id` berilsa so'rov HUJJAT sifatida qaraladi: o'sha
    hujjat (tovar+ombor bo'yicha) qayta kelsa farq ikki marta qo'llanmaydi — faqat o'zgargan
    qismi (idempotent; tarmoq xatosida qayta yuborish xavfsiz). `document_id` siz — avvalgidek:
    har so'rov farqni qo'llaydi."""

    product_id: Optional[int] = Field(
        None, description="Tovar id (server). Yoki `product_external_id`.", examples=[1]
    )
    product_external_id: Optional[str] = Field(
        None, description="Tovarning 1C kodi — `product_id` o'rniga (1C uchun qulay).", examples=["76315"]
    )
    warehouse_id: Optional[int] = Field(
        None, description="Ombor id (server). Yoki `warehouse_external_id`.", examples=[4]
    )
    warehouse_external_id: Optional[str] = Field(
        None, description="Omborning 1C kodi — `warehouse_id` o'rniga. Arxivlangan ombor rad etiladi.", examples=["003"]
    )
    quantity: Optional[Decimal] = Field(
        None,
        description="FARQ: musbat — kirim, manfiy — chiqim (kasr mumkin, masalan -0.5 kg). "
        "`absolute_quantity` berilsa e'tiborsiz. Ikkalasidan biri shart.",
        examples=[-0.5],
    )
    absolute_quantity: Optional[Decimal] = Field(
        None,
        description="Qoldiqni aynan shu songa tenglash (inventarizatsiya): farq server tomonda hisoblanadi. "
        "Qayta yuborilsa hech narsa o'zgarmaydi.",
        examples=[12.5],
    )
    movement_type: MovementType = Field(
        MovementType.ADJUSTMENT,
        description="Harakat turi tarixda: ADJUSTMENT (standart), INCOME, WRITE_OFF, SUPPLIER_RETURN va h.k. "
        "(SALE/RETURN/TRANSFER_* sotuv va ko'chirish uchun — bu yerda ishlatmang).",
        examples=["ADJUSTMENT"],
    )
    document_type: Optional[str] = Field(
        None, description="Hujjat turi (erkin matn, masalan 1C_DOC) — tarixda ko'rinadi.", examples=["1C_DOC"]
    )
    document_id: Optional[str] = Field(
        None,
        description="Hujjat raqami (1C). Berilsa — idempotent: o'sha hujjat qayta kelsa faqat o'zgargan farq "
        "qo'llanadi, javobda `already_applied`. 1C uchun DOIM yuborish tavsiya etiladi.",
        examples=["ИНВ-000012"],
    )
    note: Optional[str] = Field(
        None, description="Izoh (tarixda ko'rinadi).", examples=["Inventarizatsiya 10.09"]
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "product_external_id": "76315",
                    "warehouse_external_id": "003",
                    "quantity": -0.5,
                    "movement_type": "ADJUSTMENT",
                    "document_type": "1C_DOC",
                    "document_id": "ИНВ-000012",
                    "note": "Inventarizatsiya 10.09",
                }
            ]
        }
    )


class StockAdjustResponse(StockResponse):
    """Tuzatish natijasi: yangi qoldiq + qancha farq qo'llangani."""

    applied_delta: Decimal = Field(
        Decimal("0"), description="Aynan shu so'rovda qo'llangan farq (0 — hech narsa o'zgarmadi).", examples=[-0.5]
    )
    already_applied: bool = Field(
        False, description="true — bu hujjat avval qo'llangan, so'rov takror; qoldiq o'zgarmadi.", examples=[False]
    )
    document_id: Optional[str] = Field(None, description="So'rovdagi hujjat raqami.", examples=["ИНВ-000012"])


class StockAdjustBatch(BaseModel):
    """Bir nechta tuzatish bitta so'rovda (POST /api/v1/warehouses/stocks/adjust/batch). Har element
    alohida: xato bo'lgani `errors[]`/`problems[]` ga tushadi, qolganlari qo'llanadi."""

    items: list[StockAdjust] = Field(
        min_length=1, description="Tuzatishlar (har biri StockAdjust).",
        examples=[[{"product_external_id": "76315", "warehouse_external_id": "003", "quantity": 5, "document_id": "ИНВ-000012"}]],
    )
    stop_on_error: bool = Field(
        False, description="true — birinchi xatoda to'xtash (undan keyingilar qo'llanmaydi).", examples=[False]
    )

    model_config = ConfigDict(json_schema_extra={"examples": [{
        "items": [
            {"product_external_id": "76315", "warehouse_external_id": "003", "quantity": 5, "document_id": "ИНВ-000012", "document_type": "1C_DOC"},
            {"product_external_id": "1001", "warehouse_external_id": "003", "absolute_quantity": 40, "document_id": "ИНВ-000012", "document_type": "1C_DOC"},
        ],
        "stop_on_error": False,
    }]})


class StockAdjustProblem(BaseModel):
    index: int = Field(description="items[] dagi tartib raqami (0 dan).", examples=[1])
    product: Optional[str] = Field(None, description="Tovar (1C kodi yoki id).", examples=["76315"])
    warehouse: Optional[str] = Field(None, description="Ombor (1C kodi yoki id).", examples=["003"])
    code: str = Field(description="Xato kodi.", examples=["PRODUCT_NOT_FOUND"])
    message: str = Field(description="Sabab (o'zbekcha).", examples=["'76315' kodli tovar topilmadi (yoki boshqa kompaniyaniki)."])


class StockAdjustBatchResponse(BaseModel):
    processed: int = Field(description="Qabul qilingan elementlar soni.", examples=[2])
    applied: int = Field(description="Qoldig'i o'zgargan elementlar.", examples=[1])
    already_applied: int = Field(description="Takror hujjat — o'zgarmagan elementlar.", examples=[1])
    failed: int = Field(description="Xato bo'lgan elementlar.", examples=[0])
    errors: list[str] = Field(description="Xatolar (o'zbekcha, index bilan).", examples=[[]])
    problems: list[StockAdjustProblem] = Field(description="Xatolar tuzilgan ko'rinishda.", examples=[[]])
    stocks: list[StockAdjustResponse] = Field(description="Muvaffaqiyatli elementlar natijasi.")


class StockTransferItem(BaseModel):
    """Ko'chirish hujjatining bitta qatori — tovar 1C kodi yoki id bilan."""

    product_external_id: Optional[str] = Field(
        None,
        description="Tovarning 1C kodi. product_id o'rniga yoki u bilan birga — ikkalasidan biri shart.",
        examples=["76315"],
    )
    product_id: Optional[int] = Field(
        None, description="Tovar id (TezSavdo ichki kodi); product_external_id berilmasa shart.",
        examples=[1],
    )
    quantity: Decimal = Field(
        description="Ko'chiriladigan miqdor, kasr mumkin (tarozili tovar, kg). 0 — shu tovar hujjatdan "
        "olib tashlanadi (bekor qilish): qoldig'i manba omborga qaytadi, qatori «cancelled» izohi bilan qoladi; "
        "hamma qator 0 bo'lsa hujjat butunlay bekor qilinadi. Manfiy bo'lmaydi.",
        examples=[1.5],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"product_external_id": "76315", "product_id": 1, "quantity": 1.5}]
        }
    )


class StockTransferRequest(BaseModel):
    """Ombordan omborga ko'chirish hujjati — 1C dagi hujjat raqami bilan."""
    document_id: str = Field(
        description="1C'dagi ko'chirish hujjati raqami — noyob va o'zgarmas. O'sha raqam qayta kelsa "
        "(POST yoki PATCH) hujjat almashtiriladi: farq qo'llanadi, ikki marta ko'chirilmaydi.",
        examples=["ПМ-000045"],
    )
    document_date: Optional[date] = Field(
        None,
        description="Hujjat sanasi (1C'dan, YYYY-MM-DD yoki to'liq ISO vaqt) — kechikkan hujjatni o'tgan "
        "sana bilan yuborish uchun. Qoldiq baribir JORIY holatga qo'llanadi (tovar ko'chgan), sana esa "
        "hisobotlar kesimini va javobdagi `is_backdated` belgisini belgilaydi. Berilmasa — bugungi kun; "
        "kelajak sana 400 bilan rad etiladi.",
        examples=["2026-10-11"],
    )
    from_warehouse_external_id: Optional[str] = Field(
        None,
        description="Manba omborning 1C kodi (from_warehouse_id o'rniga yoki u bilan; biri shart). "
        "Ombor token kompaniyasiniki bo'lishi kerak.",
        examples=["002"],
    )
    from_warehouse_id: Optional[int] = Field(
        None, description="Manba ombor id; from_warehouse_external_id berilmasa shart.", examples=[3]
    )
    to_warehouse_external_id: Optional[str] = Field(
        None,
        description="Qabul qiluvchi omborning 1C kodi (to_warehouse_id o'rniga yoki u bilan; biri shart). "
        "Manba ombordan farq qilishi shart.",
        examples=["003"],
    )
    to_warehouse_id: Optional[int] = Field(
        None, description="Qabul qiluvchi ombor id; to_warehouse_external_id berilmasa shart.",
        examples=[4],
    )
    note: Optional[str] = Field(
        None, description="Izoh — ikkala ombor tarixida (stock-movements) ko'rinadi.",
        examples=["Asosiydan Safarobodga"],
    )
    items: list[StockTransferItem] = Field(
        description="Ko'chiriladigan tovarlar. Biror qatorda tovar topilmasa yoki manba omborda qoldiq "
        "yetmasa — butun hujjat 400 bilan rad etiladi, hech narsa o'zgarmaydi.",
        examples=[[{"product_external_id": "76315", "product_id": 1, "quantity": 1.5}]],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "document_id": "ПМ-000045",
                    "document_date": "2026-10-11",
                    "from_warehouse_external_id": "002",
                    "from_warehouse_id": 3,
                    "to_warehouse_external_id": "003",
                    "to_warehouse_id": 4,
                    "note": "Asosiydan Safarobodga",
                    "items": [
                        {"product_external_id": "76315", "product_id": 1, "quantity": 1.5},
                        {"product_external_id": "1001", "product_id": 2, "quantity": 2},
                    ],
                },
                {
                    "document_id": "ПМ-000046",
                    "from_warehouse_external_id": "002",
                    "to_warehouse_external_id": "003",
                    "items": [{"product_external_id": "76315", "quantity": 1}],
                },
            ]
        }
    )

    @field_validator("document_date", mode="before")
    @classmethod
    def _document_date_only(cls, value):
        """To'liq ISO vaqt ("2026-10-11T12:30:00") kelsa ham sanani qabul qilamiz."""
        if isinstance(value, str) and len(value.strip()) > 10:
            return value.strip()[:10]
        return value


class StockTransferStock(BaseModel):
    product_id: int = Field(description="Tovar id.", examples=[1])
    product_external_id: Optional[str] = Field(
        None, description="Tovarning 1C kodi; yo'q bo'lsa null.", examples=["76315"]
    )
    quantity: Decimal = Field(
        description="Shu hujjat bo'yicha ko'chirilgan miqdor.", examples=[1.5]
    )
    from_quantity: Decimal = Field(
        description="Ko'chirishdan keyin manba omborda qolgan qoldiq.", examples=[10.5]
    )
    to_quantity: Decimal = Field(
        description="Ko'chirishdan keyin qabul qiluvchi ombordagi qoldiq.", examples=[1.5]
    )


class StockTransferResponse(BaseModel):
    document_id: str = Field(description="Bajarilgan hujjat raqami.", examples=["ПМ-000045"])
    document_date: Optional[date] = Field(
        None, description="Hujjat sanasi (1C'dan); berilmasa null — harakat `created_at` bilan bir xil.",
        examples=["2026-10-11"],
    )
    is_backdated: bool = Field(
        False,
        description="true — hujjat o'tgan sanaga kiritilgan (document_date < bugun). "
        "Qoldiq baribir joriy holatga qo'llangan; bu belgi kechiktirilgan kiritishni ko'rsatadi.",
        examples=[True],
    )
    from_warehouse_external_id: Optional[str] = Field(
        None, description="Manba omborning 1C kodi.", examples=["002"]
    )
    to_warehouse_external_id: Optional[str] = Field(
        None, description="Qabul qiluvchi omborning 1C kodi.", examples=["003"]
    )
    moved: int = Field(description="Ko'chirilgan tovar turlari (qatorlar) soni.", examples=[2])
    cancelled: int = Field(
        0, description="`quantity: 0` bilan hujjatdan olib tashlangan tovarlar soni (qoldig'i manbaga qaytdi).",
        examples=[0],
    )
    errors: list[str] = Field(
        description="Xatolar ro'yxati; muvaffaqiyatli javobda doim bo'sh [] (xato bo'lsa 400 qaytadi).",
        examples=[[]],
    )
    warnings: Optional[list[str]] = Field(
        None, description="Rad etilmagan, lekin e'tiborsiz qoldirilgan narsalar — masalan, hujjatda bo'lmagan tovar uchun 0.",
        examples=[None],
    )
    stocks: list[StockTransferStock] = Field(
        description="Har tovar bo'yicha ko'chirishdan keyingi qoldiqlar (manba va qabul qiluvchi).",
        examples=[[{"product_id": 1, "product_external_id": "76315", "quantity": 1.5,
                    "from_quantity": 10.5, "to_quantity": 1.5}]],
    )


class StockMovementResponse(BaseModel):
    id: int = Field(description="Harakat yozuvi id.", examples=[1])
    product_id: int = Field(description="Tovar id.", examples=[1])
    warehouse_id: int = Field(description="Ombor id.", examples=[4])
    product_external_id: Optional[str] = Field(
        None, description="Tovarning 1C kodi; yo'q bo'lsa null.", examples=["76315"]
    )
    warehouse_external_id: Optional[str] = Field(
        None, description="Omborning 1C kodi; yo'q bo'lsa null.", examples=["003"]
    )
    quantity: Decimal = Field(
        description="Harakat miqdori (farq): + kirim, − chiqim; 3 kasrgacha.", examples=[-1.5]
    )
    movement_type: MovementType = Field(
        description="Harakat turi: INCOME, SALE, RETURN, TRANSFER_IN, TRANSFER_OUT, ADJUSTMENT, "
        "WRITE_OFF, SUPPLIER_RETURN (ta'minotchiga qaytarildi), SALE_CANCEL (bekor qilingan sotuv qaytdi), "
        "RETURN_CANCEL (qaytarish bekor qilindi — tovar qayta chiqdi), SALE_EDIT (sotuv tahriri farqi).",
        examples=["SALE"],
    )
    document_type: Optional[str] = Field(
        None,
        description="Hujjat turi: 1C_DOC — 1C hujjati, 1C_SYNC — 1C surati, SALE — kassa sotuvi, RETURN, "
        "SALE_CANCEL, RETURN_CANCEL, SALE_EDIT, TRANSFER — ko'chirish, ADMIN — paneldan/API'dan tuzatish.",
        examples=["SALE"],
    )
    document_id: Optional[str] = Field(
        None,
        description="Hujjat raqami: 1C hujjati (ПН-000123), ko'chirish (ПМ-000045) yoki sotuv external_id.",
        examples=["S-1788933224242-4"],
    )
    note: Optional[str] = Field(None, description="Izoh.", examples=["Kassa sotuvi"])
    document_date: Optional[datetime] = Field(
        None,
        description="Hujjat sanasi (1C backdating); null — sana berilmagan, `created_at` bilan bir xil.",
        examples=["2026-10-11T00:00:00"],
    )
    created_at: datetime = Field(
        description="Harakat qachon kiritilgani (server vaqti, audit — o'zgarmaydi).",
        examples=["2026-09-09T12:30:00"],
    )

    model_config = ConfigDict(from_attributes=True)
