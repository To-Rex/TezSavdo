from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class StationBase(BaseModel):
    """Sotuv nuqtasi (kassa stansiyasi) — kassa dasturi ishlayotgan joy: Kassa 1, Kassa 2 …
    1C'ga chiqmaydi; sotuvlar shu nuqta bilan yoziladi va hisobot shu kesimda olinadi."""

    name: str = Field(min_length=1, max_length=100, description="Nomi; filial ichida takrorlanmaydi.", examples=["Kassa 1"])
    branch_id: Optional[int] = Field(None, description="Filial id (GET /api/v1/branches/). Menejer uchun o'z filiali qo'yiladi. null — hamma filial uchun umumiy.", examples=[14])
    is_active: bool = Field(True, description="Nofaol nuqtada sotib bo'lmaydi (400).", examples=[True])
    sort_order: int = Field(0, ge=0, description="Ro'yxatdagi o'rni.", examples=[0])


class StationCreate(StationBase):
    """POST /api/v1/stations/ — huquq: SUPERADMIN, ADMIN, MANAGER."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"name": "Kassa 2", "branch_id": 14}]})


class StationUpdate(BaseModel):
    """PUT /api/v1/stations/{id} — faqat yuborilgan maydonlar o'zgaradi."""

    name: Optional[str] = Field(None, min_length=1, max_length=100, examples=["Kassa 2"])
    branch_id: Optional[int] = Field(None, examples=[14])
    is_active: Optional[bool] = Field(None, examples=[False])
    sort_order: Optional[int] = Field(None, ge=0, examples=[1])


class StationResponse(StationBase):
    id: int = Field(examples=[1])
    branch_name: Optional[str] = Field(None, description="Filial nomi (server to'ldiradi).", examples=["Asosiy"])
    created_at: datetime
    is_open: bool = Field(True, description="Smena ochiq (menejer ochgan). Yopiq nuqtada kassa dasturi sotmaydi.")
    occupant_name: Optional[str] = Field(None, description="Hozir kassada turgan kassir (band bo'lsa).", examples=["Ali Valiyev"])
    is_free: bool = Field(True, description="Nuqta BO'SH — hech kim egallamagan (kassir tanlashi mumkin). "
                                            "Band bo'lsa `false` va `occupant_name` to'ldiriladi.")

    model_config = ConfigDict(from_attributes=True)


class StationPaymentRow(BaseModel):
    type: str = Field(description="To'lov turi (CASH, CARD, …) yoki kassa nomi.", examples=["CASH"])
    amount: Decimal = Field(examples=[1250000])


class StationCashboxRow(BaseModel):
    """Pul qaysi kassaga tushdi (NAQD PUL, UZCARD, HUMO … — kompaniyaning kassalari, qat'iy emas) va shu
    davrda undan qancha qaytarildi. Nasiya (DEBT) kassaga tushmaydi — u `by_payment` da."""

    cashbox_id: Optional[int] = Field(None, description="Kassa id si; null — kassasi ko'rsatilmagan to'lovlar.", examples=[3])
    name: str = Field(description="Kassa nomi (null kassada «—»).", examples=["UZCARD"])
    type: str = Field("", description="Kassaga tushgan asosiy to'lov turi: CASH, CARD, TRANSFER, …", examples=["CARD"])
    count: int = Field(0, description="Shu kassaga tushgan to'lov qatorlari soni.", examples=[42])
    amount: Decimal = Field(Decimal(0), description="Tushgan summa (so'm).", examples=[1250000])
    returns: int = Field(0, description="Shu kassadan qaytarilgan pul qatorlari soni.", examples=[1])
    returned: Decimal = Field(Decimal(0), description="Shu kassadan qaytarilgan summa (so'm).", examples=[45000])
    net: Decimal = Field(Decimal(0), description="Sof: tushgan − qaytarilgan.", examples=[1205000])


class StationCashierRow(BaseModel):
    cashier_id: Optional[int] = Field(None, examples=[3])
    name: str = Field(examples=["Ali Valiyev"])
    sales: int = Field(description="Cheklar soni.", examples=[42])
    items: Decimal = Field(description="Sotilgan miqdor.", examples=[130])
    revenue: Decimal = Field(examples=[980000])


class StationReportRow(BaseModel):
    station_id: Optional[int] = Field(None, description="null — nuqtasiz (eski) sotuvlar.", examples=[1])
    name: str = Field(examples=["Kassa 1"])
    branch_id: Optional[int] = Field(None, examples=[14])
    is_active: bool = Field(True)
    sales: int = Field(description="Cheklar soni.", examples=[120])
    items: Decimal = Field(description="Sotilgan miqdor.", examples=[540])
    revenue: Decimal = Field(description="Tushum (so'm).", examples=[3500000])
    avg_check: Decimal = Field(examples=[29166.67])
    returns: int = Field(description="Qaytarishlar soni.", examples=[2])
    returned: Decimal = Field(description="Qaytarilgan summa.", examples=[45000])
    by_payment: list[StationPaymentRow]
    by_cashier: list[StationCashierRow]
    by_cashbox: list[StationCashboxRow] = Field(default_factory=list, description="Kassalar kesimi: shu nuqtada pul qaysi kassaga tushdi.")


class StationClaim(BaseModel):
    """Kassa dasturining nuqtani egallash / ushlab turish / bo'shatish so'rovi."""

    device_id: str = Field(min_length=1, max_length=100, description="Kassa dasturi qurilmasining id si (login'dagi device_id).", examples=["pos-7f3a"])
    force: bool = Field(False, description="Faqat bo'shatishda, menejer uchun: boshqa qurilmaning bandligini majburan olib tashlash.", examples=[False])

    model_config = ConfigDict(json_schema_extra={"examples": [{"device_id": "pos-7f3a"}]})


class StationOccupant(BaseModel):
    cashier_id: Optional[int] = Field(None, examples=[3])
    name: str = Field(description="Kassir (ism-familiya yoki login).", examples=["Ali Valiyev"])
    device_id: Optional[str] = Field(None, examples=["pos-7f3a"])
    since: Optional[datetime] = Field(None, description="Qachondan beri kassada.")
    seen_at: Optional[datetime] = Field(None, description="Oxirgi heartbeat.")
    stale: bool = Field(False, description="5 daqiqadan beri signal yo'q — bo'sh hisoblanadi.")


class StationStatusResponse(BaseModel):
    """Nuqtaning joriy holati: smena (ochiq/yopiq) va bandlik."""

    id: int = Field(examples=[1])
    name: str = Field(examples=["Kassa 1"])
    branch_id: Optional[int] = Field(None, examples=[14])
    is_active: bool = Field(True)
    is_open: bool = Field(True, description="Menejer ochgan — sotish mumkin. Yopiq bo'lsa kassa dasturi sotmaydi.")
    opened_at: Optional[datetime] = None
    opened_by_name: Optional[str] = Field(None, examples=["Dilnoza"])
    closed_at: Optional[datetime] = None
    closed_by_name: Optional[str] = Field(None, examples=["Dilnoza"])
    occupant: Optional[StationOccupant] = Field(None, description="Hozir kassada kim (bo'sh — null).")
    mine: bool = Field(False, description="So'rov yuborgan qurilma shu nuqtaning egasi.")


class StationLiveItem(BaseModel):
    product_id: Optional[int] = Field(None, examples=[12])
    name: str = Field(examples=["Coca-Cola 1.5L"])
    quantity: Decimal = Field(examples=[14])
    amount: Decimal = Field(examples=[210000])


class StationLiveRow(StationStatusResponse):
    """Smena ko'rsatkichlari: ochilgandan (yoki bugun 00:00 dan) hozirgacha (yopiq bo'lsa — yopilgungacha)."""

    since: datetime = Field(description="Ko'rsatkichlar shu vaqtdan.")
    until: datetime = Field(description="Shu vaqtgacha (ochiq nuqtada — hozir).")
    sales: int = Field(description="Cheklar soni.", examples=[37])
    revenue: Decimal = Field(description="Tushum.", examples=[1450000])
    items_count: Decimal = Field(description="Sotilgan miqdor.", examples=[120])
    last_sale_at: Optional[datetime] = Field(None, description="Smenadagi oxirgi chek vaqti (chek bo'lmasa null) — boshqa kassani yopishdan oldin ko'rsatiladi.", examples=["2026-09-26T18:42:00"])
    cash_total: Decimal = Field(description="Kassada yig'ilgan naqd (CASH to'lovlari).", examples=[900000])
    by_payment: list[StationPaymentRow]
    by_cashier: list[StationCashierRow]
    items: list[StationLiveItem] = Field(description="Nimalar sotilgan — summa bo'yicha kamayib.")


class StationLiveResponse(BaseModel):
    """GET /api/v1/stations/live — menejer uchun jonli ko'rinish."""

    now: datetime
    rows: list[StationLiveRow]


class StationStaffStation(BaseModel):
    """Xodim shu davrda sotgan nuqta va undagi ulushi."""

    station_id: Optional[int] = Field(None, description="null — nuqtasiz sotuvlar.", examples=[1])
    name: str = Field(examples=["Kassa 1"])
    sales: int = Field(description="Cheklar soni.", examples=[12])
    revenue: Decimal = Field(description="Tushum (so'm).", examples=[340000])


class StationStaffRow(BaseModel):
    """Xodim kesimi (hamma nuqtalar bo'yicha): cheklari, chegirmasi, to'lov turlari, qaysi nuqtalarda
    sotgani va o'zi bajargan qaytarishlar (qaysi nuqtaning sotuvi bo'lishidan qat'i nazar)."""

    cashier_id: Optional[int] = Field(None, examples=[3])
    name: str = Field(examples=["Ali Valiyev"])
    sales: int = Field(description="Cheklar soni.", examples=[42])
    items: Decimal = Field(description="Sotilgan miqdor.", examples=[130])
    revenue: Decimal = Field(description="Tushum (so'm).", examples=[980000])
    avg_check: Decimal = Field(examples=[23333.33])
    discount: Decimal = Field(description="Cheklaridagi chegirmalar yig'indisi.", examples=[15000])
    returns: int = Field(description="Shu xodim bajargan qaytarishlar soni.", examples=[1])
    returned: Decimal = Field(description="U qaytargan summa.", examples=[12000])
    by_payment: list[StationPaymentRow]
    by_station: list[StationStaffStation]
    by_cashbox: list[StationCashboxRow] = Field(default_factory=list, description="Kassalar kesimi: xodim olgan pul qaysi kassaga tushdi, u qaytargan pul qaysi kassadan chiqdi.")
    first_sale_at: Optional[datetime] = Field(None, description="Davrdagi birinchi cheki (kassa vaqti).")
    last_sale_at: Optional[datetime] = Field(None, description="Davrdagi oxirgi cheki (kassa vaqti).")


class StationReportResponse(BaseModel):
    """GET /api/v1/stations/report — sotuv nuqtalari kesimida hisobot, `staff` — xodimlar kesimi."""

    period: dict
    branch_id: Optional[int] = Field(None)
    rows: list[StationReportRow]
    total_revenue: Decimal = Field(examples=[5000000])
    total_sales: int = Field(examples=[180])
    by_cashbox: list[StationCashboxRow] = Field(default_factory=list, description="Kassalar kesimi butun davr bo'yicha (hamma nuqtalar).")
    staff: list[StationStaffRow] = Field(default_factory=list, description="Xodimlar kesimi: har xodim — hamma nuqtalar bo'yicha.")


# ---------- X / Z hisobot ----------
class ShiftPaymentRow(BaseModel):
    type: str = Field(description="To'lov turi: CASH, CARD, TRANSFER, BONUS, DEBT, OTHER.", examples=["CASH"])
    amount: Decimal = Field(examples=[1250000])
    count: int = Field(description="Shu turdagi to'lov qatorlari soni.", examples=[31])


class ShiftProductRow(BaseModel):
    name: str = Field(examples=["Kolbasa Doktorskaya"])
    qty: Decimal = Field(examples=[12.5])
    amount: Decimal = Field(examples=[480000])


class ShiftLineRow(BaseModel):
    name: str = Field(examples=["Non"])
    price: Decimal = Field(description="Sotilgan narx (birlik).", examples=[3000])
    qty: Decimal = Field(examples=[90])
    amount: Decimal = Field(description="Qator summasi (chegirmadan keyin).", examples=[270000])


class ShiftReceiptPayment(BaseModel):
    type: str = Field(description="To'lov turi: CASH, CARD, TRANSFER, BONUS, DEBT, OTHER.", examples=["CASH"])
    amount: Decimal = Field(examples=[50000])


class ShiftReceiptRow(BaseModel):
    """Bitta chek — o'z tovarlari bilan."""
    id: int = Field(description="Sotuv (chek) ID — serverdagi.", examples=[1024])
    number: str = Field(description="Kassaning chek raqami (external_id) — qog'oz chekdagi №.", examples=["S-ab12-1758180000000-3"])
    sold_at: Optional[datetime] = Field(None, description="Chek vaqti (kassa vaqti).")
    cashier: Optional[str] = Field(None, examples=["Ali Valiyev"])
    customer: Optional[str] = Field(None, description="Mijoz biriktirilgan bo'lsa — nomi.", examples=["Ali"])
    total: Decimal = Field(description="Chek summasi (chegirmadan keyin).", examples=[50000])
    discount: Decimal = Field(Decimal(0), examples=[2000])
    payments: list[ShiftReceiptPayment] = Field(default_factory=list)
    items: list[ShiftLineRow] = Field(default_factory=list, description="Chekdagi tovarlar: nomi, narxi, miqdori, summasi.")


class ShiftCashboxRow(BaseModel):
    cashbox_id: Optional[int] = Field(None, examples=[3])
    name: str = Field(description="To'lov kassasi nomi (naqd kassa, terminal, Click…).", examples=["Uzcard terminal"])
    type: str = Field(description="To'lov turi: CASH, CARD, TRANSFER, BONUS, DEBT, OTHER.", examples=["CARD"])
    amount: Decimal = Field(examples=[312000])
    count: int = Field(description="Shu kassaga tushgan to'lov qatorlari soni.", examples=[12])


class ShiftHourRow(BaseModel):
    hour: int = Field(description="Soat (kassa vaqti bo'yicha, 0–23).", examples=[14])
    sales: int = Field(examples=[7])
    amount: Decimal = Field(examples=[210000])


class ShiftReportResponse(BaseModel):
    """X yoki Z hisobot — nuqtaning smena bo'yicha muhrlangan raqamlari."""
    id: int = Field(description="Saqlangan hisobot ID; 0 — o'tgan kun uchun faqat hisoblangan X (saqlanmagan).", examples=[17])
    kind: str = Field(description="X — bir kunlik (smena ochiq qoladi), Z — yakuniy smena hisoboti (smena yopildi).", examples=["Z"])
    number: Optional[int] = Field(None, description="Z hisobotning nuqta bo'yicha tartib raqami; X da null.", examples=[5])
    station_id: int = Field(examples=[1])
    station_name: str = Field(examples=["Kassa 1"])
    branch_id: Optional[int] = Field(None, examples=[14])
    period_from: datetime = Field(description="Hisob oynasi boshi. X: oxirgi X/Z olingan payt (kun tanlansa — o'sha kun 00:00). Z: kun boshi (00:00) — Z kunlik.")
    period_to: datetime = Field(description="Hisob oynasi oxiri: hisobot olingan vaqt; o'tgan kun X uchun — keyingi kun 00:00.")
    generated_at: datetime
    generated_by: Optional[str] = Field(None, description="Kim oldi (kassir).", examples=["kassir1"])
    supervisor: Optional[str] = Field(None, description="Kim tasdiqladi (rahbar).", examples=["manager1"])
    sales: int = Field(description="Cheklar soni.", examples=[42])
    items: Decimal = Field(description="Sotilgan miqdor (dona/kg qo'shib).", examples=[130.5])
    gross: Decimal = Field(description="Cheklar jami (chegirmadan keyin).", examples=[980000])
    discount: Decimal = Field(description="Berilgan chegirmalar.", examples=[15000])
    received: Decimal = Field(description="Olingan pul (qarzsiz to'lovlar).", examples=[900000])
    debt: Decimal = Field(description="Qarzga yozilgan.", examples=[80000])
    cash_received: Decimal = Field(description="Mijozlardan olingan naqd (qaytim bilan).", examples=[600000])
    change_amount: Decimal = Field(description="Berilgan qaytim.", examples=[12000])
    returns: int = Field(description="Qaytarishlar soni.", examples=[2])
    returned: Decimal = Field(description="Qaytarilgan summa.", examples=[45000])
    cancelled: int = Field(description="Bekor qilingan cheklar.", examples=[1])
    by_payment: list[ShiftPaymentRow]
    by_cashier: list[StationCashierRow]
    top_products: list[ShiftProductRow]
    lines: list[ShiftLineRow] = Field(default_factory=list, description="Sotilgan tovarlarning TO'LIQ ro'yxati — tovar × narx bo'yicha (nima, qancha, necha puldan, summasi), katta summa birinchi.")
    avg_check: Decimal = Field(Decimal(0), description="O'rtacha chek (jami / cheklar).", examples=[23333.33])
    first_sale_at: Optional[datetime] = Field(None, description="Birinchi chek vaqti (kassa vaqti).")
    last_sale_at: Optional[datetime] = Field(None, description="Oxirgi chek vaqti (kassa vaqti).")
    customers: int = Field(0, description="Mijoz biriktirilgan cheklardagi turli mijozlar soni.", examples=[5])
    discounted_sales: int = Field(0, description="Chegirma berilgan cheklar soni.", examples=[3])
    debt_sales: int = Field(0, description="Qarzga (to'liq yoki qisman) yozilgan cheklar soni.", examples=[2])
    by_hour: list[ShiftHourRow] = Field(default_factory=list, description="Soatlar bo'yicha oqim (kassa vaqti): cheklar va summa.")
    by_cashbox: list[ShiftCashboxRow] = Field(
        default_factory=list,
        description="Kassalar bo'yicha: qaysi to'lov kassasiga (naqd kassa, terminal, Click…) qancha tushdi — "
        "kassa nomi, to'lov turi, summa, qatorlar soni; summa kamayib. Kassasiz qator — «—».")
    receipts: list[ShiftReceiptRow] = Field(default_factory=list, description="Cheklar bo'yicha: oynadagi har bir chek (vaqt tartibida) o'z tovarlari, to'lovlari, kassiri bilan.")
    shift_closed: bool = Field(description="Z: smena shu hisobot bilan yopildi.", examples=[True])


class ShiftReportListResponse(BaseModel):
    reports: list[ShiftReportResponse]
