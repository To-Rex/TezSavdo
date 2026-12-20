# MCP — saytni o'z AI ingizga ulash

TezSavdo **MCP server** (Model Context Protocol) beradi: markaziy superadmin saytni o'zining AI mijoziga — **Claude Code**,
**Claude Desktop / claude.ai** (custom connector), **Cursor** va boshqa MCP mijozlariga — ulaydi. Shundan keyin AI sayt
bilan to'g'ridan-to'g'ri ishlaydi: kompaniyalar ro'yxati, ma'lumotlar tuzilishi, faqat o'qiydigan SQL, panel amallari
(yaratish, tahrirlash, o'chirish), amalni orqaga qaytarish, API hujjatlari va loglar.

MCP — MX Agent ning o'zi, faqat «miya» sizning AI ingiz: vositalar, ruxsatlar, taqiqlangan amallar ro'yxati, jurnal va
orqaga qaytarish — hammasi MX Agent bilan **bir xil mexanizm** (`apps/ai_chat`). Parallel ruxsat tizimi yo'q.

Kod: `apps/mcp_server/` (`routes.py` — transport, `tools.py` — vositalar, `service.py` — kalit va kirish,
`control_models.py` — markaziy jadvallar), boshqaruv sahifasi `apps/retail_admin/mcp_pages.py`
(`/retail-admin/ai/mcp`, shablon `templates/retail_admin/ai_mcp.html`). Testlar `tests/test_mcp_server.py`.

## 1. Kim ulay oladi

- Faqat **markaziy superadmin** (`control_users`) va `policy.may(user, "mcp")` — asosiy superadmin (egasi, `is_owner`)
  doim. Kompaniya foydalanuvchilari (ADMIN, MANAGER …) va kompaniya bazasidagi SUPERADMIN MCP ga umuman kira olmaydi —
  sahifa ham, `POST /retail-admin/ai/mcp/create` ham rad etadi.
- Egasi «Superadminlar» sahifasida boshqa superadminga quyidagilarni o'chira oladi (`apps/superadmin/policy.py`):

  | Kalit | Nima beradi |
  | --- | --- |
  | `mcp` | MCP ulanishi yaratish va ishlatish. O'chirilsa — shu superadminning **hamma kalitlari darhol** 403 |
  | `mcp_write` | MCP orqali yozish (panel amallari, orqaga qaytarish). O'chirilsa — kalitlar faqat o'qiydi |
  | `ai_sql_write` | Bazaga to'g'ridan-to'g'ri SQL yozuv (`sql_write`). Kalit `READ_WRITE` va `mcp_write` ham kerak |

- Ruxsat **har so'rovda** egasining hozirgi yozuvidan qayta o'qiladi (kesh yo'q): kalit bekor qilinsa — 401, superadmin
  bloklansa yoki `mcp` olinsa — 403, `mcp_write` olinsa — keyingi chaqiruvdan boshlab yozish rad.

## 2. Ulanish (kalit)

`/retail-admin/ai/mcp` → «Yangi ulanish»:

- **Nomi** — qaysi AI / kompyuter (masalan «Claude Code — noutbuk»);
- **Rejim** — `READ` (faqat o'qish, tavsiya) yoki `READ_WRITE` (panel amallari ham);
- **Kompaniyalar** — hamma yoki bitta kompaniya (xavfsizroq); **standart kompaniya** — AI `company_id` bermasa.

Kalit `mxmcp_live_…` **faqat bir marta** ko'rsatiladi (sahifa «Qaysi AI dasturini ulaysiz?» tanlovida Claude Desktop /
claude.ai, Claude Code, Cursor va boshqa dastur uchun qisqa yo'riqnoma, tayyor sozlama va «Nusxa olish» tugmasini beradi). Bazada faqat SHA-256 hash
va ko'rinadigan boshi (`mxmcp_live_ab12cd…`). Kalit yo'qolsa — ulanishni bekor qilib yangisini yarating. Bitta
superadminda ko'pi bilan 20 ta faol ulanish.

MX Agent ham boshqara oladi (faqat MCP ruxsati bor superadmin uchun): «MCP ulanishlarimni ko'rsat» (`mcp_connections`),
«Claude Desktop uchun ulanish yarat» (`mcp_create`), «… ni bekor qil» (`mcp_revoke`). Yaratish va bekor qilish oddiy
tasdiq kartasi orqali; tasdiqlangach kalit **faqat sizning kartangizda bir marta** ko'rinadi — AI modeliga ham, suhbat
bazasiga ham yozilmaydi (`agent._settle` natijaning `_once` qismini ajratib oladi).

## 3. Mijozlarni ulash

Manzil: `https://market.mxsoft.uz/mcp` (sahifa server manzilini o'zi qo'yadi; kerak bo'lsa `MCP_PUBLIC_URL` bilan).
Transport — **Streamable HTTP**, protokol `2025-06-18` (`2025-03-26`, `2024-11-05` ham kelishiladi).

**Claude Code** (terminalda bir marta):

```bash
claude mcp add --transport http tezsavdo https://market.mxsoft.uz/mcp \
  --header "Authorization: Bearer mxmcp_live_…"
```

So'ng Claude Code da: «TezSavdo da bugun nechta sotuv bo'ldi?» — u `list_companies` → `query` ni o'zi chaqiradi.

**Claude Desktop / claude.ai** — Sozlamalar → Connectors → «Add custom connector» → **yashirin manzil**
`https://market.mxsoft.uz/mcp/k/mxmcp_live_…` (OAuth kerak emas). Bu mijozlar sarlavha yubora olmaydi, shuning uchun kalit
manzilning ichida — **manzilning o'zi sir**: uni chatga, skrinshotga, hujjatga qo'ymang. Ulanish bekor qilinsa manzil ham
ishlamay qoladi.

**Cursor** — `~/.cursor/mcp.json` (yoki loyihada `.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "tezsavdo": {
      "url": "https://market.mxsoft.uz/mcp",
      "headers": { "Authorization": "Bearer mxmcp_live_…" }
    }
  }
}
```

**Boshqa mijozlar** (VS Code, Windsurf, o'z skriptingiz) — Streamable HTTP, `POST /mcp`, sarlavha
`Authorization: Bearer mxmcp_live_…`. Tekshirish: `npx @modelcontextprotocol/inspector --cli https://…/mcp --transport http
--header "Authorization: Bearer …" --method tools/list`.

## 4. Vositalar

| Vosita | Nima qiladi | Kerak |
| --- | --- | --- |
| `list_companies` | Ulanish ko'radigan kompaniyalar (id, nomi, turi, 1C) + ulanish rejimi va ruxsatlari (yozish mumkinmi, nega) | — |
| `describe_data` | Bilim xaritasi (jadvallar, ustunlar, bog'lanishlar, hisob qoidalari) yoki `table` ning ustunlari | — |
| `query` | Faqat o'qiydigan bitta SQL (READ ONLY, 8 s, 200 qator, maxfiy ustunlar `***`) | — |
| `recent_actions` | So'nggi yozish amallaringiz (MCP va MX Agent), qaytarish mumkinmi | — |
| `list_actions` | Panel amallari katalogi (POST yo'llari, forma maydonlari) | yozish |
| `perform_action` | Panel amalini bajarish — xuddi tugma bosilgandek | yozish |
| `undo_action` | Bajarilgan amalni orqaga qaytarish | yozish |
| `sql_write` | Bitta INSERT / UPDATE / DELETE; standart `dry_run=true` (bajarib qaytaradi) | yozish + `ai_sql_write` |
| `search_api`, `get_endpoint`, `list_api_section`, `get_1c_entity`, `read_guide` | API hujjatlari va qo'llanmalar | — |
| `api_logs`, `api_log_entry` | API loglari (hamma kompaniya) | — |
| `system_health` | Tizim diagnostikasi | — |
| `integration_log`, `integration_log_entry` | Kompaniyaning 1C so'rovlari jurnali | — |

Kompaniya vositalari `company_id` oladi (berilmasa — ulanishning standart kompaniyasi; bitta kompaniyali ulanishda —
o'sha). `tools/list` faqat hozir ruxsat etilgan vositalarni ko'rsatadi; chaqiruvda ruxsat yana tekshiriladi.

Misol (Claude Code ichida, oddiy so'z bilan): «Lola Market da kecha eng ko'p sotilgan 10 ta tovar» → AI `describe_data`,
keyin `query` (`SELECT … FROM sale_items JOIN sales … GROUP BY … ORDER BY … LIMIT 10`). «Hydrolife brendini qo'sh» →
`list_actions(query="brand")` → `perform_action(path="/retail-admin/catalog/brand", form={"name": "Hydrolife"}, reason=…)`
→ natijada `action_id`; xato bo'lsa `undo_action(action_id)`.

## 5. Xavfsizlik qoidalari (yumshatma)

- **MX Agent bilan bitta mexanizm**: o'qish — `scope.scoped_select` (qo'riqchi: bitta o'qiydigan buyruq, READ ONLY,
  vaqt chegarasi, `pg_*` / fayl funksiyalari taqiqlangan); yozish — `actions.check_admin_action` + panelning o'z POST yo'li
  ulanish egasi nomidan ichki so'rov bilan (5 daqiqalik ichki token, `via: mcp`; jarayondan tashqariga chiqmaydi). Panel
  qila olmaydigan narsani MCP ham qila olmaydi.
- **`actions.EXCLUDED`** o'sha: kirish / chiqish, kompaniya almashtirish, filial / kompaniyani tozalash, kalitlar, parollar,
  foydalanuvchi ruxsati, fayl yuklash, AI sozlamalari (shu jumladan MCP sahifasining o'zi) — MCP orqali ham yo'q. Maxfiy
  maydonli forma (parol, token…) rad etiladi.
- **SQL yozuv** — faqat `READ_WRITE` + `mcp_write` + `ai_sql_write`; sxema buyruqlari (DROP, ALTER, TRUNCATE…) va WHERE
  siz UPDATE / DELETE rad.
- **Jurnal va qaytarish**: har yozuv kompaniya bazasida egasining MX Agent suhbati «MCP orqali bajarilgan amallar» ga
  (`ai_chats.source = 'MCP'`) amal kartasi bo'lib tushadi (`decided_by = «login · MCP»`, `payload.via = MCP`), o'zgarishlar
  jurnali (`ai_action_changes`) bilan — panelda ham ko'rinadi va u yerdan ham qaytariladi; MX Agent «Tekshiruv → Amallar»
  da ham. Har kompaniya chaqiruvi `ai_audit` ga (model «MCP · ulanish nomi»). Har chaqiruv markaziy `mcp_calls` ga
  (vosita, kompaniya, natija, qisqa xulosa — kalitsiz, 90 kun) — sahifadagi «Foydalanish jurnali».
- **Maxfiylik rejimi**: kompaniyada MX Agent maxfiylik rejimi (`privacy`) yoqilgan bo'lsa MCP natijalari ham niqoblanadi
  — ma'lumot baribir tashqi AI ga ketadi. Parol / token ustunlari doim `***`.
- **Kalit logga tushmaydi**: Authorization sarlavhasi API logida yashirin; yashirin manzildagi kalit API logida
  (`api_log.service.redact_path` / `redact_tokens`) va uvicorn access logida (`service.install_log_mask`) `mxmcp_live_***`
  bo'lib yoziladi; sozlama namunalari bor javob tanasida ham niqoblanadi.
- **Noto'g'ri kalit**: bir IP dan 10 daqiqada 20 ta xato urinishdan keyin 429 (jarayon xotirasida, engil himoya).
  Brauzerdan begona `Origin` bilan kelgan so'rov — 403 (DNS rebinding; ruxsat etilganlar `MCP_ALLOWED_ORIGINS`).
- **Tenant aniqlash**: `TenantMiddleware` `mxmcp_…` kalitini kompaniyalar bo'ylab qidirmaydi (legacy token yo'li) —
  har vosita o'z `company_id` si bilan `tenant_session` ochadi.

## 6. Protokol tafsilotlari

- `POST /mcp` (sarlavha bilan) yoki `POST /mcp/k/<kalit>` — JSON-RPC 2.0: `initialize`, `notifications/initialized`,
  `ping`, `tools/list`, `tools/call`; to'plam (batch, 2025-03-26) ham. Javob `application/json`; faqat bildirishnoma /
  javob — `202` tanasiz. Server holatsiz — `Mcp-Session-Id` berilmaydi. `GET` / `DELETE /mcp` — `405`.
- `MCP-Protocol-Version` sarlavhasi qo'llanmaydigan versiya bo'lsa — `400`.
- Xatolar: kalit yaroqsiz / bekor — `401` (`WWW-Authenticate: Bearer`), egasi bloklangan / ruxsat yo'q — `403`,
  JSON-RPC: `-32700` (JSON o'qilmadi), `-32600`, `-32601` (usul yo'q), `-32602` (noma'lum vosita), `-32001` (kirish).
  `error.data.code`: `MCP_TOKEN_INVALID`, `MCP_TOKEN_REVOKED`, `MCP_OWNER_GONE`, `MCP_OWNER_BLOCKED`, `MCP_NOT_ALLOWED`.
- Vosita xatosi (ruxsat yo'q, SQL xato, amal rad etildi) — JSON-RPC xatosi EMAS: `result.isError = true`, matn o'zbekcha
  — AI o'qiydi va boshqa yo'l tanlaydi. Natija matni JSON, 60 000 belgigacha.
- OAuth hozircha yo'q: Claude Desktop / claude.ai uchun yashirin manzil ishlatiladi.

## 7. Markaziy jadvallar (Alembic yo'q — `ensure_control_schema`)

- `mcp_connections`: `owner_id` (control_users.id), `name`, `prefix`, `token_hash` (unique), `mode`, `company_id`
  (NULL — hamma), `default_company_id`, `created_by/at`, `last_used_at`, `last_ip`, `last_client`, `uses`,
  `revoked_at/by`.
- `mcp_calls`: `connection_id`, `owner_id`, `tool`, `company_id`, `ok`, `error`, `summary`, `duration_ms`, `ip`,
  `created_at`.
