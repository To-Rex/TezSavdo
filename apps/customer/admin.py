from sqladmin import ModelView

from .models import Customer, CustomerTransaction


class CustomerAdmin(ModelView, model=Customer):
    icon = "fa-solid fa-users"
    column_list = [Customer.id, Customer.name, Customer.phone_number,
                   Customer.card_number, Customer.balance, Customer.created_at]
    column_searchable_list = [Customer.name, Customer.phone_number, Customer.card_number]


class CustomerTransactionAdmin(ModelView, model=CustomerTransaction):
    icon = "fa-solid fa-money-bill-transfer"
    column_list = [CustomerTransaction.id, CustomerTransaction.customer_id,
                   CustomerTransaction.transaction_type, CustomerTransaction.amount,
                   CustomerTransaction.sale_id, CustomerTransaction.created_at]
    can_create = False
    can_edit = False
    can_delete = False
