from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class MxikImportResult(BaseModel):
    """Tasnif shablonini yuklash natijasi (markaziy `mxik_codes` jadvali)."""
    processed: int = Field(description="Sarlavhadan keyingi o'qilgan qatorlar.", examples=[2])
    created: int = Field(description="Yangi yozilgan kodlar.", examples=[2])
    updated: int = Field(description="Bor bo'lgani uchun yangilangan kodlar.", examples=[0])
    skipped: int = Field(description="G ustunida 17 raqamli MXIK kodi bo'lmagan qatorlar.", examples=[0])
    errors: list[str] = Field([], description="Fayl darajasidagi xatolar (sarlavha topilmadi, xlsx emas).")


class MxikCodeOut(BaseModel):
    code: str = Field(examples=["00201001001001001"])
    name: str = Field(examples=["Совутилган лаҳм мол гўшти: Promeat, олий навли, вакуумли қадоқда 500 гр"])
    group_name: Optional[str] = None
    class_name: Optional[str] = None
    position_name: Optional[str] = None
    subposition_name: Optional[str] = None
    brand_name: Optional[str] = None
    attribute_name: Optional[str] = None
    barcode: Optional[str] = Field(None, examples=["4780074540164"])
    strict_unit_group: Optional[str] = None
    strict_unit: Optional[str] = None
    strict_packages: Optional[str] = None
    recommended_unit_group: Optional[str] = None
    recommended_unit: Optional[str] = None
    benefit_id: Optional[str] = None
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MxikFillMatch(BaseModel):
    product_id: int = Field(examples=[102])
    product_name: str = Field(examples=["PROMEAT 500"])
    barcode: str = Field(examples=["4780074540164"])
    code: str = Field(examples=["00201001001001001"])
    mxik_name: str = Field(examples=["Совутилган лаҳм мол гўшти: Promeat…"])
    old_code: str = Field("", description="Almashtirilayotgan noto'g'ri formatdagi eski qiymat (masalan, MXIK katagiga skan qilib qo'yilgan markirovka kodi); bo'sh — MXIK bo'sh edi.")


class MxikFillCandidate(BaseModel):
    barcode: str
    code: str
    name: str


class MxikFillAmbiguous(BaseModel):
    product_id: int
    product_name: str
    candidates: list[MxikFillCandidate]


class MxikFillBad(BaseModel):
    """Noto'g'ri formatdagi (17 ta raqam bo'lmagan) MXIK'li tovar va reja unga nima qiladi."""
    product_id: int
    product_name: str
    old_code: str = Field(description="Hozir maydonda turgan noto'g'ri qiymat.", examples=["0104780044571471217D_J_JbLEvOZf93XU0k"])
    reason: str = Field(description="Nima ekani: markirovka kodi skan qilingan / raqamlar soni noto'g'ri / 17 ta raqam emas.")
    status: str = Field(description="matched — Tasnif'dan almashtiriladi; ambiguous — ikki xil MXIK, qo'lda; unmatched — shtrix-kodi Tasnif'da yo'q; no_gtin — haqiqiy GS1 kodi yo'q.")
    new_code: str = Field("", description="Yoziladigan MXIK (status=matched).")
    mxik_name: str = Field("", description="Tasnif nomi (status=matched).")
    barcode: str = Field("", description="Moslik topilgan / tekshirilgan shtrix-kod.")
    candidates: list[MxikFillCandidate] = Field([], description="Nomzodlar (status=ambiguous).")


class MxikFillResult(BaseModel):
    """Tovarlarning bo'sh yoki noto'g'ri formatdagi MXIK'ini Tasnif'dan shtrix-kod bo'yicha to'ldirish rejasi/natijasi."""
    matched: list[MxikFillMatch] = Field([], description="Bir ma'noli mosliklar (dry_run=false bo'lsa yozilganlari); `old_code` bo'sh bo'lmasa — noto'g'ri qiymat almashtiriladi.")
    ambiguous: list[MxikFillAmbiguous] = Field([], description="Bir tovarga ikki xil MXIK chiqqan — qo'lda tanlanadi, yozilmaydi.")
    unmatched: int = Field(0, description="Haqiqiy shtrix-kodi bor, Tasnif'da topilmagan tovarlar.")
    no_gtin: int = Field(0, description="Haqiqiy GS1 kodi bo'lmagan (ichki kod/kodsiz) tovarlar.")
    bad: list[MxikFillBad] = Field([], description="MXIK maydonida 17 ta raqam bo'lmagan qiymat turgan tovarlar — har birining holati bilan.")
    applied: int = Field(0, description="Yozilgan tovarlar soni (dry_run=true bo'lsa 0).")
    fixed: int = Field(0, description="Yozilganlardan noto'g'ri qiymat o'rniga tushganlari (dry_run=true bo'lsa 0).")


class MxikSuggestionOut(BaseModel):
    """Tovarga eng yaqin Tasnif kodi TAKLIFI — odam tasdiqlashi uchun (avtomatik yozilmaydi)."""
    code: str = Field(description="MXIK (IKPU) kodi, 17 raqam.", examples=["00201001001001001"])
    name: str = Field(description="Tasnif nomi.", examples=["Совутилган лаҳм мол гўшти: Promeat"])
    barcode: Optional[str] = Field(None, description="Tasnif'dagi shtrix-kod (bo'lsa).", examples=["4780074540164"])
    brand: Optional[str] = Field(None, description="Brend.", examples=["Promeat"])
    unit: Optional[str] = Field(None, description="O'lchov birligi (qat'iy yoki tavsiya).", examples=["дона"])
    score: int = Field(description="Yaqinlik, 0–100: 100 — shtrix-kod aynan mos; nom bo'yicha 28 dan yuqori takliflar.", examples=[100])
    why: str = Field(description="Nima uchun taklif qilindi.", examples=["shtrix-kod mos"])
