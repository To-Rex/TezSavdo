"""Mijoz boti — xabarlar mijozning Telegramiga (bepul, SMS dan alohida; ikkalasi ham yoqilgan bo'lishi mumkin).

* Buyurtma holati — `picking_service.notify` dan (SMS bilan bir joydan): yangi, yig'ilmoqda, yig'ildi, qabul qilindi,
  tayyor, yo'lda, yetkazildi («✅ Qabul qildim» tugmasi bilan), bekor. Kompaniya sozlamasi `notify_orders`.
* Do'kondagi xarid cheki — `cashback.service.accrue_after_sale` dan (sotuvning HAR yo'li shu yerdan o'tadi): tovarlar,
  jami, qarzga qolgan qism va to'lash muddati, keshbek, joriy balans. Mobil buyurtmadan yaratilgan sotuv (`MO-…`)
  chiqmaydi — u buyurtma xabarlarida bor. Sozlama `notify_sales`.
* Do'konda tasdiqlandi — `signup_confirm.confirmed_at_till` dan (kassa mijoz QR ini skanerladi): tasdiq kutayotgan chat
  (`WAITING`) faollashadi va «tasdiqlandi» xabari ketadi (`signup_confirmed`).
Hammasi fon vazifasi va alohida sessiyada: xatosi sotuv / buyurtma oqimini buzmaydi. Mijoz botni bloklagan bo'lsa
(Telegram 403) bog'lanish `BLOCKED` bo'ladi — botga qayta yozsa o'zi tiklanadi.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.customer_bot import service, ui
from apps.customer_bot.control_models import CustomerBotLink
from apps.telegram_courier import api as tg
from config import tenancy

esc, money = ui.esc, ui.money
ORDER_ACTIONS = ("created", "picking", "picked", "accepted", "ready", "courier", "delivered", "cancelled")


def order_text(action: str, order, company: str, **extra) -> str:
    oid, total = order.id, money(order.picked_total if order.picked_total is not None else order.total_amount)
    head = {
        "created": f"🆕 <b>Buyurtmangiz #{oid} qabul qilindi</b>\nTez orada yig'ishni boshlaymiz.",
        "picking": f"🧺 <b>Buyurtma #{oid} yig'ilmoqda</b>",
        "picked": f"✅ <b>Buyurtma #{oid} yig'ildi</b>\nJami: {total} so'm — do'kon tasdiqlashi kutilmoqda.",
        "accepted": f"👍 <b>Buyurtma #{oid} tasdiqlandi</b>\nJami: <b>{total} so'm</b>",
        "ready": (f"📦 <b>Buyurtma #{oid} tayyor</b>\n" + ("Tez orada kuryer yetkazadi." if order.address else "Do'kondan olib ketishingiz mumkin.")),
        "courier": f"🚚 <b>Buyurtma #{oid} yo'lda</b>" + (f"\nKuryer: {esc(extra.get('courier_name') or order.courier_name)}"
                                                       if (extra.get('courier_name') or order.courier_name) else ""),
        "delivered": f"🏁 <b>Buyurtma #{oid} yetkazildi</b>\nQabul qilgan bo'lsangiz pastdagi tugmani bosing.",
        "cancelled": f"✖️ <b>Buyurtma #{oid} bekor qilindi</b>",
    }[action]
    return f"{head}\n🏪 {esc(company)}"


async def _send(control: AsyncSession, rt: service.Runtime, links: list[CustomerBotLink], text: str, markup: Optional[dict]) -> int:
    sent = 0
    for link in links:
        try:
            await rt.api.send_message(link.chat_id, text, markup)
            sent += 1
        except tg.TelegramError as e:
            if e.code == 403:              # mijoz botni bloklagan / o'chirgan
                link.status = "BLOCKED"
            else:
                rt.row.last_error = f"chat {link.chat_id}: {e.description[:200]}"
    return sent


async def signup_confirmed(tid: int, account_id: int, customer_id: int) -> int:
    """Kassa mijoz QR ini skanerladi — botda tasdiq kutayotgan chat (`WAITING`) shu mijozga bog'lanadi va «tasdiqlandi»
    xabari yuboriladi. Bot to'xtatilgan bo'lsa ham chat faollashadi (xabarsiz). Bitta hisob — bitta chat: bir nechta
    chat kutayotgan bo'lsa oxirgi faoli olinadi. Qaytadi: faollashgan chatlar soni (0 yoki 1)."""
    from datetime import datetime

    from apps.customer.control_models import CustomerAccount

    async with tenancy.control_session() as control:
        waiting = list((await control.execute(select(CustomerBotLink).where(
            CustomerBotLink.tenant_id == tid, CustomerBotLink.account_id == account_id, CustomerBotLink.status == "WAITING")
            .order_by(CustomerBotLink.last_seen_at.desc().nulls_last(), CustomerBotLink.id.desc()))).scalars().all())
        if not waiting:
            return 0
        now = datetime.now()
        link = waiting[0]
        link.status, link.customer_id, link.linked_at, link.via, link.unlinked_at = "ACTIVE", customer_id, now, "CONFIRMED", None
        for other in (await control.execute(select(CustomerBotLink).where(
                CustomerBotLink.tenant_id == tid, CustomerBotLink.account_id == account_id, CustomerBotLink.id != link.id,
                CustomerBotLink.status.in_(("ACTIVE", "BLOCKED", "WAITING"))))).scalars().all():
            other.status, other.unlinked_at = "UNLINKED", now
        await control.flush()
        rt = await service.runtime(control, tid)
        if rt is not None:
            account = await control.get(CustomerAccount, account_id)
            company = await service.tenant_name(control, tid)
            name = (account.name if account else None) or link.tg_name or "Mijoz"
            if await _send(control, rt, [link], ui.confirmed(name, company), ui.main_menu()):
                url = rt.app_url(tid)
                if url:
                    await _send(control, rt, [link], "🛍 Do'kon ilovasi — katalog, savat, buyurtmalar va hisobingiz:", ui.shop_keyboard(url))
        await control.commit()
        return 1


async def _links(control: AsyncSession, tid: int, *, account_id: Optional[int] = None, customer_id: Optional[int] = None) -> list[CustomerBotLink]:
    q = select(CustomerBotLink).where(CustomerBotLink.tenant_id == tid, CustomerBotLink.status == "ACTIVE")
    if account_id is not None:
        q = q.where(CustomerBotLink.account_id == account_id)
    if customer_id is not None:
        q = q.where(CustomerBotLink.customer_id == customer_id)
    return list((await control.execute(q)).scalars().all())


async def order_event(control: AsyncSession, tid: int, action: str, order_id: int, **extra) -> int:
    from apps.customer.control_models import CustomerOrder

    if action not in ORDER_ACTIONS:
        return 0
    rt = await service.runtime(control, tid)
    if rt is None or not rt.row.notify_orders:
        return 0
    order = await control.get(CustomerOrder, order_id)
    if order is None or order.tenant_id != tid:
        return 0
    links = await _links(control, tid, account_id=order.account_id)
    if not links:
        return 0
    company = await service.tenant_name(control, tid)
    return await _send(control, rt, links, order_text(action, order, company, **extra), event_keyboard(order, action, rt.app_url(tid, f"order-{order.id}")))


def event_keyboard(order, action: str, url: Optional[str]) -> dict:
    """Tugmalar hodisaga qarab (buyurtma holatiga emas): xabar ba'zan chaqiruvchi commit qilishidan oldin yuboriladi —
    bazadagi holat hali eski bo'lishi mumkin. Bosilganda haqiqiy holat baribir tekshiriladi."""
    rows: list[list[tuple]] = [[("📋 Batafsil", {"web_app": url})]] if url else [[("📋 Batafsil", f"o:{order.id}")]]
    if action == "created":
        rows.append([("✖️ Bekor qilish", f"oc:{order.id}")])
    elif action == "delivered" and not order.customer_confirmed_at:
        rows.append([("✅ Qabul qildim", f"ok:{order.id}")])
    return ui.kb(rows)


async def order_event_safe(tid: Optional[int], action: str, order_id: int, **extra) -> None:
    if tid is None or action not in ORDER_ACTIONS:
        return
    try:
        async with tenancy.control_session() as control:
            await order_event(control, tid, action, order_id, **extra)
            await control.commit()
    except Exception as e:  # noqa: BLE001
        print(f"[!] customer bot order #{order_id} ({action}): {e}")


# ---------- do'kondagi xarid cheki ----------
async def sale_text(ts, sale, bonus: Decimal, company: str) -> str:
    from apps.branch.models import Branch
    from apps.customer.models import Customer
    from apps.product.models import Product
    from apps.sale.models import PaymentStatus, PaymentType, SaleItem

    items = (await ts.execute(select(SaleItem).where(SaleItem.sale_id == sale.id).order_by(SaleItem.id))).scalars().all()
    names = dict((await ts.execute(select(Product.id, Product.name).where(Product.id.in_({i.product_id for i in items} or {-1})))).all())
    branch = (await ts.execute(select(Branch.name).where(Branch.id == sale.branch_id))).scalar_one_or_none() if sale.branch_id else None
    pays = [p for p in (sale.payments or []) if getattr(p, "status", None) != PaymentStatus.CANCELLED]
    debt = sum((Decimal(p.amount) for p in pays if p.payment_type == PaymentType.DEBT), Decimal("0"))
    by_bonus = sum((Decimal(p.amount) for p in pays if p.payment_type == PaymentType.BONUS), Decimal("0"))
    when = (sale.sold_at or sale.created_at)
    lines = ["🧾 <b>Xaridingiz uchun rahmat!</b>",
             " · ".join(x for x in (f"🏬 {esc(branch)}" if branch else f"🏪 {esc(company)}", when.strftime("%d.%m.%Y %H:%M") if when else "") if x),
             ui.LINE]
    for it in items[:12]:
        lines.append(f"• {esc(names.get(it.product_id, 'Tovar'))} × {ui.qty(it.quantity)} — {money(it.amount)}")
    if len(items) > 12:
        lines.append(f"… va yana {len(items) - 12} xil")
    lines += [ui.LINE, f"💰 Jami: <b>{money(sale.total_amount)} so'm</b>"]
    if by_bonus > 0:
        lines.append(f"🎁 Bonus bilan to'landi: {money(by_bonus)} so'm")
    if debt > 0:
        due = f" · to'lash muddati: <b>{sale.debt_due_date.strftime('%d.%m.%Y')}</b>" if sale.debt_due_date else ""
        lines.append(f"📝 Qarzga: <b>{money(debt)} so'm</b>{due}")
    if bonus and Decimal(bonus) > 0:
        lines.append(f"🎁 Keshbek: <b>+{money(bonus)} so'm</b>")
    customer = await ts.get(Customer, sale.customer_id)
    if customer is not None:
        await ts.refresh(customer)
        lines.append(f"💳 Hisobingiz: {ui.signed(customer.balance)}")
    return "\n".join(lines)


async def sale_receipt(control: AsyncSession, tid: int, sale_id: int, bonus: Decimal) -> int:
    from sqlalchemy.orm import selectinload

    from apps.sale.models import Sale, SaleStatus

    rt = await service.runtime(control, tid)
    if rt is None or not rt.row.notify_sales:
        return 0
    async with tenancy.tenant_session(tid) as ts:
        sale = (await ts.execute(select(Sale).options(selectinload(Sale.payments)).where(Sale.id == sale_id))).scalar_one_or_none()
        if sale is None or not sale.customer_id or sale.status == SaleStatus.CANCELLED or (sale.external_id or "").startswith("MO-"):
            return 0
        links = await _links(control, tid, customer_id=sale.customer_id)
        if not links:
            return 0
        text = await sale_text(ts, sale, bonus, await service.tenant_name(control, tid))
    url = rt.app_url(tid, "account")
    return await _send(control, rt, links, text, ui.kb([[("💳 Hisobim", {"web_app": url})]]) if url else None)


async def sale_receipt_safe(tid: Optional[int], sale_id: int, bonus) -> None:
    if tid is None or not sale_id:
        return
    try:
        async with tenancy.control_session() as control:
            await sale_receipt(control, tid, sale_id, Decimal(str(bonus or 0)))
            await control.commit()
    except Exception as e:  # noqa: BLE001
        print(f"[!] customer bot sale #{sale_id}: {e}")
