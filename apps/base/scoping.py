"""Kompaniya bo'yicha ko'rinish doirasi (multi-tenant izolyatsiya).

Qoida: SUPERADMIN hamma narsani ko'radi; qolganlar faqat o'z kompaniyasi
yozuvlarini + kompaniyaga biriktirilmagan (company_id IS NULL) umumiy
yozuvlarni ko'radi. company_id ustunlari indekslangan, ichki subquery'lar
ham indeksli ustunlar ustida ishlaydi — filtr katta hajmda ham tez.

Filialga biriktirilgan foydalanuvchi (User.branch_id) uchun qo'shimcha
qavat bor: u FAQAT o'z filialiga tegishli narx/tovar/qoldiqni ko'radi —
qo'shni filialning narxi va u orqali tovari ko'rinmaydi. Filiali yo'q
foydalanuvchi (agent, kompaniya admini) avvalgidek butun kompaniya
kesimini ko'radi.

company_id ustuni yo'q jadvallar egasi orqali toraytiriladi:
Stock/StockMovement -> warehouse, Price -> product, Cashbox -> branch,
Sale -> branch yoki kassir, SaleReturn -> sale yoki kassir,
FiscalReceipt -> sale, MarkingCode -> product, Device -> user.
"""

from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import with_loader_criteria

from apps.branch.models import Branch
from apps.product.models import Price, Product
from apps.promotion.models import PromotionProduct
from apps.sale.models import Sale, SaleReturn
from apps.user.models import User, UserType, UserWarehouse
from apps.warehouse.models import Warehouse


def is_superadmin(user: User) -> bool:
    return user.user_type == UserType.SUPERADMIN


def company_ok(user: User, company_id) -> bool:
    """Yozuvni ko'rish/tahrirlash mumkinmi: o'z kompaniyasi yoki umumiy yozuv."""
    return is_superadmin(user) or company_id is None or company_id == user.company_id


def bind_company(user: User, payload_company_id):
    """Yaratishda kompaniya biriktirish: kompaniyali foydalanuvchi yozuvi doim
    o'z kompaniyasiga bog'lanadi; boshqa kompaniyani ko'rsatish taqiqlanadi.
    SUPERADMIN payload'dagi qiymatni saqlaydi."""
    if is_superadmin(user):
        return payload_company_id
    if payload_company_id is not None and payload_company_id != user.company_id:
        raise HTTPException(
            status_code=403, detail="Cannot assign records to another company"
        )
    return user.company_id


def check_company_field(user: User, payload: dict):
    """Tahrirlashda company_id ni boshqa kompaniyaga ko'chirishni taqiqlaydi."""
    if is_superadmin(user):
        return
    if "company_id" in payload and payload["company_id"] not in (None, user.company_id):
        raise HTTPException(
            status_code=403, detail="Cannot assign records to another company"
        )


# ---------- company_id ustuni bor jadvallar ----------
def scope_company(query, model, user: User):
    if is_superadmin(user):
        return query
    return query.where(
        (model.company_id == user.company_id) | (model.company_id.is_(None))
    )


# ---------- egasi orqali toraytiriladigan jadvallar ----------
def company_branch_ids(user: User):
    return select(Branch.id).where(Branch.company_id == user.company_id).scalar_subquery()


def company_user_ids(user: User):
    return select(User.id).where(User.company_id == user.company_id).scalar_subquery()


def _own_branch_or_fallback(model, user: User, company_cond):
    """Filial qatlami, ish to'xtab qolmaydigan shaklda.

    Filialga biriktirilgan foydalanuvchi o'z filialining yozuvlarini
    (va filialsiz umumiy yozuvlarni) ko'radi. Ammo agar filialga bunday
    yozuv umuman biriktirilmagan bo'lsa — kassa/ombor hali sozlanmagan —
    avvalgidek kompaniya darajasi qoladi, aks holda kassa bo'sh ro'yxat
    olib ishlay olmay qolardi. Shart SQL ichida: qo'shimcha so'rov yo'q.
    """
    branch_id = user_branch_id(user)
    if branch_id is None:
        return company_cond
    own_cond = (model.branch_id == branch_id) | model.branch_id.is_(None)
    has_own = select(model.id).where(model.branch_id == branch_id).exists()
    return or_(and_(has_own, own_cond), and_(~has_own, company_cond))


def assigned_warehouse_ids(user: User):
    """Foydalanuvchiga biriktirilgan omborlar (user_warehouses) — scalar subquery."""
    return (
        select(UserWarehouse.warehouse_id)
        .where(UserWarehouse.user_id == user.id)
        .scalar_subquery()
    )


def _assigned_or(user: User, fallback):
    """Ombor qatlami: foydalanuvchiga ombor biriktirilgan bo'lsa — FAQAT shular;
    biriktirilmagan bo'lsa — avvalgi qoida (`fallback`) aynan qoladi. Shart SQL
    ichida, qo'shimcha so'rov yo'q. SUPERADMIN uchun o'zgarish yo'q."""
    if is_superadmin(user) or getattr(user, "id", None) is None:
        return fallback
    has_assigned = select(UserWarehouse.id).where(UserWarehouse.user_id == user.id).exists()
    return or_(
        and_(has_assigned, Warehouse.id.in_(assigned_warehouse_ids(user))),
        and_(~has_assigned, fallback),
    )


def sees_every_warehouse(user: User) -> bool:
    """Omborchi (WAREHOUSE) kompaniyaning HAMMA omborini ko'radi.

    Sanoq va ombor nazorati butun kompaniya bo'ylab: qoldiq (`/warehouses/stocks`,
    katalogdagi `stocks`), ombor ro'yxati va harakatlar unga biriktirish va
    filial qatlamisiz keladi. Biriktirilgan omborlari faqat «asosiy» omborni
    (`default_warehouse_id`) belgilaydi. Kassir va qolganlar uchun o'zgarish
    yo'q: biriktirilganlari, bo'lmasa filial qoidasi.
    """
    return getattr(user, "user_type", None) == UserType.WAREHOUSE


def _warehouse_layer(user: User, company_cond):
    """Ombor qatlami: omborchiga kompaniyaning hammasi; qolganlarga biriktirilganlari
    (bo'lmasa filial qoidasi)."""
    if sees_every_warehouse(user):
        return company_cond
    return _assigned_or(user, _own_branch_or_fallback(Warehouse, user, company_cond))


def visible_warehouse_ids(user: User):
    """Ko'rinadigan omborlar: biriktirilganlari; bo'lmasa filialniki (bo'lmasa — kompaniyaniki);
    omborchiga (WAREHOUSE) — kompaniyaning hammasi.

    Arxivlangan ombor chiqmaydi: POS ombor ro'yxatini olmagan holda uning
    qoldig'ini olsa, qoldiq lokal bazada osilib qolar edi.
    """
    company_cond = (Warehouse.company_id == user.company_id) | (
        Warehouse.company_id.is_(None)
    )
    return (
        select(Warehouse.id)
        .where(
            Warehouse.deleted_at.is_(None),
            company_cond,
            _warehouse_layer(user, company_cond),
        )
        .scalar_subquery()
    )


def scope_warehouses(query, user: User):
    """Ombor ro'yxatining o'zi (POS katalogi uchun): biriktirilganlari, bo'lmasa filial qoidasi;
    omborchiga kompaniyaning hammasi."""
    if is_superadmin(user):
        return query
    company_cond = (Warehouse.company_id == user.company_id) | (
        Warehouse.company_id.is_(None)
    )
    return query.where(company_cond, _warehouse_layer(user, company_cond))


def company_product_ids(user: User):
    return (
        select(Product.id)
        .where((Product.company_id == user.company_id) | (Product.company_id.is_(None)))
        .scalar_subquery()
    )


def scope_by_warehouse(query, model, user: User):
    """Stock / StockMovement — ombor egaligi orqali (filial qatlami bilan)."""
    if is_superadmin(user):
        return query
    return query.where(model.warehouse_id.in_(visible_warehouse_ids(user)))


def scope_by_branch(query, model, user: User):
    """Cashbox kabi branch_id li jadvallar (filialsiz umumiy yozuvlar ham ko'rinadi).

    Filialli foydalanuvchiga o'z filiali kassalari; filialda kassa
    biriktirilmagan bo'lsa — kompaniya darajasi (ish to'xtamasligi uchun).
    """
    if is_superadmin(user):
        return query
    company_cond = model.branch_id.in_(company_branch_ids(user)) | model.branch_id.is_(
        None
    )
    return query.where(_own_branch_or_fallback(model, user, company_cond))


def scope_by_product(query, model, user: User):
    """Price / MarkingCode — tovar egaligi orqali (tovarsiz yozuvlar ham ko'rinadi)."""
    if is_superadmin(user):
        return query
    return query.where(
        model.product_id.in_(company_product_ids(user)) | model.product_id.is_(None)
    )


def user_branch_id(user: User):
    """Foydalanuvchi biriktirilgan filial (biriktirilmagan bo'lsa None)."""
    return getattr(user, "branch_id", None)


def visible_price_cond(user: User, *, branch_scoped: bool = True):
    """Foydalanuvchi ko'ra oladigan narx qatorlari.

    Filialga biriktirilgan foydalanuvchi: o'z filiali narxi, kompaniyaning
    filialsiz (umumiy) narxi va chin umumiy narx. Qo'shni filialning narxi
    ko'rinmaydi — POS'da boshqa filial tovarlari chiqib qolmasligi uchun.

    Filiali yo'q foydalanuvchi (yoki branch_scoped=False — masalan admin
    panel, u kompaniya kesimida boshqaradi): butun kompaniya narxlari.
    """
    branch_id = user_branch_id(user) if branch_scoped else None
    if branch_id is not None:
        owner = (
            (Price.branch_id == branch_id)
            | ((Price.company_id == user.company_id) & Price.branch_id.is_(None))
            | (Price.company_id.is_(None) & Price.branch_id.is_(None))
        )
    else:
        owner = (
            (Price.company_id == user.company_id)
            | Price.branch_id.in_(company_branch_ids(user))
            | (Price.company_id.is_(None) & Price.branch_id.is_(None))
        )
    # Soft delete: arxivlangan narx qatori ko'rinmaydi (yozuv bazada qoladi)
    return Price.deleted_at.is_(None) & owner


def price_row_visible(user: User, row: dict) -> bool:
    """visible_price_cond ning Python nusxasi — barcode keshidagi (dict)
    narx qatorlari uchun. Qoida ikkala joyda bir xil turishi shart.

    Filialli foydalanuvchi: o'z filiali narxi yoki kompaniyaning filialsiz
    narxi. Filialsiz foydalanuvchi: kompaniya narxi. Ikkalasiga ham chin
    umumiy (kompaniyasiz, filialsiz) narx ko'rinadi.
    """
    if row.get("deleted_at") is not None:
        return False                                   # arxivlangan narx
    if is_superadmin(user):
        return True
    company_id, branch_id = row.get("company_id"), row.get("branch_id")
    if company_id is None and branch_id is None:
        return True                                    # chin umumiy narx
    own_branch = user_branch_id(user)
    if own_branch is not None:
        return branch_id == own_branch or (
            branch_id is None and company_id == user.company_id
        )
    return company_id == user.company_id


def scope_prices(query, user: User, *, branch_scoped: bool = True):
    if is_superadmin(user):
        return query
    return query.where(visible_price_cond(user, branch_scoped=branch_scoped))


def visible_product_ids(user: User, *, branch_scoped: bool = True):
    """Tovar faqat narxi kiritilgan kompaniyaga/filialga ko'rinadi."""
    return (
        select(Price.product_id)
        .where(visible_price_cond(user, branch_scoped=branch_scoped))
        .scalar_subquery()
    )


def scope_products(query, user: User, include_tombstones: bool = False,
                   *, branch_scoped: bool = True):
    """Tovarlar uchun to'liq qoida: kompaniya izolyatsiyasi + "narx
    kiritilmagan tovar ko'rinmaydi" + nested prices[] da faqat o'ziga
    tegishli narx qatorlari (with_loader_criteria).

    include_tombstones=True (delta sync): o'chirilgan/noaktiv yozuvlar
    narx qatori (qandaydir yo'l bilan) yo'qolgan bo'lsa ham qaytadi —
    POS tombstone'ni albatta olishi uchun.
    """
    if is_superadmin(user):
        return query
    visible = Product.id.in_(visible_product_ids(user, branch_scoped=branch_scoped))
    if include_tombstones:
        visible = (
            visible
            | Product.deleted_at.isnot(None)
            | (Product.is_active == False)  # noqa: E712
        )
    return (
        scope_company(query, Product, user)
        .where(visible)
        .options(
            with_loader_criteria(
                Price,
                visible_price_cond(user, branch_scoped=branch_scoped),
                include_aliases=True,
            )
        )
    )


def scope_promotion_refs(query, user: User):
    """Aksiya ichidagi products[] havolalarida boshqa kompaniyaning xususiy
    tovar id'lari ko'rinmasin (umumiy va o'z tovarlari qoladi)."""
    if is_superadmin(user):
        return query
    return query.options(
        with_loader_criteria(
            PromotionProduct,
            PromotionProduct.product_id.in_(company_product_ids(user)),
            include_aliases=True,
        )
    )


def scope_sales(query, user: User):
    if is_superadmin(user):
        return query
    return query.where(
        Sale.branch_id.in_(company_branch_ids(user))
        | Sale.cashier_id.in_(company_user_ids(user))
    )


def scoped_sale_ids(user: User):
    return scope_sales(select(Sale.id), user).scalar_subquery()


def scope_returns(query, user: User):
    if is_superadmin(user):
        return query
    return query.where(
        SaleReturn.sale_id.in_(scoped_sale_ids(user))
        | SaleReturn.cashier_id.in_(company_user_ids(user))
    )
