from sqladmin import ModelView

from .models import Promotion, PromotionProduct


class PromotionAdmin(ModelView, model=Promotion):
    icon = "fa-solid fa-percent"
    column_list = [Promotion.id, Promotion.name, Promotion.discount_type,
                   Promotion.value, Promotion.is_active,
                   Promotion.start_date, Promotion.end_date]
    column_searchable_list = [Promotion.name]


class PromotionProductAdmin(ModelView, model=PromotionProduct):
    icon = "fa-solid fa-link"
    column_list = [PromotionProduct.id, PromotionProduct.promotion_id,
                   PromotionProduct.product_id]
