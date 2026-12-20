from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from apps.base.models import Base


class StockAnalysis(Base):
    """Qoldiq analizi: admin panelga yuklangan `docs/qoldiqshablon.xlsx`
    shaklidagi fayl (kod, tovar, PLU, birlik, shtrix-kodlar, kategoriya, MXIK,
    bayroqlar, kirim/sotuv narxi, qoldiq) bazadagi tovarlar, narxlar, qoldiqlar
    bilan solishtirilgan natija. Har yuklash — yangi yozuv, qatorlar
    [StockAnalysisRow] da; hech narsa o'chirilmaydi (tarix saqlanadi).
    Fayl o'rniga 1C qatorlarni API bilan yuborsa (`POST /stock-analysis/`) — `source` = "1C_API".
    """

    __tablename__ = "stock_analyses"
    # 1C hujjat raqami kompaniyada bitta analizga tegishli — qayta yuborish yangisini yaratmaydi
    __table_args__ = (
        Index("ux_stock_analyses_external", "company_id", "external_id", unique=True,
              postgresql_where=text("external_id IS NOT NULL AND deleted_at IS NULL")),
    )

    company_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    # None — kompaniyaning hamma ombori bo'yicha yig'indi
    warehouse_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    warehouse_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    uploaded_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    uploaded_by_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    rows_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Sanoq vaqti (fayldagi qoldiq qaysi paytga tegishli): farqni izlashda
    # shundan keyingi harakatlar ajratiladi. Bo'sh — yuklangan vaqt.
    counted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    # JSON: xulosa ko'rsatkichlari (service.analyze qaytargan summary)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    note: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    # Qayerdan: None — admin panelda yuklangan Excel; "1C_API" — 1C yuborgan qatorlar
    source: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    # 1C hujjat / so'rov raqami (ixtiyoriy) — qayta yuborish xavfsiz
    external_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    def __str__(self):
        return f"analysis {self.id} {self.file_name} ({self.rows_total} rows)"


class StockAnalysisRow(Base):
    """Analizning bitta qatori: fayldagi tovar (yoki faqat bazada bor tovar),
    qanday topilgani, fayl/baza qoldig'i va farqi, narxlar, aniqlangan muammolar.
    `kind`: shortage (kamomat: faylda bazadagidan kam), surplus (ortiqcha),
    match (miqdor mos), no_qty (faylda miqdor yo'q), not_found (bazada yo'q),
    db_only (faylda yo'q, bazada qoldig'i bor). `issues` — JSON ro'yxat
    (service.ISSUE_LABELS kalitlari), `data` — JSON: fayl va baza qiymatlari.
    """

    __tablename__ = "stock_analysis_rows"

    analysis_id: Mapped[int] = mapped_column(
        ForeignKey("stock_analyses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    row_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    match_by: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    product_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    code: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    name: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    file_qty: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 3), nullable=True)
    db_qty: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 3), nullable=True)
    diff: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 3), nullable=True)
    file_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    db_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    file_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    db_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    # farq × narx (baza sotuv narxi, bo'lmasa fayl narxi): kamomat manfiy
    diff_value: Mapped[Optional[Decimal]] = mapped_column(Numeric(16, 2), nullable=True)
    issues: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    data: Mapped[str] = mapped_column(Text, nullable=False, default="{}")

    def __str__(self):
        return f"row {self.row_no} {self.kind} {self.name}"
