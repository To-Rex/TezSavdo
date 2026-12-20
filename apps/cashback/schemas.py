"""Kashbek — 1C/kassa uchun o'qish sxemalari: bonus harakati va qoida."""
from datetime import datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class BonusTransactionResponse(BaseModel):
    """Mijozning bitta kashbek harakati (`customer_bonus_transactions`) — 1C ga ketadigan `BONUS` payload bilan bir xil."""

    id: int = Field(description="Harakat id.", examples=[91])
    external_id: str = Field(description="Idempotentlik kaliti — `CB-<sotuv raqami>` (sotuvdan hisoblangan bonus) yoki `CB-{id}`.",
                             examples=["CB-S-1788933224242-4"])
    customer_id: int = Field(description="Mijoz id.", examples=[15])
    customer_external_id: Optional[str] = Field(None, description="Mijozning 1C kodi.", examples=["K-0001"])
    sale_id: Optional[int] = Field(None, description="Bonus hisoblangan sotuv id (ACCRUAL); boshqa turlarda null bo'lishi mumkin.", examples=[8100])
    sale_external_id: Optional[str] = Field(None, description="Sotuvning POS raqami.", examples=["S-1788933224242-4"])
    branch_id: Optional[int] = Field(None, description="Sotuv filiali id.", examples=[3])
    branch_external_id: Optional[str] = Field(None, description="Filialning 1C kodi.", examples=["F-01"])
    kind: str = Field(description="ACCRUAL (+, sotuvdan hisoblandi) | SPEND (−, bonus bilan to'landi) | EXPIRE (−, muddati tugab kuydi) | CORRECTION (±).",
                      examples=["ACCRUAL"])
    amount: Decimal = Field(description="Bonus summasi (so'm). ACCRUAL musbat; mijoz `bonus_balance` shu harakatlar yig'indisi.", examples=[2500])
    note: Optional[str] = Field(None, examples=["Kashbek: sotuv S-1788933224242-4"])
    created_at: Optional[datetime] = Field(None, description="Harakat vaqti (server).", examples=["2026-11-07T15:20:00"])
    expires_at: Optional[datetime] = Field(
        None, description="Kirim (musbat harakat) qachon kuyadi — shu ondan boshlab ishlatib bo'lmaydi (kun boshi, 00:00: "
                          "`2026-12-11T00:00:00` = 10-dekabr kuni oxirigacha amal qiladi). null — muddatsiz, yoki harakat kirim emas. "
                          "Kuyganda alohida `EXPIRE` harakati (manfiy, `CBE-…`) keladi.", examples=["2026-12-11T00:00:00"])
    synced_to_1c: bool = Field(description="1C ga yetkazilganmi (worker yuborgach yoki 1C tortib olgach true).", examples=[False])
    onec_document_id: Optional[str] = Field(None, description="1C hujjat raqami (1C javobidan).", examples=[None])

    model_config = ConfigDict(from_attributes=True)


class CashbackRuleResponse(BaseModel):
    """Kashbek qoidasi (admin panel «Kashbek») — 1C/hisobot uchun faqat o'qish."""

    id: int
    name: str = Field(examples=["Sut mahsulotlari 3%"])
    branch_id: Optional[int] = Field(None, description="Filial id; null — kompaniyaning hamma filiallari.")
    branch_external_id: Optional[str] = Field(None, description="Filialning 1C kodi.")
    scope: str = Field(description="ALL — butun savat; CATEGORY — kategoriya; PRODUCT — bitta tovar.", examples=["CATEGORY"])
    customer_kind: str = Field("ALL", description="Kimga: ALL — hamma mijoz; INDIVIDUAL — jismoniy; CORPORATE — korporativ (va xodimlari).", examples=["ALL"])
    category_id: Optional[int] = None
    product_id: Optional[int] = None
    product_external_id: Optional[str] = Field(None, description="Tovarning 1C kodi (scope=PRODUCT).")
    min_qty: Optional[Decimal] = Field(None, description="Shart: kamida shuncha miqdor.")
    min_amount: Optional[Decimal] = Field(None, description="Shart: kamida shuncha summa.")
    percent: Optional[Decimal] = Field(None, description="Mukofot foizi.", examples=[3])
    fixed_amount: Optional[Decimal] = Field(None, description="Fiks mukofot (foizdan ustun).")
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    is_active: bool = True
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class BonusExpirySettings(BaseModel):
    """Keshbek muddati — kompaniya sozlamasi (admin «Kashbek»)."""

    mode: str = Field("NONE", description="NONE — muddatsiz; ROLLING — har bir keshbek olingan kunidan `value` kun/oy saqlanadi; "
                                          "PERIOD — davr (`value` kun yoki kalendar oy) oxirida ishlatilmagani kuyadi.", examples=["ROLLING"])
    value: int = Field(0, description="Muddat uzunligi (`unit` birligida); NONE da 0.", examples=[30])
    unit: str = Field("DAY", description="DAY | MONTH.", examples=["DAY"])
    label: str = Field("", description="Qoidaning qisqa matni (o'zbekcha).", examples=["Har bir kashbek olingan kunidan 30 kun saqlanadi, ishlatilmasa kuyadi"])
    since: Optional[datetime] = Field(None, description="Sozlama oxirgi o'zgargan payt: undan oldingi keshbek muddati shu kundan sanaladi.")
    period_start: Optional[datetime] = Field(None, description="PERIOD: joriy davrning birinchi kuni (00:00).")
    period_end: Optional[datetime] = Field(None, description="PERIOD: joriy davr tugaydigan payt — shu onda davr keshbeki kuyadi.")


class CashbackSettingsResponse(BaseModel):
    """Kompaniyaning kashbek sozlamalari: bonus bilan to'lash va keshbek muddati."""

    bonus_pay_enabled: bool = Field(True, description="Kassada bonus bilan to'lash yoqilganmi.")
    bonus_pay_max_percent: int = Field(0, description="Chekning ko'pi bilan necha foizi bonus bilan yopiladi; 0 — chegara yo'q.")
    expiry: BonusExpirySettings = Field(default_factory=BonusExpirySettings, description="Keshbek muddati.")
