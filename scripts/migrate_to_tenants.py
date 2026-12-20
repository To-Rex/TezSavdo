"""Eski yagona bazadan (MxSale) har kompaniyaga alohida bazaga ko'chirish.

    python scripts/migrate_to_tenants.py \
        --source   postgresql://postgres:toor@HOST:5432/MxSale \
        --control  postgresql://postgres:toor@HOST:5433/MXMarket \
        [--only 17,16] [--orphans-to 17] [--force] [--dry-run]

Nima qiladi (har kompaniya uchun):
  1. markaziy bazada tenant yozuvi + `company_<id>_db` bazasi + Alembic (config.tenancy);
  2. shu kompaniyaga tegishli qatorlarni ID'larini SAQLAB ko'chiradi:
     kompaniya, filiallar, foydalanuvchilar (+tokenlar), omborlar, kassalar,
     kategoriya/brend, tovarlar (+shtrix-kodlar, narxlar, slotlar), qoldiq va
     tarixi, mijozlar (+qarz), sotuvlar (+qatorlar, to'lovlar, tahrir tarixi),
     qaytarishlar, fiskal, markirovka, aksiyalar, 1C navbati/jurnali, qurilmalar,
     bildirishnomalar, joylashuvlar, ish sessiyalari, ilova versiyalari;
  3. ketma-ketliklarni (sequence) qayta o'rnatadi;
  4. SUPERADMIN (kompaniyasiz) foydalanuvchilarni markaziy `control_users` ga,
     har tenant foydalanuvchisini `user_index` ga, legacy tokenlarni `token_index` ga.

Tovar qaysi kompaniyaniki:
  - `products.company_id` bo'lsa — o'sha;
  - bo'lmasa — narxi/qoldig'i/sotuvi/aksiyasi/sloti bor har kompaniyaga (bir tovar
    bir nechta kompaniyada bo'lishi mumkin — har bazada o'z nusxasi);
  - hech kim ishlatmagan (yetim) tovarlar — `--orphans-to` kompaniyaga
    (standart: narxi eng ko'p kompaniya).

Manba bazaga hech narsa yozilmaydi. Tenant bazasi bo'sh bo'lmasa `--force`
bo'lmaguncha ko'chirilmaydi (`--force` avval jadvallarni tozalaydi).
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from datetime import datetime

import asyncpg

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)


STATS: list[str] = []


def _pg(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://")


# ---------- jadval → (manba filtri) ; {C} = kompaniya id, {P} = tovarlar CTE ----------
# Tartib FK bog'lanishlariga mos (avval otalar).
PLAN: list[tuple[str, str]] = [
    ("security_keys", "company_id = {C}"),
    ("branches", "company_id = {C}"),
    ("users", "id IN ({U})"),
    ("access_tokens", "user_id IN ({U})"),
    ("warehouses", "company_id = {C}"),
    ("cashboxes", "branch_id IN (SELECT id FROM branches WHERE company_id = {C})"),
    ("product_categories", "company_id = {C} OR company_id IS NULL"),
    ("product_brands", "company_id = {C} OR company_id IS NULL"),
    ("products", "id IN ({P})"),
    ("product_barcodes", "product_id IN ({P})"),
    ("prices", "product_id IN ({P}) AND (company_id = {C} OR company_id IS NULL)"),
    ("scale_slots", "company_id = {C}"),
    ("stocks", "warehouse_id IN (SELECT id FROM warehouses WHERE company_id = {C})"),
    ("stock_movements", "warehouse_id IN (SELECT id FROM warehouses WHERE company_id = {C})"),
    ("customers", "company_id = {C}"),
    ("customer_balances", "customer_id IN (SELECT id FROM customers WHERE company_id = {C})"),
    ("sales", "branch_id IN (SELECT id FROM branches WHERE company_id = {C}) OR cashier_id IN (SELECT id FROM users WHERE company_id = {C})"),
    ("sale_items", "sale_id IN ({S})"),
    ("payments", "sale_id IN ({S})"),
    ("sale_revisions", "sale_id IN ({S})"),
    ("customer_transactions", "customer_id IN (SELECT id FROM customers WHERE company_id = {C})"),
    ("sale_returns", "sale_id IN ({S})"),
    ("sale_return_items", "return_id IN (SELECT id FROM sale_returns WHERE sale_id IN ({S}))"),
    ("return_payments", "return_id IN (SELECT id FROM sale_returns WHERE sale_id IN ({S}))"),
    ("fiscal_receipts", "sale_id IN ({S})"),
    ("marking_codes", "sale_id IN ({S}) OR warehouse_id IN (SELECT id FROM warehouses WHERE company_id = {C}) OR product_id IN ({P})"),
    ("promotions", "company_id = {C}"),
    ("promotion_products", "promotion_id IN (SELECT id FROM promotions WHERE company_id = {C})"),
    ("sync_queue", "company_id = {C} OR (company_id IS NULL AND {C} = {ORPHANS})"),
    ("sync_logs", "company_id = {C} OR (company_id IS NULL AND {C} = {ORPHANS})"),
    ("devices", "user_id IN (SELECT id FROM users WHERE company_id = {C})"),
    ("notifications", "company_id = {C} OR company_id IS NULL"),
    ("notification_user_status", "user_id IN (SELECT id FROM users WHERE company_id = {C})"),
    ("locations", "user_id IN (SELECT id FROM users WHERE company_id = {C})"),
    ("working_sessions", "user_id IN (SELECT id FROM users WHERE company_id = {C})"),
    ("apps", "TRUE"),
    ("app_versions", "TRUE"),
    ("desktop_app_versions", "TRUE"),
]

SALES_SUBQ = ("SELECT id FROM sales WHERE branch_id IN (SELECT id FROM branches WHERE company_id = {C}) "
              "OR cashier_id IN (SELECT id FROM users WHERE company_id = {C})")

# Kompaniya foydalanuvchilari + kompaniyasiz (superadmin emas) → egasiz kompaniyaga
# + kompaniya filialiga biriktirilgan yoki uning sotuvlarini urgan foydalanuvchilar
# (masalan boshqa kompaniyada ro'yxatdan o'tgan, lekin shu filialda ishlaydigan kassir)
USERS_SUBQ = """
    SELECT id FROM users WHERE user_type <> 'SUPERADMIN' AND (
        company_id = {C}
        OR (company_id IS NULL AND {C} = {ORPHANS})
        OR branch_id IN (SELECT id FROM branches WHERE company_id = {C})
        OR id IN (SELECT cashier_id FROM sales WHERE branch_id IN (SELECT id FROM branches WHERE company_id = {C}))
    )
"""

# FK tozalagich: ustun → (jadval, bo'sh bo'lishi mumkinmi). Tenant bazasida
# ishora qilingan qator bo'lmasa: nullable → NULL, aks holda qator tashlanadi.
FK_COLUMNS = {
    "branch_id": ("branches", True), "warehouse_id": ("warehouses", True), "cashbox_id": ("cashboxes", True),
    "manager_id": ("users", True), "cashier_id": ("users", True), "user_id": ("users", False),
    "customer_id": ("customers", True), "category_id": ("product_categories", True),
    "brand_id": ("product_brands", True), "parent_id": ("product_categories", True),
    "product_id": ("products", False), "sale_id": ("sales", True), "return_id": ("sale_returns", False),
    "promotion_id": ("promotions", False), "notification_id": ("notifications", False),
    "device_id": ("devices", True), "app_id": ("apps", False),
}
# Bu jadvallarda FK NOT NULL bo'lgan ustunlar (tozalagich qatorni tashlaydi)
NOT_NULL_FK = {
    ("customer_transactions", "customer_id"), ("customer_balances", "customer_id"), ("sale_items", "sale_id"),
    ("payments", "sale_id"), ("sale_revisions", "sale_id"), ("sale_returns", "sale_id"), ("fiscal_receipts", "sale_id"),
    ("stocks", "warehouse_id"), ("stock_movements", "warehouse_id"), ("prices", "product_id"), ("scale_slots", "product_id"),
    ("product_barcodes", "product_id"), ("cashboxes", "branch_id"), ("access_tokens", "user_id"),
}

PRODUCTS_SUBQ = """
    SELECT id FROM products WHERE company_id = {C}
    UNION SELECT product_id FROM prices WHERE company_id = {C}
    UNION SELECT product_id FROM stocks WHERE warehouse_id IN (SELECT id FROM warehouses WHERE company_id = {C})
    UNION SELECT product_id FROM stock_movements WHERE warehouse_id IN (SELECT id FROM warehouses WHERE company_id = {C})
    UNION SELECT si.product_id FROM sale_items si WHERE si.sale_id IN ({S})
    UNION SELECT pp.product_id FROM promotion_products pp WHERE pp.promotion_id IN (SELECT id FROM promotions WHERE company_id = {C})
    UNION SELECT product_id FROM scale_slots WHERE company_id = {C}
    UNION SELECT product_id FROM prices WHERE company_id IS NULL
"""
ORPHAN_PRODUCTS_SUBQ = """
    SELECT id FROM products WHERE company_id IS NULL
      AND id NOT IN (SELECT product_id FROM prices WHERE company_id IS NOT NULL)
      AND id NOT IN (SELECT product_id FROM stocks)
      AND id NOT IN (SELECT product_id FROM stock_movements)
      AND id NOT IN (SELECT product_id FROM sale_items)
      AND id NOT IN (SELECT product_id FROM promotion_products)
      AND id NOT IN (SELECT product_id FROM scale_slots)
"""


async def columns(conn: asyncpg.Connection, table: str) -> list[str]:
    rows = await conn.fetch(
        "SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name=$1 ORDER BY ordinal_position",
        table)
    return [r[0] for r in rows]


async def table_exists(conn: asyncpg.Connection, table: str) -> bool:
    return bool(await conn.fetchval(
        "SELECT 1 FROM information_schema.tables WHERE table_schema='public' AND table_name=$1", table))


async def copy_table(src: asyncpg.Connection, dst: asyncpg.Connection, table: str, where: str, dry: bool, company_id: int | None = None) -> int:
    if not await table_exists(src, table) or not await table_exists(dst, table):
        return -1
    scols = await columns(src, table)
    dcols = set(await columns(dst, table))
    cols = [c for c in scols if c in dcols]
    if "company_id" in cols and table in ("prices", "product_categories", "product_brands", "notifications"):
        pass
    rows = await src.fetch(f'SELECT {", ".join(cols)} FROM "{table}" WHERE {where}')
    if dry or not rows:
        return len(rows)
    # FK tozalash: tenant bazasida yo'q yozuvga ishora qilgan ustunlar
    id_sets: dict[str, set] = {}
    fk_cols = [c for c in cols if c in FK_COLUMNS and not (table == "users" and c == "user_id")]
    for c in fk_cols:
        ref = FK_COLUMNS[c][0]
        if ref == table:
            continue  # o'z-o'ziga ishora (parent_id, manager_id) — quyida alohida
        if ref not in id_sets and await table_exists(dst, ref):
            id_sets[ref] = {r[0] for r in await dst.fetch(f'SELECT id FROM "{ref}"')}
    own_ids = {r["id"] for r in rows} if "id" in cols else set()
    records, nulled, dropped, rehomed = [], 0, 0, 0
    origin: list = []   # har qator manbada qaysi kompaniyaniki edi (dedup uchun)
    for r in rows:
        vals = dict(r)
        drop = False
        orig_company = vals.get("company_id")
        # Tenant bazasida faqat bitta kompaniya bor: boshqa kompaniya id si bilan
        # kelgan qator (masalan shu filialda ishlaydigan chet kassir, umumiy tovar)
        # shu kompaniyaniki bo'ladi
        if company_id is not None and "company_id" in vals and vals["company_id"] not in (None, company_id) and table != "companies":
            vals["company_id"] = company_id
            rehomed += 1
        for c in fk_cols:
            ref, nullable = FK_COLUMNS[c]
            v = vals.get(c)
            if v is None:
                continue
            present = (v in own_ids) if ref == table else (v in id_sets.get(ref, set()))
            if present:
                continue
            if (table, c) in NOT_NULL_FK or not nullable:
                drop = True
                break
            vals[c] = None
            nulled += 1
        if drop:
            dropped += 1
            continue
        records.append(tuple(vals[c] for c in cols))
        origin.append(orig_company)
    if table == "users":
        # Tenant sxemasida username, email, user_1c_login unikal; eski bazada
        # user_1c_login unikal bo'lmagan. Ikki foydalanuvchi bir xil 1C login
        # bilan kelsa — shu kompaniyaniki saqlaydi, boshqasiniki NULL bo'ladi.
        # Avval ASLIDA shu kompaniyaniki bo'lgan foydalanuvchilar — unikal
        # qiymat (1C login) ularda qoladi
        order = sorted(range(len(records)), key=lambda i: 0 if origin[i] == company_id else 1)
        records = [records[i] for i in order]
        for ucol, action in (("username", "drop"), ("email", "null"), ("user_1c_login", "null")):
            if ucol not in cols:
                continue
            idx = cols.index(ucol)
            seen: set = set()
            kept = []
            for t in records:
                v = t[idx]
                if v is not None and v in seen:
                    if action == "drop":
                        dropped += 1
                        STATS.append(f"users: '{v}' takror — qator tashlandi")
                        continue
                    t = t[:idx] + (None,) + t[idx + 1:]
                    STATS.append(f"users: {ucol}='{v}' takror — bu kompaniya foydalanuvchisida saqlandi, boshqasida NULL")
                elif v is not None:
                    seen.add(v)
                kept.append(t)
            records = kept
    if records:
        await dst.copy_records_to_table(table, records=records, columns=cols)
    if nulled or dropped or rehomed:
        STATS.append(f"{table}: {nulled} ta chet ishora NULL qilindi, {dropped} ta qator tashlandi, {rehomed} ta qator shu kompaniyaga o'tkazildi")
    return len(records)


async def reset_sequences(dst: asyncpg.Connection) -> None:
    tables = [r[0] for r in await dst.fetch(
        "SELECT table_name FROM information_schema.columns WHERE table_schema='public' AND column_name='id' "
        "AND column_default LIKE 'nextval%'")]
    for t in tables:
        await dst.execute(
            f"SELECT setval(pg_get_serial_sequence('{t}','id'), GREATEST(COALESCE((SELECT max(id) FROM \"{t}\"), 0), 1), "
            f"(SELECT max(id) FROM \"{t}\") IS NOT NULL)")


async def tenant_is_empty(dst: asyncpg.Connection) -> bool:
    for t in ("users", "products", "sales", "branches"):
        if await table_exists(dst, t) and await dst.fetchval(f'SELECT count(*) FROM "{t}"'):
            return False
    return True


async def truncate_tenant(dst: asyncpg.Connection) -> None:
    tables = [t for t, _ in reversed(PLAN)]
    existing = [t for t in tables if await table_exists(dst, t)]
    if existing:
        await dst.execute("TRUNCATE " + ", ".join(f'"{t}"' for t in existing) + " RESTART IDENTITY CASCADE")


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    ap.add_argument("--control", required=True)
    ap.add_argument("--only", default="", help="faqat shu kompaniya id lari (vergul bilan)")
    ap.add_argument("--orphans-to", type=int, default=0, help="egasiz tovar/log qaysi kompaniyaga")
    ap.add_argument("--force", action="store_true", help="tenant bazasi bo'sh bo'lmasa — tozalab ko'chirish")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    os.environ["CONTROL_DATABASE_URL"] = args.control if "+asyncpg" in args.control else args.control.replace("postgresql://", "postgresql+asyncpg://")
    os.environ["DATABASE_URL"] = os.environ["CONTROL_DATABASE_URL"]
    from config import tenancy
    from config.database import SCALE_INDEXES

    src = await asyncpg.connect(_pg(args.source))
    companies = await src.fetch("SELECT id, name, inn, base_url, asl_belgi_token, created_at FROM companies ORDER BY id")
    only = {int(x) for x in args.only.split(",") if x.strip()}
    if only:
        companies = [c for c in companies if c["id"] in only]
    if not companies:
        print("kompaniya topilmadi"); return 1

    orphans_to = args.orphans_to
    if not orphans_to:
        orphans_to = await src.fetchval(
            "SELECT company_id FROM prices WHERE company_id IS NOT NULL GROUP BY company_id ORDER BY count(*) DESC LIMIT 1") or companies[0]["id"]
    print(f"manba: {args.source.split('@')[-1]} | markaziy: {args.control.split('@')[-1]} | egasiz yozuvlar → {orphans_to}")
    total_orphans = await src.fetchval(f"SELECT count(*) FROM ({ORPHAN_PRODUCTS_SUBQ}) o")
    print(f"egasiz tovarlar: {total_orphans} (→ kompaniya {orphans_to})")

    await tenancy.ensure_control_schema()

    # ---- SUPERADMIN → control_users ----
    sas = await src.fetch("SELECT id, username, email, password, first_name, last_name, user_status, created_at FROM users WHERE user_type = 'SUPERADMIN'")
    async with tenancy.control_session() as s:
        from sqlalchemy import select
        for u in sas:
            exists = (await s.execute(select(tenancy.ControlUser).where(tenancy.ControlUser.username == u["username"]))).scalar_one_or_none()
            if exists is None and not args.dry_run:
                s.add(tenancy.ControlUser(username=u["username"], email=u["email"], password=u["password"],
                                          first_name=u["first_name"], last_name=u["last_name"],
                                          user_status=u["user_status"] or "ACTIVE", created_at=u["created_at"] or datetime.now()))
        await s.commit()
    print(f"SUPERADMIN → markaziy: {len(sas)} ta ({', '.join(u['username'] for u in sas)})")

    for c in companies:
        cid = c["id"]
        print(f"\n=== kompaniya {cid} «{c['name']}» ===")
        tenant = await tenancy.get_tenant(cid)
        if tenant is None:
            if args.dry_run:
                print("  tenant yaratiladi (dry-run)")
                tenant = tenancy.Tenant(id=cid, name=c["name"], db_name=tenancy.tenant_db_name(cid))
            else:
                tenant = await tenancy.create_tenant(c["name"], tenant_id=cid, scale_indexes=SCALE_INDEXES)
                print(f"  tenant yaratildi → {tenant.db_name}")
        else:
            if not args.dry_run:
                await tenancy.ensure_tenant_database(tenant, SCALE_INDEXES)
            print(f"  tenant bor → {tenant.db_name}")
        if args.dry_run:
            dst = None
        else:
            dst = await asyncpg.connect(_pg(tenant.url))
            if not await tenant_is_empty(dst):
                if not args.force:
                    print("  !!! baza bo'sh emas — o'tkazib yuborildi (--force bilan tozalab ko'chiriladi)")
                    await dst.close()
                    continue
                await truncate_tenant(dst)
                print("  baza tozalandi (--force)")

        prod_subq = PRODUCTS_SUBQ.format(C=cid, S=SALES_SUBQ.format(C=cid))
        if cid == orphans_to:
            prod_subq += f" UNION {ORPHAN_PRODUCTS_SUBQ}"
        ctx = {"C": cid, "P": prod_subq, "S": SALES_SUBQ.format(C=cid), "ORPHANS": orphans_to,
               "U": USERS_SUBQ.format(C=cid, ORPHANS=orphans_to)}
        STATS.clear()

        # kompaniya qatori: tenant bazasidagi qatorni manbadagi ma'lumot bilan to'ldiramiz
        if dst is not None:
            await dst.execute(
                "INSERT INTO companies (id, name, inn, base_url, asl_belgi_token, created_at) VALUES ($1,$2,$3,$4,$5,$6) "
                "ON CONFLICT (id) DO UPDATE SET name=EXCLUDED.name, inn=EXCLUDED.inn, base_url=EXCLUDED.base_url, "
                "asl_belgi_token=EXCLUDED.asl_belgi_token, created_at=EXCLUDED.created_at",
                cid, c["name"], c["inn"], c["base_url"] or "", c["asl_belgi_token"] or "", c["created_at"] or datetime.now())

        for table, where in PLAN:
            w = where.format(**ctx)
            if dst is None:
                if not await table_exists(src, table):
                    continue
                n = await src.fetchval(f'SELECT count(*) FROM "{table}" WHERE {w}')
            else:
                n = await copy_table(src, dst, table, w, False, cid)
            if n == -1:
                print(f"  - {table:24s} (jadval yo'q, o'tkazildi)")
            elif n:
                print(f"  + {table:24s} {n}")

        if dst is not None:
            # global (kompaniyasiz) narx qatorlari shu kompaniyaniki bo'ladi
            await dst.execute("UPDATE prices SET company_id = $1 WHERE company_id IS NULL", cid)
            await dst.execute("UPDATE products SET company_id = $1 WHERE company_id IS NULL", cid)
            await dst.execute("UPDATE product_categories SET company_id = $1 WHERE company_id IS NULL", cid)
            await dst.execute("UPDATE product_brands SET company_id = $1 WHERE company_id IS NULL", cid)
            await dst.execute("UPDATE users SET company_id = $1 WHERE company_id IS NULL", cid)
            await dst.execute("UPDATE sync_queue SET company_id = $1 WHERE company_id IS NULL", cid)
            await dst.execute("UPDATE sync_logs SET company_id = $1 WHERE company_id IS NULL", cid)
            await reset_sequences(dst)
            # markaziy indekslar: login → tenant, legacy token → tenant
            users = await dst.fetch("SELECT id, username, email FROM users")
            for u in users:
                await tenancy.index_user(u["username"], u["email"], cid, u["id"])
            toks = await dst.fetch("SELECT access_token, user_id, expires_in FROM access_tokens")
            for t in toks:
                await tenancy.index_token(t["access_token"], cid, t["user_id"], t["expires_in"])
            print(f"  indeks: {len(users)} foydalanuvchi, {len(toks)} legacy token")
            for line in STATS:
                print(f"  ! {line}")
            await dst.close()

    await src.close()
    await tenancy.dispose_all()
    print("\nTAYYOR" if not args.dry_run else "\nDRY-RUN tugadi (hech narsa yozilmadi)")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
