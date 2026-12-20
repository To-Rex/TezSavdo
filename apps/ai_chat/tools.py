"""AI chat vositalari: yordamchi nima qila olishi — foydalanuvchining roliga qarab.

Har vosita `Scope` orqali tekshiriladi va modelga faqat shu foydalanuvchi ishlata oladigan vositalar ko'rsatiladi
(`specs`). O'qiydigan vositalar darhol bajariladi; yozadiganlar (`admin_action`, `run_sql_write`) hech narsa
bajarmaydi — tasdiq kutadigan amal (`Outcome.pending`) qaytaradi, uni foydalanuvchi tasdiqlagach `run_pending`
bajaradi.

  O'qish:  list_tables, describe_table, run_sql (rol doirasida), search_api / get_endpoint / get_1c_entity /
           read_guide (API hujjatlari bo'limi bor rollar — hamma qo'llanma; qolganlar — `api_docs.PUBLIC_GUIDES`), api_logs / api_log_entry (faqat SUPERADMIN — API loglari
           sahifasi kabi), system_health (Tizim holati bo'limi), list_admin_actions.
  Ko'rsatish: show_chart (javobga diagramma — `charts.py`; baza yoki tizimga tegmaydi), export_excel (Excel fayl —
           FAQAT foydalanuvchi so'raganda; suhbatda yuklab olish kartasi chiqadi, fayl bosilganda yig'iladi).
  Yozish:  admin_action (panel amali, foydalanuvchi nomidan), run_sql_write (faqat SUPERADMIN).
  MCP:     mcp_connections / mcp_create / mcp_revoke — faqat markaziy superadmin va `may(user, "mcp")` (`Scope.mcp`,
           docs/MCP.md). Yaratilgan kalit modelga ham, bazaga ham tushmaydi: `run_pending` natijasining `_once` qismi
           `agent._settle` da ajratilib FAQAT foydalanuvchi kartasiga (bir marta) beriladi.
  Xotira:  remember / forget / recall — foydalanuvchining SHAXSIY eslatmalari (`learning.py`): faqat o'rganish yoqilgan
           oddiy suhbatda (`Ctx.learning`; rejali hisobot va kuzatuvda yo'q), faqat egasining o'z xotirasiga yozadi —
           biznes ma'lumotiga tegmaydi va ruxsat bermaydi; har yozuv suhbatda kartada ko'rinadi (bekor qilish tugmasi bilan).

Maxfiylik rejimi yoqilgan bo'lsa (`Ctx.mask`, `privacy.py`) modelga qaytadigan har natija niqoblanadi; sahifadagi
tafsilot (foydalanuvchining o'zi ko'radigan jadval) o'zgarmaydi.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from apps.ai_chat import actions, charts, integration, learning, privacy
from apps.ai_chat.providers import ToolSpec
from apps.ai_chat.scope import Scope, scoped_select, section_of_table
from apps.api_log import service as api_log
from apps.retail_admin import ai_assistant as base
from apps.retail_admin.di import SECTIONS

MAX_RESULT_CHARS = 14000      # modelga qaytadigan bitta natija (kattasi kesiladi)
PREVIEW_ROWS = 30             # sahifadagi tafsilotda ko'rsatiladigan qatorlar
LOG_BODY_CHARS = 6000
WRITE_TOOLS = ("admin_action", "run_sql_write", "mcp_create", "mcp_revoke")
MCP_KINDS = ("mcp_create", "mcp_revoke")     # MCP ulanishini boshqarish — tasdiqdan keyin `apps/mcp_server/service.agent_run`
EXCEL_INLINE_ROWS = 1000      # model o'zi bergan jadval (so'rovsiz) — ko'pi bilan shuncha qator
EXCEL_COLUMNS = 40


@dataclass
class Ctx:
    session: AsyncSession
    scope: Scope
    app: Any = None                         # FastAPI ilovasi (API katalogi uchun)
    cookies: dict[str, str] = field(default_factory=dict)
    host: str = ""
    tenant_id: int | None = None
    mask: str = privacy.OFF                 # maxfiylik rejimi (OFF | CONTACTS | STRICT) — yurish boshida o'qiladi
    learning: bool = False                  # foydalanuvchini o'rganish (xotira vositalari) — yurish boshida o'qiladi
    chat_id: int | None = None              # joriy suhbat (xotira yozuvi qayerdan kelgani)


@dataclass
class Outcome:
    content: Any                            # modelga qaytadigan natija
    summary: str                            # sahifadagi bir qatorlik izoh
    detail: dict | None = None              # ochiladigan tafsilot
    pending: dict | None = None             # tasdiq kutadigan amal: {kind, title, payload, preview}
    sql: str | None = None                  # bajarilgan O'QISH so'rovi (tekshiruv izi uchun)
    error: str | None = None

    def text(self) -> str:
        """Modelga yuboriladigan matn (JSON), chegaragacha."""
        out = json.dumps(self.content, ensure_ascii=False, default=str)
        if len(out) > MAX_RESULT_CHARS:
            out = out[:MAX_RESULT_CHARS] + f'… [natija kesildi: jami {len(out)} belgi — so\'rovni toraytiring]'
        return out


def _obj(props: dict | None = None, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props or {}, "required": required or []}


def specs(scope: Scope, memory: bool = False) -> list[ToolSpec]:
    """Shu foydalanuvchi uchun vositalar ro'yxati (tartibi barqaror — suhbat prefiksi o'zgarmasin). `memory` — o'rganish
    yoqilgan oddiy suhbat: oxirida xotira vositalari (remember, forget, recall)."""
    s = {"type": "string"}
    out = _read_specs(s)
    out.append(ToolSpec("show_chart", charts.TOOL_DESCRIPTION, charts.TOOL_PARAMETERS))
    out.append(ToolSpec(
        "export_excel",
        "Excel (xlsx) fayl tayyorlash. FAQAT foydalanuvchi aniq so'raganda chaqiring (Excel, fayl, yuklab olish, eksport) — so'ralmagan "
        "bo'lsa hech qachon. Foydalanuvchiga yuklab olish tugmasi chiqadi. Ikki yo'l: sql — o'qiydigan so'rov (fayl yuklab olinayotganda "
        "to'liq bajariladi, 50 000 qatorgacha — katta ro'yxatlar uchun shu; ustunlarga tushunarli nom bering: AS \"Tovar\"); yoki "
        "columns + rows — tayyor kichik jadval (ko'pi bilan 1000 qator). title — fayl nomi. Fayl mazmunini javobda takrorlamang.",
        _obj({"title": s, "sql": s, "columns": {"type": "array", "items": s},
              "rows": {"type": "array", "items": {"type": "array", "items": {}}}}, ["title"])))
    return out + _role_specs(scope, s) + (list(learning.TOOL_SPECS) if memory else [])


def _read_specs(s: dict) -> list[ToolSpec]:
    return [
        ToolSpec("list_tables", "Ma'lumotlar bazasidagi siz ko'ra oladigan jadvallar: nomi, qaysi bo'limga tegishli, taxminiy qator soni.", _obj()),
        ToolSpec("describe_table", "Jadval ustunlari: turi, bo'sh bo'lishi mumkinligi, standart qiymat, tashqi kalitlar.",
                 _obj({"table": s}, ["table"])),
        ToolSpec("run_sql", "PostgreSQL'da FAQAT O'QIYDIGAN bitta so'rov (SELECT / WITH). Tranzaksiya READ ONLY; ko'pi bilan 200 qator "
                 "qaytadi — hisobot uchun agregat (COUNT, SUM, GROUP BY) ishlating. deleted_at IS NULL — faol yozuv. "
                 "Rolingiz ko'ra olmaydigan jadvalga so'rov rad etiladi.", _obj({"sql": s}, ["sql"])),
    ]


def _role_specs(scope: Scope, s: dict) -> list[ToolSpec]:
    out: list[ToolSpec] = []
    if scope.can_view("api-docs"):
        out += [
            ToolSpec("search_api", "API endpointlarini kalit so'z bo'yicha qidirish (manzil, usul, vazifa, tana kalitlari).",
                     _obj({"query": s}, ["query"])),
            ToolSpec("get_endpoint", "Bitta endpointning to'liq hujjati: parametrlar, tana, javob (HAMMA kalitlar, joriy koddan), misollar. "
                     "path — shablon yoki aniq manzil (/api/v1/branch-data/1/sales?skip=0 ham bo'ladi). field — kalit nomi "
                     "(masalan is_bundle): shu endpointda bor-yo'qligini aniq tekshiradi.",
                     _obj({"method": s, "path": s, "field": s}, ["path"])),
            ToolSpec("get_1c_entity", "POST /api/v1/sync/from-1c ning bitta entity_type turi (PRODUCT, PRICE, STOCK, WAREHOUSE…): kalitlar va misollar.",
                     _obj({"code": s}, ["code"])),
            ToolSpec("read_guide", "docs/ qo'llanmalaridan bo'limlar (1C integratsiyasi, o'qish API, analitika, realtime…). slug bo'sh — ro'yxat.",
                     _obj({"slug": s, "query": s})),
            ToolSpec("list_api_section", "API bo'limidagi HAMMA endpointlar ro'yxati (usul, manzil, vazifasi) — istalgan bo'lim uchun: kassa, "
                     "mobil ilova, oshxona, analitika, mijozlar, sotuvlar va h.k. section — bo'lim kaliti yoki nomining bir qismi (API "
                     "xaritasidagi ro'yxatdan); bo'sh qoldirilsa — hamma bo'limlar. Keyin aniq endpoint uchun get_endpoint.",
                     _obj({"section": s})),
            ToolSpec("api_changes", "API bilimining reaktiv hisoboti: joriy registr (nechta endpoint/1C turi/qo'llanma), oxirgi "
                     "API_REGISTRY.json bazasidan keyin qanday API/hujjat o'zgargani (yangi/o'zgargan/o'chgan endpoint, 1C turi "
                     "kalitlari, qo'llanmalar), shu jarayonda aniqlangan o'zgarishlar va hujjat to'liqligi kamchiliklari. "
                     "Kodda nimadir o'zgargan bo'lsa savol berishdan oldin buni bir marta chaqir.",
                     _obj()),
            ToolSpec("try_request", "1C so'rovini tekshirib ko'rish (/api/v1/sync/from-1c). Ko'p turlar SINOV REJIMIDA haqiqatan bajariladi — "
                     "shu kompaniyaning haqiqiy ma'lumoti bilan tekshiriladi, lekin HECH NARSA SAQLANMAYDI. CUSTOMER, BRANCH, SALE, SALE_CANCEL, "
                     "RETURN_CANCEL, SALE_UPDATE, NO_BARCODE turlari bajarilmaydi — ular HUJJAT BO'YICHA tekshiriladi (majburiy kalitlar, "
                     "hujjatda yo'q kalitlar); bu ham foydali natija, rad etish emas. method — POST (standart), PATCH yoki DELETE; body — "
                     "{entity_type, items}.",
                     _obj({"method": {"type": "string", "enum": list(integration.METHODS)}, "body": {"type": "object"}}, ["body"])),
            ToolSpec("integration_log", "Shu kompaniyaga 1C dan kelgan so'nggi so'rovlar jurnali: vaqt, usul, manzil, holat, xato xulosasi. "
                     "status='error' — faqat muammoli so'rovlar; text — manzil yoki tana bo'yicha qidirish. To'liq tana va javob: "
                     "integration_log_entry(id). Jurnal — so'nggi yozuvlarning cheklangan buferi.",
                     _obj({"status": {"type": "string", "enum": ["error", "ok"]}, "text": s, "limit": {"type": "integer"}})),
            ToolSpec("integration_log_entry", "Jurnaldagi bitta so'rov to'liq: so'rov tanasi va javob tanasi (maxfiy maydonlar yashirilgan).",
                     _obj({"id": s}, ["id"])),
        ]
    else:
        # «API hujjatlari» bo'limi yo'q rol ham dasturlar va ish qoidalari bo'yicha qo'llanmalarni o'qiydi (texnik / ichki
        # qo'llanmalarsiz — `api_docs.PUBLIC_GUIDES`)
        out.append(ToolSpec("read_guide", "Qo'llanmalardan bo'limlar: kassa dasturi, MXManager (etiketka / tarozi), MX Food, "
                            "valyutada savdo, Telegram botlari, mijoz ilovasi, asosiy kassir va huquqlar, kam qolgan tovarlar va "
                            "boshqalar — «bu qanday ishlaydi / qayerda / nega» savollari uchun. slug bo'sh — ro'yxat.",
                            _obj({"slug": s, "query": s})))
    if scope.superadmin:
        out += [
            ToolSpec("api_logs", "API loglari: so'nggi kiruvchi (1C, kassa, mobil, brauzer) va chiquvchi (1C ga) so'rovlar — vaqt, manzil, "
                     "holat, davomiylik, xulosa. Muammoni topish uchun: status='error' (4xx/5xx va istisnolar), path yoki text bo'yicha filtr. "
                     "Tana va javob uchun api_log_entry(id).",
                     _obj({"direction": {"type": "string", "enum": ["in", "out"]}, "status": {"type": "string", "enum": ["error", "ok"]},
                           "path": s, "text": s, "limit": {"type": "integer"}})),
            ToolSpec("api_log_entry", "Bitta API log yozuvi to'liq: so'rov tanasi, javob tanasi, sarlavhalar (maxfiylar yashirilgan).",
                     _obj({"id": s}, ["id"])),
        ]
    if scope.can_view("system"):
        out.append(ToolSpec("system_health", "Tizim diagnostikasi: bazalar, Redis, MinIO, 1C sinxron worker va navbat, push, fon vazifalari, "
                            "server resurslari — har biri holati va izohi bilan.", _obj()))
    if scope.can_act:
        out += [
            ToolSpec("list_admin_actions", "Admin panelda SIZ bajara oladigan amallar (tugmalar ortidagi yo'llar): manzil, vazifasi, forma "
                     "maydonlari. section (bo'lim kaliti, masalan products) yoki query bilan toraytiring.",
                     _obj({"section": s, "query": s})),
            ToolSpec("admin_action", "Admin panel amalini foydalanuvchi nomidan bajarish (yaratish, tahrirlash, o'chirish, sozlash…). "
                     "Darhol BAJARILMAYDI — foydalanuvchiga tasdiq uchun ko'rsatiladi. path — list_admin_actions dagi manzil, {…} o'rniga "
                     "aniq id; form — maydonlar. Tahrirlashda forma odatda TO'LIQ yuboriladi: avval joriy qiymatlarni run_sql bilan o'qing "
                     "va o'zgarmaydiganlarini ham bering. reason — nima uchun, foydalanuvchi tilida bir jumla.",
                     _obj({"path": s, "form": {"type": "object"}, "reason": s}, ["path", "form", "reason"])),
        ]
    if scope.superadmin and scope.can_act:
        out.append(ToolSpec("run_sql_write", "Bazaga to'g'ridan-to'g'ri yozish: bitta INSERT / UPDATE / DELETE (WHERE bilan). Faqat panel amali "
                            "bilan qilib bo'lmaydigan tuzatishlar uchun. Darhol BAJARILMAYDI: sinab ko'riladi (nechta qator o'zgarishi), keyin "
                            "foydalanuvchi tasdiqlaydi. Sxema buyruqlari (DROP, ALTER, TRUNCATE…) rad etiladi.",
                            _obj({"sql": s, "reason": s}, ["sql", "reason"])))
    if scope.mcp:
        # MCP ulanishlari (docs/MCP.md) — faqat markaziy superadmin, `may(user, "mcp")`. Kalit modelga HECH QACHON berilmaydi.
        out.append(ToolSpec("mcp_connections", "Foydalanuvchining MCP ulanishlari (saytni o'z AI siga — Claude Code, Claude Desktop, Cursor — "
                            "ulash kalitlari): nomi, kalit boshi, rejim (READ / READ_WRITE), kompaniya doirasi, oxirgi foydalanish, holati. "
                            "Kalitning o'zi bu yerda yo'q va so'ralmaydi.", _obj()))
        if scope.can_act:
            out += [
                ToolSpec("mcp_create", "Yangi MCP ulanishi yaratish. Darhol BAJARILMAYDI — foydalanuvchi kartada tasdiqlaydi; tasdiqlagach "
                         "kalit va sozlama buyrug'i FAQAT foydalanuvchining kartasida bir marta ko'rinadi (sen uni ko'rmaysan — so'rama). "
                         "name — qaysi AI / kompyuter (masalan «Claude Code — noutbuk»); mode — READ (faqat o'qish, standart) yoki "
                         "READ_WRITE; company_id — bitta kompaniyaga cheklash (bo'sh — hamma kompaniya). reason — nima uchun.",
                         _obj({"name": s, "mode": {"type": "string", "enum": ["READ", "READ_WRITE"]}, "company_id": {"type": "integer"},
                               "reason": s}, ["name", "reason"])),
                ToolSpec("mcp_revoke", "MCP ulanishini bekor qilish (qaytarib bo'lmaydi — shu kalit bilan darhol kirib bo'lmaydi). "
                         "Darhol BAJARILMAYDI — foydalanuvchi tasdiqlaydi. id — mcp_connections dagi raqam; reason — nima uchun.",
                         _obj({"id": {"type": "integer"}, "reason": s}, ["id", "reason"])),
            ]
    return out


def _preview(result: dict) -> dict:
    """SQL natijasining sahifada ko'rsatiladigan qismi."""
    return {"columns": result.get("columns", []), "rows": (result.get("rows") or [])[:PREVIEW_ROWS],
            "row_count": result.get("row_count", 0), "truncated": bool(result.get("truncated")),
            "elapsed_ms": result.get("elapsed_ms")}


async def _list_tables(ctx: Ctx) -> Outcome:
    out = await base.list_tables(ctx.session)
    if "error" in out:
        return Outcome(out, "Jadvallar ro'yxati olinmadi", error=str(out["error"]))
    rows = []
    for t in out["tables"]:
        if not ctx.scope.table_allowed(t["table"]):
            continue
        section = section_of_table(t["table"])
        rows.append({"table": t["table"], "section": SECTIONS.get(section, section) if section else "tizim",
                     "approx_rows": t.get("approx_rows", 0)})
    return Outcome({"tables": rows}, f"Jadvallar ro'yxati — {len(rows)} ta")


async def _describe(ctx: Ctx, table: str) -> Outcome:
    table = (table or "").strip().lower()
    if not ctx.scope.table_allowed(table):
        msg = f"Sizning rolingiz («{ctx.scope.role_label}») «{table}» jadvalini ko'ra olmaydi"
        return Outcome({"error": msg, "refused": True}, msg, error=msg)
    out = await base.describe_table(ctx.session, table)
    return Outcome(out, f"Jadval: {table}", error=out.get("error"))


async def _run_sql(ctx: Ctx, sql: str) -> Outcome:
    out = await scoped_select(ctx.session, ctx.scope, sql)
    if out.get("error"):
        refused = bool(out.get("refused"))
        return Outcome(out, ("SQL rad etildi: " if refused else "SQL xato: ") + str(out["error"])[:300],
                       detail={"sql": sql}, sql=sql, error=str(out["error"]))
    n = out.get("row_count", 0)
    return Outcome(out, f"Bazadan o'qildi — {n} qator" + (" (kesilgan)" if out.get("truncated") else ""),
                   detail={"sql": sql, **_preview(out)}, sql=sql)


def _log_row(r: dict) -> dict:
    ts = r.get("ts")
    row = {"id": r.get("id"), "time": datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S") if ts else None,
           "direction": r.get("direction"), "source": r.get("source"), "tenant": r.get("tenant"),
           "method": r.get("method"), "path": r.get("path"), "status": r.get("status_code"),
           "ms": r.get("duration_ms")}
    for key in ("summary", "error", "note", "query"):
        if r.get(key):
            row[key] = str(r[key])[:400]
    return row


async def _api_logs(ctx: Ctx, args: dict) -> Outcome:
    rows = await api_log.fetch(limit=api_log.max_entries())
    direction, status = str(args.get("direction") or ""), str(args.get("status") or "")
    path, text = str(args.get("path") or "").lower(), str(args.get("text") or "").lower()
    try:
        limit = max(1, min(int(args.get("limit") or 40), 100))
    except (TypeError, ValueError):
        limit = 40
    picked = []
    for r in rows:
        if direction and r.get("direction") != direction:
            continue
        code = r.get("status_code")
        bad = bool(r.get("error")) or code is None or (isinstance(code, int) and code >= 400) or bool(
            r.get("summary") and isinstance(code, int) and code < 400)
        if status == "error" and not bad:
            continue
        if status == "ok" and bad:
            continue
        if path and path not in str(r.get("path") or "").lower():
            continue
        if text and not any(text in str(r.get(k) or "").lower() for k in ("path", "query", "request_body", "response_body", "summary", "error")):
            continue
        picked.append(_log_row(r))
    out = {"total_in_log": len(rows), "matched": len(picked), "entries": picked[:limit],
           "note": "Log — so'nggi yozuvlarning cheklangan buferi (bir sutkagacha). Tana va javob: api_log_entry(id)."}
    return Outcome(out, f"API loglari — {len(picked)} ta mos yozuv ({len(rows)} tadan)",
                   detail={"entries": picked[:PREVIEW_ROWS]})


async def _api_log_entry(ctx: Ctx, entry_id: str) -> Outcome:
    row = await api_log.get_entry(str(entry_id or "").strip())
    if row is None:
        msg = "Log yozuvi topilmadi — eskirgan yoki tozalangan"
        return Outcome({"error": msg}, msg, error=msg)
    out = _log_row(row)
    out["headers"] = row.get("headers") or {}
    for key in ("request_body", "response_body"):
        body = row.get(key)
        out[key] = (body[:LOG_BODY_CHARS] + f"… [kesildi: jami {len(body)} belgi]") if isinstance(body, str) and len(body) > LOG_BODY_CHARS else body
    return Outcome(out, f"Log yozuvi: {row.get('method')} {row.get('path')} → {row.get('status_code')}")


async def _system_health(ctx: Ctx) -> Outcome:
    from apps.retail_admin import diagnostics as diag
    from config import tenancy

    try:
        async with tenancy.control_session() as control:
            out = await diag.run_all(ctx.session, control, ctx.tenant_id)
    except Exception as e:  # noqa: BLE001
        msg = f"Diagnostika bajarilmadi: {str(e)[:200]}"
        return Outcome({"error": msg}, msg, error=msg)
    checks = out.get("checks") if isinstance(out, dict) else None
    bad = [c for c in checks or [] if isinstance(c, dict) and c.get("status") not in ("ok", "OK")]
    return Outcome(out, f"Tizim diagnostikasi — {len(checks or [])} tekshiruv, {len(bad)} tasida e'tibor kerak")


def _show_chart(args: dict) -> Outcome:
    spec, error = charts.normalize(args)
    if error:
        return Outcome({"error": error}, "Diagramma chizilmadi: " + error[:300], error=error)
    return Outcome({"status": "shown", "note": "Diagramma foydalanuvchiga ko'rsatildi. Uni qayta chizmang; xulosani so'z bilan yozing."},
                   "Diagramma: " + spec["title"], detail={"chart": spec})


async def _export_excel(ctx: Ctx, args: dict) -> Outcome:
    """Excel fayl kartasi. So'rov bo'lsa — hozir rol doirasida sinab ko'riladi (xato modelga qaytadi), fayl esa yuklab
    olinayotganda to'liq yig'iladi; tayyor jadval bo'lsa — tekshirilib qadam tafsilotiga saqlanadi."""
    title = " ".join(str(args.get("title") or "").split())[:80] or "Hisobot"
    sql = str(args.get("sql") or "").strip()
    if sql:
        out = await scoped_select(ctx.session, ctx.scope, sql)
        if out.get("error"):
            return Outcome(out, "Excel fayl tayyorlanmadi: " + str(out["error"])[:300], detail={"sql": sql}, sql=sql, error=str(out["error"]))
        if not out.get("columns"):
            msg = "So'rov ustun qaytarmadi — Excel uchun SELECT kerak"
            return Outcome({"error": msg}, msg, error=msg)
        n = int(out.get("row_count") or 0)
        return Outcome({"status": "file_ready", "rows_checked": n, "more_rows": bool(out.get("truncated")),
                        "note": "Yuklab olish tugmasi foydalanuvchiga ko'rsatildi. Fayl mazmunini javobda takrorlamang — bir jumla yetarli."},
                       f"Excel fayl tayyor — {title}", detail={"excel": {"title": title, "sql": sql, "rows": None if out.get("truncated") else n}},
                       sql=sql)
    columns, rows = args.get("columns"), args.get("rows")
    if not isinstance(columns, list) or not columns or not isinstance(rows, list) or not rows:
        msg = "sql yoki columns + rows kerak"
        return Outcome({"error": msg}, msg, error=msg)
    if len(columns) > EXCEL_COLUMNS or len(rows) > EXCEL_INLINE_ROWS:
        msg = f"Jadval juda katta (ko'pi bilan {EXCEL_COLUMNS} ustun, {EXCEL_INLINE_ROWS} qator) — katta ro'yxat uchun sql bering"
        return Outcome({"error": msg}, msg, error=msg)
    clean = []
    for row in rows:
        if not isinstance(row, list):
            msg = "rows — qatorlar ro'yxati, har qator — kataklar ro'yxati bo'lishi kerak"
            return Outcome({"error": msg}, msg, error=msg)
        clean.append([v if isinstance(v, (int, float, bool)) or v is None else str(v)[:2000] for v in row[:len(columns)]])
    return Outcome({"status": "file_ready", "rows": len(clean),
                    "note": "Yuklab olish tugmasi foydalanuvchiga ko'rsatildi. Fayl mazmunini javobda takrorlamang — bir jumla yetarli."},
                   f"Excel fayl tayyor — {title}",
                   detail={"excel": {"title": title, "columns": [str(c)[:120] for c in columns], "data": clean, "rows": len(clean)}})


def _admin_action(ctx: Ctx, args: dict) -> Outcome:
    action, path, form, error = actions.check_admin_action(ctx.scope, str(args.get("path") or ""), args.get("form"))
    if error:
        return Outcome({"error": error, "refused": True}, "Amal rad etildi: " + error[:300], error=error)
    title = f"{action.title} — POST {path}"
    reason = str(args.get("reason") or "").strip()[:400]
    return Outcome({"status": "awaiting_user_confirmation"}, "Tasdiq kutilmoqda: " + action.title[:200],
                   pending={"kind": "admin_action", "title": title[:300],
                            "payload": {"path": path, "form": form, "reason": reason, "section": action.section},
                            "preview": {"section": SECTIONS.get(action.section, action.section)}})


async def _sql_write(ctx: Ctx, args: dict) -> Outcome:
    sql = str(args.get("sql") or "")
    checked, preview, error = await actions.sql_write_preview(ctx.session, ctx.scope, sql)
    if error:
        return Outcome({"error": error, "refused": True}, "SQL yozuv rad etildi: " + error[:300], detail={"sql": sql}, error=error)
    n = preview.get("rows_affected")
    reason = str(args.get("reason") or "").strip()[:400]
    return Outcome({"status": "awaiting_user_confirmation", "dry_run_rows_affected": n},
                   f"Tasdiq kutilmoqda: SQL yozuv ({n if n is not None else '?'} qator)",
                   pending={"kind": "sql_write", "title": "Bazaga yozish (SQL)", "payload": {"sql": checked, "reason": reason},
                            "preview": {"rows_affected": n}})


def _mcp_cid(scope: Scope) -> int | None:
    """Markaziy superadmin hisobi (`control_users.id`) — AI jadvallarida u manfiy id bilan (`scope.owner_id`)."""
    return -scope.user_id if scope.mcp and scope.user_id is not None and scope.user_id < 0 else None


async def _mcp_list(ctx: Ctx) -> Outcome:
    from apps.mcp_server import service as mcp

    cid = _mcp_cid(ctx.scope)
    if cid is None:
        msg = "MCP ulanishlarini faqat markaziy superadmin boshqaradi"
        return Outcome({"error": msg, "refused": True}, msg, error=msg)
    out = await mcp.agent_list(cid)
    if out.get("error"):
        return Outcome(out, str(out["error"]), error=str(out["error"]))
    return Outcome(out, f"MCP ulanishlari — {out['active']} ta faol",
                   detail={"columns": ["Nomi", "Rejim", "Kompaniya", "Oxirgi", "Holat"],
                           "rows": [[c["name"], c["mode_title"], c["company"], c["last_used_at"] or "—", "faol" if c["active"] else "bekor"]
                                    for c in out["connections"][:PREVIEW_ROWS]], "row_count": len(out["connections"])})


def _mcp_pending(ctx: Ctx, name: str, args: dict) -> Outcome:
    """`mcp_create` / `mcp_revoke` — tasdiq kartasi (bajarish `run_pending` da, ruxsat o'shanda qayta tekshiriladi)."""
    reason = str(args.get("reason") or "").strip()[:400]
    if name == "mcp_create":
        mode = str(args.get("mode") or "READ").upper()
        form = {"name": " ".join(str(args.get("name") or "").split())[:120], "mode": mode if mode in ("READ", "READ_WRITE") else "READ"}
        if args.get("company_id") not in (None, "", 0):
            form["company_id"] = str(args.get("company_id"))
        if not form["name"]:
            msg = "Ulanish nomi (name) kerak"
            return Outcome({"error": msg}, msg, error=msg)
        title = f"MCP ulanishi yaratish: «{form['name']}» ({'o‘qish va yozish' if form['mode'] == 'READ_WRITE' else 'faqat o‘qish'})"
    else:
        try:
            form = {"id": str(int(args.get("id")))}
        except (TypeError, ValueError):
            msg = "id — mcp_connections dagi ulanish raqami"
            return Outcome({"error": msg}, msg, error=msg)
        title = f"MCP ulanishini bekor qilish: #{form['id']}"
    return Outcome({"status": "awaiting_user_confirmation",
                    "note": "Kalit tasdiqdan keyin faqat foydalanuvchining kartasida ko'rinadi — uni so'rama va takrorlama." if name == "mcp_create" else ""},
                   "Tasdiq kutilmoqda: " + title[:200],
                   pending={"kind": name, "title": title[:300], "payload": {"form": form, "reason": reason},
                            "preview": {"section": "MX Agent · MCP"}})


_SAVED_SUMMARY = {"saved": "Eslab qolindi", "updated": "Eslatma yangilandi", "proposed": "Eslab qolishni taklif qildi",
                  "exists": "Allaqachon eslab qolingan"}
_SAVED_NOTE = {
    "saved": "Eslab qolindi. Foydalanuvchiga bir jumlada ayt (u kartadagi tugma bilan bekor qila oladi).",
    "updated": "Eslatma yangilandi. Bir jumlada ayt.",
    "proposed": "Foydalanuvchi tasdiqlashi kerak — unga «eslab qolaymi?» kartasi ko'rsatildi. Buni bir jumlada ayt.",
    "exists": "Bu allaqachon eslab qolingan — qayta saqlash shart emas.",
}


async def _memory(ctx: Ctx, name: str, args: dict) -> Outcome:
    """Xotira vositalari — egasining o'z xotirasi (`learning.py`). Yozuv `ctx.session` da darhol saqlanadi: u o'qish
    so'rovlari uchun ham ishlatiladi (har biri rollback bilan), shu sabab avval tranzaksiya tozalanadi."""
    session, owner = ctx.session, ctx.scope.user_id
    if owner is None:
        msg = "Xotira faqat foydalanuvchi suhbatida ishlaydi"
        return Outcome({"error": msg, "refused": True}, msg, error=msg)
    await session.rollback()
    if name == "recall":
        rows = await learning.recall(session, owner, str(args.get("query") or ""))
        await session.rollback()
        return Outcome({"memories": rows, "total": len(rows)}, f"Xotira ko'rib chiqildi — {len(rows)} ta eslatma")
    if name == "forget":
        rows = await learning.forget(session, owner, memory_id=args.get("id"), text=str(args.get("text") or ""))
        if not rows:
            await session.rollback()
            msg = "Bunday eslatma topilmadi"
            return Outcome({"status": "not_found", "note": msg + " — recall bilan raqamini toping."}, msg, error=msg)
        await session.commit()
        first = learning.memory_out(rows[0])
        return Outcome({"status": "forgotten", "ids": [m.id for m in rows], "note": "Unutildi. Bir jumlada ayt."},
                       "Unutildi: «" + first["text"][:160] + "»" + (f" (+{len(rows) - 1})" if len(rows) > 1 else ""),
                       detail={"memory": {**first, "status": "FORGOTTEN"},
                               "forgotten": [{"id": m.id, "text": m.text} for m in rows]})
    kind = learning.TOOL_KINDS.get(str(args.get("kind") or "").lower(), learning.NOTE)
    source = learning.TOOL_SOURCES.get(str(args.get("source") or "").lower(), learning.AGENT)
    try:
        saved = await learning.remember(session, owner, args.get("text"), kind=kind, source=source, chat_id=ctx.chat_id,
                                        replaces=args.get("replaces"))
    except learning.LearnError as e:
        await session.rollback()
        return Outcome({"status": "refused", "error": str(e)}, "Eslab qolinmadi: " + str(e), error=str(e))
    if saved.memory is None:
        await session.rollback()
        return Outcome({"status": "refused", "note": saved.note}, "Eslab qolinmadi: " + saved.note, error=saved.note)
    await session.commit()
    out = learning.memory_out(saved.memory)
    return Outcome({"status": saved.status, "id": out["id"], "note": _SAVED_NOTE.get(saved.status, "")},
                   _SAVED_SUMMARY.get(saved.status, "Eslab qolindi") + ": «" + out["text"][:160] + "»", detail={"memory": out})


async def execute(ctx: Ctx, name: str, args: dict) -> Outcome:
    """Bitta vosita chaqiruvi. Ruxsat bu yerda QAYTA tekshiriladi — model ro'yxatda yo'q vositani so'rasa ham.
    Maxfiylik rejimi yoqilgan bo'lsa modelga qaytadigan natija niqoblanadi."""
    outcome = await _execute(ctx, name, args)
    if ctx.mask != privacy.OFF and outcome.pending is None:
        people = bool(outcome.sql and privacy.PEOPLE_TABLES.search(outcome.sql))
        outcome.content, touched = privacy.apply(outcome.content, ctx.mask, people)
        if touched and isinstance(outcome.detail, dict):
            outcome.detail = {**outcome.detail, "masked": touched[:12]}
    return outcome


async def _execute(ctx: Ctx, name: str, args: dict) -> Outcome:
    args = args if isinstance(args, dict) else {}
    allowed = {t.name for t in specs(ctx.scope, memory=ctx.learning)}
    if name not in allowed:
        msg = f"«{name}» vositasi sizning rolingizda («{ctx.scope.role_label}») mavjud emas"
        return Outcome({"error": msg, "refused": True}, msg, error=msg)
    try:
        if name == "list_tables":
            return await _list_tables(ctx)
        if name == "describe_table":
            return await _describe(ctx, str(args.get("table") or ""))
        if name == "run_sql":
            return await _run_sql(ctx, str(args.get("sql") or ""))
        if name == "show_chart":
            return _show_chart(args)
        if name == "export_excel":
            return await _export_excel(ctx, args)
        if name in ("search_api", "get_endpoint", "get_1c_entity", "read_guide"):
            from apps.retail_admin import api_docs as apidocs

            cat = apidocs.catalog_for(ctx.app) if ctx.app is not None else None
            if name == "get_1c_entity":
                out = base.get_1c_entity(str(args.get("code") or ""))
            elif name == "read_guide":
                out = base.read_guide(str(args.get("slug") or ""), str(args.get("query") or ""),
                                      None if ctx.scope.can_view("api-docs") else apidocs.PUBLIC_GUIDES)
            elif cat is None:
                out = {"error": "API katalogi mavjud emas"}
            elif name == "search_api":
                out = base.search_api(cat, str(args.get("query") or ""))
            else:
                out = base.get_endpoint(cat, str(args.get("method") or ""), str(args.get("path") or ""),
                                        str(args.get("field") or ""))
            return Outcome(out, base._summarise(name, args, out), error=out.get("error") if isinstance(out, dict) else None)
        if name == "api_changes":
            from apps.ai_chat import api_watch

            if ctx.app is None:
                return Outcome({"error": "API katalogi mavjud emas"}, "API katalogi mavjud emas", error="API katalogi mavjud emas")
            rep = api_watch.report(ctx.app)
            counts = rep.get("counts") or {}
            base_diff = rep.get("since_baseline")
            changed = bool(base_diff and not base_diff.get("equal")) or bool(rep.get("runtime"))
            gaps = len((rep.get("health") or {}).get("gaps") or [])
            summary = (f"API registri: {counts.get('ops', 0)} endpoint ({counts.get('hidden', 0)} yopiq), "
                       f"{counts.get('entities', 0)} 1C turi, {counts.get('guides', 0)} qo'llanma"
                       + (" — o'zgarish bor!" if changed else " — o'zgarish yo'q")
                       + (f"; hujjat kamchiliklari: {gaps}" if gaps else ""))
            return Outcome(rep, summary)
        if name == "list_api_section":
            from apps.retail_admin import api_docs as apidocs

            if ctx.app is None:
                return Outcome({"error": "API katalogi mavjud emas"}, "API katalogi mavjud emas", error="API katalogi mavjud emas")
            cat = apidocs.catalog_for(ctx.app)
            want = str(args.get("section") or "").strip().lower()
            if not want:
                rows = [{"section": slug, "title": c.title, "endpoints": len(c.ops)} for slug, c in cat.by_slug.items()]
                return Outcome({"sections": rows}, f"API bo'limlari — {len(rows)} ta")
            hit = cat.by_slug.get(want) or next((c for slug, c in cat.by_slug.items() if want in slug or want in c.title.lower()), None)
            if hit is None:
                msg = f"«{want}» bo'limi topilmadi"
                return Outcome({"error": msg, "sections": [f"{slug} — {c.title}" for slug, c in cat.by_slug.items()]}, msg, error=msg)
            ops = [{"method": o.method, "path": o.path, "purpose": " ".join(o.purpose.split())[:180]} for o in hit.ops]
            return Outcome({"title": hit.title, "endpoints": ops[:200], "total": len(ops)}, f"API bo'limi: {hit.title} — {len(ops)} ta endpoint")
        if name == "try_request":
            out = await integration.try_request(ctx.cookies, ctx.host, str(args.get("method") or "POST"), args.get("body"))
            failed = bool(out.get("error")) or not out.get("ok")
            return Outcome(out, integration.summary(out), detail={"json": integration.dumps(out.get("response") or out)[:6000]},
                           error=(str(out.get("error") or f"HTTP {out.get('status')}") if failed else None))
        if name == "integration_log":
            out = await integration.log(ctx.tenant_id, status=str(args.get("status") or ""), text=str(args.get("text") or ""),
                                        limit=args.get("limit") or 50)
            return Outcome(out, f"Integratsiya jurnali — {out['matched']} ta so'rov", detail={"entries": out["entries"][:PREVIEW_ROWS]})
        if name == "integration_log_entry":
            row = await integration.entry(ctx.tenant_id, str(args.get("id") or ""))
            if row is None:
                msg = "Jurnal yozuvi topilmadi — eskirgan yoki bu kompaniyaga tegishli emas"
                return Outcome({"error": msg}, msg, error=msg)
            return Outcome(row, f"So'rov: {row.get('method')} {row.get('path')} → {row.get('status')}")
        if name == "api_logs":
            return await _api_logs(ctx, args)
        if name == "api_log_entry":
            return await _api_log_entry(ctx, str(args.get("id") or ""))
        if name == "system_health":
            return await _system_health(ctx)
        if name == "list_admin_actions":
            out = actions.listing(ctx.scope, str(args.get("section") or ""), str(args.get("query") or ""))
            return Outcome(out, f"Panel amallari — {out['total']} ta")
        if name == "admin_action":
            return _admin_action(ctx, args)
        if name == "run_sql_write":
            return await _sql_write(ctx, args)
        if name == "mcp_connections":
            return await _mcp_list(ctx)
        if name in MCP_KINDS:
            return _mcp_pending(ctx, name, args)
        if name in learning.TOOL_NAMES:
            return await _memory(ctx, name, args)
    except Exception as e:  # noqa: BLE001 — vosita xatosi suhbatni to'xtatmaydi: model ko'radi va boshqa yo'l tanlaydi
        msg = f"Vosita xatosi ({name}): {str(e)[:300] or type(e).__name__}"
        return Outcome({"error": msg}, msg, error=msg)
    msg = f"Noma'lum vosita: {name}"
    return Outcome({"error": msg}, msg, error=msg)


async def run_pending(ctx: Ctx, kind: str, payload: dict) -> dict:
    """Foydalanuvchi TASDIQLAGAN amalni bajaradi. Ruxsat bajarish paytida yana tekshiriladi (rol o'zgargan bo'lishi mumkin)."""
    if kind == "admin_action":
        action, path, form, error = actions.check_admin_action(ctx.scope, str(payload.get("path") or ""), payload.get("form"))
        if error:
            return {"ok": False, "error": error}
        return await actions.run_admin_action(ctx.cookies, ctx.host, path, form)
    if kind == "sql_write":
        return await actions.sql_write_run(ctx.session, ctx.scope, str(payload.get("sql") or ""))
    if kind in MCP_KINDS:
        # Yaratilganda xom kalit natijaning `_once` qismida — `agent._settle` uni faqat foydalanuvchi kartasiga beradi
        from apps.mcp_server import service as mcp

        if not (ctx.scope.mcp and ctx.scope.can_act):
            return {"ok": False, "error": "MCP ulanishlarini faqat ruxsat berilgan markaziy superadmin boshqaradi"}
        scheme = "http" if (ctx.host or "").startswith(("localhost", "127.")) else "https"
        return await mcp.agent_run(kind, payload, _mcp_cid(ctx.scope), mcp.public_base(scheme, ctx.host))
    return {"ok": False, "error": f"Noma'lum amal turi: {kind}"}
