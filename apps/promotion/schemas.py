from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from apps.promotion import rules
from apps.promotion.models import DiscountType, PromotionKind, PromotionScope

_KIND_DESC = (
    "Aksiya turi: PRODUCT (default) — ro'yxatdagi tovarlarga discount_type/value chegirma (min_qty bilan "
    "«N ta olsang»); BUY_X_GET_Y — «1+1», «2+1», «3 ta olsang 2 taga»: buy_qty ta olsa get_qty tasi "
    "get_discount_percent foizga arzon (100 = bepul); CART — savat summasi ≥ min_amount bo'lsa butun savatga "
    "PERCENT/AMOUNT (max_discount bilan chegaralab) yoki gift_product_id × gift_qty sovg'a; BUNDLE — ro'yxatdagi "
    "tovarlar to'plami (har biridan kamida 1 ta) value narxda; TIERED — pog'onali narx: `tiers` ro'yxati "
    "(min_qty → bir dona narxi), masalan 1 kg 12 000, 2 kg dan 10 000, 3 kg dan 8 000."
)


class PromotionTierIn(BaseModel):
    """Pog'ona (TIERED): `min_qty` dan boshlab bir dona (kg) narxi `price`."""
    min_qty: Decimal = Field(description="Shu miqdordan boshlab (o'lchov birligida; kg tovar uchun — kg).",
                             examples=[2])
    price: Decimal = Field(description="Bir dona (kg) narxi, so'mda.", examples=[10000])


class PromotionTierOut(BaseModel):
    """Pog'ona javobi — kassa shu ro'yxat bo'yicha narx tanlaydi (kichikdan katta)."""
    min_qty: Decimal = Field(description="Shu miqdordan boshlab.", examples=[2])
    price: Decimal = Field(description="Bir dona (kg) narxi, so'mda.", examples=[10000])

    model_config = ConfigDict(from_attributes=True)


class PromotionBase(BaseModel):
    name: str = Field(
        description="Aksiya nomi (POS chekida ko'rsatilishi mumkin).",
        examples=["Kolbasaga 10% chegirma"],
    )
    external_id: Optional[str] = Field(
        None,
        description="1C'dagi aksiya kodi (tashqi id); tizim bo'ylab unikal. Berilmasa null.",
        examples=["1C-PROMO-01"],
    )
    company_id: Optional[int] = Field(
        None,
        description="Kompaniya id. ADMIN uchun berilmaydi — o'z kompaniyasi avtomatik; boshqa kompaniya "
        "ko'rsatilsa 403 COMPANY_MISMATCH. Faqat SUPERADMIN tanlaydi.",
        examples=[17],
    )
    branch_id: Optional[int] = Field(
        None,
        description="Filial id (GET /api/v1/branches/). Berilsa aksiya faqat shu filialda amal qiladi; "
        "berilmasa umumiy — kompaniyaning hamma filiallarida.",
        examples=[5],
    )
    discount_type: DiscountType = Field(
        DiscountType.PERCENT,
        description="Chegirma turi: PERCENT (default) — value foiz (10 = 10%); AMOUNT — value so'mda "
        "ayirma (5000 = 5000 so'm arzon); FIXED_PRICE — value yangi qat'iy narx. CART da PERCENT/AMOUNT; "
        "BUNDLE da value = to'plam narxi; BUY_X_GET_Y da e'tiborga olinmaydi.",
        examples=["PERCENT"],
    )
    value: Decimal = Field(
        Decimal("0"),
        description="Chegirma qiymati — ma'nosi discount_type va kind ga bog'liq: PERCENT → 10 = 10%; "
        "AMOUNT → 5000 so'm; FIXED_PRICE → 45000 so'm aksiya narxi; BUNDLE → to'plam narxi; BUY_X_GET_Y → 0.",
        examples=[10],
    )
    start_date: Optional[datetime] = Field(
        None,
        description="Amal qilish boshlanish vaqti (server, Toshkent); berilmasa boshlanish cheklanmagan.",
        examples=["2026-09-09T00:00:00"],
    )
    end_date: Optional[datetime] = Field(
        None,
        description="Amal qilish tugash vaqti; berilmasa tugash cheklanmagan.",
        examples=["2026-09-30T23:59:59"],
    )
    is_active: bool = Field(
        True,
        description="false = aksiya to'xtatilgan (POS katalogiga tushmaydi). Default true.",
        examples=[True],
    )
    # ---- qoida
    kind: PromotionKind = Field(PromotionKind.PRODUCT, description=_KIND_DESC, examples=["BUY_X_GET_Y"])
    scope: PromotionScope = Field(
        PromotionScope.PRODUCTS,
        description="Qaysi tovarlarga: PRODUCTS (default) — product_ids ro'yxati; CATEGORIES — category_ids "
        "kategoriyalaridagi hamma tovar; ALL — hamma tovar (CART uchun odatda ALL). BUNDLE faqat PRODUCTS.",
        examples=["PRODUCTS"],
    )
    buy_qty: Decimal = Field(Decimal("0"), description="BUY_X_GET_Y: nechta olsa (1+1 → 1; 2+1 → 2; «3 ta olsang 2 taga» → 2, get_qty 1).", examples=[1])
    get_qty: Decimal = Field(Decimal("0"), description="BUY_X_GET_Y: nechtasi chegirmali/bepul.", examples=[1])
    get_discount_percent: Decimal = Field(
        Decimal("100"), description="BUY_X_GET_Y: «get» donalariga chegirma foizi, 100 = bepul (default), 50 = yarim narx.",
        examples=[100],
    )
    min_qty: Decimal = Field(Decimal("0"), description="PRODUCT: qatorda kamida shuncha dona bo'lsa amal qiladi (0 = har doim). «3 ta olsang 10%» → 3.", examples=[0])
    min_amount: Decimal = Field(Decimal("0"), description="CART: savat summasi (so'm) shundan boshlab.", examples=[0])
    max_discount: Decimal = Field(Decimal("0"), description="PERCENT chegirmaning so'mdagi yuqori chegarasi (0 = chegarasiz).", examples=[0])
    max_uses: int = Field(0, description="BUY_X_GET_Y: bir chekda necha marta takrorlanadi (0 = cheksiz).", examples=[0])
    gift_product_id: Optional[int] = Field(None, description="CART: sovg'a tovar id — savatda bo'lsa gift_qty donasi bepul.", examples=[None])
    gift_qty: Decimal = Field(Decimal("0"), description="CART: sovg'a donalari soni.", examples=[0])
    priority: int = Field(0, description="Bir qatorga bir nechta aksiya to'g'ri kelsa kattasi avval qo'llanadi.", examples=[0])
    stackable: bool = Field(False, description="true — boshqa aksiyalar bilan qo'shilib qo'llanadi; false — qatorga eng foydali bittasi.", examples=[False])
    mix_and_match: bool = Field(False, description="BUY_X_GET_Y: ro'yxatdagi turli tovarlar birga sanaladi (eng arzoni bepul).", examples=[False])
    customer_only: bool = Field(False, description="true — faqat mijoz (karta) biriktirilgan sotuvda.", examples=[False])
    days_of_week: str = Field("", description="Hafta kunlari: «1,2,5» (dushanba = 1 … yakshanba = 7); bo'sh = har kuni.", examples=[""])
    time_from: str = Field("", description="Kun ichida boshlanish «HH:MM»; bo'sh = kun boshidan.", examples=[""])
    time_to: str = Field("", description="Kun ichida tugash «HH:MM»; bo'sh = kun oxirigacha.", examples=[""])
    receipt_text: str = Field("", max_length=200, description="Chekda ko'rsatiladigan matn; bo'sh — aksiya nomi.", examples=[""])
    tiers: list[PromotionTierIn] = Field(
        [], description="TIERED: pog'onalar (min_qty → bir dona narxi), kichikdan katta; narx pasayib borishi shart, "
        "birinchi pog'ona 1 dan boshlanadi. Boshqa turlarda e'tiborga olinmaydi.",
        examples=[[{"min_qty": 1, "price": 12000}, {"min_qty": 2, "price": 10000}, {"min_qty": 3, "price": 8000}]],
    )

    @field_validator("days_of_week", mode="before")
    @classmethod
    def _days(cls, v):
        return rules.normalize_days(v)

    @field_validator("time_from", "time_to", mode="before")
    @classmethod
    def _time(cls, v):
        text = str(v or "").strip()
        if text and not rules.normalize_time(text):
            raise ValueError("time must be HH:MM")
        return rules.normalize_time(text)

    @field_validator("receipt_text", mode="before")
    @classmethod
    def _receipt(cls, v):
        return str(v or "").strip()


def _rule_error(m) -> str | None:
    return rules.validate_rule(
        kind=getattr(m.kind, "value", m.kind), discount_type=getattr(m.discount_type, "value", m.discount_type),
        value=m.value, buy_qty=m.buy_qty, get_qty=m.get_qty, get_discount_percent=m.get_discount_percent,
        min_qty=m.min_qty, min_amount=m.min_amount, max_discount=m.max_discount, max_uses=m.max_uses,
        gift_product_id=m.gift_product_id, gift_qty=m.gift_qty, scope=getattr(m.scope, "value", m.scope),
        tiers=[(t.min_qty, t.price) for t in m.tiers],
    )


class PromotionCreate(PromotionBase):
    """Yangi aksiya yaratish (ADMIN/MANAGER/MARKETING) — tovarlar / kategoriyalar ro'yxati bilan."""

    product_ids: list[int] = Field(
        [],
        description="Aksiya qo'llanadigan tovar id'lari (GET /api/v1/products/). Hammasi o'z "
        "kompaniyangizda mavjud bo'lishi shart — topilmasa 400. Takrorlar birlashtiriladi; "
        "bo'sh — tovarsiz aksiya (scope ALL / CATEGORIES bo'lmasa hech narsaga qo'llanmaydi).",
        examples=[[1, 2]],
    )
    category_ids: list[int] = Field(
        [], description="scope = CATEGORIES: aksiya qo'llanadigan kategoriya id'lari (GET /api/v1/categories/).",
        examples=[[]],
    )

    @model_validator(mode="after")
    def _check_rule(self):
        err = _rule_error(self)
        if err:
            raise ValueError(err)
        return self

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "Kolbasaga 10% chegirma",
                    "external_id": "1C-PROMO-01",
                    "branch_id": 5,
                    "discount_type": "PERCENT",
                    "value": 10,
                    "start_date": "2026-09-09T00:00:00",
                    "end_date": "2026-09-30T23:59:59",
                    "is_active": True,
                    "product_ids": [1, 2],
                },
                {
                    "name": "Ichimlik 2+1",
                    "external_id": "1C-PROMO-02",
                    "kind": "BUY_X_GET_Y",
                    "buy_qty": 2, "get_qty": 1, "get_discount_percent": 100, "mix_and_match": True,
                    "product_ids": [7, 8, 9],
                },
                {
                    "name": "100 000 dan oshsa 5%",
                    "external_id": "1C-PROMO-03",
                    "kind": "CART", "scope": "ALL",
                    "discount_type": "PERCENT", "value": 5, "min_amount": 100000, "max_discount": 50000,
                    "days_of_week": "1,2,3,4,5", "time_from": "09:00", "time_to": "18:00",
                },
            ]
        }
    )


class PromotionUpdate(BaseModel):
    """Aksiyani tahrirlash — faqat yuborilgan maydonlar o'zgaradi (qoida yig'ilib tekshiriladi)."""

    name: Optional[str] = Field(None, description="Aksiya nomi; berilmasa o'zgarmaydi.", examples=["Kolbasaga 10% chegirma"])
    external_id: Optional[str] = Field(None, description="1C'dagi aksiya kodi; berilmasa o'zgarmaydi.", examples=["1C-PROMO-01"])
    company_id: Optional[int] = Field(
        None,
        description="Kompaniya id. ADMIN o'z kompaniyasidan boshqasini ko'rsata olmaydi (403); berilmasa o'zgarmaydi.",
        examples=[17],
    )
    branch_id: Optional[int] = Field(None, description="Filial id — faqat shu filialda amal qiladi; berilmasa o'zgarmaydi.", examples=[5])
    discount_type: Optional[DiscountType] = Field(None, description="Chegirma turi: PERCENT, AMOUNT, FIXED_PRICE; berilmasa o'zgarmaydi.", examples=["PERCENT"])
    value: Optional[Decimal] = Field(None, description="Chegirma qiymati (ma'nosi discount_type/kind ga bog'liq); berilmasa o'zgarmaydi.", examples=[10])
    start_date: Optional[datetime] = Field(None, description="Boshlanish vaqti; berilmasa o'zgarmaydi.", examples=["2026-09-09T00:00:00"])
    end_date: Optional[datetime] = Field(None, description="Tugash vaqti; berilmasa o'zgarmaydi.", examples=["2026-09-30T23:59:59"])
    is_active: Optional[bool] = Field(None, description="false = aksiyani to'xtatish; berilmasa o'zgarmaydi.", examples=[True])
    kind: Optional[PromotionKind] = Field(None, description=_KIND_DESC)
    scope: Optional[PromotionScope] = Field(None, description="PRODUCTS | CATEGORIES | ALL; berilmasa o'zgarmaydi.")
    buy_qty: Optional[Decimal] = Field(None, description="BUY_X_GET_Y: nechta olsa.")
    get_qty: Optional[Decimal] = Field(None, description="BUY_X_GET_Y: nechtasi chegirmali.")
    get_discount_percent: Optional[Decimal] = Field(None, description="BUY_X_GET_Y: «get» donalariga foiz (100 = bepul).")
    min_qty: Optional[Decimal] = Field(None, description="PRODUCT: kamida shuncha dona.")
    min_amount: Optional[Decimal] = Field(None, description="CART: savat summasi shundan boshlab.")
    max_discount: Optional[Decimal] = Field(None, description="PERCENT chegirmaning so'mdagi chegarasi (0 = yo'q).")
    max_uses: Optional[int] = Field(None, description="BUY_X_GET_Y: bir chekda necha marta (0 = cheksiz).")
    gift_product_id: Optional[int] = Field(None, description="CART: sovg'a tovar id (0 — olib tashlash).")
    gift_qty: Optional[Decimal] = Field(None, description="CART: sovg'a donalari.")
    priority: Optional[int] = Field(None, description="Ustuvorlik (kattasi avval).")
    stackable: Optional[bool] = Field(None, description="Boshqa aksiyalar bilan qo'shiladimi.")
    mix_and_match: Optional[bool] = Field(None, description="BUY_X_GET_Y: turli tovarlar birga sanaladimi.")
    customer_only: Optional[bool] = Field(None, description="Faqat mijozli sotuvda.")
    days_of_week: Optional[str] = Field(None, description="«1,2,5»; bo'sh — har kuni.")
    time_from: Optional[str] = Field(None, description="«HH:MM»; bo'sh — kun boshidan.")
    time_to: Optional[str] = Field(None, description="«HH:MM»; bo'sh — kun oxirigacha.")
    receipt_text: Optional[str] = Field(None, max_length=200, description="Chekdagi matn; bo'sh — nomi.")
    product_ids: Optional[list[int]] = Field(
        None,
        description="Berilsa tovarlar ro'yxati TO'LIQ almashtiriladi (eskilari o'chirilib yangilari "
        "yoziladi, topilmagan id → 400); berilmasa tarkib o'zgarmaydi.",
        examples=[[1, 2]],
    )
    category_ids: Optional[list[int]] = Field(None, description="Berilsa kategoriyalar ro'yxati TO'LIQ almashtiriladi.", examples=[[]])

    @field_validator("days_of_week", mode="before")
    @classmethod
    def _days(cls, v):
        return None if v is None else rules.normalize_days(v)

    @field_validator("time_from", "time_to", mode="before")
    @classmethod
    def _time(cls, v):
        if v is None:
            return None
        text = str(v).strip()
        if text and not rules.normalize_time(text):
            raise ValueError("time must be HH:MM")
        return rules.normalize_time(text)

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"name": "Kolbasaga 10% chegirma", "discount_type": "PERCENT", "value": 10, "product_ids": [1, 2]},
                {"kind": "BUY_X_GET_Y", "buy_qty": 1, "get_qty": 1, "max_uses": 3},
            ]
        }
    )


class PromotionProductResponse(BaseModel):
    id: int = Field(description="Aksiya–tovar bog'lami id.", examples=[1])
    product_id: int = Field(description="Tovar id.", examples=[1])
    product_external_id: Optional[str] = Field(
        None, description="Tovarning 1C kodi; yo'q bo'lsa null.", examples=["76315"]
    )

    model_config = ConfigDict(from_attributes=True)


class PromotionCategoryResponse(BaseModel):
    id: int = Field(description="Aksiya–kategoriya bog'lami id.", examples=[1])
    category_id: int = Field(description="Kategoriya id.", examples=[3])

    model_config = ConfigDict(from_attributes=True)


class PromotionResponse(PromotionBase):
    id: int = Field(description="Aksiya id (TezSavdo ichki kodi).", examples=[1])
    branch_external_id: Optional[str] = Field(
        None, description="Aksiya filialining 1C kodi; umumiy aksiyada null.", examples=["1"]
    )
    rule_text: str = Field("", description="Qoida bir qatorda: «2+1», «≥ 100 000 so'm → −5%», «−10% (kamida 3 ta)».", examples=["2+1"])
    schedule_text: str = Field("", description="Jadval bir qatorda: «Du, Se, Ju · 09:00–18:00»; jadvalsiz — bo'sh.", examples=[""])
    created_at: datetime = Field(
        description="Yaratilgan vaqt (server, Toshkent).", examples=["2026-09-09T12:30:00"]
    )
    updated_at: Optional[datetime] = Field(
        None,
        description="Oxirgi o'zgartirilgan vaqt (tarkib o'zgarganda ham yangilanadi — POS delta sync uchun).",
        examples=["2026-09-09T12:30:00"],
    )
    deleted_at: Optional[datetime] = Field(
        None,
        description="O'chirilgan vaqt (soft delete). null — faol; POS delta sync'da tombstone.",
        examples=["2026-09-09T12:30:00"],
    )
    products: list[PromotionProductResponse] = Field(
        [], description="Aksiya qo'llanadigan tovarlar (scope = PRODUCTS; BUNDLE to'plami).",
        examples=[[{"id": 1, "product_id": 1, "product_external_id": "76315"}]],
    )
    categories: list[PromotionCategoryResponse] = Field(
        [], description="Aksiya qo'llanadigan kategoriyalar (scope = CATEGORIES).", examples=[[]],
    )
    tiers: list[PromotionTierOut] = Field(
        [], description="TIERED: pog'onalar (min_qty → bir dona narxi), kichikdan katta. Kassa shu ro'yxatdan "
        "miqdorga mos ENG KATTA pog'onani oladi.", examples=[[{"min_qty": 1, "price": 12000}, {"min_qty": 2, "price": 10000}]],
    )

    model_config = ConfigDict(from_attributes=True)
