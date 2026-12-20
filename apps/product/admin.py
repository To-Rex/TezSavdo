from sqladmin import ModelView

from .models import Brand, Category, Price, Product, ProductBarcode


class ProductAdmin(ModelView, model=Product):
    icon = "fa-solid fa-box"
    column_list = [Product.id, Product.name, Product.external_id,
                   Product.unit, Product.is_marked, Product.is_active, Product.created_at]
    column_searchable_list = [Product.name, Product.external_id, Product.sku]
    column_sortable_list = [Product.id, Product.name, Product.created_at]


class CategoryAdmin(ModelView, model=Category):
    icon = "fa-solid fa-sitemap"
    column_list = [Category.id, Category.name, Category.external_id, Category.created_at]
    column_searchable_list = [Category.name]


class BrandAdmin(ModelView, model=Brand):
    icon = "fa-solid fa-tag"
    column_list = [Brand.id, Brand.name, Brand.external_id, Brand.created_at]
    column_searchable_list = [Brand.name]


class ProductBarcodeAdmin(ModelView, model=ProductBarcode):
    icon = "fa-solid fa-barcode"
    column_list = [ProductBarcode.id, ProductBarcode.barcode,
                   ProductBarcode.product_id, ProductBarcode.created_at]
    column_searchable_list = [ProductBarcode.barcode]


class PriceAdmin(ModelView, model=Price):
    icon = "fa-solid fa-money-bill"
    column_list = [Price.id, Price.product_id, Price.branch_id,
                   Price.price, Price.currency, Price.updated_at]
