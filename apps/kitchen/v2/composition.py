"""Tarkibi tanlanadigan taomlar (CR10, `docs/KITCHEN_V2.md` §6): masalan «Bishteks» — garnir, kotlet, sous tanlanadi.

Bitta narxlash modeli (egasi har taom uchun konfiguratsiyada belgilaydi — dasturchi taxmin qilmaydi):

    porsiya narxi = asos + Σ (tanlangan miqdor × tarkib narxi)

* asos (`base_mode`): CATALOG — taomning o'z katalog narxi (mavjud narx mexanizmi), NONE — 0 (narx faqat tarkiblardan);
* tarkib narxi (`price_mode`): CATALOG — tarkib mahsulotining katalog narxi, FIXED — konfiguratsiyadagi narx (0 — bepul,
  masalan sous). Yarim porsiya — `qty_step` 0.5 va miqdor 0.5;
* guruh: majburiyligi va guruhdagi jami miqdor chegarasi (min/max); variant: tanlansa min/max, qadam, dastlabki tanlov.

Qoldiq (narxlashdagi `base_mode` dan MUSTAQIL): tarkibli taom yig'iladi — uning alohida tayyor zaxirasi yo'q, porsiya
FAQAT tanlangan tarkiblardan kamayadi. Har tarkib — haqiqiy katalog mahsuloti, porsiya ledgeri shu mahsulotning o'z oshxona
sozlamasi bo'yicha (FINITE — cheklangan, ON_DEMAND — cheklovsiz, tarix yuritiladi); sarf = qator miqdori × porsiya miqdori.
Asosiy taom ledgerga tushmaydi (qatorda `availability_mode = COMPONENTS`) va FINITE bo'la olmaydi: konfiguratsiyani yoqishda,
taom sozlamasini FINITE qilishda va yuborishda (oldin saqlangan holat) rad — `COMPOSITE_MAIN_FINITE`; mavjud qoldiqlarga
tegilmaydi. Eski (shu qoidadan oldin yuborilgan) qatorlar o'z rejimida (FINITE / ON_DEMAND) davom etadi — rezervi o'sha
bo'yicha yopiladi. Retail sotuvga faqat asosiy taom (bitta qator, tarkib summasi narx ichida) kiradi — tarkib sarfi sotuv
sifatida qo'shilmaydi.

Quote hech narsa yozmaydi. Yuborishda narx va konfiguratsiya qayta hisoblanadi: reviziya yoki narx o'zgargan bo'lsa yashirin
yangi summada yuborilmaydi — 409 CONFIGURATION_CHANGED / PRICE_CHANGED (javobda yangi quote).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.kitchen.v2 import days as D
from apps.kitchen.v2 import errors as E
from apps.kitchen.v2.models import (KitchenComposition, KitchenCompositionGroup, KitchenCompositionOption,
                                    KitchenOrderItemComponent)
from apps.kitchen.v2.transport import Ctx, bump, money_str, q2, q3, qty_str
from apps.product.models import Product

ZERO = Decimal("0")
STEP_MIN = Decimal("0.001")
# Tarkibli taom qatorining rejimi (`kitchen_order_items.availability_mode`): asosiy taom ledgerga tushmaydi, porsiya
# faqat tarkiblardan
COMPONENTS_ONLY = "COMPONENTS"
MAIN_FINITE_CODE = "COMPOSITE_MAIN_FINITE"
MAIN_FINITE_MSG = ("Tarkibli taom yig'iladi — porsiya tarkiblardan kamayadi; asosiy taomni FINITE qilmang "
                   "(oshxona sozlamasida ON_DEMAND tanlang)")


def main_in_ledger(item) -> bool:
    """Qatorning asosiy mahsuloti porsiya ledgeriga tushadimi: oddiy taom va qoidadan oldingi tarkibli qator — ha,
    yangi tarkibli qator (`COMPONENTS`) — yo'q."""
    return getattr(item, "availability_mode", None) != COMPONENTS_ONLY


@dataclass
class Config:
    comp: KitchenComposition
    groups: list[KitchenCompositionGroup]
    options: list[KitchenCompositionOption]

    @property
    def active_groups(self) -> dict[int, KitchenCompositionGroup]:
        return {g.id: g for g in self.groups if g.is_active}

    @property
    def active_options(self) -> dict[int, KitchenCompositionOption]:
        groups = self.active_groups
        return {o.id: o for o in self.options if o.is_active and o.group_id in groups}


# ---------- yuklash ----------
async def load_configs(session: AsyncSession, branch_id: int, product_ids: Optional[Iterable[int]] = None, *,
                       active_only: bool = True) -> dict[int, Config]:
    """Filialdagi konfiguratsiyalar (taom id → Config). `product_ids` berilmasa — hammasi."""
    q = select(KitchenComposition).where(KitchenComposition.branch_id == branch_id, KitchenComposition.deleted_at.is_(None))
    if product_ids is not None:
        ids = [p for p in set(product_ids) if p is not None]
        if not ids:
            return {}
        q = q.where(KitchenComposition.product_id.in_(ids))
    if active_only:
        q = q.where(KitchenComposition.is_active.is_(True))
    comps = (await session.execute(q)).scalars().all()
    if not comps:
        return {}
    cids = [c.id for c in comps]
    groups = (await session.execute(select(KitchenCompositionGroup).where(KitchenCompositionGroup.composition_id.in_(cids))
                                    .order_by(KitchenCompositionGroup.sort_order, KitchenCompositionGroup.id))).scalars().all()
    options = (await session.execute(select(KitchenCompositionOption).where(KitchenCompositionOption.composition_id.in_(cids))
                                     .order_by(KitchenCompositionOption.sort_order, KitchenCompositionOption.id))).scalars().all()
    by_g: dict[int, list] = defaultdict(list)
    by_o: dict[int, list] = defaultdict(list)
    for g in groups:
        by_g[g.composition_id].append(g)
    for o in options:
        by_o[o.composition_id].append(o)
    return {c.product_id: Config(c, by_g[c.id], by_o[c.id]) for c in comps}


async def get_config(session: AsyncSession, branch_id: int, product_id: int, *, lock: bool = False) -> Optional[Config]:
    q = select(KitchenComposition).where(KitchenComposition.branch_id == branch_id, KitchenComposition.product_id == product_id,
                                         KitchenComposition.deleted_at.is_(None))
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    comp = (await session.execute(q)).scalar_one_or_none()
    if comp is None:
        return None
    groups = list((await session.execute(select(KitchenCompositionGroup).where(KitchenCompositionGroup.composition_id == comp.id)
                                         .order_by(KitchenCompositionGroup.sort_order, KitchenCompositionGroup.id))).scalars().all())
    options = list((await session.execute(select(KitchenCompositionOption).where(KitchenCompositionOption.composition_id == comp.id)
                                          .order_by(KitchenCompositionOption.sort_order, KitchenCompositionOption.id))).scalars().all())
    return Config(comp, groups, options)


async def _products(session: AsyncSession, ids: Iterable[int]) -> dict[int, Product]:
    ids = [i for i in set(ids) if i is not None]
    if not ids:
        return {}
    return {p.id: p for p in (await session.execute(select(Product).where(Product.id.in_(ids)))).scalars().all()}


# ---------- narx ----------
def option_price(o: KitchenCompositionOption, prices: dict) -> Decimal:
    return q2(prices.get(o.product_id, 0)) if o.price_mode == "CATALOG" else q2(o.price or 0)


def base_price(cfg: Config, prices: dict) -> Decimal:
    return q2(prices.get(cfg.comp.product_id, 0)) if cfg.comp.base_mode == "CATALOG" else ZERO


def price_from(cfg: Config, prices: dict) -> Decimal:
    """«Boshlang'ich narx» (menyu uchun): asos + har majburiy / minimal miqdorli guruhning eng arzon to'ldirilishi."""
    total = base_price(cfg, prices)
    options = cfg.active_options
    for g in cfg.active_groups.values():
        if not (g.required or q3(g.min_qty) > 0):
            continue
        cands = [o for o in options.values() if o.group_id == g.id]
        if not cands:
            continue
        cheapest = min(option_price(o, prices) for o in cands)
        smallest = min(max(q3(o.min_qty), q3(o.qty_step) or STEP_MIN) for o in cands)
        total += q2(max(q3(g.min_qty), smallest) * cheapest)
    return q2(total)


@dataclass
class Quote:
    product_id: int
    quantity: Decimal
    configuration_version: int
    base_mode: str
    base_price: Decimal
    unit_price: Decimal
    total: Decimal
    lines: list[dict] = field(default_factory=list)        # tanlangan tarkiblar (bitta porsiya uchun)
    errors: list[dict] = field(default_factory=list)
    availability: list[dict] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.errors

    def out(self) -> dict:
        return {
            "product_id": self.product_id, "quantity": qty_str(self.quantity),
            "configuration_version": self.configuration_version, "base_mode": self.base_mode,
            "base_price": money_str(self.base_price), "unit_price": money_str(self.unit_price), "total": money_str(self.total),
            "currency": "UZS", "valid": self.valid,
            "components": [{"option_id": c["option"].id, "group_id": c["option"].group_id, "group_name": c["group_name"],
                            "product_id": c["option"].product_id, "name": c["name"], "unit": c["unit"],
                            "per_unit_quantity": qty_str(c["quantity"]), "quantity": qty_str(q3(self.quantity * c["quantity"])),
                            "unit_price": money_str(c["unit_price"]), "amount": money_str(c["amount"]),
                            "total": money_str(q2(c["amount"] * self.quantity))} for c in self.lines],
            "availability": self.availability, "errors": self.errors,
        }

    def signature(self) -> tuple:
        return tuple(sorted((c["option"].id, str(q3(c["quantity"]))) for c in self.lines))


def selections_signature(selections) -> tuple:
    return tuple(sorted((int(s.option_id), str(q3(s.quantity))) for s in (selections or [])))


async def quote(session: AsyncSession, branch_id: int, cfg: Config, quantity: Decimal, selections, prices: dict) -> Quote:
    """Tanlovni tekshiradi va narxni hisoblaydi. Hech narsa yozmaydi; xatolar `errors` da (kod + qaysi guruh / variant)."""
    errors: list[dict] = []
    groups = cfg.active_groups
    options = cfg.active_options
    products = await _products(session, [o.product_id for o in options.values()])
    base = base_price(cfg, prices)
    if cfg.comp.base_mode == "CATALOG" and base <= 0:
        errors.append({"code": "PRICE_MISSING", "product_id": cfg.comp.product_id, "message": "Taomning asosiy narxi belgilanmagan"})
    per_group: dict[int, Decimal] = defaultdict(lambda: ZERO)
    lines = []
    for sel in selections or []:
        o = options.get(int(sel.option_id))
        if o is None:
            errors.append({"code": "OPTION_INVALID", "option_id": int(sel.option_id), "message": "Variant topilmadi yoki nofaol"})
            continue
        q = q3(sel.quantity)
        step = q3(o.qty_step) if q3(o.qty_step) > 0 else STEP_MIN
        if q <= 0 or (q % step) != 0:
            errors.append({"code": "QTY_STEP_INVALID", "option_id": o.id, "message": f"Miqdor {q} qadamga ({step}) karrali emas"})
            continue
        if (q3(o.min_qty) > 0 and q < q3(o.min_qty)) or (o.max_qty is not None and q > q3(o.max_qty)):
            errors.append({"code": "SELECTION_OUT_OF_RANGE", "option_id": o.id, "min": qty_str(o.min_qty),
                           "max": qty_str(o.max_qty) if o.max_qty is not None else None, "message": "Miqdor chegaradan tashqarida"})
            continue
        unit_price = option_price(o, prices)
        if o.price_mode == "CATALOG" and unit_price <= 0:
            errors.append({"code": "OPTION_PRICE_MISSING", "option_id": o.id, "message": "Tarkib narxi belgilanmagan"})
            continue
        per_group[o.group_id] += q
        p = products.get(o.product_id)
        lines.append({"option": o, "group_name": groups[o.group_id].name, "name": o.name or (p.name if p else ""),
                      "unit": (p.unit if p else None) or "", "quantity": q, "unit_price": unit_price, "amount": q2(q * unit_price)})
    for g in groups.values():
        total = per_group.get(g.id, ZERO)
        if g.required and total <= 0:
            errors.append({"code": "SELECTION_REQUIRED", "group_id": g.id, "message": f"«{g.name}» tanlanmagan"})
            continue
        if total > 0 or g.required:
            if q3(g.min_qty) > 0 and total < q3(g.min_qty):
                errors.append({"code": "SELECTION_OUT_OF_RANGE", "group_id": g.id, "min": qty_str(g.min_qty),
                               "max": qty_str(g.max_qty) if g.max_qty is not None else None, "message": f"«{g.name}»: kam tanlangan"})
            elif g.max_qty is not None and total > q3(g.max_qty):
                errors.append({"code": "SELECTION_OUT_OF_RANGE", "group_id": g.id, "min": qty_str(g.min_qty),
                               "max": qty_str(g.max_qty), "message": f"«{g.name}»: ko'p tanlangan"})
    unit = q2(base + sum((c["amount"] for c in lines), ZERO))
    if unit <= 0 and not any(e["code"] == "PRICE_MISSING" for e in errors):
        errors.append({"code": "PRICE_MISSING", "product_id": cfg.comp.product_id, "message": "Taom narxi 0 — tarkib tanlang"})
    qty = q3(quantity)
    result = Quote(product_id=cfg.comp.product_id, quantity=qty, configuration_version=int(cfg.comp.version),
                   base_mode=cfg.comp.base_mode, base_price=base, unit_price=unit, total=q2(qty * unit), lines=lines, errors=errors)
    await _availability(session, branch_id, cfg, result)
    return result


async def _availability(session: AsyncSession, branch_id: int, cfg: Config, result: Quote) -> None:
    """FINITE tarkiblar ochiq kunda yetadimi — faqat ma'lumot (yuborish RESERVE da qayta tekshiradi). Asosiy taom talab
    qilinmaydi (porsiya tarkiblardan); u FINITE bo'lsa — `COMPOSITE_MAIN_FINITE`."""
    need: dict[int, Decimal] = defaultdict(lambda: ZERO)
    for c in result.lines:
        need[c["option"].product_id] += q3(result.quantity * c["quantity"])
    settings = await D.settings_for(session, branch_id, [*need, cfg.comp.product_id])
    main = settings.get(cfg.comp.product_id)
    if main is not None and main.availability_mode == "FINITE":     # qoidadan oldin saqlangan holat — sotilmaydi
        result.errors.insert(0, {"code": MAIN_FINITE_CODE, "product_id": cfg.comp.product_id, "message": MAIN_FINITE_MSG})
    finite = [pid for pid in need if pid in settings and settings[pid].availability_mode == "FINITE"]
    if not finite:
        return
    day = await D.get_open_day(session, branch_id)
    if day is None:
        result.errors.append({"code": "KITCHEN_DAY_NOT_OPEN", "message": "Cheklangan porsiyali tarkib uchun oshxona kuni ochiq bo'lishi kerak"})
        return
    from apps.kitchen.v2.models import KitchenDayBalance
    bals = {b.product_id: b for b in (await session.execute(select(KitchenDayBalance).where(
        KitchenDayBalance.day_id == day.id, KitchenDayBalance.product_id.in_(finite)))).scalars().all()}
    for pid in sorted(finite):
        avail = q3(bals[pid].available) if pid in bals else ZERO
        ok = avail >= need[pid]
        result.availability.append({"product_id": pid, "needed": qty_str(need[pid]), "available": qty_str(avail), "sufficient": ok})
        if not ok:
            result.errors.append({"code": "INSUFFICIENT_AVAILABLE", "product_id": pid, "message": "Porsiya yetarli emas"})


# ---------- konfiguratsiya javobi ----------
async def config_out(session: AsyncSession, cfg: Config, prices: dict) -> dict:
    products = await _products(session, [o.product_id for o in cfg.options] + [cfg.comp.product_id])
    main = products.get(cfg.comp.product_id)
    return {
        "product_id": cfg.comp.product_id, "branch_id": cfg.comp.branch_id, "name": main.name if main else "",
        "base_mode": cfg.comp.base_mode, "base_price": money_str(base_price(cfg, prices)),
        "price_from": money_str(price_from(cfg, prices)), "is_active": bool(cfg.comp.is_active),
        "configuration_version": int(cfg.comp.version), "version": int(cfg.comp.version),
        "groups": [{
            "id": g.id, "name": g.name, "required": g.required, "min_qty": qty_str(g.min_qty),
            "max_qty": qty_str(g.max_qty) if g.max_qty is not None else None, "sort_order": g.sort_order, "is_active": g.is_active,
            "options": [{
                "id": o.id, "product_id": o.product_id, "name": o.name or (products[o.product_id].name if o.product_id in products else ""),
                "unit": (products[o.product_id].unit if o.product_id in products else None) or "",
                "qty_step": qty_str(o.qty_step), "min_qty": qty_str(o.min_qty),
                "max_qty": qty_str(o.max_qty) if o.max_qty is not None else None, "default_qty": qty_str(o.default_qty),
                "price_mode": o.price_mode, "price": money_str(o.price or 0), "unit_price": money_str(option_price(o, prices)),
                "sort_order": o.sort_order, "is_active": o.is_active,
            } for o in cfg.options if o.group_id == g.id],
        } for g in cfg.groups],
    }


# ---------- konfiguratsiyani yozish ----------
async def put_config(session: AsyncSession, ctx: Ctx, product_id: int, body, prices: dict) -> Config:
    """To'liq konfiguratsiya: guruh/variant `id` bilan yangilanadi, yangisi qo'shiladi, ro'yxatda yo'q mavjudi nofaol bo'ladi
    (o'chirilmaydi — eski buyurtma snapshot'i o'z variantini topadi). Har yozuvda reviziya +1."""
    branch_id = ctx.require_branch()
    def visible(p: Product) -> bool:          # kompaniya izolyatsiyasi: umumiy spravochnik yoki o'z kompaniyasi
        return p.company_id is None or ctx.is_platform or p.company_id == ctx.company_id

    main = (await session.execute(select(Product).where(Product.id == product_id, Product.deleted_at.is_(None)))).scalar_one_or_none()
    if main is None or not main.is_active or not visible(main):
        raise E.not_found("Taom topilmadi yoki nofaol", "PRODUCT_NOT_FOUND")
    option_pids = {o.product_id for g in body.groups for o in g.options}
    found = {p.id: p for p in (await session.execute(select(Product).where(
        Product.id.in_(option_pids or {-1}), Product.deleted_at.is_(None), Product.is_active.is_(True)))).scalars().all()
        if visible(p)}
    missing = sorted(option_pids - set(found))
    if missing:
        raise E.bad("PRODUCT_NOT_FOUND", "Tarkib mahsuloti topilmadi yoki nofaol", {"product_ids": missing})
    if product_id in option_pids:
        raise E.bad("COMPOSITION_INVALID", "Taom o'zining tarkibi bo'lolmaydi", {"product_id": product_id})
    nested = sorted((await load_configs(session, branch_id, option_pids, active_only=True)).keys())
    if nested:
        raise E.bad("COMPOSITION_INVALID", "Tarkib o'zi tarkibli taom bo'lolmaydi", {"product_ids": nested})
    problems = []
    # Birinchi bosqich: tarkibli taom BITTA bo'limda tayyorlanadi — tarkib mahsulotining o'z bo'limi boshqa bo'lsa rad
    # (turli bo'limli tarkib alohida kelishiladi; jim qabul qilinmaydi)
    settings = await D.settings_for(session, branch_id, [product_id, *option_pids])
    main_station = settings[product_id].station_id if product_id in settings else None
    if body.is_active and product_id in settings and settings[product_id].availability_mode == "FINITE":
        problems.append({"code": MAIN_FINITE_CODE, "product_id": product_id, "message": MAIN_FINITE_MSG})
    for pid in sorted(option_pids):
        st = settings[pid].station_id if pid in settings else None
        if st is not None and st != main_station:
            problems.append({"product_id": pid, "station_id": st, "main_station_id": main_station,
                             "message": "Tarkib boshqa bo'limda tayyorlanadi — tarkibli taom bitta bo'limda bo'lsin"})
    for gi, g in enumerate(body.groups):
        if g.max_qty is not None and q3(g.max_qty) < q3(g.min_qty):
            problems.append({"group": gi, "message": "guruh: max_qty min_qty dan kichik"})
        if g.required and g.max_qty is not None and q3(g.max_qty) <= 0:
            problems.append({"group": gi, "message": "majburiy guruhda max_qty 0 dan katta bo'lsin"})
        for oi, o in enumerate(g.options):
            step = q3(o.qty_step)
            if step <= 0:
                problems.append({"group": gi, "option": oi, "message": "qty_step 0 dan katta bo'lsin"})
                continue
            if o.max_qty is not None and q3(o.max_qty) < q3(o.min_qty):
                problems.append({"group": gi, "option": oi, "message": "max_qty min_qty dan kichik"})
            for name, val in (("min_qty", o.min_qty), ("max_qty", o.max_qty), ("default_qty", o.default_qty)):
                if val is not None and q3(val) < 0:
                    problems.append({"group": gi, "option": oi, "message": f"{name} manfiy bo'lmasin"})
                elif val is not None and q3(val) > 0 and (q3(val) % step) != 0:
                    problems.append({"group": gi, "option": oi, "message": f"{name} qadamga ({step}) karrali emas"})
            if q3(o.default_qty) > 0 and ((q3(o.min_qty) > 0 and q3(o.default_qty) < q3(o.min_qty))
                                         or (o.max_qty is not None and q3(o.default_qty) > q3(o.max_qty))):
                problems.append({"group": gi, "option": oi, "message": "default_qty chegaradan tashqarida"})
            if o.price_mode == "FIXED" and (o.price is None or q2(o.price) < 0):
                problems.append({"group": gi, "option": oi, "message": "FIXED narx: price 0 yoki undan katta bo'lsin"})
            if o.price_mode == "CATALOG" and q2(prices.get(o.product_id, 0)) <= 0:
                problems.append({"group": gi, "option": oi, "product_id": o.product_id,
                                 "message": "Tarkib mahsulotining katalog narxi yo'q — narx bering yoki FIXED tanlang"})
    if body.base_mode == "CATALOG" and q2(prices.get(product_id, 0)) <= 0:
        problems.append({"message": "Taomning katalog narxi yo'q — base_mode=NONE tanlang yoki narx belgilang"})
    if problems:
        raise E.bad("COMPOSITION_INVALID", "Konfiguratsiya xato", {"problems": problems})

    cfg = await get_config(session, branch_id, product_id, lock=True)
    current = int(cfg.comp.version) if cfg is not None else 0
    if int(body.expected_version) != current:
        raise E.conflict("VERSION_CONFLICT", "Konfiguratsiya yangilangan. Qayta yuklang.", {"current_version": current})
    if cfg is None:
        comp = KitchenComposition(branch_id=branch_id, product_id=product_id, version=0)
        session.add(comp)
        await session.flush()
        cfg = Config(comp, [], [])
    comp = cfg.comp
    comp.base_mode, comp.is_active, comp.updated_by = body.base_mode, body.is_active, ctx.user_id
    groups_by = {g.id: g for g in cfg.groups}
    options_by = {o.id: o for o in cfg.options}
    seen_g, seen_o = set(), set()
    for g_in in body.groups:
        if g_in.id is not None:
            g = groups_by.get(g_in.id)
            if g is None:
                raise E.bad("COMPOSITION_INVALID", "Guruh bu taomniki emas", {"group_id": g_in.id})
        else:
            g = KitchenCompositionGroup(composition_id=comp.id, name=g_in.name)
            session.add(g)
            await session.flush()
            cfg.groups.append(g)
        g.name, g.required, g.min_qty = g_in.name.strip(), g_in.required, q3(g_in.min_qty)
        g.max_qty = q3(g_in.max_qty) if g_in.max_qty is not None else None
        g.sort_order, g.is_active = g_in.sort_order, g_in.is_active
        seen_g.add(g.id)
        for o_in in g_in.options:
            if o_in.id is not None:
                o = options_by.get(o_in.id)
                if o is None:
                    raise E.bad("COMPOSITION_INVALID", "Variant bu taomniki emas", {"option_id": o_in.id})
            else:
                o = KitchenCompositionOption(composition_id=comp.id, group_id=g.id, product_id=o_in.product_id)
                session.add(o)
                await session.flush()
                cfg.options.append(o)
            o.group_id, o.product_id = g.id, o_in.product_id
            o.name = (o_in.name or "").strip() or found[o_in.product_id].name or ""
            o.qty_step, o.min_qty = q3(o_in.qty_step), q3(o_in.min_qty)
            o.max_qty = q3(o_in.max_qty) if o_in.max_qty is not None else None
            o.default_qty = q3(o_in.default_qty)
            o.price_mode = o_in.price_mode
            o.price = q2(o_in.price or 0) if o_in.price_mode == "FIXED" else ZERO
            o.sort_order, o.is_active = o_in.sort_order, o_in.is_active
            seen_o.add(o.id)
    for g in cfg.groups:
        if g.id not in seen_g:
            g.is_active = False
    for o in cfg.options:
        if o.id not in seen_o:
            o.is_active = False
    bump(comp)
    await session.flush()
    cfg.groups.sort(key=lambda x: (x.sort_order, x.id))
    cfg.options.sort(key=lambda x: (x.sort_order, x.id))
    return cfg


# ---------- buyurtma qatori ----------
async def snapshot_components(session: AsyncSession, branch_id: int, order_id: int, item_id: int, q: Quote,
                              settings: dict) -> list[KitchenOrderItemComponent]:
    """Tanlangan tarkibni qator snapshot'iga yozadi (nom, birlik, miqdor, narx, bo'lim, rejim)."""
    rows = []
    for c in q.lines:
        o = c["option"]
        st = settings.get(o.product_id)
        row = KitchenOrderItemComponent(
            order_id=order_id, item_id=item_id, option_id=o.id, group_id=o.group_id, group_name=c["group_name"],
            product_id=o.product_id, name=c["name"], unit=c["unit"] or None, quantity=c["quantity"],
            unit_price=c["unit_price"], amount=c["amount"], station_id=st.station_id if st else None,
            availability_mode=st.availability_mode if st else "ON_DEMAND")
        session.add(row)
        rows.append(row)
    await session.flush()
    return rows


async def components_of(session: AsyncSession, item) -> list[KitchenOrderItemComponent]:
    cached = getattr(item, "_components", None)
    if cached is not None:
        return cached
    if getattr(item, "composition_version", None) is None:
        return []
    rows = list((await session.execute(select(KitchenOrderItemComponent).where(KitchenOrderItemComponent.item_id == item.id)
                                       .order_by(KitchenOrderItemComponent.id))).scalars().all())
    item._components = rows
    return rows


async def is_composite_main(session: AsyncSession, branch_id: int, product_id: int) -> bool:
    """Filialda shu taomning FAOL tarkib konfiguratsiyasi bormi (taom sozlamasini FINITE qilishdan oldin)."""
    return (await session.execute(select(KitchenComposition.id).where(
        KitchenComposition.branch_id == branch_id, KitchenComposition.product_id == product_id,
        KitchenComposition.deleted_at.is_(None), KitchenComposition.is_active.is_(True)))).first() is not None


async def move_item(session: AsyncSession, ctx: Ctx, day, item, type_: str, q: Decimal, *, reason: Optional[str],
                    order_id: int, op: Optional[str]) -> None:
    """Qatorning porsiya harakati — bitta joy: asosiy mahsulot (ledgerga tushsa) va tarkiblar, bitta tranzaksiyada."""
    if main_in_ledger(item):
        await D.move(session, ctx, day, item.product_id, item.station_id, type_, q, reason=reason, order_id=order_id,
                     item_id=item.id, operation_id=op, finite=item.availability_mode == "FINITE")
    await move_components(session, ctx, day, item, type_, q, reason=reason, order_id=order_id, op=op)


async def move_components(session: AsyncSession, ctx: Ctx, day, item, type_: str, main_qty: Decimal, *, reason: Optional[str],
                          order_id: int, op: Optional[str]) -> None:
    """Tarkibli qator uchun porsiya harakati: har tarkib mahsulotiga `main_qty × porsiya miqdori` (asosiy taom harakati
    bilan bir tranzaksiyada; FINITE tarkib yetmasa RESERVE butun yuborishni rad etadi)."""
    if day is None or getattr(item, "composition_version", None) is None:
        return
    for c in await components_of(session, item):
        q = q3(main_qty * q3(c.quantity))
        if q <= 0:
            continue
        await D.move(session, ctx, day, c.product_id, c.station_id, type_, q, reason=reason, order_id=order_id, item_id=item.id,
                     operation_id=op, finite=c.availability_mode == "FINITE")
