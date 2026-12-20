"""AI chat ruxsatlari: yordamchi foydalanuvchining ROLI doirasidan chiqmaydi.

Qoida bitta: yordamchi foydalanuvchi admin panelda o'zi qila oladigan narsadan ortig'ini qila olmaydi.
  * O'QISH — jadval qaysi bo'limga tegishli bo'lsa (`TABLE_SECTIONS`), o'sha bo'limni ko'ra oladigan rolgina o'qiydi.
    Xaritada yo'q jadval (tokenlar, kalitlar, boshqalarning suhbatlari…) — faqat SUPERADMIN. So'rov matniga
    ishonilmaydi: PostgreSQL rejasi (`EXPLAIN`) qaysi jadvallarga tegishini aytadi, ruxsat shunga qarab beriladi.
  * YOZISH — admin panelning o'z amallari orqali (`actions.py`): so'rov foydalanuvchi nomidan o'sha manzilga
    boradi, demak rol tekshiruvi panelning o'zidagi kabi. To'g'ridan-to'g'ri SQL yozuv — faqat SUPERADMIN.
  * Foydalanuvchiga `ai` bo'limi «faqat ko'rish» qilib cheklangan bo'lsa — yordamchi shu odamda faqat o'qiydi.
    Faqat ko'radigan rolda (masalan CEO) o'zgartiradigan bo'lim yo'q — yordamchi ham o'zgartira olmaydi.
  * Har yozuv foydalanuvchi tasdiqlagandan keyingina bajariladi (`agent.py`).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncSession

from apps.retail_admin import ai_assistant as base
from apps.retail_admin.di import SECTIONS, access_of, role_value

# Jadval → admin panel bo'limi. Yangi jadval qo'shilganda shu yerga yoziladi; yozilmasa — faqat SUPERADMIN o'qiydi.
# AI jadvallari (ai_chats, ai_usage, ai_settings, ai_schedules, ai_chat_files…) ataylab yo'q: boshqalarning suhbati va sarfi.
TABLE_SECTIONS: dict[str, str] = {
    **{t: "products" for t in ("products", "product_barcodes", "prices", "product_expiry", "scale_slots",
                               "product_image_jobs", "product_image_job_items", "product_images", "label_requests",
                               "product_bundle_items", "nasiya_product_tags")},
    **{t: "catalog" for t in ("product_categories", "product_brands")},
    **{t: "promotions" for t in ("promotions", "promotion_products", "promotion_categories")},
    "banners": "banners",
    "customer_shop_views": "customer-bot",      # mini ilova ko'rinish sozlamalari
    **{t: "cashback" for t in ("cashback_rules", "customer_bonus_transactions", "customer_bonus_lots", "customer_bonus_lot_uses")},
    **{t: "sales" for t in ("sales", "sale_items", "payments", "sale_revisions", "shift_reports", "supervisor_grant_uses")},
    **{t: "returns" for t in ("sale_returns", "sale_return_items", "return_payments")},
    "cart_removals": "cart-removals",
    **{t: "customers" for t in ("customers", "customer_balances", "customer_transactions", "supplier_documents")},
    **{t: "warehouses" for t in ("warehouses", "stocks", "stock_movements", "user_warehouses")},
    **{t: "analysis" for t in ("stock_analyses", "stock_analysis_rows")},
    "cashboxes": "cashboxes", "pos_stations": "stations", "currency_rates": "currency",
    "companies": "companies",
    **{t: "branches" for t in ("branches", "branch_settings", "receipt_templates")},
    "users": "users",
    **{t: "sync" for t in ("sync_logs", "sync_queue")},
    "marking_codes": "marking", **{t: "fiscal" for t in ("fiscal_receipts", "fiscal_events")},
    "working_sessions": "sessions", "devices": "devices",
    **{t: "notifications" for t in ("notifications", "notification_user_status")},
    **{t: "apps" for t in ("apps", "app_versions")},
}
KITCHEN_PREFIX = "kitchen_"
FITNESS_PREFIX = "fitness_"

ROLE_LABELS = {
    "SUPERADMIN": "Superadmin", "ADMIN": "Administrator", "MANAGER": "Menejer", "CEO": "Rahbar", "SUPERVISOR": "Supervayzer",
    "FINANCIST": "Moliyachi", "CASHIER": "Kassir", "WAREHOUSE": "Omborchi", "SALESMAN": "Sotuvchi", "MARKETING": "Marketing",
    "HR": "Kadrlar", "MERCHANDISER": "Merchandayzer", "AGENT": "Agent", "DELIVERER": "Yetkazuvchi",
    "INTEGRATOR": "Integrator",
}

# Rol doirasidagi (SUPERADMIN bo'lmagan) so'rovda taqiqlangan funksiyalar: ular ichida boshqa so'rov bajaradi
# yoki tizim holatini ko'rsatadi — reja (EXPLAIN) orqali ko'rinmaydi.
_SCOPED_FUNCS = re.compile(
    r"\b(pg_\w+|query_to_xml\w*|table_to_xml\w*|cursor_to_xml\w*|database_to_xml\w*|schema_to_xml\w*|xpath_table|"
    r"current_query|inet_server_\w+|inet_client_\w+|version|current_database|current_user|session_user|has_\w+_privilege)\s*\(",
    re.I)
_SCOPED_WORDS = re.compile(r"\b(current_user|session_user|current_role|current_catalog|current_schema|user)\b(?!\s*\.)", re.I)
_READ_HEADS = ("SELECT", "WITH", "TABLE", "VALUES")


def owner_id(user) -> int | None:
    """AI jadvallaridagi egasi. Markaziy SUPERADMIN kompaniya bazasida yo'q va uning id si shu kompaniyadagi oddiy
    foydalanuvchi id si bilan bir xil bo'lib qolishi mumkin — u MANFIY id bilan yoziladi (suhbatlar aralashmasin)."""
    uid = getattr(user, "id", None)
    if uid is None:
        return None
    if role_value(user) == "SUPERADMIN" and getattr(user, "company_id", None) is None:
        return -abs(int(uid))
    return int(uid)


def section_of_table(table: str) -> str | None:
    table = (table or "").lower()
    if table.startswith(KITCHEN_PREFIX):
        return "kitchen"
    if table.startswith(FITNESS_PREFIX):
        return "fitness"                 # fitnes jadvallari — o'sha bo'lim (B45)
    return TABLE_SECTIONS.get(table)


@dataclass
class Scope:
    """Bitta foydalanuvchining yordamchi orqali qila oladigan ishlari."""
    user_id: int | None
    username: str
    role: str
    access: dict[str, str] = field(default_factory=dict)     # bo'lim → ro | rw (panel bilan bir xil manba)
    # SQL yozuvga ruxsat — SUPERADMIN, va egasi (asosiy superadmin) bu imkoniyatni o'chirmagan bo'lsa
    # (`apps/superadmin/policy.py` kaliti `ai_sql_write`, 2026-12-04)
    sql_write_allowed: bool = True
    # MCP ulanishlarini boshqara oladi (markaziy superadmin va `policy.may(user, "mcp")`, docs/MCP.md) — MX Agent
    # vositalari `mcp_connections` / `mcp_create` / `mcp_revoke` faqat shunda
    mcp: bool = False

    @classmethod
    def of(cls, user) -> "Scope":
        from apps.superadmin import policy

        mcp = (role_value(user) == "SUPERADMIN" and getattr(user, "company_id", None) is None
               and getattr(user, "_control_row", None) is not None and policy.may(user, "mcp"))
        return cls(user_id=owner_id(user), username=getattr(user, "username", "") or "",
                   role=role_value(user), access=dict(access_of(user)),
                   sql_write_allowed=policy.may(user, "ai_sql_write"), mcp=mcp)

    @property
    def superadmin(self) -> bool:
        return self.role == "SUPERADMIN"

    @property
    def can_act(self) -> bool:
        """Yordamchi yozadigan amal taklif qila oladimi (`ai` bo'limi rw)."""
        return self.access.get("ai") == "rw"

    def can_view(self, section: str) -> bool:
        return section in self.access

    def can_write(self, section: str) -> bool:
        return self.can_act and self.access.get(section) == "rw"

    def table_allowed(self, table: str) -> bool:
        if self.superadmin:
            return True
        section = section_of_table(table)
        return section is not None and self.can_view(section)

    @property
    def role_label(self) -> str:
        return ROLE_LABELS.get(self.role, self.role.title())

    def sections_text(self) -> tuple[list[str], list[str]]:
        """(o'zgartira oladigan bo'limlar, faqat ko'radigan bo'limlar) — nomlari bilan."""
        rw = [SECTIONS.get(s, s) for s, m in self.access.items() if m == "rw" and s not in ("home", "ai")]
        ro = [SECTIONS.get(s, s) for s, m in self.access.items() if m != "rw" and s not in ("home", "ai")]
        if not self.can_act:
            ro, rw = rw + ro, []
        return rw, ro

    def readonly(self) -> "Scope":
        """Shu rol, lekin faqat o'qiydi (rejali hisobot va kuzatuv: tasdiqlaydigan odam yo'q — yozuv bo'lmaydi)."""
        return Scope(user_id=self.user_id, username=self.username, role=self.role, access={**self.access, "ai": "ro"},
                     sql_write_allowed=self.sql_write_allowed, mcp=self.mcp)

    def signature(self) -> str:
        """Ruxsatlar imzosi — system matni va vositalar shunga bog'liq (o'zgarsa suhbat prefiksi ham o'zgaradi).
        MCP belgisi faqat yoqilganda qo'shiladi — qolgan hamma uchun imzo bayt-bayt avvalgidek."""
        return json.dumps([self.role, sorted(self.access.items())] + (["mcp"] if self.mcp else []), ensure_ascii=False)


def _walk(node, found: set[tuple[str, str]]) -> None:
    if isinstance(node, dict):
        name = node.get("Relation Name")
        if name:
            found.add((str(node.get("Schema") or "public"), str(name)))
        for value in node.values():
            if isinstance(value, (dict, list)):
                _walk(value, found)
    elif isinstance(node, list):
        for item in node:
            _walk(item, found)


async def plan_relations(session: AsyncSession, checked_sql: str) -> set[tuple[str, str]]:
    """So'rov haqiqatda qaysi jadvallarni o'qishini PostgreSQL rejasidan oladi (ko'rinishlar, CTE, ichki
    so'rovlar ochilgan holda). Hech narsa bajarilmaydi — faqat rejalashtiriladi, READ ONLY tranzaksiyada."""
    await session.rollback()
    try:
        conn = await session.connection()
        await conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        await conn.exec_driver_sql(f"SET LOCAL statement_timeout = {int(base.SQL_TIMEOUT_MS)}")
        res = await conn.exec_driver_sql("EXPLAIN (VERBOSE, FORMAT JSON) " + checked_sql)
        plan = res.scalar()
    finally:
        await session.rollback()
    if isinstance(plan, str):
        plan = json.loads(plan)
    found: set[tuple[str, str]] = set()
    _walk(plan, found)
    return found


async def authorize(session: AsyncSession, scope: Scope, sql: str) -> dict | None:
    """Rol doirasidagi O'QISH ruxsati: avval umumiy qo'riqchi (faqat o'qiydigan bitta buyruq), keyin — SUPERADMIN
    bo'lmasa — so'rov tegadigan har jadval foydalanuvchi ko'ra oladigan bo'limga tegishli ekani tekshiriladi.
    Ruxsat bo'lsa None, aks holda `{error, refused?}`."""
    try:
        checked = base.guard_sql(sql)
    except base.SqlRefused as e:
        return {"error": str(e), "refused": True}
    if not scope.superadmin:
        if checked.split(None, 1)[0].upper() not in _READ_HEADS:
            return {"error": "Sizning rolingizda faqat SELECT so'rovlari mumkin", "refused": True}
        scan = base._QUOTED_IDENT.sub('""', base._STRING.sub("''", checked))
        m = _SCOPED_FUNCS.search(scan) or _SCOPED_WORDS.search(scan)
        if m:
            return {"error": f"Taqiqlangan funksiya: {m.group(1)}", "refused": True}
        try:
            relations = await plan_relations(session, checked)
        except Exception as e:  # noqa: BLE001 — sintaksis xatosi va h.k.: model tuzatib qayta so'raydi
            return {"error": base._pg_error(e)}
        denied = sorted({name for schema, name in relations if schema != "public" or not scope.table_allowed(name)})
        if denied:
            return {"error": "Sizning rolingiz («%s») bu jadvallarni ko'ra olmaydi: %s" % (scope.role_label, ", ".join(denied)),
                    "refused": True, "denied_tables": denied}
    return None


async def scoped_select(session: AsyncSession, scope: Scope, sql: str) -> dict:
    """Rol doirasidagi O'QISH (modelga: ko'pi bilan `MAX_ROWS` qator, uzun kataklar qisqartirilgan)."""
    return await authorize(session, scope, sql) or await base.run_readonly(session, sql)


EXPORT_ROWS = 50_000
EXPORT_TIMEOUT_MS = 60_000


async def scoped_export(session: AsyncSession, scope: Scope, sql: str, max_rows: int = EXPORT_ROWS) -> dict:
    """Excel eksporti uchun o'sha so'rov, o'sha ruxsat tekshiruvi bilan — lekin to'liq: `max_rows` qatorgacha, kataklar
    qisqartirilmagan (turi saqlanadi). Maxfiy ustunlar (parol, token…) bu yerda ham yashiriladi. READ ONLY."""
    refused = await authorize(session, scope, sql)
    if refused:
        return refused
    checked = base.guard_sql(sql)
    await session.rollback()
    try:
        conn = await session.connection()
        await conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        await conn.exec_driver_sql(f"SET LOCAL statement_timeout = {int(EXPORT_TIMEOUT_MS)}")
        res = await conn.exec_driver_sql(checked)
        columns = [str(c) for c in res.keys()]
        raw = res.fetchmany(max_rows + 1) if res.returns_rows else []
    except Exception as e:  # noqa: BLE001
        return {"error": base._pg_error(e)}
    finally:
        await session.rollback()
    hidden = [i for i, c in enumerate(columns) if base.SENSITIVE.search(c)]
    rows = []
    for r in raw[:max_rows]:
        vals = list(r)
        for i in hidden:
            if vals[i] is not None:
                vals[i] = "***"
        rows.append(vals)
    return {"columns": columns, "rows": rows, "truncated": len(raw) > max_rows}
