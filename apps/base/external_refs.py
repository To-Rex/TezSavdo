"""1C kodlarini (external_id) javoblarga biriktirish.

Muammo: o'qish API'lari faqat TezSavdo ichki id'larini qaytarardi
(`product_id: 1250`), 1C esa o'z kodlarini biladi (`"1732"`). Har safar
moslik jadvalini tuzib o'tirmaslik uchun bog'langan yozuvning `external_id`
si javobga qo'shiladi.

Usul: `column_property` + correlated scalar subquery — kod yozuvning o'zi
bilan bitta SELECT ichida keladi. Ya'ni qo'shimcha so'rov ham, lazy-load
ham yo'q (async'da xavfsiz), yozish yo'llariga umuman ta'sir qilmaydi.
Ichki id maydonlari o'z joyida qoladi — hech narsa olib tashlanmaydi.

Bu modul barcha modellar ro'yxatdan o'tgach import qilinadi (apps/routes.py
oxirida). Yangi jadval qo'shilsa, kodni shu yerga yozing.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import column_property

from apps.branch.models import Branch
from apps.customer.models import Customer, CustomerTransaction
from apps.fiscal.models import FiscalReceipt
from apps.marking.models import MarkingCode
from apps.product.models import Brand, Category, Price, Product, ScaleSlot
from apps.promotion.models import Promotion, PromotionProduct
from apps.sale.models import (
    Cashbox,
    Payment,
    ReturnPayment,
    Sale,
    SaleItem,
    SaleReturn,
    SaleReturnItem,
)
from apps.user.models import User
from apps.warehouse.models import Stock, StockMovement, Warehouse


def _ext(model, external_model, fk_column):
    """`fk_column` ko'rsatgan yozuvning external_id si (NULL bo'lsa None)."""
    return column_property(
        select(external_model.external_id)
        .where(external_model.id == fk_column)
        .correlate_except(external_model)
        .scalar_subquery()
    )


def _ext_via_sale(external_model, sale_fk_column, sale_id_column):
    """Sotuv orqali ikki bosqichli kod: qaytarish -> sotuv -> filial/ombor/kassa."""
    return column_property(
        select(external_model.external_id)
        .select_from(Sale)
        .join(external_model, external_model.id == sale_fk_column)
        .where(Sale.id == sale_id_column)
        .correlate_except(Sale, external_model)
        .scalar_subquery()
    )


# ---------- Sotuv ----------
Sale.branch_external_id = _ext(Sale, Branch, Sale.branch_id)
Sale.warehouse_external_id = _ext(Sale, Warehouse, Sale.warehouse_id)
Sale.cashbox_external_id = _ext(Sale, Cashbox, Sale.cashbox_id)
SaleItem.product_external_id = _ext(SaleItem, Product, SaleItem.product_id)
Payment.cashbox_external_id = _ext(Payment, Cashbox, Payment.cashbox_id)


def _cashier_1c_id(cashier_fk):
    """Sotuvchining 1C kodi (users.user_1c_id) — butun son."""
    return column_property(
        select(User.user_1c_id)
        .where(User.id == cashier_fk)
        .correlate_except(User)
        .scalar_subquery()
    )


def _cashier_name(cashier_fk):
    """Sotuvchi ismi: 'Ism Familiya', bo'lmasa username — 1C kodi
    to'ldirilmagan xodimni ham taniy olishi uchun."""
    display = func.nullif(
        func.trim(
            func.concat_ws(" ", User.first_name, User.last_name)
        ),
        "",
    )
    return column_property(
        select(func.coalesce(display, User.username))
        .where(User.id == cashier_fk)
        .correlate_except(User)
        .scalar_subquery()
    )


# Sotuvning qancha qismi qarzga, qanchasi to'langan — bitta so'rovda ko'rinsin
Sale.debt_amount = column_property(
    select(func.coalesce(func.sum(Payment.amount), 0))
    .where(Payment.sale_id == Sale.id, Payment.payment_type == "DEBT")
    .correlate_except(Payment)
    .scalar_subquery()
)
Sale.paid_amount = column_property(
    select(func.coalesce(func.sum(Payment.amount), 0))
    .where(Payment.sale_id == Sale.id, Payment.payment_type != "DEBT")
    .correlate_except(Payment)
    .scalar_subquery()
)

Sale.cashier_1c_id = _cashier_1c_id(Sale.cashier_id)
Sale.cashier_name = _cashier_name(Sale.cashier_id)
SaleReturn.cashier_1c_id = _cashier_1c_id(SaleReturn.cashier_id)
SaleReturn.cashier_name = _cashier_name(SaleReturn.cashier_id)

# ---------- Qaytarish ----------
SaleReturn.sale_external_id = column_property(
    select(Sale.external_id)
    .where(Sale.id == SaleReturn.sale_id)
    .correlate_except(Sale)
    .scalar_subquery()
)
SaleReturn.branch_external_id = _ext_via_sale(Branch, Sale.branch_id, SaleReturn.sale_id)
SaleReturn.warehouse_external_id = _ext_via_sale(
    Warehouse, Sale.warehouse_id, SaleReturn.sale_id
)
SaleReturn.cashbox_external_id = _ext_via_sale(Cashbox, Sale.cashbox_id, SaleReturn.sale_id)
SaleReturnItem.product_external_id = _ext(
    SaleReturnItem, Product, SaleReturnItem.product_id
)
ReturnPayment.cashbox_external_id = _ext(
    ReturnPayment, Cashbox, ReturnPayment.cashbox_id
)


def _sale_field(column):
    """Qaytarish uchun asl sotuvning maydoni (branch_id / warehouse_id / cashbox_id)."""
    return column_property(
        select(column)
        .where(Sale.id == SaleReturn.sale_id)
        .correlate_except(Sale)
        .scalar_subquery()
    )


SaleReturn.branch_id = _sale_field(Sale.branch_id)
SaleReturn.warehouse_id = _sale_field(Sale.warehouse_id)
SaleReturn.cashbox_id = _sale_field(Sale.cashbox_id)

# Mijoz: sotuvda to'g'ridan-to'g'ri, qaytarishda asl sotuv orqali
Sale.customer_external_id = _ext(Sale, Customer, Sale.customer_id)
SaleReturn.customer_id = _sale_field(Sale.customer_id)
SaleReturn.customer_external_id = _ext_via_sale(
    Customer, Sale.customer_id, SaleReturn.sale_id
)

# Filialga bog'langan yozuvlarda filial kodi
Cashbox.branch_external_id = _ext(Cashbox, Branch, Cashbox.branch_id)
Warehouse.branch_external_id = _ext(Warehouse, Branch, Warehouse.branch_id)
Promotion.branch_external_id = _ext(Promotion, Branch, Promotion.branch_id)

# ---------- Tovar / narx ----------
Product.category_external_id = _ext(Product, Category, Product.category_id)
Product.brand_external_id = _ext(Product, Brand, Product.brand_id)
Price.product_external_id = _ext(Price, Product, Price.product_id)
Price.branch_external_id = _ext(Price, Branch, Price.branch_id)
# Tarozi sloti kompaniyaniki — narx qatori qaysi kompaniyaga tegishli bo'lsa,
# o'sha kompaniyaning sloti bilan keladi (umumiy narxda kompaniya yo'q → NULL).
# Kassa o'z filiali narx qatorini oladi, slot ham shu bilan birga keladi.
Price.scale_plu = column_property(
    select(ScaleSlot.scale_plu)
    .where(
        ScaleSlot.product_id == Price.product_id,
        ScaleSlot.company_id == Price.company_id,
        ScaleSlot.deleted_at.is_(None),
    )
    .correlate_except(ScaleSlot)
    .scalar_subquery()
)

# ---------- Ombor / qoldiq ----------
Stock.product_external_id = _ext(Stock, Product, Stock.product_id)
Stock.warehouse_external_id = _ext(Stock, Warehouse, Stock.warehouse_id)
StockMovement.product_external_id = _ext(StockMovement, Product, StockMovement.product_id)
StockMovement.warehouse_external_id = _ext(
    StockMovement, Warehouse, StockMovement.warehouse_id
)

# ---------- Mijoz tranzaksiyalari ----------
CustomerTransaction.customer_external_id = _ext(
    CustomerTransaction, Customer, CustomerTransaction.customer_id
)
CustomerTransaction.cashbox_external_id = _ext(
    CustomerTransaction, Cashbox, CustomerTransaction.cashbox_id
)
CustomerTransaction.sale_external_id = column_property(
    select(Sale.external_id)
    .where(Sale.id == CustomerTransaction.sale_id)
    .correlate_except(Sale)
    .scalar_subquery()
)
# Pul tushgan kassaning filiali — to'lov qaysi filialga tegishli (kassasiz to'lovda null)
CustomerTransaction.branch_id = column_property(
    select(Cashbox.branch_id)
    .where(Cashbox.id == CustomerTransaction.cashbox_id)
    .correlate_except(Cashbox)
    .scalar_subquery()
)
# Operator ismi — sotuvdagi `cashier_name` bilan bir xil qoida
CustomerTransaction.cashier_name = _cashier_name(CustomerTransaction.cashier_id)

# ---------- Aksiya tarkibi ----------
PromotionProduct.product_external_id = _ext(
    PromotionProduct, Product, PromotionProduct.product_id
)

# ---------- Markirovka / fiskal ----------
MarkingCode.product_external_id = _ext(MarkingCode, Product, MarkingCode.product_id)
MarkingCode.warehouse_external_id = _ext(MarkingCode, Warehouse, MarkingCode.warehouse_id)
MarkingCode.sale_external_id = column_property(
    select(Sale.external_id)
    .where(Sale.id == MarkingCode.sale_id)
    .correlate_except(Sale)
    .scalar_subquery()
)
FiscalReceipt.sale_external_id = column_property(
    select(Sale.external_id)
    .where(Sale.id == FiscalReceipt.sale_id)
    .correlate_except(Sale)
    .scalar_subquery()
)
