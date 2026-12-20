from sqladmin import ModelView

from .models import Stock, StockMovement, Warehouse


class WarehouseAdmin(ModelView, model=Warehouse):
    icon = "fa-solid fa-warehouse"
    column_list = [Warehouse.id, Warehouse.name, Warehouse.external_id,
                   Warehouse.branch_id, Warehouse.created_at]
    column_searchable_list = [Warehouse.name]


class StockAdmin(ModelView, model=Stock):
    icon = "fa-solid fa-cubes"
    column_list = [Stock.id, Stock.product_id, Stock.warehouse_id,
                   Stock.quantity, Stock.updated_at]


class StockMovementAdmin(ModelView, model=StockMovement):
    icon = "fa-solid fa-right-left"
    column_list = [StockMovement.id, StockMovement.product_id, StockMovement.warehouse_id,
                   StockMovement.quantity, StockMovement.movement_type,
                   StockMovement.document_id, StockMovement.created_at]
    can_create = False
    can_edit = False
    can_delete = False
