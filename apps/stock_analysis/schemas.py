"""Qoldiq analizi API: 1C qoldiq ro'yxatini (admin paneldagi Excel o'rniga) JSON bilan yuboradi."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

ITEMS_MAX = 100_000


class StockAnalysisIn(BaseModel):
    """1C dan qoldiq ro'yxati — Excel shablonining (docs/qoldiqshablon.xlsx) har qatori bitta JSON obyekt."""

    external_id: Optional[str] = Field(
        None, max_length=100,
        description="1C hujjat / so'rov raqami (ixtiyoriy, tavsiya etiladi). Shu raqam bilan qayta yuborish yangi "
                    "analiz yaratmaydi: xuddi shu ma'lumot bo'lsa — avvalgisi qaytadi (`duplicate: true`), boshqa "
                    "ma'lumot bo'lsa — 409. Yangi analiz uchun yangi raqam.",
        examples=["ОСТ-000123"])
    title: Optional[str] = Field(
        None, max_length=255,
        description="Analiz nomi — admin paneldagi ro'yxatda «Fayl» ustunida. Bo'sh — «1C API».",
        examples=["Остатки на 04.10.2026"])
    warehouse_id: Optional[int] = Field(None, description="Ombor (TezSavdo id). Bo'sh va `warehouse_external_id` ham bo'sh — kompaniyaning hamma ombori yig'indisi.")
    warehouse_external_id: Optional[str] = Field(None, max_length=100, description="Ombor 1C kodi (`warehouse_id` o'rniga).", examples=["1000"])
    counted_at: Optional[datetime] = Field(
        None,
        description="Qoldiq qaysi paytga tegishli (1C hisobot vaqti). Farqni izlashda shundan keyingi harakatlar "
                    "ajratiladi. Zonasiz — server vaqti; bo'sh — qabul qilingan vaqt.",
        examples=["2026-10-04T10:54:00"])
    note: Optional[str] = Field(None, max_length=300, description="Izoh (admin panelda ko'rinadi).")
    items: list[dict[str, Any]] = Field(
        min_length=1, max_length=ITEMS_MAX,
        description="Qatorlar (hammasi bitta so'rovda — faylda yo'q tovarlar shu ro'yxatga qarab topiladi). Kalitlar: "
                    "`code` (tovarning 1C kodi; yoki `external_id`, `product_external_id`), `name`, `qty` (qoldiq; "
                    "yoki `quantity`; bo'sh — «miqdorsiz»), `barcodes` (ro'yxat yoki vergul bilan), `price` (sotuv "
                    "narxi), `cost` (kirim narxi; yoki `cost_price`), `unit`, `category`, `parent`, `mxik` (yoki "
                    "`mxik_code`), `plu`, `weight`, `active`, `marked`, `weighted` (true/false, «Да»/«Нет», 1/0). "
                    "Excel sarlavhalari ham bo'ladi («Код», «Товар», «Количество Остаток», …). Tovar topish: kod → "
                    "shtrix-kod → nom. `code`, `name`, `barcodes` ning hammasi bo'sh qator o'tkazib yuboriladi; "
                    "yuborilmagan maydon bo'yicha solishtirilmaydi.",
        examples=[[
            {"code": "76315", "name": "Kolbasa Doktorskaya", "qty": 12.48, "barcodes": ["4780012345678"],
             "price": 89000, "cost": 72000, "unit": "kg", "weighted": True, "mxik": "01602001001000000"},
            {"code": "129", "name": "PEPSI 0,5 л", "qty": 232, "price": 6900},
        ]],
    )


class StockAnalysisOut(BaseModel):
    """Analiz: sarlavha va xulosa (admin paneldagi kabi)."""

    id: int
    external_id: Optional[str] = None
    source: str = Field(description="Excel (admin panel) yoki 1C_API")
    title: str = Field(description="Fayl nomi yoki API dagi `title`")
    warehouse_id: Optional[int] = None
    warehouse_name: Optional[str] = Field(None, description="Bo'sh — hamma omborlar yig'indisi")
    counted_at: Optional[datetime] = None
    created_at: datetime
    uploaded_by: Optional[int] = None
    uploaded_by_name: Optional[str] = None
    note: Optional[str] = None
    rows_total: int = Field(description="Solishtirilgan qatorlar")
    summary: dict[str, Any] = Field(
        description="Xulosa: `kinds` (holat → soni), `shortage` / `surplus` (kamomat / ortiqcha qatorlar), "
                    "`shortage_units` / `surplus_units`, `shortage_value` / `surplus_value` (so'm), `exact` (mos), "
                    "`not_found` (bazada topilmadi), `db_only` (faylda yo'q, bazada qoldig'i bor), `file_qty` / "
                    "`db_qty`, `issues` (muammo → soni), `skipped`, `warnings`, `columns_missing`.")
    url: str = Field(description="Admin paneldagi natija sahifasi (manzilning yo'l qismi)")
    duplicate: bool = Field(False, description="true — shu `external_id` bilan avval yaratilgan analiz qaytdi")


class StockAnalysisRowOut(BaseModel):
    """Analiz qatori: fayl (1C) va baza qiymatlari, farq, muammolar."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    row_no: int = Field(description="Qator raqami: API da — `items` dagi o'rni (1 dan); faylda yo'qlar — 0")
    kind: str = Field(description="shortage (kamomat) · surplus (ortiqcha) · match (mos) · no_qty (miqdorsiz) · not_found (bazada topilmadi) · db_only (faylda yo'q)")
    kind_label: str
    match_by: Optional[str] = Field(None, description="code · barcode · name — tovar qanday topilgan")
    product_id: Optional[int] = None
    code: Optional[str] = None
    name: str
    file_qty: Optional[Decimal] = None
    db_qty: Optional[Decimal] = None
    diff: Optional[Decimal] = Field(None, description="1C − baza: manfiy — kamomat, musbat — ortiqcha")
    file_price: Optional[Decimal] = None
    db_price: Optional[Decimal] = None
    file_cost: Optional[Decimal] = None
    db_cost: Optional[Decimal] = None
    diff_value: Optional[Decimal] = Field(None, description="Farq × baza sotuv narxi (bo'lmasa 1C narxi)")
    issues: list[str] = Field(default_factory=list, description="Muammo kodlari: price, cost, mxik, barcode_new, …")
    issue_labels: list[str] = Field(default_factory=list)
