
from apps.base.models import Base
from apps.user.models import User, AccessToken
from apps.company.models import Company, SecurityKey
from apps.branch.models import Branch
from apps.device.models import Device
from apps.location.models import Location
from apps.app_version.models import App, Version
from apps.working_session_tracking.models import WorkingSession
from apps.notification.models import Notification, NotificationUserStatus

# Retail (oziq-ovqat) modellari — Alembic autogenerate to'liq ko'rishi uchun
from apps.product.models import Brand, Category, Price, Product, ProductBarcode
from apps.warehouse.lot_models import StockLot, StockLotMove  # noqa: F401 — partiya (FIFO) jadvallari
from apps.warehouse.models import Stock, StockMovement, Warehouse
from apps.customer.models import Customer, CustomerBalance, CustomerTransaction
from apps.customer_bot.models import CustomerShopView  # noqa: F401 — Mini App ko'rinish sozlamalari
from apps.promotion.models import Promotion, PromotionProduct
from apps.sale.models import (
    Cashbox, Payment, Sale, SaleItem, SaleReturn, SaleReturnItem,
)
from apps.marking.models import MarkingCode
from apps.fiscal.models import FiscalReceipt
from apps.sync.models import SyncLog, SyncQueue
from apps.label_request.models import LabelRequest
from apps.station.models import PosStation
from apps.cart_removal.models import CartRemoval
# Bu modellar ilgari bu yerda yo'q edi: Alembic autogenerate va bo'sh baza uchun
# create_all (config/tenancy.py) ularni ko'rmas edi. tests/test_migrations.py
# har bir apps.*.models jadvali shu yerda ro'yxatda bo'lishini tekshiradi.
from apps.branch_setting.models import BranchSetting
from apps.receipt_template.models import BranchReceiptTemplate
from apps.cashback.models import CashbackRule, CustomerBonusLot, CustomerBonusLotUse, CustomerBonusTransaction
from apps.stock_analysis.models import StockAnalysis, StockAnalysisRow
from apps.audit.models import ResetAudit
# Oshxona: xonalar, stollar, stol buyurtmalari (ll6c2d3e4f5a)
from apps.kitchen.models import KitchenHall, KitchenOrder, KitchenOrderItem, KitchenTable
# Kitchen v2 (oo9f5a6b7c8d): bron, seating, bo'limlar, kunlik ledger, ticketlar, davomat, chop, rasm
from apps.kitchen.v2 import models as kitchen_v2_models  # noqa: F401
# Mijoz ilovasi bannerlari (ss3d9e0f1a2b)
from apps.banner.models import Banner
# Valyuta kurslari (ak0c6d7e8f9a)
from apps.currency.models import CurrencyRate
# Fitnes zal (FITNESS): tariflar, abonementlar, tashriflar, smena, tasdiqlar, jadval, maosh
from apps.fitness import models as fitness_models  # noqa: F401
# AI chat (ac2a8b9c0d1e): provayderlar, suhbatlar, xabarlar, tasdiq kutadigan amallar
from apps.ai_chat.models import AiActionChange  # noqa: F401 — amal o'zgarishlari jurnali (af5d1e2f3a4b)
from apps.ai_chat.models import (AiAction, AiChat, AiFile, AiMessage, AiPrompt, AiProvider, AiSchedule, AiSetting,
                                 AiUsage)
# Nasiya savdo (hf9c0d1e2f3a): kredit tariflari, nasiya shartnomalari, to'lov grafigi, to'lovlar
from apps.nasiya.models import (CreditTariff, InstallmentContract, InstallmentPayment,  # noqa: F401
                                InstallmentSchedule, ProductTag)
# Ovozli boshqaruv — ovoz egasi izi (speaker verification)
from apps.voice_control.models import UserVoiceprint  # noqa: F401

__all__ = [
    "Base", "User", "AccessToken",
    "Company", "SecurityKey", "Branch", "Device", "Location",
    "App", "Version", "WorkingSession",
    "Notification", "NotificationUserStatus",
    "Brand", "Category", "Price", "Product", "ProductBarcode",
    "Stock", "StockMovement", "Warehouse",
    "Customer", "CustomerBalance", "CustomerTransaction", "CustomerShopView",
    "Promotion", "PromotionProduct",
    "Cashbox", "Payment", "Sale", "SaleItem", "SaleReturn", "SaleReturnItem",
    "MarkingCode", "FiscalReceipt",
    "SyncLog", "SyncQueue",
    "LabelRequest", "PosStation", "CartRemoval",
    "BranchSetting", "BranchReceiptTemplate",
    "CashbackRule", "CustomerBonusTransaction", "CustomerBonusLot", "CustomerBonusLotUse",
    "StockAnalysis", "StockAnalysisRow", "ResetAudit",
    "KitchenHall", "KitchenTable", "KitchenOrder", "KitchenOrderItem",
    "Banner",
    "AiProvider", "AiChat", "AiMessage", "AiAction",
    "CreditTariff", "InstallmentContract", "InstallmentSchedule", "InstallmentPayment", "ProductTag",
]