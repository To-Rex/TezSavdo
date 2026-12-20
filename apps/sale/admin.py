from sqladmin import ModelView

from .models import Cashbox, Payment, Sale, SaleItem, SaleReturn


class SaleAdmin(ModelView, model=Sale):
    icon = "fa-solid fa-cart-shopping"
    column_list = [Sale.id, Sale.external_id, Sale.branch_id, Sale.total_amount,
                   Sale.status, Sale.fiscal_status, Sale.synced_to_1c, Sale.created_at]
    column_searchable_list = [Sale.external_id]
    column_sortable_list = [Sale.id, Sale.total_amount, Sale.created_at]
    can_create = False
    can_delete = False


class SaleItemAdmin(ModelView, model=SaleItem):
    icon = "fa-solid fa-list"
    column_list = [SaleItem.id, SaleItem.sale_id, SaleItem.product_id,
                   SaleItem.quantity, SaleItem.price, SaleItem.amount]
    can_create = False
    can_edit = False
    can_delete = False


class PaymentAdmin(ModelView, model=Payment):
    icon = "fa-solid fa-credit-card"
    column_list = [Payment.id, Payment.sale_id, Payment.payment_type,
                   Payment.amount, Payment.status, Payment.created_at]
    can_create = False
    can_delete = False


class SaleReturnAdmin(ModelView, model=SaleReturn):
    icon = "fa-solid fa-rotate-left"
    column_list = [SaleReturn.id, SaleReturn.external_id, SaleReturn.sale_id,
                   SaleReturn.total_amount, SaleReturn.synced_to_1c, SaleReturn.created_at]
    column_searchable_list = [SaleReturn.external_id]
    can_create = False
    can_delete = False


class CashboxAdmin(ModelView, model=Cashbox):
    icon = "fa-solid fa-cash-register"
    column_list = [Cashbox.id, Cashbox.name, Cashbox.branch_id,
                   Cashbox.is_active, Cashbox.created_at]
    column_searchable_list = [Cashbox.name]
