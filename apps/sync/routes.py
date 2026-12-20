from datetime import datetime
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload, with_loader_criteria

from apps.audit.models import ResetAudit
from apps.cashback.service import accrue_after_sale
from apps.base.scoping import (
    company_ok,
    is_superadmin,
    scope_by_warehouse,
    scope_company,
    scope_products,
    scope_warehouses,
    scope_promotion_refs,
    user_branch_id,
    visible_price_cond,
    visible_product_ids,
)
from apps.customer.models import Customer
from apps.customer.control_models import CustomerAccount, CustomerCompanyLink
from apps.product import bundles as product_bundles
from apps.product.models import Price, Product
from apps.product.schemas import ProductResponse
from apps.promotion.models import Promotion
from apps.sale.services import create_return_idempotent, create_sale_idempotent, publish_negative_sale
from apps.sync import gate
from apps.sync.models import SyncDirection, SyncLog, SyncQueue, SyncStatus
from apps.sync.schemas import (
    CatalogResponse,
    From1CRequest,
    From1CResponse,
    NoBarcodeAckRequest,
    NoBarcodeAckResponse,
    NoBarcodeItem,
    NoBarcodeListResponse,
    PosSyncRequest,
    PosSyncResponse,
    PosSyncResultItem,
    SyncLogResponse,
    SyncQueueResponse,
)
from apps.base.errors import explain, explain_sync_error
from apps.sync import dry_run, no_barcode
from apps.sync.services import (apply_from_1c, correct_inventory_audits, correct_stocks, correct_supplier_returns,
                                correct_write_offs, delete_stock_documents, delete_stock_transfers,
                                delete_supplier_payments,
    delete_promotions,
                                delete_supplier_returns, delete_write_offs, upsert_sale_deletes)
from apps.user import supervisor
from apps.user.di import get_current_user_by_token
from apps.user.models import User, UserType, UserWarehouse
from apps.warehouse.models import Stock, Warehouse
from config.database import get_async_session
from config.limits import clamp_limit
from config import tenancy
router = APIRouter(
    prefix="/sync",
    tags=["Sync"],
)

_ADMIN_ROLES = [UserType.SUPERADMIN, UserType.ADMIN]
_POS_ROLES = [
    UserType.SUPERADMIN,
    UserType.ADMIN,
    UserType.MANAGER,
    UserType.CASHIER,
    UserType.SALESMAN,
]
# MXManager hisoblari (label-requests bilan bir xil ro'yxat)
_LABEL_ROLES = (UserType.SUPERADMIN, UserType.ADMIN, UserType.MANAGER, UserType.WAREHOUSE,
                UserType.CASHIER, UserType.SALESMAN)


# ---------- POS -> Backend (TZ 9-10-bo'limlar) ----------
@router.post("/pos", response_model=PosSyncResponse)
async def pos_sync(
    data: PosSyncRequest,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """POS to'plagan offline operatsiyalarni qabul qilish.

    Har bir sotuv/qaytarish external_id bo'yicha idempotent — POS bir xil
    to'plamni qayta yuborsa dublikat yaratilmaydi (TZ 16-bo'lim).
    """
    if current_user.user_type not in _POS_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")

    # Xato elementdan keyin session.rollback() ORM obyektlarini eskirtiradi;
    # current_user ga keyingi murojaat async kontekstda sinxron yuklashga
    # urinib yiqiladi. Shuning uchun kerakli maydonlar oldindan olinadi.
    cashier_id = current_user.id
    company_id = current_user.company_id
    cashier_branch_id = current_user.branch_id
    # Sotish huquqi (`users.can_sell`) bu yerda RAD ETMAYDI: navbatdagi sotuv kassada allaqachon bo'lib o'tgan
    # (pul olingan, tovar ketgan) — yo'qolmasin. Huquqi o'chiq kassirdan kelgani sinxronizatsiya jurnalida
    # alohida qayd etiladi (kassa huquq kelgach «Sotish» ni o'zi yopadi; onlayn yo'llar — 403 SALE_NOT_ALLOWED)
    from apps.sale.routes import may_sell
    sell_allowed = may_sell(current_user)

    sale_results: list[PosSyncResultItem] = []
    for sale_data in data.sales:
        try:
            sale, created = await create_sale_idempotent(
                session,
                sale_data,
                cashier_id=cashier_id,
                company_id=company_id,
                cashier_branch_id=cashier_branch_id,
            )
            await session.commit()
            await publish_negative_sale(sale)   # minusga sotilgan qatorlar — MXManager / Telegram
            if created:
                await accrue_after_sale(session, sale)  # kashbek — POST /sales/ bilan bir xil
            sale_results.append(
                PosSyncResultItem(
                    external_id=sale_data.external_id,
                    status="created" if created else "duplicate",
                    id=sale.id,
                )
            )
        except IntegrityError:
            await session.rollback()
            sale_results.append(
                PosSyncResultItem(
                    external_id=sale_data.external_id, status="duplicate"
                )
            )
        except HTTPException as e:
            await session.rollback()
            msg, code = explain(e.detail, e.status_code)
            sale_results.append(
                PosSyncResultItem(
                    external_id=sale_data.external_id, status="error",
                    error=msg, error_raw=str(e.detail), code=code,
                )
            )
        except Exception as e:
            await session.rollback()
            sale_results.append(
                PosSyncResultItem(
                    external_id=sale_data.external_id, status="error",
                    error=f"Serverda kutilmagan xato: {type(e).__name__}: {str(e)[:300]}",
                    error_raw=str(e)[:500], code="INTERNAL_ERROR",
                )
            )

    return_results: list[PosSyncResultItem] = []
    from apps.sale.routes import MAIN_CASHIER_ONLY, is_main_cashier
    may_return = is_main_cashier(current_user)
    for return_data in data.returns:
        approval = None
        if not may_return:
            if not return_data.supervisor_grant:
                # sotuvlar qabul qilinaveradi; qaytarish — asosiy kassirdan yoki rahbar tasdig'i bilan
                return_results.append(PosSyncResultItem(
                    external_id=return_data.external_id, status="error",
                    error=MAIN_CASHIER_ONLY, error_raw=MAIN_CASHIER_ONLY, code="FORBIDDEN",
                ))
                continue
            try:
                # Oddiy kassir: bir martalik tasdiq — faqat qaytarish uchun berilgani
                approval = supervisor.read_grant(return_data.supervisor_grant,
                                                 actions=(supervisor.ACTION_RETURN,), legacy=False)
            except HTTPException as e:
                msg, code = explain(e.detail, e.status_code)
                return_results.append(PosSyncResultItem(
                    external_id=return_data.external_id, status="error",
                    error=msg, error_raw=str(e.detail), code=code,
                ))
                continue
        try:
            sale_return, created = await create_return_idempotent(
                session,
                return_data,
                cashier_id=cashier_id,
                company_id=company_id,
                approval=approval,
            )
            await session.commit()
            return_results.append(
                PosSyncResultItem(
                    external_id=return_data.external_id,
                    status="created" if created else "duplicate",
                    id=sale_return.id,
                )
            )
        except IntegrityError:
            await session.rollback()
            return_results.append(
                PosSyncResultItem(
                    external_id=return_data.external_id, status="duplicate"
                )
            )
        except HTTPException as e:
            await session.rollback()
            msg, code = explain(e.detail, e.status_code)
            return_results.append(
                PosSyncResultItem(
                    external_id=return_data.external_id, status="error",
                    error=msg, error_raw=str(e.detail), code=code,
                )
            )
        except Exception as e:
            await session.rollback()
            return_results.append(
                PosSyncResultItem(
                    external_id=return_data.external_id, status="error",
                    error=f"Serverda kutilmagan xato: {type(e).__name__}: {str(e)[:300]}",
                    error_raw=str(e)[:500], code="INTERNAL_ERROR",
                )
            )

    session.add(
        SyncLog(
            entity_type="POS_BATCH",
            entity_id=data.device_uuid,
            direction=SyncDirection.FROM_POS,
            status="DONE",
            message=_log_message(
                ("" if sell_allowed or not any(x.status == "created" for x in sale_results)
                 else "DIQQAT: sotish huquqi o'chirilgan kassir (offline navbat, qabul qilindi). ")
                + f"sales={len(sale_results)}, returns={len(return_results)}, "
                f"errors={sum(1 for x in sale_results + return_results if x.status == 'error')}"
                + _doc_ids_suffix([f"{x.external_id} ({x.status})" for x in sale_results + return_results]),
                [f"{x.external_id}: {x.error}" for x in sale_results + return_results if x.status == "error"],
            ),
            company_id=company_id,
        )
    )
    await session.commit()

    return PosSyncResponse(
        sales=sale_results, returns=return_results, server_time=datetime.now()
    )


# ---------- Backend -> POS katalog (TZ 13, 20-bo'limlar) ----------
@router.get("/catalog", response_model=CatalogResponse)
async def get_catalog(
    request: Request = None,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    updated_after: datetime | None = None,
    warehouse_id: int | None = None,
    limit: int = Query(default=1000, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
    after_id: int | None = Query(default=None, ge=0),
    bundles: bool = Query(
        default=False,
        description="To'plamlarni (sovg'a to'plami — `is_bundle`, `bundle.items`) ham yuborish. To'plamni sota oladigan "
        "kassa `bundles=1` bilan so'raydi. Bermagan (eski) kassaga to'plamlar yuborilmaydi — u to'plamni oddiy tovar "
        "deb sotib, fiskal chekni buzmasin; deltada esa to'plam `is_active: false` bo'lib boradi (kassa yashiradi).",
    ),
):
    """POS lokal bazasi (SQLite yoki boshqa) uchun to'liq/inkremental katalog.

    - updated_after YO'Q (to'liq sync): faqat aktiv, o'chirilmagan yozuvlar.
    - updated_after BOR (delta sync): o'zgargan HAMMA yozuvlar — o'chirilgan
      (deleted_at != null) va noaktiv (is_active=false) ham qaytadi, POS ularni
      lokal bazadan olib tashlaydi/yashiradi (tombstone).
    - Pagination (id bo'yicha tartiblangan), 2 usul:
        * keyset (tavsiya, katta hajmda ham tez): has_more[k]=true bo'lsa
          keyingi so'rovda after_id=last_id[k] yuboriladi;
        * offset (moslik uchun): offset += limit.
      after_id berilsa offset e'tiborga olinmaydi.
    - server_time so'rov BOSHIDA olinadi va >= bilan solishtiriladi — so'rov
      paytida o'zgargan yozuv keyingi delta'da albatta keladi (yo'qolish yo'q,
      nari borsa takror keladi — POS upsert uchun zararsiz).
    """
    server_time = datetime.now()

    def _scoped(query, model, by_company: bool = True):
        # Kompaniya izolyatsiyasi: har kim faqat o'z kompaniyasi katalogini oladi
        if by_company:
            query = scope_company(query, model, current_user)
        if updated_after is not None:
            # Delta: o'zgargan hamma narsa, tombstone'lar bilan
            return query.where(
                (model.created_at >= updated_after)
                | (model.updated_at >= updated_after)
                | (model.deleted_at >= updated_after)
            )
        # To'liq sync: faqat tiriklar
        return query.where(model.deleted_at.is_(None))

    async def _page(query, model, name: str, results: dict, has_more: dict):
        # limit+1 olamiz: ortiqcha yozuv chiqsa — yana sahifa bor
        if after_id is not None:
            query = query.where(model.id > after_id)
            rows_result = await session.execute(
                query.order_by(model.id).limit(limit + 1)
            )
        else:
            rows_result = await session.execute(
                query.order_by(model.id).offset(offset).limit(limit + 1)
            )
        rows = rows_result.scalars().all()
        has_more[name] = len(rows) > limit
        page = rows[:limit]
        results[name] = page
        last_id[name] = page[-1].id if page else None

    results: dict = {}
    has_more: dict[str, bool] = {}
    last_id: dict[str, int | None] = {}

    # Tovarlar: kompaniya izolyatsiyasi + "narx kiritilmagan tovar ko'rinmaydi"
    # + prices[] da faqat o'z narx qatorlari (scope_products ichida)
    products_query = scope_products(
        _scoped(
            select(Product).options(
                selectinload(Product.barcodes), selectinload(Product.prices)
            ),
            Product,
            by_company=False,
        ),
        current_user,
        # Delta: narxsiz qolgan o'chirilgan/noaktiv yozuv ham tombstone bo'lib boradi
        include_tombstones=updated_after is not None,
    )
    if updated_after is None:
        products_query = products_query.where(Product.is_active == True)  # noqa: E712
    # To'plamlar (apps/product/bundles.py) — faqat ularni sota oladigan mijozga: `?bundles=1` bilan so'ragan kassa va
    # MXManager (etiketka chop etadi, sotmaydi). Qolganlarga (eski kassa): to'liq sinxronda umuman bormaydi, deltada
    # nofaol bo'lib boradi — tovar keyin to'plamga aylansa ham eski kassa uni yashiradi.
    agent = (request.headers.get("user-agent") or "") if request is not None else ""
    with_bundles = bundles is True or agent.startswith("MXManager")
    if not with_bundles and updated_after is None:
        products_query = products_query.where(Product.is_bundle.is_(False))
    await _page(products_query, Product, "products", results, has_more)
    set_rows = [p for p in results["products"] if getattr(p, "is_bundle", False)]
    if set_rows and with_bundles:
        set_parts = await product_bundles.parts(session, [p.id for p in set_rows if p.deleted_at is None])
        for p in set_rows:
            p.bundle = product_bundles.public(set_parts.get(p.id, [])) if p.deleted_at is None else None
    elif set_rows:
        from apps.sync.schemas import CatalogProduct
        results["products"] = [
            CatalogProduct.model_validate(p).model_copy(update={"is_active": False, "is_bundle": False, "bundle": None})
            if getattr(p, "is_bundle", False) else p
            for p in results["products"]]

    # Galereya: qo'shimcha rasmi bor tovarlarda `images` (hamma rasmlar, birinchisi — asosiy); qolganlarida maydon
    # null — javob og'irlashmaydi. Sahifaga BITTA indeksli so'rov, savepoint ichida: xatosi (jadval hali yo'q)
    # katalogni buzmaydi, tovarlar galereyasiz ketadi. `image_url` / `thumb_url` ga tegilmaydi.
    tenant_id = tenancy.current_tenant_id()
    live_products = [p for p in results["products"] if p.deleted_at is None]
    if live_products and tenant_id is not None:
        from apps.product import gallery as product_gallery
        extra_pictures = await product_gallery.safe_for_products(session, [p.id for p in live_products])
        for p in live_products if extra_pictures else ():
            rows = extra_pictures.get(p.id)
            if rows:
                p.images = product_gallery.sync_items(tenant_id, p.id, p.image_updated_at, rows)

    # Stock'da company_id yo'q — ombor egaligi orqali toraytiriladi;
    # ko'rinmaydigan (narxsiz) tovar qoldig'i ham yuborilmaydi
    if updated_after is not None:
        # Delta: qatorning o'zi o'zgargan YOKI bandi o'zgargan bo'lishi mumkin (tovar ichida turgan to'plamning shu
        # ombordagi soni / tarkibi o'zgargan) — kassa yangi «qoldiq − band» ni olishi kerak
        stocks_base = select(Stock).where(
            (Stock.created_at >= updated_after) | (Stock.updated_at >= updated_after)
            | (Stock.deleted_at >= updated_after) | product_bundles.changed_since(updated_after))
    else:
        stocks_base = _scoped(select(Stock), Stock, by_company=False)
    stocks_query = scope_by_warehouse(stocks_base, Stock, current_user)
    if not is_superadmin(current_user):
        stocks_query = stocks_query.where(
            Stock.product_id.in_(visible_product_ids(current_user))
        )
    if warehouse_id is not None:
        stocks_query = stocks_query.where(Stock.warehouse_id == warehouse_id)
    await _page(stocks_query, Stock, "stocks", results, has_more)
    # To'plamlar ichida BAND turgan miqdor qoldiqdan ayirib yuboriladi (kassa 100 emas, 98 ni ko'radi); baza qatori
    # o'zgarmaydi — javob uchun nusxa. Band yo'q kompaniyada (to'plam yo'q) qatorlar aynan avvalgidek.
    stock_page = results["stocks"]
    if stock_page:
        held = await product_bundles.safe_reserved(
            session, product_ids={s.product_id for s in stock_page}, warehouse_ids={s.warehouse_id for s in stock_page})
        if held:
            from apps.warehouse.schemas import StockResponse
            results["stocks"] = [
                StockResponse.model_validate(s).model_copy(update={
                    "quantity": Decimal(s.quantity) - held[(s.product_id, s.warehouse_id)],
                    "reserved": held[(s.product_id, s.warehouse_id)]})
                if (s.product_id, s.warehouse_id) in held else s
                for s in stock_page]
        # «Eng past narx»: tannarxidan past sotish taqiqlangan partiyasi bor tovar × omborga (gibrid / 1C'siz rejim,
        # 1C `STOCK` → `allow_below_cost: false`). Taqiq yo'q kompaniyada qatorlar aynan avvalgidek.
        from apps.warehouse import lots as stock_lots
        floors = await stock_lots.safe_price_floors(
            session, product_ids={s.product_id for s in stock_page}, warehouse_ids={s.warehouse_id for s in stock_page})
        if floors:
            from apps.warehouse.schemas import StockResponse
            results["stocks"] = [
                StockResponse.model_validate(s).model_copy(update={"min_price": floors[(s.product_id, s.warehouse_id)]})
                if (s.product_id, s.warehouse_id) in floors else s
                for s in results["stocks"]]

    # Ombor: kompaniya + filial qatlami (filialda ombor bo'lmasa kompaniya darajasi)
    await _page(
        scope_warehouses(_scoped(select(Warehouse), Warehouse, by_company=False), current_user),
        Warehouse, "warehouses", results, has_more,
    )
    # Kassir uchun asosiy ombor: biriktirilgan «asosiy», bo'lmasa bittagina biriktirilgani
    results["default_warehouse_id"] = None
    if not is_superadmin(current_user) and current_user.id is not None:
        assigned = (await session.execute(
            select(UserWarehouse.warehouse_id, UserWarehouse.is_default)
            .join(Warehouse, Warehouse.id == UserWarehouse.warehouse_id)
            .where(UserWarehouse.user_id == current_user.id, Warehouse.deleted_at.is_(None))
            .order_by(UserWarehouse.is_default.desc(), UserWarehouse.id)
        )).all()
        if assigned:
            defaults = [r[0] for r in assigned if r[1]]
            results["default_warehouse_id"] = defaults[0] if defaults else (assigned[0][0] if len(assigned) == 1 else None)
    # Biriktirilgan asosiy bo'lmasa — filialning asosiy ombori (warehouses.is_main), ko'rinadiganlar ichidan
    if results["default_warehouse_id"] is None:
        visible = results.get("warehouses") or []
        own = [w for w in visible if getattr(w, "is_main", False) and not getattr(w, "deleted_at", None)
               and (current_user.branch_id is None or w.branch_id in (current_user.branch_id, None))]
        if own:
            own.sort(key=lambda w: (w.branch_id is None, w.id))
            results["default_warehouse_id"] = own[0].id
    await _page(_scoped(select(Customer), Customer), Customer, "customers", results, has_more)

    # Aksiya: o'z filialiniki va filialsiz (butun kompaniya bo'ylab) aksiyalar
    promotions_query = scope_promotion_refs(
        # products + categories oldindan yuklanadi: PromotionResponse.categories lazy-load qila olmaydi (async)
        _scoped(select(Promotion).options(selectinload(Promotion.products),
                                          selectinload(Promotion.categories),
                                          selectinload(Promotion.tiers)), Promotion),
        current_user,
    )
    branch_id = user_branch_id(current_user)
    if branch_id is not None and not is_superadmin(current_user):
        promotions_query = promotions_query.where(
            (Promotion.branch_id == branch_id) | Promotion.branch_id.is_(None)
        )
    if updated_after is None:
        promotions_query = promotions_query.where(Promotion.is_active == True)  # noqa: E712
    await _page(promotions_query, Promotion, "promotions", results, has_more)

    # Katalog epoch'i: oxirgi reset auditining id'si. Reset products
    # jadvalini TRUNCATE qiladi (tombstone yozmaydi), shuning uchun POS
    # uchun bu — "snapshotni to'liq qayta ol" degan yagona ishonchli belgi.
    # Audit qatori reset tranzaksiyasi bilan birga commit bo'ladi.
    epoch = (await session.execute(select(func.max(ResetAudit.id)))).scalar()

    # Korporativ belgilar: control bazadagi hisob turi/roli va ota-mijoz.
    # Kassa mijozlar ro'yxatida «korporativ / oddiy» va xodimning qaysi
    # korporativ mijozga bog'langanini ko'rsatadi. Xato bo'lsa katalog
    # baribir qaytadi — belgilar shunchaki bo'sh qoladi.
    customers_page = results["customers"]
    if customers_page and tenant_id is not None:
        try:
            page_ids = [c.id for c in customers_page]
            async with tenancy.control_session() as control:
                link_rows = (await control.execute(
                    select(CustomerCompanyLink, CustomerAccount.kind)
                    .join(CustomerAccount, CustomerAccount.id == CustomerCompanyLink.account_id, isouter=True)
                    .where(CustomerCompanyLink.tenant_id == tenant_id,
                           CustomerCompanyLink.customer_id.in_(page_ids),
                           CustomerCompanyLink.status == "ACTIVE")
                )).all()
            by_customer = {link.customer_id: (link, kind) for link, kind in link_rows}
            parent_ids = {link.parent_customer_id for link, _ in link_rows if link.parent_customer_id}
            parent_names = dict((await session.execute(
                select(Customer.id, Customer.name).where(Customer.id.in_(parent_ids)))).all()) if parent_ids else {}
            for c in customers_page:
                link, kind = by_customer.get(c.id, (None, None))
                c.is_corporate = bool(link and (kind == "CORPORATE" or link.role))
                c.role = link.role if link else None
                c.corporate_customer_id = link.parent_customer_id if link else None
                c.corporate_name = (parent_names.get(link.parent_customer_id)
                                    if link and link.parent_customer_id else None)
        except Exception as e:  # noqa: BLE001
            print(f"[!] katalog korporativ belgilari: {e}")

    # Kompaniya sozlamalari — bonus bilan to'lash (kassa to'lov oynasida «Bonus» qatorini shunga qarab ko'rsatadi)
    try:
        from apps.cashback import payment as bonus_pay
        from apps.sync.schemas import CatalogSettings
        conf = await bonus_pay.settings(session, current_user.company_id)
        from apps.cashback import expiry as bonus_expiry
        pol = await bonus_expiry.policy(session, current_user.company_id)
        from apps.customer import debt_due
        catalog_settings = CatalogSettings(
            bonus_pay_enabled=conf["enabled"], bonus_pay_max_percent=conf["max_percent"],
            bonus_expiry_mode=pol.mode if pol.active else "NONE", bonus_expiry_value=pol.value if pol.active else 0,
            bonus_expiry_unit=pol.unit,
            debt_due_required=await debt_due.required(session, current_user.company_id))
    except Exception as e:  # noqa: BLE001 — sozlama o'qilmasa katalog baribir ketadi
        print(f"[!] katalog sozlamalari: {e}")
        catalog_settings = None
    # Valyutada savdo: filialda yoqilgan va kurs yuklangan bo'lsa kurslar bilan; aks holda `enabled: false`.
    # O'qilmasa kalit umuman bormaydi — kassa buni ham «o'chiq» deb oladi.
    if catalog_settings is not None:
        try:
            from apps.currency import service as currency_service
            catalog_settings.currency_sale = await currency_service.sale_settings(session, current_user.branch_id)
        except Exception as e:  # noqa: BLE001
            print(f"[!] katalog valyuta sozlamasi: {e}")

    return CatalogResponse(
        settings=catalog_settings,
        products=results["products"],
        stocks=results["stocks"],
        warehouses=results["warehouses"],
        customers=results["customers"],
        promotions=results["promotions"],
        has_more=has_more,
        last_id=last_id,
        limit=limit,
        offset=offset,
        server_time=server_time,
        catalog_epoch=str(epoch or 0),
        default_warehouse_id=results.get("default_warehouse_id"),
    )


def _problems(errors: list[str], limit: int = 50) -> list[dict]:
    return [explain_sync_error(e) for e in errors[:limit]]


def _log_message(head: str, errors: list[str]) -> str:
    """sync_logs xabari: sonlar + birinchi sabablar (o'zbekcha), panelda ko'rinadi."""
    if not errors:
        return head
    reasons = [explain_sync_error(e)["message"] for e in errors[:3]]
    tail = f" (+{len(errors) - 3} ta)" if len(errors) > 3 else ""
    return f"{head}; sabablar: " + " | ".join(reasons) + tail


def _doc_ids_suffix(items: list[str], cap: int = 50) -> str:
    """Muvaffaqiyatli batch'da ham external_id'lar jurnalda qolsin — keyin qidirish uchun.

    Arzon: ID'lar allaqachon xotirada; qo'shimcha so'rov yo'q. Uzun batch
    yozuvni shishirmasin — 50 tadan keyin qisqartiriladi."""
    if not items:
        return ""
    shown = items[:cap]
    more = f" … (+{len(items) - cap})" if len(items) > cap else ""
    return "; ID: " + ", ".join(shown) + more



# ---------- 1C -> Backend (TZ 13-bo'lim) ----------
@router.post("/from-1c", response_model=From1CResponse, response_model_exclude_none=True)
async def sync_from_1c(
    data: From1CRequest,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """1C dan kelgan katalog ma'lumotlarini upsert qilish (universal API).

    Yozuvlar bearer token egasining kompaniyasiga avtomatik bog'lanadi.
    Token egasi kompaniyasiz bo'lsa (SUPERADMIN), item ichidagi company_id
    ishlatiladi (mavjudligi tekshiriladi — topilmasa element errors[] ga tushadi).
    """
    # Sinov rejimi (`?dry_run=1`, `X-Dry-Run: 1`, tanada `dry_run`, sinov kaliti): hammasi tekshiriladi, hech narsa saqlanmaydi
    dry = dry_run.begin(request, data, current_user, session, _ADMIN_ROLES)

    # 1C o'chirilgan kompaniyaga 1C dan yozuv qabul qilinmaydi (`apps/sync/gate.py`)
    if await gate.blocked(session, current_user.company_id):
        raise HTTPException(status_code=403, detail={"code": gate.DISABLED_CODE,
                                                     "message": gate.DISABLED_MESSAGE})

    documents = data.document_headers()
    if documents and data.entity_type.upper() not in ("STOCK", "SUPPLIER_RETURN"):
        raise HTTPException(status_code=400, detail="document / documents is supported only for STOCK and SUPPLIER_RETURN")
    try:
        result = await apply_from_1c(
            session,
            data.entity_type,
            data.items,
            default_company_id=current_user.company_id,
            default_branch_id=current_user.branch_id,
            apply_stock=data.apply_stock,
            documents=documents or None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    session.add(
        SyncLog(
            entity_type=data.entity_type.upper(),
            entity_id=None,
            direction=SyncDirection.FROM_1C,
            status="DONE" if not result.errors else "PARTIAL",
            message=_log_message(
                f"processed={len(data.items)}, created={result.created}, "
                f"updated={result.updated}, errors={len(result.errors)}",
                result.errors,
            ),
            company_id=current_user.company_id,
        )
    )
    try:
        await session.commit()
    except IntegrityError as e:
        # Kutilmagan FK/unique xatosi 500 emas, tushunarli 400 bo'lib qaytsin
        await session.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Integrity error while saving {data.entity_type}: {str(e.orig)[:300]}",
        )

    return From1CResponse(
        dry_run=True if dry else None,
        entity_type=data.entity_type.upper(),
        processed=len(data.items),
        created=result.created,
        updated=result.updated,
        renamed=getattr(result, "renamed", 0),
        detached=getattr(result, "detached", 0) or None,
        errors=[pr["message"] for pr in _problems(result.errors)],
        errors_raw=result.errors[:50],
        warnings=result.warnings[:50] or None,
        problems=_problems(result.errors),
        sales=result.sales or None,
        returns=getattr(result, "returns", None) or None,
    )


@router.patch("/from-1c", response_model=From1CResponse, response_model_exclude_none=True)
async def correct_from_1c(
    data: From1CRequest,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """1C yuborgan qoldiqni hujjat raqami bo'yicha tuzatish.

    Tana POST /from-1c bilan bir xil (`entity_type: "STOCK"`, `"WRITE_OFF"`,
    `"SUPPLIER_RETURN"` yoki `"INVENTORY_AUDIT"`), faqat har item'da `document_id`
    majburiy. `quantity` — hujjatning to'g'ri miqdori (WRITE_OFF va
    SUPPLIER_RETURN da musbat, 0 = bekor qilish; INVENTORY_AUDIT da to'g'ri
    sanalgan miqdor). Yangi yozuv yaratilmaydi:
    hujjat topilmasa yoki undan keyin yana surat kelgan bo'lsa, element
    `errors[]` ga tushadi, qolganlari tuzatiladi.
    """
    # Sinov rejimi (`?dry_run=1`, `X-Dry-Run: 1`, tanada `dry_run`, sinov kaliti): hammasi tekshiriladi, hech narsa saqlanmaydi
    dry = dry_run.begin(request, data, current_user, session, _ADMIN_ROLES)
    # 1C o'chirilgan kompaniyaga 1C dan yozuv qabul qilinmaydi (`apps/sync/gate.py`)
    if await gate.blocked(session, current_user.company_id):
        raise HTTPException(status_code=403, detail={"code": gate.DISABLED_CODE,
                                                     "message": gate.DISABLED_MESSAGE})
    entity = data.entity_type.upper()
    if entity not in ("STOCK", "WRITE_OFF", "SUPPLIER_RETURN", "INVENTORY_AUDIT", "PRICE",
                      "STOCK_TRANSFER", "SALE_CANCEL", "RETURN_CANCEL", "SALE_UPDATE", "SHELF_LIFE",
                      "SUPPLIER_PAYMENT"):
        raise HTTPException(
            status_code=400,
            detail=f"PATCH supports only STOCK, WRITE_OFF, SUPPLIER_RETURN, INVENTORY_AUDIT, PRICE, STOCK_TRANSFER, SALE_CANCEL, RETURN_CANCEL, SALE_UPDATE, SHELF_LIFE or SUPPLIER_PAYMENT, got '{data.entity_type}'",
        )

    documents = data.document_headers()
    if documents and entity not in ("STOCK", "SUPPLIER_RETURN"):
        raise HTTPException(status_code=400, detail="document / documents is supported only for STOCK and SUPPLIER_RETURN")
    if entity == "INVENTORY_AUDIT":
        result = await correct_inventory_audits(
            session, data.items,
            default_company_id=current_user.company_id,
            default_branch_id=current_user.branch_id,
        )
    elif entity == "WRITE_OFF":
        result = await correct_write_offs(
            session, data.items,
            default_company_id=current_user.company_id,
            default_branch_id=current_user.branch_id,
        )
    elif entity == "SUPPLIER_RETURN":
        result = await correct_supplier_returns(
            session, data.items,
            default_company_id=current_user.company_id,
            default_branch_id=current_user.branch_id,
            documents=documents or None,
        )
    elif entity in ("PRICE", "STOCK_TRANSFER", "SALE_CANCEL", "RETURN_CANCEL", "SALE_UPDATE", "SHELF_LIFE",
                    "SUPPLIER_PAYMENT"):
        # Narx/slot, ko'chirish hujjati, sotuv/qaytarishni bekor qilish uchun
        # tahrirlash = qayta yuborish (idempotent: ikki marta yozilmaydi)
        result = await apply_from_1c(
            session, entity, data.items,
            default_company_id=current_user.company_id,
            default_branch_id=current_user.branch_id,
        )
    else:
        result = await correct_stocks(
            session,
            data.items,
            default_company_id=current_user.company_id,
            default_branch_id=current_user.branch_id,
            documents=documents or None,
        )

    session.add(
        SyncLog(
            entity_type=entity,
            entity_id=None,
            direction=SyncDirection.FROM_1C,
            status="DONE" if not result.errors else "PARTIAL",
            message=_log_message(
                f"correction: processed={len(data.items)}, "
                f"updated={result.updated}, errors={len(result.errors)}",
                result.errors,
            ),
            company_id=current_user.company_id,
        )
    )
    try:
        await session.commit()
    except IntegrityError as e:
        await session.rollback()
        raise HTTPException(
            status_code=400,
            detail=f"Integrity error while correcting STOCK: {str(e.orig)[:300]}",
        )

    return From1CResponse(
        dry_run=True if dry else None,
        entity_type=entity,
        processed=len(data.items),
        created=result.created,
        updated=result.updated,
        renamed=getattr(result, "renamed", 0),
        detached=getattr(result, "detached", 0) or None,
        errors=[pr["message"] for pr in _problems(result.errors)],
        errors_raw=result.errors[:50],
        warnings=result.warnings[:50] or None,
        problems=_problems(result.errors),
        sales=result.sales or None,
        returns=getattr(result, "returns", None) or None,
    )


@router.delete("/from-1c", response_model=From1CResponse, response_model_exclude_none=True)
async def delete_from_1c(
    data: From1CRequest,
    request: Request,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """1C hujjatini bekor qilish (`entity_type: "WRITE_OFF"`, `"SUPPLIER_RETURN"`, `"STOCK"`, `"STOCK_TRANSFER"`),
    aksiyani o'chirish (`"PROMOTION"`) yoki sotuvni o'chirish (`"SALE"`).

    SALE: sotuvni o'chirish — `POST` + `SALE_DELETE` bilan AYNAN bir xil (o'sha ishlovchi, o'sha javob `sales[]`):
    item'da `external_id` (yoki `sale_id`), ixtiyoriy `branch_external_id`, `reason`, `removed_at`,
    `onec_document_id`. Sotuv bekor qilinadi (hali qilinmagan bo'lsa — tovar omborga qaytadi) va «O'chirilgan» deb
    belgilanadi; bazadan yo'qolmaydi, `status` CANCELLED. Takror DELETE zararsiz (`already_deleted: true`).
    Sinov rejimida rad etiladi.

    PROMOTION: item'da `external_id` (1C aksiya kodi). Aksiya `deleted_at` bilan
    belgilanadi (bazadan yo'qolmaydi): admin, API ro'yxatlari va to'liq katalogda
    ko'rinmaydi, kassalar delta sync'da tombstone sifatida olib, aksiyani olib
    tashlaydi; sotuvlardagi `promotion_id`/`promotion_name`/`promo_discount` tarixi
    saqlanadi; `is_active` tegilmaydi. O'sha kod bilan qayta POST kelsa aksiya
    avvalgi holatida tiklanadi. Topilmagan / allaqachon o'chirilgan — `errors[]`.

    STOCK_TRANSFER: adashib boshqa omborga o'tkazilgan hujjat — `document_id` bilan
    (ixtiyoriy `product_external_id` — faqat o'sha tovar; `from_/to_warehouse_external_id`
    berilsa mosligi tekshiriladi). Tovar qabul qiluvchi ombordan olinib manba omborga
    qaytadi; u yerdan allaqachon sotilgan bo'lsa qoldiq minusga tushadi — `warnings[]`.

    STOCK: faqat `document_id` bilan kelgan hujjat (kirim/chiqim) bekor qilinadi —
    uning ta'siri qoldiqdan qaytariladi; hujjatsiz surat bekor qilinmaydi (yangi
    surat yuboriladi). Qoldiq minusga tushsa yoki hujjatdan keyin surat kelgan
    bo'lsa — `warnings[]`.

    Tana POST/PATCH bilan bir xil ko'rinishda: item'da `document_id` majburiy;
    `product_external_id` + `warehouse_external_id` berilsa faqat o'sha qator,
    berilmasa hujjatning hamma qatorlari; `reason` ixtiyoriy; `quantity` kerak emas.
    Bazadan HECH NARSA O'CHIRILMAYDI: qator «o'chirilgan» deb belgilanadi
    (`deleted_at`, izohda sabab), chiqarilgan miqdor qoldiqqa qaytadi. O'chirilgan
    qator tarix (GET stock-movements), admin, X/Z hisobot va PATCH uchun yo'q
    hisoblanadi; o'sha raqam bilan qayta POST kelsa yangi qator yaratiladi.
    Topilmagan / allaqachon o'chirilgan hujjat `errors[]` ga tushadi (takror DELETE zararsiz).
    """
    # Sinov rejimi (`?dry_run=1`, `X-Dry-Run: 1`, tanada `dry_run`, sinov kaliti): hammasi tekshiriladi, hech narsa saqlanmaydi
    dry = dry_run.begin(request, data, current_user, session, _ADMIN_ROLES)
    # 1C o'chirilgan kompaniyaga 1C dan yozuv qabul qilinmaydi (`apps/sync/gate.py`)
    if await gate.blocked(session, current_user.company_id):
        raise HTTPException(status_code=403, detail={"code": gate.DISABLED_CODE,
                                                     "message": gate.DISABLED_MESSAGE})
    entity = data.entity_type.upper()
    if entity not in ("WRITE_OFF", "SUPPLIER_RETURN", "STOCK", "STOCK_TRANSFER", "PROMOTION", "SALE",
                      "SUPPLIER_PAYMENT"):
        raise HTTPException(
            status_code=400,
            detail=f"DELETE supports only WRITE_OFF, SUPPLIER_RETURN, STOCK, STOCK_TRANSFER, PROMOTION, SALE or SUPPLIER_PAYMENT, got '{data.entity_type}'")
    delete_handler = {
        "WRITE_OFF": delete_write_offs,
        "SUPPLIER_RETURN": delete_supplier_returns,
        "STOCK": delete_stock_documents,
        "STOCK_TRANSFER": delete_stock_transfers,
        # Ta'minotchi to'lovini bekor qilish (gibrid rejim) — balansga ta'siri qaytariladi
        "SUPPLIER_PAYMENT": delete_supplier_payments,
        "PROMOTION": delete_promotions,
        # Sotuvni o'chirish — `POST` + `SALE_DELETE` ning o'zi (egasining talabi 2026-12-08: DELETE usuli bilan ham)
        "SALE": upsert_sale_deletes,
    }[entity]
    result = await delete_handler(
        session, data.items,
        default_company_id=current_user.company_id,
        default_branch_id=current_user.branch_id,
    )
    session.add(
        SyncLog(
            entity_type=entity,
            entity_id=None,
            direction=SyncDirection.FROM_1C,
            status="DONE" if not result.errors else "PARTIAL",
            message=_log_message(
                f"delete: processed={len(data.items)}, deleted={result.updated}, errors={len(result.errors)}",
                result.errors,
            ),
            company_id=current_user.company_id,
        )
    )
    try:
        await session.commit()
    except IntegrityError as e:
        await session.rollback()
        raise HTTPException(status_code=400, detail=f"Integrity error while deleting {entity}: {str(e.orig)[:300]}")
    return From1CResponse(
        dry_run=True if dry else None,
        entity_type=entity,
        processed=len(data.items),
        created=0,
        updated=result.updated,
        renamed=0,
        errors=[pr["message"] for pr in _problems(result.errors)],
        errors_raw=result.errors[:50],
        warnings=result.warnings[:50] or None,
        problems=_problems(result.errors),
        sales=result.sales or None,                 # faqat SALE: har sotuv bo'yicha natija (boshqa turlarda yo'q)
    )


# ---------- Queue boshqaruvi ----------
# ---------- Shtrixsiz tovarlar: 1C → MXManager (bazaga yozilmaydi) ----------
@router.get("/no-barcode", response_model=NoBarcodeListResponse, response_model_exclude_none=True)
async def list_no_barcode(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: Optional[int] = Query(None, description="Filial; berilmasa — hisobning filiali (filialsiz hisob: hammasi); 0 — hammasi. Filialsiz yozuvlar har doim kiradi."),
    take: bool = Query(False, description="true — olish bilan navbatdan o'chirish (ack'siz oddiy integratsiya). MXManager false bilan oladi va keshlagach `ack` qiladi."),
):
    """MXManager «Shtrixsiz tovarlar»: 1C `NO_BARCODE` bilan yuborgan tovar kodlari
    navbati — har biriga `products` jadvalidagi karta (narx, shtrix-kod, birlik) qo'shilgan.

    Navbat bazada emas (Redis / xotira). Olingan yozuvlar `POST /sync/no-barcode/ack`
    bilan tasdiqlanadi va o'chadi; tasdiqlanmasa keyingi so'rovda yana keladi.
    """
    if current_user.user_type not in _LABEL_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    if branch_id is None:
        branch_id = current_user.branch_id
    entries = await no_barcode.list_entries(branch_id=branch_id or None)
    codes = {e["external_id"] for e in entries}
    products: dict[str, Product] = {}
    if codes:
        query = scope_company(
            select(Product)
            .options(selectinload(Product.barcodes), selectinload(Product.prices))
            .where(Product.external_id.in_(codes), Product.deleted_at.is_(None)),
            Product, current_user,
        )
        if not is_superadmin(current_user):
            # katalogdagi kabi: faqat o'z filiali / kompaniyasi narx qatorlari
            query = query.options(with_loader_criteria(Price, visible_price_cond(current_user), include_aliases=True))
        for p in (await session.execute(query.order_by(Product.id))).scalars().all():
            products.setdefault(p.external_id, p)
    items = []
    for e in entries:
        p = products.get(e["external_id"])
        row = no_barcode.public(e)
        if p is not None and not row.get("name"):
            row["name"] = p.name
        items.append(NoBarcodeItem(**row, product=ProductResponse.model_validate(p) if p is not None else None))
    if take and entries:
        await no_barcode.ack([e["id"] for e in entries])
    return NoBarcodeListResponse(items=items, count=len(items),
                                 server_time=datetime.now().replace(microsecond=0).isoformat())


@router.post("/no-barcode/ack", response_model=NoBarcodeAckResponse)
async def ack_no_barcode(
    data: NoBarcodeAckRequest,
    current_user: User = Depends(get_current_user_by_token),
):
    """MXManager olgan yozuvlarini tasdiqlaydi — ular navbatdan o'chadi (takror ack zararsiz).
    1C olish bilan tasdiq orasida o'sha kodni qayta yuborgan bo'lsa, yangi nusxa qoladi."""
    if current_user.user_type not in _LABEL_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    removed = await no_barcode.ack(data.ids)
    return NoBarcodeAckResponse(removed=removed, pending=await no_barcode.count())


@router.get("/queue", response_model=list[SyncQueueResponse])
async def list_sync_queue(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    queue_status: SyncStatus | None = None,
    skip: int = 0,
    limit: int = 200,
):
    limit = clamp_limit(limit)
    if current_user.user_type not in _ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    query = select(SyncQueue).order_by(SyncQueue.id.desc())
    if not is_superadmin(current_user):
        query = query.where(
            (SyncQueue.company_id == current_user.company_id)
            | (SyncQueue.company_id.is_(None))
        )
    if queue_status is not None:
        query = query.where(SyncQueue.status == queue_status)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()


@router.post("/queue/{queue_id}/retry", response_model=SyncQueueResponse)
async def retry_sync_queue_item(
    queue_id: int,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    if current_user.user_type not in _ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    result = await session.execute(select(SyncQueue).where(SyncQueue.id == queue_id))
    item = result.scalar_one_or_none()
    if not item or not company_ok(current_user, item.company_id):
        raise HTTPException(status_code=404, detail="Queue item not found")
    item.status = SyncStatus.PENDING
    item.error = None
    await session.commit()
    await session.refresh(item)
    return item


@router.get("/logs", response_model=list[SyncLogResponse])
async def list_sync_logs(
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    direction: SyncDirection | None = None,
    skip: int = 0,
    limit: int = 200,
):
    limit = clamp_limit(limit)
    if current_user.user_type not in _ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Not enough permissions")
    query = select(SyncLog).order_by(SyncLog.id.desc())
    if not is_superadmin(current_user):
        query = query.where(
            (SyncLog.company_id == current_user.company_id)
            | (SyncLog.company_id.is_(None))
        )
    if direction is not None:
        query = query.where(SyncLog.direction == direction)
    result = await session.execute(query.offset(skip).limit(limit))
    return result.scalars().all()
