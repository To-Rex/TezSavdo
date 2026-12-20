"""Bilim xaritasi: ma'lumotlar tuzilishining ixcham grafi — yordamchi har savolda tuzilmani qaytadan o'rganmasin.

Ilgari har yangi savolda model avval `list_tables`, keyin bir necha `describe_table` chaqirardi — har chaqiruv butun
suhbatni provayderga qayta yuboradi (token va vaqt). Endi shu foydalanuvchi KO'RA OLADIGAN jadvallar, ularning
ustunlari, turlari, enum qiymatlari va bog'lanishlari (tashqi kalitlar — graf qirralari) system matniga oldindan
qo'shiladi: model birinchi qadamdayoq to'g'ri so'rov yozadi. Xarita:

  * modellardan (SQLAlchemy metadata) yig'iladi — bazaga so'rov yo'q, natija jarayon davomida keshlanadi;
  * rolga qarab: faqat `scope.table_allowed` jadvallar (boshqa rol tuzilmasi modelga umuman berilmaydi);
  * BARQAROR: qatorlar soni, sana kabi o'zgaruvchan narsa yo'q, tartib qat'iy — provayder keshi (prompt caching)
    aynan shu matn ustida ishlaydi; matn o'zgarsa kesh ham, Claude fikrlash bloklari ham yangidan boshlanadi;
  * ixcham: har jadvaldagi umumiy ustunlar (id, created_at, updated_at, deleted_at) bir marta aytiladi, matn turi
    yozilmaydi, maxfiy ustunlar (parol, token…) kiritilmaydi; hajm `MAX_CHARS` dan oshsa oxirgi bo'limlar faqat
    jadval nomi bilan qoladi (ustunlari — `describe_table` orqali).

Xaritada yo'q jadvallar uchun `list_tables` / `describe_table` vositalari o'z joyida. Xarita modelga ketadi,
foydalanuvchiga ko'rsatilmaydi (ichki tuzilish maxfiy — `agent.SECRECY_*`).

API xaritasi (`api_map`) — xuddi shu g'oya integratsiya savollari uchun (1C dasturchisi): 1C → TezSavdo hujjat turlari
(`entity_type`), integratsiyaga tegishli endpointlar va qo'llanmalar ro'yxati. Model qidirib o'tirmasdan kerakli tur
yoki manzil hujjatini to'g'ridan-to'g'ri ochadi (`get_1c_entity`, `get_endpoint`, `read_guide`). «API hujjatlari»
bo'limini ko'ra oladigan rollarga beriladi; ilovaning API katalogidan yig'iladi (deploy davomida o'zgarmaydi).
"""
from __future__ import annotations

from pathlib import Path

from apps.ai_chat.scope import KITCHEN_PREFIX, Scope, section_of_table
from apps.retail_admin import ai_assistant as base
from apps.retail_admin.di import SECTIONS

MAX_CHARS = 30_000            # xaritaning eng katta hajmi (~8 ming token) — to'liq ruxsatli rol uchun
ENUM_VALUES = 14              # shundan ko'p qiymatli enum qisqartiriladi
COMMON = ("id", "created_at", "updated_at", "deleted_at")

# Bo'limlar tartibi: eng ko'p so'raladiganlar birinchi (hajm chegarasida oxirgilari qisqaradi)
SECTION_ORDER = ("sales", "returns", "products", "catalog", "warehouses", "customers", "cashboxes", "stations", "promotions",
                 "cashback", "cart-removals", "branches", "users", "companies", "sync", "analysis", "fiscal", "marking",
                 "sessions", "devices", "notifications", "banners", "apps", "kitchen")

# Hisob-kitob qoidalari — kod bilan tekshirilgan (apps/sale, apps/customer/debt.py, admin hisobotlari)
# (kerakli jadval — rol uni ko'rmasa qoida ham berilmaydi; None — hammaga, matn)
RULES: tuple[tuple[str | None, str], ...] = (
    (None, "O'chirilgan yozuv: deleted_at IS NOT NULL — hisobotga kirmaydi (har jadvalda deleted_at IS NULL shartini qo'y)."),
    ("sales", "Sotuv sanasi: COALESCE(sales.sold_at, sales.created_at). Sotuv hisobotiga bekor qilinganlar kirmaydi: "
              "sales.status <> 'CANCELLED'. Sotuv tarkibi — sale_items, to'lov turlari — payments (ikkalasi sale_id orqali)."),
    ("sale_returns", "Qaytarish: faqat faollari — sale_returns.status <> 'CANCELLED'."),
    ("sales", "Qarz muddati: sales.debt_due_date (qarzga sotuvda kassir kiritadi), kassir izohi — sales.comment. Mijoz "
              "to'lovi avval eng ESKI qarzni yopadi (FIFO), shuning uchun «muddati o'tgan qarz» — debt_due_date < bugun va shu "
              "chekning qarzi hali yopilmagan; aniq ro'yxat admin «Qarz muddatlari» sahifasida."),
    ("customers", "Mijoz qarzi: customers.balance manfiy bo'lsa mijoz qarzdor; qarz summasi = GREATEST(-balance, 0)."),
    ("supplier_documents", "Ta'minotchi — customers.is_supplier = true bo'lgan mijoz; balansi musbat bo'lsa KOMPANIYA unga "
                           "qarzdor. Ta'minotchi hujjatlari — supplier_documents (kind: RECEIPT — kirim, RETURN — "
                           "ta'minotchiga qaytarish, PAYMENT — to'lov; document_id, customer_id, total_amount, currency, "
                           "comment, document_date; amount — balansga ta'siri, musbat = qarz oshgan; bekor qilingani "
                           "deleted_at IS NOT NULL). Kirim partiyasi shu hujjatga stock_lots.document_id orqali bog'lanadi."),
    ("currency_rates", "Valyuta kursi: currency_rates (rate — 1 birlik valyuta necha so'm; branch_id bo'sh — kompaniyaning "
                       "hamma filialiga; amaldagisi — valid_from <= hozir bo'lgan eng yangisi). source: 1C, ADMIN — qo'lda, "
                       "CBU — Markaziy bankdan yuklangan. Valyutada savdo filialda: branches.currency_sale_enabled "
                       "(kompaniya tanlovi — companies.currency_sale_enabled, yangi filial shu holatda ochiladi)."),
    ("stocks", "Ombor qoldig'i: stocks.quantity (tovar × ombor); tovar bo'yicha jami — SUM(quantity) GROUP BY product_id."),
    ("products", "Tovar tavsiflari (height_mm, width_mm, depth_mm, weight_g, volume_ml, color/color_code/colors, "
                 "material, metal, has_warranty/warranty_months, country_of_origin, model, packaging, gender, season, "
                 "care_instructions …) — IXTIYORIY maydonlar (`products` ustunlari); 1C `PRODUCT` ularni `specs` "
                 "obyekti yoki yassi kalitlar bilan yuboradi — kelmagan kalit o'zgarmaydi, yaroqsiz qiymat `errors[]` "
                 "ga tushadi (tovar baribir saqlanadi). Katalog javobida `brand_name`, `highlights`, bitta tovarda "
                 "`specs` bor; rasm ↔ rang bog'lanishi — `image_colors`, o'zi yaratilgan ranglar HEX'i — `color_swatches`. "
                 "Modellar (2026-12-12): products.models JSONB — bitta tovarning bir nechta modeli (code, name, barcode, "
                 "stock [ko'rsatish uchun], colors, image_ids, description, description_html, specs — tovar tavsiflarining "
                 "ustidan); tovar darajasida description / description_html (xavfsiz HTML). Mavjud bo'lmasa — avvalgidek."),
    ("product_bundle_items", "To'plam (sovg'a to'plami): products.is_bundle = true — tovar ichida boshqa tovarlar "
                             "(product_bundle_items: bundle_id — to'plam, product_id — ichidagi tovar, quantity — BITTA "
                             "to'plamdagi miqdor, mode). To'plamlar soni — to'plamning o'z stocks.quantity si. mode = 'SUBTRACT' "
                             "tovar BAND: band = shu ombordagi to'plamlar soni × quantity; kassa ko'radigan qoldiq = "
                             "stocks.quantity − band. Sotuvda to'plam BITTA qator (sale_items.bundle IS NOT NULL) — ichidagi "
                             "tovarlar o'z sotuv hisobotiga kirmaydi."),
    ("sales", "Valyutada savdo: sales.total_amount, sale_items.amount va payments.amount HAR DOIM so'mda — hisobotlar shulardan. "
              "Valyutadagi sotuvda sales.currency <> 'UZS', asl summa sales.total_amount_cur, kurs sales.currency_rate; to'lov "
              "qatorining o'z valyutasi payments.currency / amount_cur; payments.is_change — boshqa valyutada berilgan qaytim "
              "(manfiy). Har xil valyutadagi *_cur summalarni bir-biriga qo'shma."),
    ("customers", "Valyutadagi qarz: customer_balances (customer_id, currency, amount) — manfiy bo'lsa shu valyutada qarzdor; "
                  "customers.balance faqat so'mdagi balans."),
    ("prices", "Narx: prices.price HAR DOIM so'mda (prices.currency — uning valyutasi, UZS). Narx dollar / yevro … da "
               "yuklangan bo'lsa asl qiymati prices.price_cur, valyutasi prices.price_currency, o'girilgan kurs "
               "prices.currency_rate (so'mdagi narxda NULL); valyutadagi narxlar — price_currency IS NOT NULL."),
    (None, "Pul — so'mda; filial bo'yicha kesim — branch_id."),
)

_TYPES = {"Integer": "int", "BigInteger": "int", "SmallInteger": "int", "Numeric": "num", "Float": "num", "Boolean": "bool",
          "DateTime": "ts", "Date": "date", "Time": "time", "JSONB": "json", "JSON": "json", "LargeBinary": "bin", "ARRAY": "array"}

_cache: dict[str, str] = {}
_api_cache: dict[tuple, str] = {}

# Integratsiya (1C) uchun asosiy bo'limlar — endpointlari xaritaga to'liq kiradi; qolgan bo'limlar faqat nomi bilan
API_CORE = ("sync", "branch-data", "1c-bridge", "stock-analysis", "label-requests", "cashback", "suppliers")
API_PURPOSE = 80              # endpoint vazifasi shuncha belgigacha


def _column(col) -> str | None:
    """Bitta ustun ixcham ko'rinishda: `nom`, `nom tur`, `nom→jadval`, `nom(A|B|C)`."""
    name = col.name
    if name in COMMON or base.SENSITIVE.search(name):
        return None
    target = next(iter(col.foreign_keys), None)
    if target is not None:
        return f"{name}→{target.column.table.name}"
    values = getattr(col.type, "enums", None)
    if values:
        shown = "|".join(str(v) for v in values[:ENUM_VALUES]) + ("|…" if len(values) > ENUM_VALUES else "")
        return f"{name}({shown})"
    kind = _TYPES.get(type(col.type).__name__, "")
    return f"{name} {kind}" if kind else name


def _tables() -> dict:
    import apps  # noqa: F401 — hamma modellar metadata'da
    from apps.base.models import Base

    return Base.metadata.tables


def _visible(scope: Scope) -> dict[str, list[str]]:
    """Bo'lim → shu foydalanuvchi ko'ra oladigan jadvallar (nomi bo'yicha tartiblangan)."""
    out: dict[str, list[str]] = {}
    for name in sorted(_tables()):
        section = section_of_table(name)
        if section is None or not scope.table_allowed(name):
            continue                                  # bo'limga bog'lanmagan (tizim) jadvallar xaritaga kirmaydi
        out.setdefault(section, []).append(name)
    return out


def schema_map(scope: Scope) -> str:
    """Shu rol uchun bilim xaritasi (matn). Bir xil ruxsatlar — bir xil matn (bayt-bayt): kesh shunga tayanadi."""
    key = scope.signature()
    if key in _cache:
        return _cache[key]
    tables, visible = _tables(), _visible(scope)
    order = [s for s in SECTION_ORDER if s in visible] + sorted(s for s in visible if s not in SECTION_ORDER)
    head = ("BILIM XARITASI — sen ko'ra oladigan ma'lumotlar tuzilishi (tayyor; uni qayta so'rama)\n"
            "Har jadvalda yana: id, created_at ts, updated_at ts, deleted_at ts. Yozuv: «ustun tur» (tur yozilmagan — matn), "
            "«ustun→jadval» — o'sha jadvalning id siga bog'lanish, «ustun(A|B)» — mumkin bo'lgan qiymatlar.")
    parts, used, brief = [head], len(head), []
    for section in order:
        lines = []
        for name in visible[section]:
            cols = [c for c in (_column(col) for col in tables[name].columns) if c]
            lines.append(f"{name}: " + ", ".join(cols))
        block = f"[{SECTIONS.get(section, section)}]\n" + "\n".join(lines)
        # Oshxona jadvallari ko'p va faqat oshxona kompaniyalarida kerak — ular doim qisqa ko'rinishda
        if section == "kitchen" or used + len(block) > MAX_CHARS:
            brief.append(f"[{SECTIONS.get(section, section)}] " + ", ".join(visible[section]))
            continue
        parts.append(block)
        used += len(block) + 2
    if brief:
        parts.append("Quyidagi jadvallarning ustunlari xaritada yo'q — kerak bo'lsa describe_table bilan ol:\n" + "\n".join(brief))
    seen = {name for names in visible.values() for name in names}
    parts.append("HISOB QOIDALARI\n" + "\n".join("- " + text for table, text in RULES if table is None or table in seen))
    text = "\n\n".join(parts) if visible else ""
    _cache[key] = text
    return text


def stats(scope: Scope) -> dict:
    """Xarita hajmi (tekshiruv va testlar uchun)."""
    text = schema_map(scope)
    return {"chars": len(text), "tables": sum(len(v) for v in _visible(scope).values()), "kitchen_brief": KITCHEN_PREFIX in text}


def api_map(app) -> str:
    """API xaritasi (matn): 1C hujjat turlari, integratsiya endpointlari, qolgan bo'limlar va qo'llanmalar.
    Reaktiv: katalog imzosi (OpenAPI + yashirin routelar + 1C hujjatlari) yoki qo'llanmalar o'zgarsa qayta yig'iladi."""
    if app is None:
        return ""
    from apps.retail_admin import api_docs as apidocs
    from apps.retail_admin import api_docs_1c as docs_1c

    try:
        cat = apidocs.catalog_for(app)
    except Exception:  # noqa: BLE001 — katalog yig'ilmasa suhbat xaritasiz ishlaydi
        return ""
    def _guide_sig(slug: str, file: str) -> tuple:
        p = apidocs.DOCS_DIR / file
        try:
            st = p.stat()
            return (slug, file, st.st_mtime_ns, st.st_size)
        except OSError:
            return (slug, file, 0, -1)

    guides_key = tuple(_guide_sig(slug, file) for slug, file in apidocs.GUIDES)
    key = (id(app), cat.signature, guides_key)
    if key in _api_cache:
        return _api_cache[key]
    parts = ["API XARITASI — butun backend API (aniq maydon/misol — get_endpoint/get_1c_entity; o'zgarishlar — api_changes())"]
    parts.append(f"Registr: {cat.op_count} endpoint ({cat.hidden_count} yopiq/ichki), {len(docs_1c.ENTITIES)} 1C turi, "
                 f"{len(guides_key)} qo'llanma — joriy kod bilan sinxron; yopiq API larni ham qidiruv topadi.")
    types = [f"{e.code} — {e.title} [{'/'.join(e.method_list)}]" for e in docs_1c.BY_CODE.values()]
    parts.append("1C → TezSavdo: POST /api/v1/sync/from-1c, tanada entity_type. Turlar (get_1c_entity(code) — kalitlar va misol):\n"
                 + "\n".join(types))
    parts.append("PRODUCT: tovar tavsiflari — `specs` yoki yassi (`height_mm`, `warranty_months`, `color` …) — ixtiyoriy; "
                 "kelmagan kalit o'zgarmaydi. To'liq — `get_1c_entity('PRODUCT')`.")
    parts.append("STOCK/SUPPLIER_RETURN: sarlavha `items`dan tashqarida — `document`/`documents` (`document_id`, "
                 "`supplier_external_id`, `total_amount`, `comment`, `document_date`, `currency`); qatorda "
                 "`amount`/`line_total`/`total_amount` — QATOR SUMMASI; eski usul o'zgarmagan; boshqa turga 400. "
                 "Misol — `get_1c_entity('STOCK')`.")
    core, rest = [], []
    for slug, c in cat.by_slug.items():
        if slug in API_CORE:
            core.append((API_CORE.index(slug), f"[{c.title}]\n" + "\n".join(
                f"{o.method} {o.path} — {' '.join(o.purpose.split())[:API_PURPOSE]}" for o in c.ops)))
        else:
            rest.append(f"{slug} — {c.title} ({len(c.ops)})")
    parts.append("Integratsiya endpointlari (get_endpoint(method, path) — parametrlar, tana, javob):\n\n"
                 + "\n\n".join(block for _i, block in sorted(core)))
    parts.append("Boshqa API bo'limlari: kalit — nomi (endpointlar soni). Bo'limning hamma endpointlari — list_api_section(kalit), "
                 "so'z bo'yicha qidirish — search_api:\n" + "\n".join(rest))
    guides = [f"{slug} — {apidocs._guide_title(apidocs.DOCS_DIR / name)}" for slug, name in apidocs.GUIDES
              if (apidocs.DOCS_DIR / name).exists()]
    parts.append("Qo'llanmalar (read_guide(slug, query)):\n" + "\n".join(guides))
    text = "\n\n".join(parts)
    _api_cache.clear()
    _api_cache[key] = text
    return text


_RECENT_CACHE: dict[str, tuple[tuple[int, int], str]] = {}
AI_KNOWLEDGE_PATH = Path(__file__).resolve().parents[2] / "docs" / "AI_KNOWLEDGE.md"


def recent_notes(max_chars: int = 4000, app=None) -> str:
    """`docs/AI_KNOWLEDGE.md` — so'nggi o'zgarishlar + avtomatik API o'zgarishlari (reaktiv).

    Tizim matniga qo'shiladi (barqaror: fayl va API registri o'zgarmaguncha matn o'zgarmaydi — provayder keshi
    buzilmaydi). `app` berilsa `api_watch.changes_text` ham qo'shiladi: kodda API o'zgargan bo'lsa (yoki hujjatda
    kamchilik bo'lsa) AI shu yerda xabar oladi. Fayl yo'q bo'lsa ham avtomatik ogohlantirish qoladi.
    To'liq nusxa — `read_guide("updates")`.
    """
    path = AI_KNOWLEDGE_PATH
    base = ""
    try:
        st = path.stat()
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        sig = None
    if sig is not None:
        cached = _RECENT_CACHE.get("notes")
        if cached and cached[0] == sig:
            base = cached[1]
        else:
            try:
                body = path.read_text("utf-8").strip()
            except OSError:
                body = ""
            if len(body) > max_chars:
                cut = body.rfind("\n", 0, max_chars)
                body = body[: cut if cut > 0 else max_chars].rstrip() + "\n…"
            base = "SO'NGGI O'ZGARISHLAR (MX Agent bilishi kerak; to'liq — read_guide(\"updates\"))\n" + body
            _RECENT_CACHE["notes"] = (sig, base)
    auto = ""
    if app is not None:
        try:
            from apps.ai_chat import api_watch

            auto = api_watch.changes_text(app)
        except Exception:  # noqa: BLE001 — registr yig'ilmasa suhbat baribir ishlasin
            auto = ""
    if base and auto:
        return base + "\n\n" + auto
    return base or auto
