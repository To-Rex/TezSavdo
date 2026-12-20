from sqladmin import ModelView

from .models import FiscalReceipt


class FiscalReceiptAdmin(ModelView, model=FiscalReceipt):
    icon = "fa-solid fa-receipt"
    column_list = [FiscalReceipt.id, FiscalReceipt.sale_id, FiscalReceipt.fiscal_number,
                   FiscalReceipt.status, FiscalReceipt.attempts, FiscalReceipt.created_at]
    column_searchable_list = [FiscalReceipt.fiscal_number]
    can_create = False
    can_delete = False
