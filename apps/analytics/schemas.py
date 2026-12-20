from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class Period(BaseModel):
    from_: datetime = Field(alias="from", description="Davr boshi.", examples=["2026-08-15T00:00:00"])
    to: datetime = Field(description="Davr oxiri.", examples=["2026-09-14T23:59:59"])
    days: int = Field(description="Davr uzunligi, kun.", examples=[30])

    model_config = {"populate_by_name": True}


class Money(BaseModel):
    revenue: Decimal = Field(description="Tushum (so'm).", examples=[12500000])
    sales: int = Field(description="Cheklar soni.", examples=[420])
    items: Decimal = Field(description="Sotilgan birliklar (dona/kg).", examples=[1830])
    avg_check: Decimal = Field(description="O'rtacha chek (so'm).", examples=[29761.9])


class Delta(BaseModel):
    revenue_pct: Optional[float] = Field(None, description="Tushum o'zgarishi, % (oldingi shunday davrga nisbatan).", examples=[12.5])
    sales_pct: Optional[float] = Field(None, examples=[-3.1])
    items_pct: Optional[float] = Field(None, examples=[8.0])


class ProductRow(BaseModel):
    product_id: int = Field(examples=[1])
    name: str = Field(examples=["Kolbasa Doktorskaya"])
    code: Optional[str] = Field(None, description="1C kodi.", examples=["76315"])
    unit: str = Field(examples=["kg"])
    is_weighted: bool = Field(examples=[True])
    qty: Decimal = Field(description="Sotilgan miqdor.", examples=[152.4])
    revenue: Decimal = Field(description="Tushum (so'm).", examples=[7620000])
    sales: int = Field(description="Nechta chekda.", examples=[130])
    share_pct: float = Field(description="Tushumdagi ulushi, %.", examples=[6.1])
    last_sold_at: Optional[datetime] = Field(None, examples=["2026-09-14T11:20:00"])
    stock: Optional[Decimal] = Field(None, description="Hozirgi qoldiq (filial omborlari).", examples=[12.5])


class OverviewResponse(BaseModel):
    period: Period
    branch_id: Optional[int] = Field(None, examples=[14])
    current: Money
    previous: Money
    delta: Delta
    top: list[ProductRow] = Field(description="Eng ko'p sotilganlar (tushum bo'yicha, 5 ta).")
    low_stock: int = Field(description="Tez tugaydigan tovarlar soni (7 kundan kam yetadi).", examples=[9])
    out_of_stock: int = Field(description="Tugagan, lekin sotilib turgan tovarlar soni.", examples=[3])
    recommendations: int = Field(description="Olib kelish tavsiyalari soni.", examples=[6])


class ProductsResponse(BaseModel):
    period: Period
    mode: str = Field(description="top | bottom | dead", examples=["top"])
    total: int = Field(description="Ro'yxatdagi jami tovarlar (sahifalashdan oldin).", examples=[312])
    total_revenue: Decimal = Field(examples=[125000000])
    rows: list[ProductRow]


class Bucket(BaseModel):
    key: str = Field(description="Guruh kaliti: 2026-09 | 5 (hafta kuni 1=Dush) | 14 (soat) | 2026-09-14", examples=["5"])
    label: str = Field(examples=["Juma"])
    qty: Decimal = Field(examples=[48])
    revenue: Decimal = Field(examples=[2400000])
    sales: int = Field(examples=[33])
    share_pct: float = Field(description="Davr tushumidagi ulushi, %.", examples=[22.4])


class SeasonalityResponse(BaseModel):
    period: Period
    group: str = Field(description="month | weekday | hour | day", examples=["weekday"])
    product_id: Optional[int] = Field(None, examples=[1])
    product_name: Optional[str] = Field(None, examples=["Gugurt"])
    buckets: list[Bucket]
    best: Optional[Bucket] = Field(None, description="Eng yaxshi guruh (tushum bo'yicha).")
    worst: Optional[Bucket] = Field(None, description="Eng past guruh (sotuv bo'lgan guruhlar ichida).")


class StockRow(BaseModel):
    product_id: int = Field(examples=[7])
    name: str = Field(examples=["Gugurt"])
    code: Optional[str] = Field(None, examples=["2002"])
    unit: str = Field(examples=["dona"])
    is_weighted: bool = Field(examples=[False])
    stock: Decimal = Field(description="Hozirgi qoldiq.", examples=[5])
    avg_daily: Decimal = Field(description="O'rtacha kunlik sotuv (oxirgi N kun).", examples=[3.4])
    sold_period: Decimal = Field(description="Shu N kunda sotilgan.", examples=[102])
    days_left: Optional[float] = Field(None, description="Qoldiq necha kunga yetadi; sotuv bo'lmasa null.", examples=[1.5])
    status: str = Field(description="out | low | ok | idle (sotilmayapti)", examples=["low"])


class StockResponse(BaseModel):
    days: int = Field(description="Sotuv tezligi hisoblangan kunlar.", examples=[30])
    threshold_days: int = Field(description="Shu kundan kam yetsa — «kam qolgan».", examples=[7])
    branch_id: Optional[int] = None
    counts: dict[str, int] = Field(description="Holatlar bo'yicha soni.", examples=[{"out": 3, "low": 9, "ok": 120, "idle": 40}])
    rows: list[StockRow]


class Recommendation(BaseModel):
    product_id: int = Field(examples=[7])
    name: str = Field(examples=["Gugurt"])
    code: Optional[str] = Field(None, examples=["2002"])
    unit: str = Field(examples=["dona"])
    is_weighted: bool = Field(examples=[False])
    stock: Decimal = Field(description="Hozirgi qoldiq.", examples=[5])
    expected: Decimal = Field(description="Keyingi `horizon_days` kunda kutilayotgan sotuv (hafta kunlari bo'yicha).", examples=[26])
    order_qty: Decimal = Field(description="Olib kelish tavsiyasi (zaxira bilan).", examples=[25])
    days_left: Optional[float] = Field(None, examples=[1.3])
    peak_weekday: Optional[int] = Field(None, description="Eng ko'p sotiladigan hafta kuni, 1=Dushanba … 7=Yakshanba.", examples=[5])
    peak_avg: Decimal = Field(description="O'sha kuni o'rtacha sotuv.", examples=[9.5])
    weekday_avg: list[Decimal] = Field(description="Dushanbadan yakshanbagacha o'rtacha kunlik sotuv (7 ta).", examples=[[2, 2.5, 3, 3, 9.5, 6, 1]])
    urgency: str = Field(description="today | soon | plan — bugun tugaydi / shu kunlarda / rejalashtirish.", examples=["soon"])


class RecommendationsResponse(BaseModel):
    horizon_days: int = Field(examples=[7])
    history_days: int = Field(description="Hafta kunlari profili hisoblangan kunlar.", examples=[56])
    branch_id: Optional[int] = None
    rows: list[Recommendation]


class TopProductRow(BaseModel):
    """Kassa tez tanlovi uchun bitta tovar: pul ko'rsatilmaydi."""

    product_id: int = Field(examples=[1])
    name: str = Field(examples=["Non"])
    code: Optional[str] = Field(None, description="1C kodi.", examples=["1001"])
    unit: str = Field(examples=["dona"])
    is_weighted: bool = Field(examples=[False])
    qty: Decimal = Field(description="Davrda sotilgan miqdor.", examples=[540])
    sales: int = Field(description="Nechta chekda uchragan — reyting shu bo'yicha.", examples=[210])


class TopProductsResponse(BaseModel):
    """GET /api/v1/analytics/top-products — kassa uchun eng ko'p sotiladigan tovarlar."""

    period: Period
    branch_id: Optional[int] = Field(None, description="Qaysi filial bo'yicha; null — butun kompaniya.", examples=[14])
    rows: list[TopProductRow]
