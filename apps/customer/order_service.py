"""Buyurtma → sotuv/qarz (DEBT) xizmati.

Bitta mantiq ikki joydan chaqiriladi:
- `apps/customer/order_routes.py` — xodimlar API (JWT);
- `apps/retail_admin/routes.py` — admin panel (cookie).
Natija har ikkalasida bir xil: kompaniya bazasida DEBT to'lovli sotuv,
buyurtma ACCEPTED, idempotent `MO-{order.id}` external_id.
Yig'ilgan (PICKED) buyurtmada sotuv qatorlari — yig'uvchi belgilagan miqdor va o'rniga olingan
tovarlar (`picking_service.effective_lines`); yo'q tovar sotuvga kirmaydi. PICKING — kutiladi.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer.control_models import (
    CustomerCompanyLink,
    CustomerOrder,
    CustomerOrderItem,
)
from apps.customer.models import Customer
from apps.product.models import Product
from apps.sale.models import PaymentType
from apps.sale.schemas import PaymentCreate, SaleCreate, SaleItemCreate
from apps.sale.services import create_sale_idempotent, publish_negative_sale


async def accept_order(
    control: AsyncSession,
    session: AsyncSession,
    order_id: int,
    tid: Optional[int],
    *,
    cashier_id: Optional[int],
    company_id: Optional[int],
    cashier_branch_id: Optional[int] = None,
    branch_id: Optional[int] = None,
) -> dict:
    """Buyurtmani qabul qilish: kompaniya bazasida sotuv + DEBT yoziladi.

    Qaytaradi: {"order": CustomerOrder, "sale": Sale, "created": bool}.
    Xato: HTTPException (404 buyurtma, 400 holat/tovar/mijoz).
    """
    order = await control.get(CustomerOrder, order_id)
    if order is None or (tid is not None and order.tenant_id != tid):
        raise HTTPException(status_code=404, detail="Buyurtma topilmadi")
    if order.status == "PICKING":
        raise HTTPException(
            status_code=400,
            detail=f"Buyurtma yig'ilmoqda (yig'uvchi: {order.picker_name or order.picker_id}) — yakunlanishini kuting yoki yig'uvchini bo'shating",
        )
    if order.status not in ("NEW", "PICKED"):
        raise HTTPException(
            status_code=400,
            detail="Buyurtma allaqachon qabul qilingan yoki bekor qilingan",
        )

    items = (await control.execute(
        select(CustomerOrderItem).where(CustomerOrderItem.order_id == order.id).order_by(CustomerOrderItem.id)
    )).scalars().all()
    if not items:
        raise HTTPException(status_code=400, detail="Buyurtmada tovar yo'q")
    # Yig'ilgan buyurtma: sotuvga topilgan/qisman/o'rniga olingan qatorlar (yig'ilgan miqdor bilan) ketadi, yo'q tovar — yo'q
    from apps.customer.picking_service import effective_lines
    lines = effective_lines(items)
    if not lines:
        raise HTTPException(status_code=400, detail="Yig'ilgan tovar yo'q (hamma qator MISSING) — buyurtmani rad eting")

    customer_id = order.customer_id
    if customer_id is None:
        link = (await control.execute(
            select(CustomerCompanyLink).where(
                CustomerCompanyLink.account_id == order.account_id,
                CustomerCompanyLink.tenant_id == tid,
                CustomerCompanyLink.status == "ACTIVE",
            )
        )).scalar_one_or_none()
        customer_id = link.customer_id if link else None
    if customer_id is None:
        raise HTTPException(status_code=400, detail="Buyurtmaga mijoz biriktirilmagan")

    exists = (await session.execute(
        select(Customer.id).where(Customer.id == customer_id, Customer.deleted_at.is_(None))
    )).scalar_one_or_none()
    if exists is None:
        raise HTTPException(status_code=400, detail="Mijoz topilmadi")

    codes = [line["product_external_id"] for line in lines if line["product_external_id"]]
    ext_map: dict[str, int] = {}
    if codes:
        ext_map = dict((await session.execute(
            select(Product.external_id, Product.id)
            .where(Product.external_id.in_(codes), Product.deleted_at.is_(None))
        )).all())
    sale_items: list[SaleItemCreate] = []
    promo_total = Decimal("0")
    for line in lines:
        if not line["product_external_id"] or line["product_external_id"] not in ext_map:
            raise HTTPException(
                status_code=400,
                detail=f"Tovar katalogda topilmadi: {line['name']} ({line['product_external_id'] or 'kodsiz'})",
            )
        old = line.get("old_price")
        if old is not None and Decimal(str(old)) > line["price"]:
            # Aksiyali qator (kassa kabi): narx — oddiy, chegirma — aksiya farqi × miqdor; qator summasi o'zgarmaydi
            old = Decimal(str(old))
            gross = (old * line["quantity"]).quantize(Decimal("0.01"))
            disc = gross - line["amount"]
            promo_total += disc
            sale_items.append(SaleItemCreate(
                product_id=ext_map[line["product_external_id"]], quantity=line["quantity"], price=old,
                discount=disc, amount=gross, promotion_id=line.get("promotion_id"),
                promotion_name=(line.get("promotion_name") or None), promo_discount=disc,
            ))
            continue
        sale_items.append(SaleItemCreate(
            product_id=ext_map[line["product_external_id"]],
            quantity=line["quantity"],
            price=line["price"],
            discount=Decimal("0"),
            amount=line["amount"],
        ))

    total = sum((line["amount"] for line in lines), Decimal("0"))
    data = SaleCreate(
        external_id=f"MO-{order.id}",
        total_amount=total,
        discount_amount=promo_total,
        promo_discount=promo_total,
        customer_id=customer_id,
        items=sale_items,
        payments=[PaymentCreate(payment_type=PaymentType.DEBT, amount=total)],
        sold_at=datetime.now(),
        branch_id=branch_id,
    )
    sale, created = await create_sale_idempotent(
        session, data,
        cashier_id=cashier_id,
        company_id=company_id,
        cashier_branch_id=cashier_branch_id,
    )
    if created:
        await session.commit()
        await publish_negative_sale(sale)
    order.status = "ACCEPTED"
    order.customer_id = customer_id
    order.sale_external_id = sale.external_id
    order.total_amount = total          # yig'ilgan buyurtmada — haqiqiy (yig'ilgan) summa
    await control.commit()
    try:
        from apps.customer.picking_service import notify
        await notify(order.tenant_id, "accepted", order, sale_external_id=sale.external_id)
    except Exception:  # noqa: BLE001
        pass
    return {"order": order, "sale": sale, "created": created}
