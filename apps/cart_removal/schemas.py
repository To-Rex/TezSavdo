from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from apps.cart_removal.models import KINDS


class CartRemovalIn(BaseModel):
    """Kassa savatidan chiqib ketgan bitta tovar (kassa dasturi yozadi). `external_id` bo'yicha idempotent:
    qayta kelsa — `sale_external_id` va `undone` yangilanadi, qolgani o'zgarmaydi."""

    external_id: str = Field(min_length=1, max_length=100, description="Kassa bergan unikal raqam.", examples=["CR-dev1-1790940000000-3"])
    kind: str = Field("REMOVE", description="REMOVE — qator o'chirildi; DECREASE — soni/og'irligi kamaytirildi (farqi); "
                                            "CLEAR — savat tozalandi; TAB_CLOSE — tab yopildi; RESET — ma'lumotlarni tiklash / hisobdan chiqish.",
                      examples=["REMOVE"])
    product_id: Optional[int] = Field(None, description="Tovar id si.", examples=[11682])
    product_name: str = Field("", max_length=300, examples=["BANAN"])
    barcode: Optional[str] = Field(None, max_length=100, examples=["2011682"])
    quantity: Decimal = Field(Decimal("0"), ge=0, description="O'chirilgan miqdor — sotuvdagi birlikda (dona yoki kg).", examples=[0.224])
    price: Decimal = Field(Decimal("0"), ge=0, description="Bir birlik (yoki 1 kg) narxi.", examples=[69000])
    amount: Decimal = Field(Decimal("0"), ge=0, description="O'chirilgan qismning puli (chegirmasiz).", examples=[15456])
    cashier_id: Optional[int] = Field(None, description="O'chirgan kassir (kassa dasturidagi foydalanuvchi).", examples=[185])
    cashier_name: Optional[str] = Field(None, max_length=150, examples=["Dilnoza"])
    station_id: Optional[int] = Field(None, description="Sotuv nuqtasi.", examples=[1])
    cart_id: str = Field("", max_length=100, description="Kassadagi savat (mijoz) raqami.", examples=["CART-dev1-1790939000000"])
    sale_external_id: Optional[str] = Field(None, max_length=100, description="Savat sotilgan bo'lsa — chekning POS raqami.",
                                            examples=["S-dev1-1790940100000-171"])
    happened_at: datetime = Field(description="Qachon (kassa vaqti).", examples=["2026-10-03T16:01:59"])
    undone: bool = Field(False, description="Kassada o'chirish bekor qilingan («Qaytarish»).")

    def kind_ok(self) -> bool:
        return self.kind in KINDS


class CartRemovalBatch(BaseModel):
    """POST /api/v1/cart-removals/ — kassa yig'ib qo'ygan yozuvlar (1000 tagacha)."""

    device_uuid: Optional[str] = Field(None, max_length=100)
    items: list[CartRemovalIn] = Field(default_factory=list, max_length=1000)


class CartRemovalBatchResult(BaseModel):
    accepted: int = Field(description="Qabul qilingan (yangi yoki yangilangan) yozuvlar soni.")
    external_ids: list[str] = Field(default_factory=list, description="Qabul qilinganlarning raqamlari — kassa ularni «yuborildi» deb belgilaydi.")
    rejected: list[str] = Field(default_factory=list, description="Rad etilganlar (noma'lum `kind`).")


class CartRemovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    external_id: str
    kind: str
    product_id: Optional[int] = None
    product_name: str = ""
    barcode: Optional[str] = None
    quantity: Decimal
    price: Decimal
    amount: Decimal
    cashier_id: Optional[int] = None
    cashier_name: Optional[str] = None
    station_id: Optional[int] = None
    station_name: Optional[str] = Field(None, description="Sotuv nuqtasi nomi.")
    branch_id: Optional[int] = None
    cart_id: str = ""
    sale_external_id: Optional[str] = None
    sale_id: Optional[int] = Field(None, description="Savat sotilgan chekning TezSavdo id si (sotuv serverga kelgan bo'lsa).")
    happened_at: datetime
    undone: bool = False
