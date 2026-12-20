"""Tashqi savdo paneli — Distr hisobotlari (1C ma'lumotidan).

Eski Distr panelidagi uch sahifaning ma'lumoti shu yerda normallashtiriladi:
  * **Markirovka** — `Getmarksbygroup`: guruh → mahsulotlar (boshlang'ich qoldiq, kirim, chiqim, qoldiq);
  * **Markirovka chiqim** — `GetInvoicemarksbygroup`: guruh (hujjat) → mahsulot + mijoz + kod;
  * **Foto hisobotlar** — `GetlistPhotoAll` / `GetlistordersAll` / `GetlistRejectedAll` /
    `GetlistPaymentsAll`: rasmlar, buyurtmalar, rad etilganlar, to'lovlar.

1C javob shakli turlicha bo'lishi mumkin (raqamlar satr yoki son, `client` obyekt yoki matn) —
hammasi himoyalangan o'qiladi. Eksport ustunlari `export_*` funksiyalarida (bitta joy).
"""
from __future__ import annotations

from typing import Any, Optional
from urllib.parse import quote, urlsplit

from apps.trade import onec


def _list(data: Any, *keys: str) -> list:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in (*keys, "data", "results", "items"):
            value = data.get(key)
            if isinstance(value, list):
                return value
    return []


def _s(value: Any) -> str:
    return str(value).strip() if value not in (None, "") else ""


def _f(value: Any) -> float:
    try:
        return float(str(value).replace(" ", "").replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


def _i(value: Any) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _name(value: Any, *fields: str) -> str:
    """`client` / `user` — obyekt yoki oddiy matn bo'lishi mumkin."""
    if isinstance(value, dict):
        for field in fields:
            if value.get(field):
                return _s(value.get(field))
        return ""
    return _s(value)


def _host(company) -> str:
    try:
        return urlsplit(onec._base(company)).netloc
    except onec.OneCError:
        return ""


def image_url(company, raw: str) -> str:
    """1C rasm manzilini panel proksisiga aylantiradi (faqat shu kompaniyaning 1C hosti)."""
    raw = (raw or "").strip()
    if not raw:
        return ""
    host = _host(company)
    parts = urlsplit(raw)
    if parts.scheme:
        if not host or parts.netloc != host:
            return ""
        path = parts.path + (("?" + parts.query) if parts.query else "")
    elif raw.startswith("/"):
        path = raw
    else:
        return ""
    return "/trade/report/1c-image?path=" + quote(path, safe="")


# ------------------------------------------------------------------ markirovka
def marks_groups(data: Any) -> list[dict]:
    groups = []
    for group in _list(data):
        if not isinstance(group, dict):
            continue
        products = []
        for product in group.get("products") or []:
            if not isinstance(product, dict):
                continue
            products.append({
                "id": _i(product.get("id")),
                "name": _s(product.get("name")),
                "mark": _s(product.get("mark")),
                "mark_full": _s(product.get("markFull")),
                "opening": _f(product.get("boshQoldiq")),
                "in": _f(product.get("kirim")),
                "out": _f(product.get("chiqim")),
                "closing": _f(product.get("OhirgiQoldiq")),
            })
        groups.append({
            "id": _i(group.get("group_id")),
            "name": _s(group.get("group_name")) or "—",
            "products": products,
        })
    return groups


def marks_meta(groups: list[dict]) -> dict:
    products = sum(len(g["products"]) for g in groups)
    return {
        "groups": len(groups),
        "products": products,
        "in": round(sum(p["in"] for g in groups for p in g["products"]), 3),
        "out": round(sum(p["out"] for g in groups for p in g["products"]), 3),
        "closing": round(sum(p["closing"] for g in groups for p in g["products"]), 3),
    }


def marks_export(groups: list[dict]) -> tuple[list, list[list]]:
    header = ["Guruh", "ID", "Mahsulot", "GTIN", "To‘liq mark", "Boshlang‘ich qoldiq",
              "Kirim", "Chiqim", "Ohirgi qoldiq"]
    rows = []
    for group in groups:
        for product in group["products"]:
            rows.append([group["name"], product["id"], product["name"], product["mark"],
                         product["mark_full"], product["opening"], product["in"],
                         product["out"], product["closing"]])
    return header, rows


# ------------------------------------------------------------------ chiqim (faktura)
def invoice_groups(data: Any) -> list[dict]:
    groups = []
    for group in _list(data):
        if not isinstance(group, dict):
            continue
        products = []
        for product in group.get("products") or []:
            if not isinstance(product, dict):
                continue
            products.append({
                "id": _i(product.get("id")),
                "name": _s(product.get("name")),
                "mark": _s(product.get("mark")),
                "mark_full": _s(product.get("markFull")),
                "client_id": _i(product.get("client_id")),
                "client": _s(product.get("client_name")),
                "client_legal": _s(product.get("client_yur_name")),
            })
        groups.append({
            "id": _i(group.get("group_id")),
            "name": _s(group.get("group_name")) or "—",
            "products": products,
        })
    return groups


def invoice_meta(groups: list[dict]) -> dict:
    clients = {p["client"] for g in groups for p in g["products"] if p["client"]}
    return {
        "groups": len(groups),
        "batches": len(groups),
        "products": sum(len(g["products"]) for g in groups),
        "clients": len(clients),
    }


def invoice_export(groups: list[dict]) -> tuple[list, list[list]]:
    header = ["Guruh ID", "Guruh", "Mahsulot ID", "Mahsulot", "GTIN", "To‘liq mark",
              "Mijoz ID", "Mijoz", "Yuridik nom"]
    rows = []
    for group in groups:
        for product in group["products"]:
            rows.append([group["id"], group["name"], product["id"], product["name"],
                         product["mark"], product["mark_full"], product["client_id"],
                         product["client"], product["client_legal"]])
    return header, rows


# ------------------------------------------------------------------ foto hisobot
def photos_rows(company, data: Any) -> list[dict]:
    out = []
    for row in _list(data, "photo_reports"):
        if not isinstance(row, dict):
            continue
        lat, lng = _f(row.get("lat")), _f(row.get("long"))
        out.append({
            "client": _s(row.get("client")),
            "info": _s(row.get("info")),
            "user": _s(row.get("user")),
            "date": _s(row.get("date")),
            "lat": lat, "lng": lng,
            "has_location": bool(lat or lng),
            "url": image_url(company, _s(row.get("url"))),
        })
    return out


def photos_export(rows: list[dict]) -> tuple[list, list[list]]:
    header = ["Mijoz", "Izoh", "Xodim", "Sana", "Kenglik", "Uzunlik", "Rasm"]
    return header, [[r["client"], r["info"], r["user"], r["date"], r["lat"] or "",
                     r["lng"] or "", r["url"]] for r in rows]


def orders_rows(data: Any) -> list[dict]:
    out = []
    for row in _list(data, "orders"):
        if not isinstance(row, dict):
            continue
        agent = row.get("agent")
        products = []
        for item in row.get("products") or []:
            if not isinstance(item, dict):
                continue
            products.append({
                "name": _s(item.get("product_name")),
                "qty": _f(item.get("qty")),
                "price": _f(item.get("price")),
                "sum": _f(item.get("sum")),
            })
        out.append({
            "id": _i(row.get("id_doc")),
            "date": _s(row.get("date_doc")),
            "client": _s(row.get("client_name")),
            "agent": _name(agent, "agent_name"),
            "sum": _f(row.get("summa")),
            "qty": _f(row.get("qty")),
            "status": _s(row.get("status")),
            "delivery": _s(row.get("date_delivery")),
            "comment": _s(row.get("comment")),
            "payment": _s(row.get("type_payment")),
            "products": products,
        })
    return out


def orders_export(rows: list[dict]) -> tuple[list, list[list]]:
    header = ["Hujjat", "Sana", "Mijoz", "Agent", "Summa", "Soni", "Holat", "Yetkazish", "To‘lov", "Izoh"]
    return header, [[r["id"], r["date"], r["client"], r["agent"], r["sum"], r["qty"],
                     r["status"], r["delivery"], r["payment"], r["comment"]] for r in rows]


def payments_rows(data: Any) -> list[dict]:
    out = []
    for row in _list(data, "payments"):
        if not isinstance(row, dict):
            continue
        out.append({
            "id": _i(row.get("id_doc")),
            "date": _s(row.get("date")),
            "client": _name(row.get("client"), "client_name"),
            "user": _name(row.get("user"), "user_name"),
            "cash": _f(row.get("cash")),
            "card": _f(row.get("card")),
            "click": _f(row.get("click")),
            "comment": _s(row.get("comment")),
            "lat": _f(row.get("latitude")),
            "lng": _f(row.get("longitude")),
        })
    return out


def payments_export(rows: list[dict]) -> tuple[list, list[list]]:
    header = ["Hujjat", "Sana", "Mijoz", "Xodim", "Naqd", "Karta", "Click", "Izoh"]
    return header, [[r["id"], r["date"], r["client"], r["user"], r["cash"], r["card"],
                     r["click"], r["comment"]] for r in rows]


def rejects_rows(data: Any) -> list[dict]:
    out = []
    for row in _list(data, "rejects"):
        if not isinstance(row, dict):
            continue
        out.append({
            "client": _s(row.get("client")),
            "info": _s(row.get("info")),
            "comment": _s(row.get("comment")),
            "user": _s(row.get("user")),
            "date": _s(row.get("date")),
            "lat": _f(row.get("lat")),
            "lng": _f(row.get("long")),
        })
    return out


def rejects_export(rows: list[dict]) -> tuple[list, list[list]]:
    header = ["Mijoz", "Sabab", "Izoh", "Xodim", "Sana", "Kenglik", "Uzunlik"]
    return header, [[r["client"], r["info"], r["comment"], r["user"], r["date"],
                     r["lat"] or "", r["lng"] or ""] for r in rows]


def date_param(value: str) -> str:
    """`YYYY-MM-DD` (yoki `YYYYMMDD`) → 1C kutadigan `YYYYMMDD`."""
    digits = "".join(ch for ch in (value or "") if ch.isdigit())
    return digits[:8] if len(digits) >= 8 else ""


# ------------------------------------------------------------------ mijozlar (1C)
def clients_groups(data: Any) -> list[dict]:
    groups = []
    for group in _list(data):
        if not isinstance(group, dict):
            continue
        clients = []
        for c in group.get("clients") or []:
            if not isinstance(c, dict):
                continue
            debt = c.get("debt")
            debt_uzs = debt.get("UZS") if isinstance(debt, dict) else debt
            debt_usd = debt.get("USD") if isinstance(debt, dict) else 0
            clients.append({
                "id": _i(c.get("id")),
                "name": _s(c.get("name")),
                "legal": _s(c.get("Yur_Name")),
                "inn": _s(c.get("INN")),
                "phone": _s(c.get("Phone")),
                "agent": _name(c.get("agent"), "agent_name"),
                "debt_uzs": _f(debt_uzs),
                "debt_usd": _f(debt_usd),
                "last_sale": _s(c.get("PoslednayaProdaja")),
                "first_sale": _s(c.get("PervayaProdaja")),
                "category": _s(c.get("category")),
                "status": _s(c.get("status_name") or c.get("status")),
                "comment": _s(c.get("commentary")),
                "visits": _i(c.get("visitQty")),
                "filial": _s(c.get("filial_name")),
                "lat": _f(c.get("Lat")),
            })
        groups.append({"id": _i(group.get("group_id")), "name": _s(group.get("group_name")) or "—",
                       "clients": clients})
    return groups


def clients_meta(groups: list[dict]) -> dict:
    clients = [c for g in groups for c in g["clients"]]
    return {
        "groups": len(groups),
        "clients": len(clients),
        "debt_uzs": round(sum(c["debt_uzs"] for c in clients), 2),
        "debt_usd": round(sum(c["debt_usd"] for c in clients), 2),
        "with_debt": sum(1 for c in clients if c["debt_uzs"] or c["debt_usd"]),
    }


def clients_export(groups: list[dict]) -> tuple[list, list[list]]:
    header = ["Guruh", "ID", "Mijoz", "Yuridik nom", "INN", "Telefon", "Agent", "Qarz UZS", "Qarz USD",
              "Oxirgi sotuv", "Kategoriya", "Holat"]
    rows = []
    for group in groups:
        for c in group["clients"]:
            rows.append([group["name"], c["id"], c["name"], c["legal"], c["inn"], c["phone"], c["agent"],
                         c["debt_uzs"], c["debt_usd"] or "", c["last_sale"], c["category"], c["status"]])
    return header, rows


def akt_rows(data: Any) -> list[dict]:
    docs = []
    for d in _list(data):
        if not isinstance(d, dict):
            continue
        details = []
        for item in d.get("detals") or d.get("details") or []:
            if not isinstance(item, dict):
                continue
            details.append({
                "base": _s(item.get("osnova")),
                "unit": _s(item.get("ed_izm")),
                "price": _f(item.get("sena")),
                "qty": _f(item.get("qty")),
                "debt": _f(item.get("debt")),
                "credit": _f(item.get("credit")),
            })
        docs.append({
            "id": _s(d.get("id_doc")),
            "date": _s(d.get("date_doc")),
            "type": _s(d.get("type_doc")),
            "debt": _f(d.get("debt")),
            "credit": _f(d.get("credit")),
            "balance": _f(d.get("balance")),
            "details": details,
        })
    return docs


def akt_totals(docs: list[dict]) -> dict:
    return {
        "docs": len(docs),
        "debt": round(sum(d["debt"] for d in docs), 2),
        "credit": round(sum(d["credit"] for d in docs), 2),
        "balance": round(sum(d["balance"] for d in docs), 2),
    }


def akt_export(docs: list[dict]) -> tuple[list, list[list]]:
    header = ["Hujjat", "Sana", "Turi", "Debet", "Kredit", "Qoldiq", "Asos", "Birlik", "Narx", "Soni"]
    rows = []
    for d in docs:
        if not d["details"]:
            rows.append([d["id"], d["date"], d["type"], d["debt"], d["credit"], d["balance"], "", "", "", ""])
        for item in d["details"]:
            rows.append([d["id"], d["date"], d["type"], d["debt"], d["credit"], d["balance"],
                         item["base"], item["unit"], item["price"], item["qty"]])
    return header, rows


# ------------------------------------------------------------------ ombor (1C)
def warehouse_groups(data: Any) -> list[dict]:
    groups = []
    for group in _list(data):
        if not isinstance(group, dict):
            continue
        products = []
        for p in group.get("products") or []:
            if not isinstance(p, dict):
                continue
            products.append({
                "id": _i(p.get("id")),
                "name": _s(p.get("name")),
                "articul": _s(p.get("articul")),
                "unit": _s(p.get("unit")),
                "qty": _f(p.get("qty")),
                "bron": _f(p.get("bron")),
                "marking": _f(p.get("markirovka")),
                "store": _s(p.get("store_name")),
                "price": _f(p.get("price")),
                "price_type": _s(p.get("type_price")),
                "category": _s(p.get("category")),
                "brand": _s(p.get("brand")),
                "status": _s(p.get("status")),
                "currency": _s(p.get("cry")),
            })
        groups.append({"id": _i(group.get("group_id")), "name": _s(group.get("group_name")) or "—",
                       "products": products})
    return groups


def warehouse_meta(groups: list[dict]) -> dict:
    products = [p for g in groups for p in g["products"]]
    stores = {p["store"] for p in products if p["store"]}
    return {"groups": len(groups), "products": len(products), "stores": len(stores),
            "qty": round(sum(p["qty"] for p in products), 3),
            "amount": round(sum(p["qty"] * p["price"] for p in products), 2)}


def warehouse_export(groups: list[dict]) -> tuple[list, list[list]]:
    header = ["Guruh", "ID", "Tovar", "Artikul", "Birlik", "Qoldiq", "Bron", "Markirovka", "Ombor",
              "Narx", "Valyuta", "Turi", "Brend"]
    rows = []
    for group in groups:
        for p in group["products"]:
            rows.append([group["name"], p["id"], p["name"], p["articul"], p["unit"], p["qty"], p["bron"],
                         p["marking"] or "", p["store"], p["price"], p["currency"], p["price_type"], p["brand"]])
    return header, rows


# ------------------------------------------------------------------ hisobot (agent → guruh → mijoz)
def _report_client(row: dict) -> dict:
    return {
        "id": _i(row.get("client_id")),
        "name": _s(row.get("client_name")),
        "qty": _f(row.get("qty")),
        "sum": _f(row.get("summa")),
        "qty_pct": _f(row.get("qty_persent")),
        "sum_pct": _f(row.get("summa_persent")),
        "visits": _i(row.get("qty_visit")),
        "payments": _i(row.get("qty_payment")),
        "orders": _i(row.get("qty_order")),
        "photos": _i(row.get("qty_photo")),
        "returned": _i(row.get("qty_returned")),
    }


def _report_group(row: dict) -> dict:
    return {
        "id": _i(row.get("group_id")),
        "name": _s(row.get("group_name")) or "—",
        "okb": _f(row.get("OKB")),
        "akb": _f(row.get("AKB")),
        "result": _f(row.get("result")),
        "qty": _f(row.get("qty")),
        "sum": _f(row.get("summa")),
        "qty_pct": _f(row.get("qty_persent")),
        "sum_pct": _f(row.get("summa_persent")),
        "clients": [_report_client(c) for c in (row.get("clients") or []) if isinstance(c, dict)],
    }


def report_by_client(data: Any) -> dict:
    root = data if isinstance(data, dict) else {}
    agents = []
    for a in _list(root, "agents"):
        if not isinstance(a, dict):
            continue
        groups = [_report_group(g) for g in (a.get("groups") or a.get("gproups") or []) if isinstance(g, dict)]
        agents.append({
            "id": _i(a.get("agent_id")),
            "name": _s(a.get("agent_name")),
            "okb": _f(a.get("OKB")),
            "akb": _f(a.get("AKB")),
            "result": _f(a.get("result")),
            "qty": _f(a.get("qty")),
            "sum": _f(a.get("summa")),
            "qty_pct": _f(a.get("qty_persent")),
            "sum_pct": _f(a.get("summa_persent")),
            "groups": groups,
        })
    return {
        "okb": _f(root.get("OKB")),
        "akb": _f(root.get("AKB")),
        "result": _f(root.get("result")),
        "orders": _i(root.get("qty_order")),
        "photos": _i(root.get("qty_photo")),
        "rejected": _i(root.get("qty_rejected")),
        "returned": _i(root.get("qty_returned")),
        "agents": agents,
    }


def report_export(data: dict) -> tuple[list, list[list]]:
    header = ["Agent", "Guruh", "Mijoz", "Soni", "Summa", "Soni %", "Summa %",
              "Tashrif", "To‘lov", "Buyurtma", "Foto", "Qaytarilgan"]
    rows = []
    for agent in data["agents"]:
        for group in agent["groups"]:
            for c in group["clients"]:
                rows.append([agent["name"], group["name"], c["name"], c["qty"], c["sum"],
                             c["qty_pct"], c["sum_pct"], c["visits"], c["payments"],
                             c["orders"], c["photos"], c["returned"]])
    return header, rows


# ------------------------------------------------------------------ moliya (1C buyurtmalar)
def finance_meta(rows: list[dict]) -> dict:
    return {
        "orders": len(rows),
        "qty": round(sum(r["qty"] for r in rows), 3),
        "amount": round(sum(r["sum"] for r in rows), 2),
        "clients": len({r["client"] for r in rows if r["client"]}),
    }


def finance_export(rows: list[dict]) -> tuple[list, list[list]]:
    header = ["Hujjat", "Sana", "Mijoz", "Agent", "Soni", "Summa", "Holat", "Yetkazish", "To‘lov", "Izoh"]
    return header, [[r["id"], r["date"], r["client"], r["agent"], r["qty"], r["sum"], r["status"],
                     r["delivery"], r["payment"], r["comment"]] for r in rows]


# ------------------------------------------------------------------ bosh sahifa (1C)
def _sales_product(row: dict) -> dict:
    return {
        "id": _i(row.get("product_id")),
        "name": _s(row.get("product_name")),
        "unit": _s(row.get("unit")),
        "qty": _f(row.get("qty")),
        "sum": _f(row.get("summa")),
        "qty_pct": _f(row.get("qty_persent")),
        "sum_pct": _f(row.get("summa_persent")),
        "photo": _s(row.get("product_photo_url")),
    }


def sales_by_category(data: Any) -> dict:
    """Bosh sahifa: davr bo'yicha sotuv (kategoriya + agentlar) — 1C `get_sales_by_category`."""
    root = data if isinstance(data, dict) else {}
    agents = []
    for a in _list(root, "agents"):
        if not isinstance(a, dict):
            continue
        agents.append({
            "id": _s(a.get("agent_id")), "name": _s(a.get("agent_name")),
            "qty": _f(a.get("total_qty")), "sum": _f(a.get("total_summa")),
            "orders": _i(a.get("qty_order")), "clients": _i(a.get("qty_clients")),
            "average": _f(a.get("average")),
            "returned_qty": _f(a.get("returned_qty")), "returned_sum": _f(a.get("returned_summa")),
            "plan": _f(a.get("plan")), "fact": _f(a.get("fact")),
            "result": _f(a.get("rusult") if a.get("rusult") is not None else a.get("result")),
        })
    categories = []
    for c in _list(root, "sales"):
        if not isinstance(c, dict):
            continue
        categories.append({
            "id": _i(c.get("category_id")), "name": _s(c.get("category_name")) or "—",
            "qty": _f(c.get("qty")), "sum": _f(c.get("summa")),
            "qty_pct": _f(c.get("qty_persent")), "sum_pct": _f(c.get("summa_persent")),
            "products": [_sales_product(p) for p in (c.get("products") or []) if isinstance(p, dict)],
        })
    return {
        "total_qty": _f(root.get("total_qty")), "total_sum": _f(root.get("total_summa")),
        "orders": _i(root.get("qty_order")), "clients": _i(root.get("qty_clients")),
        "average": _f(root.get("average")),
        "returned_qty": _f(root.get("returned_qty")), "returned_sum": _f(root.get("returned_summa")),
        "plan": _f(root.get("plan")), "fact": _f(root.get("fact")),
        "result": _f(root.get("rusult") if root.get("rusult") is not None else root.get("result")),
        "agents": agents, "sales": categories,
    }


# ------------------------------------------------------------------ qurilma faollashtirish (1C)
def activation_rows(data: Any) -> list[dict]:
    """Faollashtirish so'rovlari — 1C `GetListQueryActivation`."""
    out = []
    for row in _list(data):
        if not isinstance(row, dict):
            continue
        out.append({
            "id": _s(row.get("id")),
            "date": _s(row.get("date")),
            "branch": _s(row.get("branch_name")),
            "user": _s(row.get("user_name")),
            "device_id": _s(row.get("DeviceID")),
            "system": _s(row.get("system")),
            "registered": bool(row.get("registered")),
        })
    return out


def activation_meta(rows: list[dict]) -> dict:
    approved = sum(1 for r in rows if r["registered"])
    return {"total": len(rows), "pending": len(rows) - approved, "approved": approved}
