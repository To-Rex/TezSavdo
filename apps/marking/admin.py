from sqladmin import ModelView

from .models import MarkingCode


class MarkingCodeAdmin(ModelView, model=MarkingCode):
    icon = "fa-solid fa-qrcode"
    column_list = [MarkingCode.id, MarkingCode.code, MarkingCode.status,
                   MarkingCode.product_id, MarkingCode.sale_id,
                   MarkingCode.asl_synced, MarkingCode.created_at]
    column_searchable_list = [MarkingCode.code, MarkingCode.gtin]
