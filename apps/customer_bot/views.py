"""Mijoz boti — ekranlar matni (HTML) ma'lumotdan: hisob (qarz va to'lash muddatlari, bonus), buyurtmalar, keshbek,
do'konlar, profil. Faqat o'qiydi; kompaniya bazasi javob bermasa matn qisqaroq chiqadi, bot yiqilmaydi."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch.models import Branch
from apps.customer.control_models import CustomerAccount, CustomerCompanyLink, CustomerOrder, CustomerOrderItem
from apps.customer.models import Customer, CustomerBalance
from apps.customer_bot import ui
from apps.customer_bot.control_models import CustomerBotLink
from config import tenancy

ORDERS_PAGE = 5
CASHBACK_PAGE = 8
KIND_LABELS = {"ACCRUAL": "➕ Keshbek", "SPEND": "➖ Xaridda ishlatildi", "EXPIRE": "🔥 Muddati tugadi", "CORRECTION": "↩️ Tuzatish"}
esc, money = ui.esc, ui.money


def _d(v) -> Decimal:
    return Decimal(str(v or 0))


async def branch_names(tid: int, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    try:
        async with tenancy.tenant_session(tid) as ts:
            return dict((await ts.execute(select(Branch.id, Branch.name).where(Branch.id.in_(ids)))).all())
    except Exception:  # noqa: BLE001
        return {}


# ---------- hisob ----------
async def balance_text(tid: int, link: CustomerBotLink, company: str) -> str:
    from apps.cashback import expiry as bonus_expiry
    from apps.customer import debt_due

    lines = [f"💳 <b>Hisobim</b> · {esc(company)}", ui.LINE]
    try:
        async with tenancy.tenant_session(tid) as ts:
            customer = await ts.get(Customer, link.customer_id) if link.customer_id else None
            if customer is None or customer.deleted_at is not None:
                return "\n".join(lines + ["Mijoz ma'lumoti topilmadi — do'konga murojaat qiling."])
            currencies = (await ts.execute(select(CustomerBalance.currency, CustomerBalance.amount)
                                           .where(CustomerBalance.customer_id == customer.id))).all()
            debts = await debt_due.customer_debts(ts, customer)
            bonus, burning, _pol = await bonus_expiry.usable(ts, customer)
            balance = _d(customer.balance)
    except Exception as e:  # noqa: BLE001
        print(f"[!] customer bot balance (tenant {tid}): {e}")
        return "\n".join(lines + ["⏳ Ma'lumot hozir olinmadi — birozdan keyin qayta urinib ko'ring."])
    lines.append(f"👤 {esc(customer.name)}")
    lines.append(f"💰 Balans: {ui.signed(balance)}")
    for code, amount in currencies:
        if _d(amount) != 0 and str(code).upper() != "UZS":
            amt = _d(amount)
            lines.append(f"   {esc(str(code))}: {'qarz ' if amt < 0 else ''}{money(abs(amt))}")
    if debts:
        lines += ["", f"🧾 <b>Ochiq qarzlar</b> · {len(debts)} ta"]
        for row in debts[:8]:
            when = row.sold_at.strftime("%d.%m.%Y") if row.sold_at else "—"
            due = row.due.strftime("%d.%m.%Y") if row.due else "muddatsiz"
            mark = {"OVERDUE": "🔴", "TODAY": "🟠", "SOON": "🟡"}.get(row.state, "⚪️")
            unit = "so'm" if row.currency == "UZS" else esc(row.currency)
            lines.append(f"{mark} {money(row.outstanding)} {unit} · {when} xarid · to'lash: <b>{due}</b>"
                         + (f" ({row.days_text})" if row.due and row.days_text else ""))
            if row.comment:
                lines.append(f"   <i>{esc(row.comment[:80])}</i>")
        if len(debts) > 8:
            lines.append(f"… va yana {len(debts) - 8} ta")
    lines += ["", f"🎁 Keshbek bonusi: <b>{money(bonus)} so'm</b>"]
    if burning:
        first = burning[0]
        lines.append(f"🔥 {money(first['amount'])} so'm {first['valid_until'].strftime('%d.%m.%Y')} gacha ishlatilsin")
    return "\n".join(lines)


# ---------- keshbek ----------
async def cashback_view(tid: int, link: CustomerBotLink, company: str, page: int = 0) -> tuple[str, Optional[dict]]:
    from apps.cashback import expiry as bonus_expiry, payment as bonus_pay
    from apps.cashback.models import CustomerBonusTransaction
    from apps.cashback.service import active_rules

    try:
        async with tenancy.tenant_session(tid) as ts:
            customer = await ts.get(Customer, link.customer_id) if link.customer_id else None
            if customer is None or customer.deleted_at is not None:
                return "Mijoz ma'lumoti topilmadi — do'konga murojaat qiling.", None
            bonus, burning, pol = await bonus_expiry.usable(ts, customer)
            total = (await ts.execute(select(func.count(CustomerBonusTransaction.id)).where(
                CustomerBonusTransaction.customer_id == customer.id))).scalar() or 0
            pages = max(1, (int(total) + CASHBACK_PAGE - 1) // CASHBACK_PAGE)
            page = max(0, min(page, pages - 1))
            txs = (await ts.execute(select(CustomerBonusTransaction).where(CustomerBonusTransaction.customer_id == customer.id)
                                    .order_by(CustomerBonusTransaction.id.desc()).offset(page * CASHBACK_PAGE).limit(CASHBACK_PAGE))).scalars().all()
            rules = await active_rules(ts)
            pay = await bonus_pay.settings(ts, tid)
    except Exception as e:  # noqa: BLE001
        print(f"[!] customer bot cashback (tenant {tid}): {e}")
        return "⏳ Ma'lumot hozir olinmadi — birozdan keyin qayta urinib ko'ring.", None
    lines = [f"🎁 <b>Keshbek</b> · {esc(company)}", ui.LINE, f"Bonusingiz: <b>{money(bonus)} so'm</b>"]
    if pay.get("enabled"):
        lines.append(f"💡 Kassada xaridning {pay.get('max_percent') or 100}% gacha qismini bonus bilan to'lash mumkin.")
    if pol.active:
        lines.append(f"⏳ {esc(pol.as_dict().get('label') or '')}")
    for b in burning[:3]:
        lines.append(f"🔥 {money(b['amount'])} so'm — {b['valid_until'].strftime('%d.%m.%Y')} gacha")
    if rules:
        lines += ["", "<b>Hozirgi aksiyalar</b>"]
        for r in rules[:5]:
            val = f"{_d(r.percent).normalize():f}%" if r.percent is not None else f"{money(r.fixed_amount)} so'm"
            lines.append(f"• {esc(r.name)} — {val}")
    if txs:
        lines += ["", "<b>Harakatlar</b>"]
        for tx in txs:
            sign = "+" if _d(tx.amount) > 0 else "−"
            when = tx.created_at.strftime("%d.%m %H:%M") if tx.created_at else ""
            lines.append(f"{KIND_LABELS.get(tx.kind, tx.kind)} {sign}{money(abs(_d(tx.amount)))} · {when}")
    else:
        lines += ["", "Hali harakat yo'q. Kassada xarid qilganda <b>«🔲 Kassa uchun QR»</b> ni ko'rsating."]
    nav = ui.pager("cb", page, pages)
    return "\n".join(lines), (ui.kb([nav]) if nav else None)


# ---------- buyurtmalar ----------
async def orders_view(control: AsyncSession, tid: int, link: CustomerBotLink, page: int, app_url) -> tuple[str, dict]:
    base = (CustomerOrder.account_id == link.account_id, CustomerOrder.tenant_id == tid)
    total = (await control.execute(select(func.count(CustomerOrder.id)).where(*base))).scalar() or 0
    if not total:
        url = app_url("")
        return ("📦 Hali buyurtma yo'q.\n\n«🛍 Do'konni ochish» — katalogdan tanlab buyurtma bering.",
                ui.shop_keyboard(url) or ui.kb([[("🔄 Yangilash", "os:0")]]))
    pages = (int(total) + ORDERS_PAGE - 1) // ORDERS_PAGE
    page = max(0, min(page, pages - 1))
    orders = (await control.execute(select(CustomerOrder).where(*base).order_by(CustomerOrder.id.desc())
                                    .offset(page * ORDERS_PAGE).limit(ORDERS_PAGE))).scalars().all()
    names = await branch_names(tid, {o.branch_id for o in orders})
    lines = [f"📦 <b>Buyurtmalarim</b> · {total} ta"]
    rows: list[list[tuple]] = []
    for o in orders:
        when = o.created_at.strftime("%d.%m %H:%M") if o.created_at else ""
        lines += ["", f"<b>#{o.id}</b> · {ui.status_label(o.status)}",
                  f"💰 {money(o.picked_total if o.picked_total is not None and o.status != 'CANCELLED' else o.total_amount)} so'm · {when}"
                  + (f" · 🏬 {esc(names[o.branch_id])}" if o.branch_id in names else "")]
        rows.append([(f"#{o.id} · {ui.status_label(o.status)}", f"o:{o.id}")])
    nav = ui.pager("os", page, pages)
    if nav:
        rows.append(nav)
    rows.append([("🔄 Yangilash", f"os:{page}")])
    return "\n".join(lines), ui.kb(rows)


async def order_card(control: AsyncSession, order: CustomerOrder) -> str:
    items = (await control.execute(select(CustomerOrderItem).where(CustomerOrderItem.order_id == order.id)
                                   .order_by(CustomerOrderItem.id))).scalars().all()
    names = await branch_names(order.tenant_id, {order.branch_id})
    head = [f"📦 <b>Buyurtma #{order.id}</b> · {ui.status_label(order.status)}"]
    if order.branch_id in names:
        head.append(f"🏬 {esc(names[order.branch_id])}")
    lines: list[str] = []
    for it in items[:20]:
        st = it.pick_status or "PENDING"
        if st == "MISSING":
            lines.append(f"✖️ <s>{esc(it.name)}</s> — topilmadi")
        elif st == "SUBSTITUTED" and it.substitute_name:
            lines.append(f"🔁 {esc(it.name)} → <b>{esc(it.substitute_name)}</b> × {ui.qty(it.picked_quantity or it.quantity)}")
        else:
            q = it.picked_quantity if (it.picked_quantity is not None and st in ("PARTIAL", "FOUND")) else it.quantity
            lines.append(f"• {esc(it.name)} × {ui.qty(q)} — {money(it.amount)}")
    if len(items) > 20:
        lines.append(f"… va yana {len(items) - 20} qator")
    total = [f"💰 Jami: <b>{money(order.total_amount)} so'm</b>"]
    if order.picked_total is not None and _d(order.picked_total) != _d(order.total_amount):
        total.append(f"🧺 Yig'ilgani: <b>{money(order.picked_total)} so'm</b>")
    if order.address:
        total.append(f"📍 {esc(order.address)}")
    else:
        total.append("🏬 Do'kondan olib ketiladi")
    if order.courier_name and order.status in ("COURIER", "DELIVERED"):
        total.append(f"🚚 Kuryer: {esc(order.courier_name)}")
    if order.note:
        total.append(f"💬 <i>{esc(order.note)}</i>")
    if order.customer_confirmed_at:
        total.append(f"✅ Qabul qildingiz: {order.customer_confirmed_at.strftime('%d.%m %H:%M')}")
    if order.created_at:
        total.append(f"🕒 {order.created_at.strftime('%d.%m.%Y %H:%M')}")
    return "\n".join(head) + f"\n{ui.LINE}\n" + "\n".join(lines) + f"\n{ui.LINE}\n" + "\n".join(total)


# ---------- do'konlar ----------
async def stores_view(control: AsyncSession, tid: int, link: CustomerBotLink, company: str) -> tuple[str, Optional[dict]]:
    current = (await control.execute(select(CustomerCompanyLink.last_branch_id).where(
        CustomerCompanyLink.account_id == link.account_id, CustomerCompanyLink.tenant_id == tid,
        CustomerCompanyLink.status == "ACTIVE").order_by(CustomerCompanyLink.id.desc()).limit(1))).scalar_one_or_none()
    try:
        async with tenancy.tenant_session(tid) as ts:
            rows = (await ts.execute(select(Branch.id, Branch.name, Branch.latitude, Branch.longitude).where(
                Branch.deleted_at.is_(None), Branch.is_blocked == False).order_by(Branch.id))).all()  # noqa: E712
    except Exception:  # noqa: BLE001
        rows = []
    if not rows:
        return f"📍 {esc(company)} — do'konlar ro'yxati hozircha yo'q.", None
    lines = [f"📍 <b>Do'konlar</b> · {esc(company)}", "Tanlangan do'kon katalog narxi va buyurtma uchun ishlatiladi."]
    buttons: list[list[tuple]] = []
    for bid, name, lat, lng in rows[:20]:
        mark = "✅" if bid == current else "🏬"
        lines.append(f"{mark} <b>{esc(name)}</b>" + (f' · <a href="{ui.map_link(lat, lng)}">xarita</a>' if lat is not None and lng is not None else ""))
        if bid != current:
            buttons.append([(f"Tanlash: {name[:40]}", f"br:{bid}")])
    return "\n".join(lines), (ui.kb(buttons) if buttons else None)


async def branch_name(tid: int, branch_id: Optional[int]) -> Optional[str]:
    """Filial nomi (faol bo'lsa) — tasdiq kutayotgan odamga «qaysi do'konga borish» ni aytish uchun. Xatosi — None."""
    if not branch_id:
        return None
    try:
        async with tenancy.tenant_session(tid) as ts:
            return (await ts.execute(select(Branch.name).where(Branch.id == branch_id, Branch.deleted_at.is_(None),
                                                               Branch.is_blocked == False))).scalar_one_or_none()  # noqa: E712
    except Exception:  # noqa: BLE001
        return None


async def stores_plain(tid: int, company: str) -> str:
    """Do'konlar ro'yxati — faqat o'qish (tasdiq kutayotgan odam hali mijoz emas: sukut do'kon tanlanmaydi)."""
    try:
        async with tenancy.tenant_session(tid) as ts:
            rows = (await ts.execute(select(Branch.name, Branch.latitude, Branch.longitude).where(
                Branch.deleted_at.is_(None), Branch.is_blocked == False).order_by(Branch.id))).all()  # noqa: E712
    except Exception:  # noqa: BLE001
        rows = []
    if not rows:
        return f"📍 {esc(company)} — do'konlar ro'yxati hozircha yo'q."
    lines = [f"📍 <b>Do'konlar</b> · {esc(company)}", "Istalgan do'kon kassasida QR kodingizni ko'rsatishingiz mumkin."]
    for name, lat, lng in rows[:20]:
        lines.append(f"🏬 <b>{esc(name)}</b>" + (f' · <a href="{ui.map_link(lat, lng)}">xarita</a>' if lat is not None and lng is not None else ""))
    return "\n".join(lines)


async def set_store(control: AsyncSession, tid: int, link: CustomerBotLink, branch_id: int) -> Optional[str]:
    try:
        async with tenancy.tenant_session(tid) as ts:
            name = (await ts.execute(select(Branch.name).where(Branch.id == branch_id, Branch.deleted_at.is_(None),
                                                                Branch.is_blocked == False))).scalar_one_or_none()  # noqa: E712
    except Exception:  # noqa: BLE001
        name = None
    if not name:
        return None
    for cl in (await control.execute(select(CustomerCompanyLink).where(
            CustomerCompanyLink.account_id == link.account_id, CustomerCompanyLink.tenant_id == tid,
            CustomerCompanyLink.status == "ACTIVE"))).scalars().all():
        cl.last_branch_id = branch_id
    return name


# ---------- profil ----------
async def profile_text(control: AsyncSession, links: list[CustomerBotLink], names: dict[int, str]) -> str:
    account = await control.get(CustomerAccount, links[0].account_id) if links and links[0].account_id else None
    lines = ["👤 <b>Profil</b>", ui.LINE]
    if account is not None:
        lines.append(f"Ism: <b>{esc(account.name or '—')}</b>")
        lines.append(f"Telefon: {esc(account.phone)}")
    for l in links:
        lines.append(f"🏪 {esc(names.get(l.tenant_id, f'#{l.tenant_id}'))} · ulangan {l.linked_at.strftime('%d.%m.%Y') if l.linked_at else '—'}")
    lines.append("\nIsm, jins va tug'ilgan sanani do'kon ilovasidagi «Hisobim → Profil» da o'zgartirasiz.")
    return "\n".join(lines)


def money_or_none(v) -> str:
    return money(v) if v is not None else "—"


def now_text() -> str:
    return datetime.now().strftime("%d.%m %H:%M")


# ---------- kategoriyalar (bot chatda ham ikonka va surat bilan) ----------
CAT_PAGE = 8


async def categories_view(tid: int, company: str, url_fn, page: int = 0) -> tuple[str, dict]:
    """Bot chatdagi kategoriyalar ro'yxati — har bir kategoriya o'z ikonkasi (emoji) va mahsulot soni bilan."""
    from sqlalchemy import func
    from apps.product import category_images
    from apps.product.models import Category, Product

    try:
        async with tenancy.tenant_session(tid) as ts:
            cats = (await ts.execute(
                select(Category).where(Category.deleted_at.is_(None)).order_by(Category.name)
            )).scalars().all()
            counts = dict((await ts.execute(
                select(Product.category_id, func.count()).where(
                    Product.deleted_at.is_(None),
                    Product.is_active == True,  # noqa: E712
                    Product.is_bundle.is_(False),
                    Product.category_id.is_not(None),
                ).group_by(Product.category_id)
            )).all())
    except Exception:  # noqa: BLE001
        cats, counts = [], {}

    if not cats:
        url = url_fn()
        return f"📂 <b>Kategoriyalar</b> · {esc(company)}\n\nHozircha kategoriyalar qo'shilmagan.", ui.shop_keyboard(url) or ui.kb([])

    total_pages = max(1, (len(cats) + CAT_PAGE - 1) // CAT_PAGE)
    page = max(0, min(page, total_pages - 1))
    chunk = cats[page * CAT_PAGE:(page + 1) * CAT_PAGE]

    lines = [f"📂 <b>Kategoriyalar</b> · {esc(company)}", ui.LINE]
    rows: list[list[tuple]] = []
    for c in chunk:
        em = category_images.icon_emoji(getattr(c, "icon", None))
        cnt = counts.get(c.id, 0)
        pic_mark = " 🖼" if getattr(c, "image_updated_at", None) else ""
        cnt_txt = f" — {cnt} ta" if cnt else ""
        lines.append(f"{em} <b>{esc(c.name)}</b>{cnt_txt}{pic_mark}")
        btn_label = f"{em} {c.name}" + (f" ({cnt})" if cnt else "")
        rows.append([(btn_label[:48], f"cat:{c.id}")])

    nav = []
    if page > 0:
        nav.append(("◀️ Oldingi", f"cats:{page - 1}"))
    if total_pages > 1:
        nav.append((f"{page + 1}/{total_pages}", "x"))
    if page + 1 < total_pages:
        nav.append(("Keyingi ▶️", f"cats:{page + 1}"))
    if nav:
        rows.append(nav)

    cat_app = url_fn("categories")
    if cat_app:
        rows.append([("🛍 Mini ilovada ochish", {"web_app": cat_app})])
    return "\n".join(lines), ui.kb(rows)


async def category_card(tid: int, category_id: int, company: str, url_fn) -> Optional[tuple[str, dict, Optional[bytes]]]:
    """Bitta kategoriya kartasi (bot chatda): surati bo'lsa PNG baytlar, nomi, ikonkasi va Mini ilova tugmasi."""
    import io as _io
    from sqlalchemy import func
    from apps.product import category_images
    from apps.product.models import Category, Product

    try:
        async with tenancy.tenant_session(tid) as ts:
            cat = (await ts.execute(
                select(Category).where(Category.id == category_id, Category.deleted_at.is_(None))
            )).scalar_one_or_none()
            if cat is None:
                return None
            cnt = int((await ts.execute(
                select(func.count()).where(
                    Product.category_id == cat.id,
                    Product.deleted_at.is_(None),
                    Product.is_active == True,  # noqa: E712
                    Product.is_bundle.is_(False),
                )
            )).scalar() or 0)
    except Exception:  # noqa: BLE001
        return None

    em = category_images.icon_emoji(getattr(cat, "icon", None))
    photo_png: Optional[bytes] = None
    if getattr(cat, "image_updated_at", None):
        raw_webp = await category_images.fetch(tid, cat.id)
        if raw_webp:
            try:
                from PIL import Image
                img = Image.open(_io.BytesIO(raw_webp)).convert("RGBA")
                bg_hex = category_images.normalize_color(getattr(cat, "color", None)) or "#F5F7FA"
                bg_rgb = tuple(int(bg_hex[i:i + 2], 16) for i in (1, 3, 5)) if len(bg_hex) == 7 else (245, 247, 250)
                canvas = Image.new("RGB", (max(360, img.width + 60), max(240, img.height + 60)), bg_rgb)
                x = (canvas.width - img.width) // 2
                y = (canvas.height - img.height) // 2
                canvas.paste(img, (x, y), img)
                buf = _io.BytesIO()
                canvas.save(buf, format="PNG")
                photo_png = buf.getvalue()
            except Exception:  # noqa: BLE001
                photo_png = None

    cnt_line = f"{cnt} ta mahsulot mavjud" if cnt else "Mahsulotlar katalogda"
    caption = f"{em} <b>{esc(cat.name)}</b>\n🏪 {esc(company)} · {cnt_line}"
    rows: list[list[tuple]] = []
    open_url = url_fn(f"cat-{cat.id}")
    if open_url:
        rows.append([(f"🛍 {cat.name} bo'limini ochish"[:48], {"web_app": open_url})])
    rows.append([("◀️ Barcha kategoriyalar", "cats:0")])
    return caption, ui.kb(rows), photo_png
