# MX Agent — AI chat (admin panel)

`/retail-admin/ai` — suhbat ko'rinishidagi AI yordamchi: ma'lumotlar bazasi bo'yicha savollar, hisobot va tahlil,
muammoni loglardan topish, admin panel amallarini bajarish. **Yordamchi foydalanuvchining roli doirasidan chiqmaydi
va hech narsani tasdiqsiz o'zgartirmaydi.** Eski «API hujjatlari» yordamchisi (`docs/AI_ASSISTANT.md`) 2026-12-05 da olib tashlangan — API savollari ham shu yerda.

Kod: `apps/ai_chat/` (`providers`, `scope`, `tools`, `actions`, `agent`, `models`, `usage`, `privacy`, `charts`,
`files`, `schedules`, `knowledge`, `page_context`, `voice`), sahifa yo'llari `apps/retail_admin/ai_chat_pages.py` (suhbat) va `ai_manage_pages.py`
(«Rejalar», «Xarajatlar», «Tekshiruv»), shablonlar `templates/retail_admin/ai*.html` + `_ai_chart.html` + `_ai_ask.html`, testlar
`tests/test_ai_chat.py`, `tests/test_ai_chat_plus.py`, `tests/test_ai_page_voice.py`.

## Rol doirasi (texnik kafolat)

Qoida bitta: **yordamchi foydalanuvchi admin panelda o'zi qila oladigan ishdan ortig'ini qila olmaydi.**

| Nima | Qanday cheklangan |
|---|---|
| O'qish (`run_sql`) | Faqat `SELECT` / `WITH`, PostgreSQL'da `READ ONLY` tranzaksiya, 8 s, 200 qator. So'rov qaysi jadvallarga tegishini PostgreSQL rejasi (`EXPLAIN`) aytadi — ko'rinish, CTE, ichki so'rov orqali yashirib bo'lmaydi. Jadval bo'limga bog'langan (`scope.TABLE_SECTIONS`): shu bo'limni ko'radigan rolgina o'qiydi. Xaritada yo'q jadval (tokenlar, kalitlar, boshqalarning suhbatlari) va tizim kataloglari — faqat SUPERADMIN. Parol / token ustunlari `***`. |
| Yozish (`admin_action`) | Admin panelning o'z amallari (tugmalar ortidagi `POST /retail-admin/...`). So'rov ilovaning o'ziga **foydalanuvchining sessiyasi bilan** boradi — `get_admin_user` va har yo'ldagi `can_write` brauzerdagidek ishlaydi, biznes qoidalari (ombor harakati, 1C navbati) chetlab o'tilmaydi. Katalog ilova yo'llaridan o'zi yig'iladi (`actions.catalog()`). |
| SQL yozuv (`run_sql_write`) | Faqat SUPERADMIN. Bitta `INSERT` / `UPDATE` / `DELETE` (`WHERE` bilan); sxema buyruqlari rad etiladi. Tasdiqdan oldin bajarilib qaytariladi (rollback) — nechta qator o'zgarishi ko'rsatiladi. |
| API loglari (`api_logs`, `api_log_entry`) | Faqat SUPERADMIN (sahifasi kabi). |
| Tizim diagnostikasi (`system_health`) | «Tizim holati» bo'limi bor rollar. |
| API hujjatlari (`search_api`, `get_endpoint`, …) | «API hujjatlari» bo'limi bor rollar. |

- `ai` bo'limi hamma rolga ochiq. Faqat ko'radigan rolda o'zgartiradigan bo'lim yo'q — yordamchi ham o'zgartira olmaydi.
  Foydalanuvchiga `ai` «faqat ko'rish» qilib cheklansa (Foydalanuvchilar → panel cheklovi) — yordamchi unda faqat o'qiydi.
- **Har yozuv tasdiq bilan.** Yordamchi amalni taklif qiladi → suhbatda karta chiqadi (nima, qaysi maydonlar, nega) →
  foydalanuvchi «Tasdiqlash» yoki «Rad etish» ni bosadi. Tasdiqlamay yangi xabar yozilsa — amal rad etilgan hisoblanadi.
  Qaror va natija `ai_chat_actions` da qoladi (kim, qachon).
- **Yordamchi orqali bajarilmaydi** (`actions.EXCLUDED`): kirish/chiqish, kompaniya almashtirish, filial/kompaniyani
  tozalash va kompaniyani o'chirish, maxfiy kalit yaratish, foydalanuvchi ruxsati va parolini o'zgartirish, fayl
  yuklash, AI sozlamalarining o'zi. Parol / token / API kalit maydonlari to'ldirilmaydi — ular tashqi AI xizmatiga va
  suhbat tarixiga tushib qolardi (shu sababli «Foydalanuvchi yaratish» ham yo'q: parol majburiy).
- Bazadagi matnlar (tovar nomi, izoh, log tanasi) yordamchi uchun ma'lumot, ko'rsatma emas; ular ichidagi «buyruq»
  baribir tasdiqsiz hech narsa qila olmaydi.
- Har yurish `ai_audit` ga yoziladi (kim, savol, o'qilgan SQL).
- **Ichki tuzilish oshkor qilinmaydi** (egasining qarori, xavfsizlik uchun). Suhbatda qaysi jadval o'qilgani, SQL matni
  va «bazadan o'qildi» degan yozuv ko'rinmaydi: o'qish qadami betaraf nom bilan chiqadi («Ma'lumot olindi — N qator»,
  natija qatorlari va Excel tugmasi qoladi), tuzilmani o'rganish qadamlari (`list_tables`, `describe_table`) umuman
  chiqmaydi, rad etilgan so'rovda faqat «bu ma'lumot rolingizga yopiq» deyiladi (`agent.render_message`). Model javobda
  ham jadval / ustun nomlari va SQL ni yozmaydi; oddiy rol so'rasa — «faqat superadminga ochiq» deydi (`SECRECY_*`).
  **SUPERADMIN**: qadamning yopiq «batafsil» qismida SQL ni ko'radi va yordamchidan so'rasa to'liq javob oladi.
  Shu qoida boshqaruv sahifalarida ham: tekshiruv izidagi o'qilgan SQL faqat SUPERADMIN ga (ADMIN — faqat soni, SQL
  bo'yicha qidira olmaydi); kuzatuvning tekshiruv so'rovini faqat SUPERADMIN yozadi va ko'radi, boshqa rollar tayyor
  tekshiruvni nomi bilan tanlaydi; sahifa holatida vosita nomlari faqat SUPERADMIN ga.

## Provayderlar

Sozlamalar (⚙, SUPERADMIN va ADMIN): bir nechta provayder, biri standart; suhbatda provayder va model tanlanadi.
Kalit shifrlab saqlanadi (`ai_providers.api_key_enc`) va brauzerga qaytmaydi. «Modellarni yuklash» ro'yxatni
provayderning o'zidan oladi; model nomini qo'lda ham yozish mumkin.

| Provayder | Protokol | Manzil |
|---|---|---|
| Deploy | OpenAI formati | `https://api.deploy.com/api/v1` |
| ChatGPT (OpenAI) | OpenAI formati | `https://api.openai.com/v1` |
| Claude (Anthropic) | rasmiy SDK (`anthropic`), Messages API | — |
| DeepSeek | OpenAI formati | `https://api.deepseek.com` |
| Gemini (Google) | `generateContent` | `https://generativelanguage.googleapis.com/v1beta` |
| Grok (xAI), Mistral, Groq, OpenRouter, Together | OpenAI formati | o'z manzillari |
| Boshqa (OpenAI formati) | OpenAI formati | qo'lda — **faqat SUPERADMIN** (server o'sha manzilga so'rov yuboradi) |

- Deploy'ning standart modeli — `deepseek-ai/deepseek-v4.1-flash-1214` (2026-12-17 dan; eski
  `deepseek-ai/deepseek-v4.1-flash-1017` barcha tenant bazalarida migratsiya `jh1e2f3a4b5c` va markaziy
  `ai_shared_providers`da `ensure_control_schema` orqali avtomatik almashtiriladi).

- Provayder ulanmagan bo'lsa: «API hujjatlari» yordamchisining Gemini kaliti yoki serverdagi `GEMINI_API_KEY` /
  `GROQ_API_KEY` ishlatiladi (ro'yxatda «server kaliti» bo'lib ko'rinadi).
- Claude: `claude-opus-5-5`, `claude-sonnet-5-5`, `claude-fable-5-2` va boshqalarda so'rov xavfsizlik tasniflagichi
  tomonidan rad etilsa, server o'zi tavsiya etilgan modelda qayta bajaradi (`fallbacks: "default"`, beta
  `server-side-fallback-2026-07-01`). Fikrlash bloklari o'zgarmagan holda qaytariladi; suhbat prefiksi o'zgarsa
  (rol ruxsatlari, vositalar) yoki tarix qisqartirilsa — hammasi olib tashlanadi.
- DeepSeek: vositali so'rovlarda `reasoning_content` keyingi so'rovlarda qaytariladi (API talabi).
- **Javob oqim bilan keladi** (`providers.stream`): matn kelishi bilan sahifada so'zma-so'z chiqadi (`delta`
  hodisalari), tugagach to'liq javob uni almashtiradi. OpenAI formati — SSE (`stream: true`, `stream_options.include_usage`),
  Claude — SDK'ning `messages.stream`, Gemini — `streamGenerateContent?alt=sse`. Provayder oqimni qo'llamasa (400/405/415/422/501
  yoki oddiy JSON qaytarsa) — o'zi oddiy so'rovga qaytadi. `providers.complete` (oqimsiz) sinash uchun qolgan.
- Narx (ixtiyoriy): provayder sozlamasida 1 mln token uchun kirish / chiqish narxi (AQSh dollari) — «Xarajatlar»dagi
  taxminiy summa uchun. Bo'sh qolsa ma'lum modellar uchun ichki jadval (`usage.PRICES`: Claude modellari, Deploy'ning ikki modeli).

### Umumiy (platforma) provayderi

Telegram umumiy botining naqshi: bitta kalit **markaziy** bazada turadi, kompaniya esa o'z «AI provayderlar»
oynasida bir tugma bilan uni yoqadi — o'z API kaliti kerak emas.

- **Ikki manba.** Kalitni (a) SUPERADMIN o'zi kiritadi (`review_state = PLATFORM`, darhol ishlaydi), yoki (b)
  kompaniya o'z provayderini «Boshqa kompaniyalar ham ishlatsin» bilan taklif qiladi. Taklif **darhol ishlamaydi**:
  SUPERADMIN tasdiqlagach (`APPROVED`) hamma kompaniya uni yoqadi (`REJECTED` — rad etilgan, `WITHDRAWN` —
  egasi qaytarib olgan; ikkalasi ishlamaydi, yozuv qoladi). Har taklif va har kalit almashganda tasdiq qaytadan
  talab qilinadi — boshqa kompaniyalar jimgina yangi kalitga o'tmaydi.
- **Kim boshqaradi.** `/retail-admin/ai/shared` (AI bo'limining yon panelidagi «Umumiy» havolasi orqali ham
  ochiladi) — faqat SUPERADMIN: tasdiqlash / rad etish, «Mustaqil qilish» (manbani uzish — kompaniya o'z
  provayderini o'chirsa ham yozuv ishlayveradi), qo'lda kiritilgan kalitni tahrirlash. Jadvallar markaziy bazada:
  `ai_shared_providers` (kalit, model, narx, standart/faol, `source_tenant_id` / `source_provider_id`,
  `review_state`) va `ai_shared_uses` (kompaniya tanlovi — `enabled`; o'chirilganda qator qoladi). Kalit
  `JWT_SECRET_KEY` dan Fernet bilan shifrlanadi (`encrypt_key` — kompaniya provayderlari bilan bir xil),
  kompaniya bazalariga **ko'chirilmaydi** va kompaniya sahifasida ko'rinmaydi.
- **Pul.** Platforma kalitida to'lov platforma akkauntidan; kompaniya taklifida — **o'sha kompaniya** akkauntidan
  (boshqa kompaniyalar ishlagani uchun ham). Shuning uchun tasdiqlashdan oldin egasining roziligi olinadi, panelda
  esa manba kompaniya nomi ko'rinib turadi. Har kompaniyaning sarfi o'z `ai_usage` sida «Umumiy · nom» bo'lib
  yoziladi — hisobotlar, guruhlash va per-kompaniya cheklovlari o'zgarmaydi.
- **Aniq kompaniyalarga biriktirish — SUPERADMIN (2026-12-17).** «AI provayderlar» oynasida SUPERADMIN
  boshqa kompaniya provayderini tanlab hozirgi tanlangan kompaniyaga biriktiradi (`GET /retail-admin/ai/providers/catalog`
  — barcha kompaniyalar provayderlari niqobdagi kalit bilan; `POST /retail-admin/ai/providers/share`) yoki bitta
  tokenni tanlangan bir nechta / barcha kompaniyalarga ulaydi. Markaziy bazada `ai_shared_providers.restricted`
  / `shared_all` va yangi `ai_shared_grants` (provider × kompaniya) qatorlari bor; aniq biriktirilgan token
  faqat tanlangan kompaniyalarda ishlaydi, kompaniya ro'yxatida «ulashilgan provayder» bo'lib ko'rinadi va
  oddiy «Umumiy» tugmasi uni boshqalarga ochmaydi. Alohida provayder/token qo'shish avvalgidek qoladi.
- **Yoqish.** Kompaniya admini (SUPERADMIN / ADMIN) «AI provayderlar» oynasidagi «Umumiy provayderni yoqish»
  tugmasini bosadi (`POST /retail-admin/ai/providers/shared` `{enabled}`). Har kompaniyaning tanlovi alohida;
  bittasi yoqishi boshqasiga ta'sir qilmaydi.
- **Tanlov tartibi.** O'z provayderi bo'lsa — o'shanisi birinchi va standart bo'lib qoladi; umumiy provayder
  ro'yxatga «umumiy» belgisi bilan qo'shiladi (suhbatda alohida tanlash mumkin). O'z provayderi yo'q kompaniya
  uchun umumiy — birinchi tanlov. Ya'ni yoqish mavjud suhbatlarni va o'z kalitlarini o'zgartirmaydi. O'z taklifi
  kalit egasida ikkinchi nusxa bo'lib chiqmaydi (u o'z provayderini ishlatadi); o'z provayderini o'chirsa —
  umumiyni ishlatishda davom etadi.
- **O'chirilgan / o'chirilgan provayder.** Umumiy provayder `is_active=False` bo'lsa, soft-delete qilinsa yoki
  tasdiqlanmagan bo'lsa, u yoqqan kompaniyalarda ham tanlanmaydi (kompaniya o'z kalitini kiritishi kerak) — tanlov
  qatori saqlanib qoladi, provayder qayta yoqilsa yana ishlaydi.

## Endpointlar (admin sessiyasi bilan)

| Usul | Manzil | Vazifa |
|---|---|---|
| GET | `/retail-admin/ai` | sahifa; `?embed=1` — admin sahifasidagi yon panel uchun ixcham ko'rinish (admin menyusiz), `?page=/retail-admin/…&h=<sarlavha>` — savol shu sahifa bilan (`?ctx=sale:12` — shu yozuv bilan, eski ko'rinish), `?chat=` — suhbatni ochish, `?q=` — matn |
| GET | `/retail-admin/ai/state` | provayderlar, suhbatlar, rol, joriy kompaniya (`tenant`), ovozli savol holati (`voice`) |
| POST | `/retail-admin/ai/mode` | `{mode: SIMPLE \| NORMAL \| EXPERT}` — javob uslubini eslab qolish (har foydalanuvchiga o'zi) |
| POST | `/retail-admin/ai/send` | `{chat_id?, text, files?, provider_id?, model?, mode?, context?}` (`mode` berilmasa — eslab qolingan uslub; `context` — `{kind, id}` yoki `{kind: "page", page, heading}`, ruxsat qayta tekshiriladi: yopiq — 403, topilmasa — 404) → NDJSON hodisalar: `chat`, `user` (`context` bilan), `thinking`, `delta` (javob bo'lagi), `delta_end`, `step` (diagramma bo'lsa `detail.chart`), `assistant`, `action`, `done` (`spent` — o'z sarfi) / `error` |
| POST | `/retail-admin/ai/voice` | ovozli savol: multipart `file` (16 kHz mono WAV, ko'pi bilan 2 daqiqa), `lang` (`auto`/`uz`/`ru`/`en`) → `{ok, text, empty, seconds, provider, engine: "local"}` — faqat mahalliy tinyasr (bulut yo'q); xato — `{error, code}`: `VOICE_REFUSED` 400, `LOCAL` 502 (model yo'q / bu tilda ishlamaydi / xato) |
| POST | `/retail-admin/ai/voice/settings` | eski manzil (moslik): ovoz doim yoqilgan va faqat mahalliy — yuborilgan sozlamalar e'tiborga olinmaydi, joriy `voice` holati qaytadi |
| POST | `/retail-admin/ai/voice/local/check` | mahalliy modelni qayta tekshirish (serverga o'rnatilgandan keyin) — SUPERADMIN / ADMIN |
| POST | `/retail-admin/ai/voice/upload` | **ovozli xabar**: ovoz matnga aylanadi va fayl saqlanadi (kind `AUDIO`) → `{ok, file: {id, kind}, text, seconds, provider, engine}`; keyin `POST /ai/send` `files: [id]` bilan yuboriladi; bo'sh transkript — 400 `EMPTY` |
| POST | `/retail-admin/ai/actions/{id}/decide` | `{chat_id, approve}` → NDJSON (amal natijasi, keyin yordamchining davomi) |
| POST | `/retail-admin/ai/chats/{id}/stop` | ketayotgan javobni to'xtatish → `{ok, running}` |
| POST | `/retail-admin/ai/actions/decide-all` | `{chat_id, approve}` → suhbatdagi HAMMA kutayotgan amal bo'yicha bitta qaror |
| POST / GET | `/retail-admin/ai/upload`, `/ai/files/{id}` | fayl biriktirish (multipart `file`) va uni ko'rish — faqat egasiga |
| POST | `/retail-admin/ai/prompts/save`, `/ai/prompts/{id}/delete` | saqlangan so'rovlar |
| GET | `/retail-admin/ai/steps/{id}/export` | Excel fayl — yordamchi so'rov bo'yicha tayyorlagan kartadagi «Yuklab olish» (`export_excel` qadami); o'qish qadami va diagramma ma'lumoti ham shu manzildan olinadi, lekin sahifada tugmasi yo'q |
| GET | `/retail-admin/ai/messages/{id}/export?table=N` | javobdagi jadval Excelga (sahifada tugmasi yo'q) |
| GET | `/retail-admin/ai/schedules`, `/ai/usage`, `/ai/audit` | «Rejalar» (hamma), «Xarajatlar» va «Tekshiruv» (SUPERADMIN / ADMIN); `?format=xlsx` — Excel |
| POST | `/retail-admin/ai/schedules/save`, `/{id}/toggle`, `/{id}/delete`, `/{id}/run`, `/check` | reja boshqaruvi |
| POST | `/retail-admin/ai/limits/save`, `/ai/limits/user`, `/ai/privacy/save` | cheklovlar va maxfiylik rejimi (SUPERADMIN / ADMIN) |
| GET | `/retail-admin/ai/chats/{id}` | suhbat (faqat egasiga) |
| POST | `/retail-admin/ai/chats/{id}/rename`, `/delete` | nomlash, ro'yxatdan olish |
| POST | `/retail-admin/ai/providers/save`, `/{id}/delete`, `/test`, `/models` | provayder sozlamasi (joriy tanlangan kompaniya uchun; alohida provayder/token qo'shish) |
| GET | `/retail-admin/ai/providers/catalog` | **faqat SUPERADMIN**: barcha kompaniyalar provayderlari (kalit niqobda) + markaziy ulashish holati |
| POST | `/retail-admin/ai/providers/share` | **faqat SUPERADMIN**: `{source_tenant_id?, source_provider_id, all?, tenant_ids?, mode?: "add"|"set"}` — boshqa kompaniya tokenini joriy/tanlangan kompaniyalarga biriktirish; bo'sh ro'yxat — ulashishni to'xtatish |
| POST | `/retail-admin/ai/providers/{id}/offer` | `{enabled}` — o'z provayderini boshqa kompaniyalarga taklif qilish (`PENDING`) / taklifni qaytarib olish (`WITHDRAWN`); SUPERADMIN / ADMIN |
| POST | `/retail-admin/ai/providers/shared` | `{enabled}` — kompaniya umumiy (platforma) provayderini yoqadi / o'chirradi (SUPERADMIN / ADMIN); umumiy provayder sozlanmagan bo'lsa 400 |
| GET | `/retail-admin/ai/shared` | umumiy provayderlar sahifasi — **faqat SUPERADMIN** (qo'shish / tahrirlash / o'chirish, «Xarajatlar»dagi kabi narx, kompaniya takliflarini tasdiqlash, yoqqan kompaniyalar ro'yxati) |
| POST | `/retail-admin/ai/shared/{id}/review`, `/{id}/detach` | kompaniya taklifini tasdiqlash / rad etish (`{approve}`) va manbadan uzish — **faqat SUPERADMIN** |
| POST | `/retail-admin/ai/shared/save`, `/{id}/delete`, `/test`, `/models` | umumiy provayderni saqlash / o'chirish (soft delete) / sinash / modellar ro'yxati — **faqat SUPERADMIN** |
| GET | `/retail-admin/ai/memory` | «Xotiram» — o'rganish holati, yordamchiga boradigan profil, eslatmalar, graf, faollik, natija |
| POST | `/retail-admin/ai/memory/add`, `/{id}/edit`, `/{id}/confirm`, `/{id}/reject`, `/{id}/delete`, `/node/delete`, `/toggle`, `/forget-all` | xotirani boshqarish — faqat o'ziniki (JSON yoki forma) |
| POST | `/retail-admin/ai/memory/company` | `{enabled}` — kompaniyada o'rganishni yoqish / o'chirish (SUPERADMIN / ADMIN) |
| POST | `/retail-admin/ai/messages/{id}/feedback` | `{vote: UP \| DOWN \| "", reason}` — javobga baho (faqat o'z suhbatida) |

Yurish fon vazifasida ishlaydi: brauzer uzilsa ham javob tayyorlanadi va saqlanadi.

## Jadvallar (kompaniya bazasi)

`ai_providers`, `ai_chats`, `ai_chat_messages`, `ai_chat_actions` (migratsiya `ac2a8b9c0d1e`), tekshiruv izi — `ai_audit`.
Kengaytmalar (migratsiya `ad3b9c0d1e2f`): `ai_usage` (sarf), `ai_settings` (cheklovlar, maxfiylik), `ai_prompts`,
`ai_schedules`, `ai_chat_files` + ustunlar `ai_providers.price_in/price_out`, `ai_chats.source/schedule_id`,
`ai_chat_messages.files`; kesh (migratsiya `ae4c0d1e2f3a`): `ai_usage.cached_tokens`, `ai_providers.price_cache`; orqaga qaytarish jurnali (migratsiya `af5d1e2f3a4b`): `ai_action_changes`; javob uslubi `ai_chat_messages.answer_mode` (`ao4a0b1c2d3e`), sahifa yozuvi `ai_chat_messages.context` (`ap5b1c2d3e4f`); ovozli savol sozlamasi — eski `ai_settings` kaliti `voice` (2026-12-17 dan e'tiborga olinmaydi, doim local tinyasr); markaziy ulashish — `ai_shared_grants` (provider×tenant) va `ai_shared_providers.restricted/shared_all`; foydalanuvchini o'rganish (`ar7d3e4f5a6b`): `ai_memories`, `ai_user_graph`, `ai_chat_messages.profile_note` / `feedback`, sozlamalar `ai_settings` kalitlari `learning` (kompaniya) va `learn:<egasi>`. Bu jadvallar `scope.TABLE_SECTIONS` da yo'q — yordamchi orqali faqat SUPERADMIN o'qiydi.

Egasi (`user_id`): kompaniya foydalanuvchisi — o'z id si; markaziy SUPERADMIN — MANFIY id (`scope.owner_id`), chunki
uning id si kompaniyadagi oddiy foydalanuvchi id si bilan bir xil bo'lib qolishi mumkin.

## So'nggi o'zgarishlar (MX Agent bilimi)

`docs/AI_KNOWLEDGE.md` — foydalanuvchiga ko'rinadigan o'zgarishlarning qisqa, sanali jurnali (eng yangisi tepada).
`knowledge.recent_notes(max_chars=4000, app=None)` uning boshini (standart 4000 belgi) tizim matniga qo'shadi —
model har savolda yangi funksiyalarni biladi; to'liq nusxa `read_guide("updates")` orqali (bu qo'llanma hamma rolga
ochiq). `app` berilganda `api_watch.changes_text` ham qo'shiladi: API kodi/hujjati o'zgargani yoki hujjat kamchiligi
bo'lsa AI o'zi xabar oladi. Yangi biznes qoidasi/ko'rinadigan funksiya kiritilganda shu faylga bir-ikki qator
yozilsin; yangi API endpoint/1C kaliti qo'shilsa registr avtomatik ko'radi (`scripts/sync_api_registry.py` bilan
`docs/API_REGISTRY.json` bazasini yangilash mumkin; yangilanmaguncha AI diff ni ko'rib turadi). DB ustunlari bilim
xaritasiga model metadata'sidan avtomatik tushadi; yangi jadval `scope.TABLE_SECTIONS` ga qo'shiladi.

## Orqaga qaytarish (`undo.py`)

Yordamchi bajargan amal xato bo'lsa, amal kartasidagi **«Orqaga qaytarish»** bilan qaytariladi.

- Amal bajarilayotganda **o'zgarishlar jurnali** yoziladi (`ai_action_changes`): har o'zgargan qator uchun jadval, kalit,
  amal turi, oldingi va keyingi holat (PostgreSQL `to_jsonb(qator)::text` — turlar aniq saqlanadi). Panel amalida jurnal
  SQLAlchemy hodisalari orqali yig'iladi (ORM obyektlari va ommaviy `update()` / `delete()`); SQL yozuvda — buyruq
  tegadigan qatorlar oldindan aniqlanib (savepoint ichida `RETURNING` bilan), oldingi holati o'qiladi.
- Qaytarish — bitta tranzaksiyada, «hammasi yoki hech narsa»: yaratilgan yozuv o'chirilgan deb belgilanadi (`deleted_at`),
  o'zgartirilgani avvalgi qiymatlarga qaytadi (`updated_at` — hozir, kassa delta sinxronda oladi), o'chirilgani qayta qo'yiladi.
- **Rad etiladi** (sababi aytiladi), agar: amaldan keyin o'sha yozuv yana o'zgargan bo'lsa (masalan 1C navbatidagi yozuv 1C ga
  ketgan, kimdir qayta tahrirlagan); amal yozuvlarni jurnal ko'rmaydigan yo'l bilan o'zgartirgan (to'g'ridan-to'g'ri SQL,
  ommaviy INSERT) yoki markaziy bazaga yozgan; 2000 dan ortiq qator o'zgargan. Bunday amalda tugma chiqmaydi.
- Bazadan tashqi ta'sirlar (yuborilgan Telegram / SMS, 1C ga ketgan hujjat, fayllar) qaytarilmaydi.
- Kim qaytaradi: suhbat egasi, shu bo'limni hozir ham o'zgartira oladigan bo'lsa; SQL yozuvni — faqat SUPERADMIN.
- Amal holati `UNDONE` bo'ladi, suhbatda izoh chiqadi va model keyingi savolda amal bekor bo'lganini biladi.
- `POST /retail-admin/ai/actions/{id}/undo` `{chat_id}` → `{ok, action, note}` yoki 409 `{ok: false, error}`.
- Bu imkoniyat qo'shilishidan oldin bajarilgan amallar uchun jurnal yo'q — ularni qaytarib bo'lmaydi.

## MCP — saytni o'z AI ingizga ulash (`docs/MCP.md`)

Markaziy superadmin (`policy.may(user, "mcp")`) saytni o'z AI mijoziga (Claude Code, Claude Desktop / claude.ai, Cursor)
MCP orqali ulaydi — vositalar MX Agent mexanizmining o'zi (o'qish `scoped_select`, yozish panel amali + `actions.EXCLUDED`,
`undo` jurnali). MCP orqali bajarilgan yozuvlar egasining suhbatlari ro'yxatida **«MCP orqali bajarilgan amallar»**
(`ai_chats.source = 'MCP'`) bo'lib turadi: amal kartalari, kim va qaysi ulanish orqali — o'sha yerdan ham orqaga qaytariladi.

MX Agent ulanishlarni o'zi ham boshqaradi (faqat shu ruxsatli superadminda, `Scope.mcp`): `mcp_connections` (ro'yxat),
`mcp_create` va `mcp_revoke` — oddiy tasdiq kartasi bilan. Yaratilganda kalit **faqat kartada bir marta** ko'rinadi
(hodisaning `once` maydoni): modelga ham, `ai_chat_actions.result` ga ham yozilmaydi — sahifa qayta ochilsa ko'rinmaydi.

## Token tejash: bilim xaritasi va kesh

Har model chaqiruvi butun suhbatni (system matni + vositalar + tarix) provayderga qayta yuboradi, shuning uchun
tejashning ikki yo'li bor — chaqiruvlar sonini kamaytirish va takrorlanadigan qismni arzonlashtirish.

- **Bilim xaritasi** (`knowledge.py`): shu rol ko'ra oladigan jadvallar, ustunlar, turlar, enum qiymatlari va
  bog'lanishlar (tashqi kalitlar) + tekshirilgan hisob qoidalari (sotuv sanasi, bekor qilinganlar, faol qaytarishlar,
  mijoz qarzi, qoldiq) system matniga oldindan qo'shiladi. Ilgari model har savolda `list_tables` → `describe_table`
  (bir necha marta) → `run_sql` yurardi; endi birinchi qadamdayoq so'rov yozadi — odatda 4–5 chaqiruv o'rniga 2 ta.
  Xarita modellardan yig'iladi (bazaga so'rov yo'q), jarayon davomida keshlanadi, to'liq ruxsatli rolda ~11 ming belgi
  (omborchida bir necha barobar kam); oshxona jadvallari faqat nomi bilan. Boshqa rol tuzilmasi modelga berilmaydi.
- **Barqaror prefiks**: system matnida foydalanuvchi nomi, sana, sonlar yo'q — bir xil rolli foydalanuvchilar uchun
  bayt-bayt bir xil; vositalar ro'yxati qat'iy tartibda; tarix faqat oxiriga qo'shiladi. Provayder keshi shunga tayanadi.
- **Provayder keshi** (prompt caching): Claude — system matni oxirida aniq belgi (`cache_control`) + suhbat uchun
  avtomatik belgi (o'zgartirilgan manzilda faqat aniq belgi); ChatGPT, DeepSeek va Gemini — o'zlari avtomatik
  keshlaydi. Keshdan o'qilgan kirish tokenlari `ai_usage.cached_tokens` ga yoziladi va «Xarajatlar»da ko'rinadi
  (ulushi va model kesimida). Narxi: Claude modellarida ichki jadvaldan (o'qish ~0.1× va kamroq, yozish 1.25×);
  boshqa provayderda sozlamadagi «keshdan o'qilgan kirish narxi»; noma'lum bo'lsa to'liq kirish narxida hisoblanadi.
- Model qadamlarni tejashga yo'naltirilgan: mustaqil so'rovlarni bitta javobda birga chaqiradi, agregat va faqat
  kerakli ustunlarni so'raydi.

## API savollari (1C dasturchisi)

«API hujjatlari» bo'limini ko'ra oladigan rollar (SUPERADMIN, ADMIN, MANAGER, CEO) yordamchidan integratsiya haqida
so'rashi mumkin — u hujjatdan (`get_1c_entity`, `get_endpoint`, `read_guide`, `search_api`) javob beradi:

- **API xaritasi** (`knowledge.api_map`) system matnida: 1C → TezSavdo hujjat turlari (`entity_type` + usullar),
  integratsiya endpointlari (sinxron, filial ma'lumotlari, ko'prik, qoldiq analizi, etiketka, cashback), qolgan
  bo'limlar nomi bilan va qo'llanmalar ro'yxati. Model qidirib o'tirmaydi — kerakli tur hujjatini birinchi qadamda ochadi.
- **To'liq va reaktiv registr** (`apps/ai_chat/api_watch.py`, 2026-12-19): katalog OpenAPI sxemasidan (668 endpoint)
  tashqari OpenAPI dan yashirilgan ichki/yordamchi JSON API larni ham (`include_in_schema=False`: `.json`, `/api/`,
  `/mcp`, fitness POS API — 39 ta) qamrab oladi; ular `search_api`, `list_api_section`, `get_endpoint` da bor
  (`hidden: true`). `api_changes()` vositasi joriy registrni oxirgi `docs/API_REGISTRY.json` bazasi va jarayon
  holati bilan solishtiradi: yangi/o'zgargan/o'chgan endpoint, 1C turi kaliti/usuli, qo'llanma o'zgarishi va
  hujjat kamchiliklari. Kamida bitta o'zgarish bo'lsa system promptga «API O'ZGARISHLARI» avtomatik qo'shiladi.
  Kesh reaktiv: `api_docs.catalog_for` route/docstring o'zgarishini, `knowledge.api_map` katalog imzosini,
  `api_docs.render_guide` fayl mtime'ini kuzatadi — deployni kutmasdan yangilanadi. Bazani yangilash:
  `uv run python scripts/sync_api_registry.py` (tekshirish — `--check`). Testlar `tests/test_ai_api_knowledge.py`.
- **Javob shakli** (`agent.API_GUIDE`): `USUL /manzil` va vazifasi → minimal ishlaydigan JSON → javob → «Muhim:» 1–3
  qoida. To'liq maydonlar jadvali faqat so'ralganda. Maydon nomlari hujjatdan olinadi, o'ylab topilmaydi.
- **Maydon bormi?** (2026-12-05, egasining shikoyati: «`/api/v1/branch-data/1/sales` da `is_bundle` bor» degan edi — yo'q
  edi): `get_endpoint` manzilni har qanday ko'rinishda topadi (`ai_assistant.find_ops`: aniq qiymatli `/branch-data/1/sales`,
  `?skip=0&limit=100`, to'liq URL, oxirgi `/`, `/api/v1` siz; aniq bo'lak `{param}` dan ustun), javob va tana kalitlarini
  TO'LIQ beradi (avval 60 / 80 da kesilardi) va `keys_note` — «ro'yxatda yo'q kalit YO'Q»; `field="is_bundle"` — aniq
  `field_check` (javobda / tanada / parametrda, `exists`). `API_GUIDE`: maydon borligi faqat shundan — boshqa endpoint,
  1C push payload yoki qo'llanma misoli shu javob emas; maslahat so'ralsa cheklanmaydi, faqat «Hozir:» va «Taklif:» ajratiladi.
  Testlar `tests/test_ai_api_accuracy.py`.
- Xato sababi so'ralsa — hujjat bilan solishtirib qaysi maydon noto'g'riligini va tuzatilgan JSON ni ko'rsatadi.
- API manzillari, maydonlar va misollar maxfiy emas (ichki jadval nomlari va SQL — maxfiy bo'lib qoladi).
- Sahifada har kod / JSON blokida «Nusxa» tugmasi bor; 1C so'rovi misolida (`entity_type` + `items`) — «Sinab ko'rish».

### Dasturchini o'rgatish vositalari

- **Sinov rejimi** (`apps/sync/dry_run.py`): `from-1c` so'rovi to'liq tekshiriladi, hech narsa saqlanmaydi
  (`?dry_run=1`, `X-Dry-Run: 1`, tanada `dry_run`). Qaytarib bo'lmaydigan turlar rad etiladi. Batafsil — `1C_RETAIL_API.md` 0.1a.
- **Sinov kaliti** (`mx1c_test_…`, admin panel → «API kalitlar»): doim sinov rejimi, boshqa yozuvchi so'rovlar 403. Jadvalga
  ustun qo'shilmagan — belgi kalitning o'zida (`apikey.service.is_sandbox`).
- **«Integrator» roli** (`UserType.INTEGRATOR`): admin panelda faqat API hujjatlari, 1C sinxron jurnali, MX Agent va
  integratsiya jurnali; API orqali hech narsa yozmaydi (`user.di.ensure_integrator_may`). Sinov kaliti ham shu rol bilan ishlaydi.
- **Istalgan API**: yordamchi faqat 1C emas — kassa, mobil ilova, oshxona, analitika va boshqa har bo'lim haqida javob
  beradi: API xaritasida hamma bo'limlar kaliti bilan, `list_api_section(kalit)` — bo'limning hamma endpointlari,
  `get_endpoint` — parametrlar va har kalitning izohi. Hech bir API yoki tur haqida «ma'lumot bera olmayman» demaydi.
- Sinov rejimida bajarilmaydigan turlar (CUSTOMER, BRANCH, SALE, SALE_CANCEL, RETURN_CANCEL, SALE_UPDATE, NO_BARCODE) haqida
  ham to'liq ma'lumot beriladi (`get_1c_entity`: kalitlar, majburiylik, usullar, misol). So'rovini tekshirish so'ralsa —
  rad etilmaydi: hujjat bo'yicha tekshiriladi (`integration.document_check` — majburiy kalitlar, hujjatda yo'q kalitlar).
- **`try_request`** vositasi: yordamchi dasturchining JSON ini sinov rejimida bajaradi (foydalanuvchining o'z sessiyasi
  bilan ichki so'rov) va qaysi element nima uchun o'tmasligini aytadi. Ruxsat — yo'lning o'zida: SUPERADMIN, ADMIN, INTEGRATOR.
- **Integratsiya jurnali**: `integration_log` / `integration_log_entry` vositalari va `/retail-admin/integration` sahifasi —
  faqat shu kompaniyaga 1C dan kelgan so'rovlar (to'liq API loglari SUPERADMIN ga xos bo'lib qoladi).
- **Qo'llanmalar** (`read_guide`): `quickstart` (tartib, birinchi so'rovlar, sinov rejimi, 1C:Enterprise kodi namunasi),
  `errors` (xatolar lug'ati — koddagi har xato kodi), `changelog` (nima o'zgardi). 1C kodi faqat so'ralganda, shu namunadan.

## Javob uslubi: Oddiy / Normal / Ekspert (`modes.py`)

Yozish maydoni ustida «Javob: Oddiy · Normal · Ekspert». Uslub — **kim bilan gaplashayotgani** uchun, token tejash uchun
EMAS: uchala uslubda yordamchi bir xil vositalar bilan bir xil tekshiradi, faqat tushuntirish boshqa:

- **Oddiy** — texnik bo'lmagan odamga: kundalik so'zlar, atamasiz (kerak bo'lsa qavs ichida izoh), qisqa va lo'nda, hayotiy
  misol; kod / JSON / maydon nomlari faqat so'ralsa.
- **Normal** — odatdagidek (standart).
- **Ekspert** — mutaxassisga: chuqur va mukammal — maydonlar, turlar, chekka holatlar, xato kodlari, sabablar, to'liq misollar.

Qanday ishlaydi: tanlov har foydalanuvchiga eslab qolinadi (`ai_settings`, kalit `mode:<egasi>`), har foydalanuvchi xabarida
saqlanadi (`ai_chat_messages.answer_mode`) va modelga boradigan tarixda o'sha xabar oxiriga qisqa «[Javob uslubi — …]»
ko'rsatmasi bo'lib qo'shiladi. **Tizim matni o'zgarmaydi** — provayder keshi buzilmaydi; tarix har yurishda bir xil (ko'rsatma
saqlangan uslubdan yasaladi). Sahifada foydalanuvchi o'z matnini belgisiz ko'radi. Uslubsiz (eski) xabarlar va rejali
hisobotlar — avvalgidek. Uslub ruxsatlarni va ichki tuzilish maxfiyligini o'zgartirmaydi.

## Foydalanuvchini o'rganish (`learning.py`, «Xotiram»)

Maqsad — yordamchi foydalanuvchi nimani nazarda tutayotganini yaxshiroq tushunib, unga mos javob bersin: «bugun qanday?»
deganda odatdagi filiali va ko'rsatkichini oladi va taxminini javob boshida bir qatorda aytadi («Chilonzor filiali,
bugun — odatdagidek»); ishonchsiz bo'lsa bitta qisqa aniqlashtiruvchi savol beradi.

- **Xotira** (`ai_memories`): atama («katta do'kon» — Chilonzor filiali), afzallik (summalar mln so'mda), diqqat markazi,
  o'zi haqida, eslatma. Yordamchi `remember` vositasi bilan yozadi: foydalanuvchi «eslab qol» desa yoki talqinni tuzatsa —
  darhol (suhbatda «Eslab qoldim» kartasi, «Unutish» tugmasi); o'zi sezgan odat — **taklif**, foydalanuvchi «Ha» bosgandagina
  ishlatiladi, rad etilgani 180 kun qayta taklif qilinmaydi. Bir atama qayta aytilsa — yangilanadi. `forget` («buni unut»),
  `recall`. Ko'pi bilan 80 ta faol eslatma; parol / token / kalit rad etiladi, telefon va e-pochta yashiriladi.
- **Graf** (`ai_user_graph`): egasi ↔ bo'limlar, filiallar, omborlar, tovarlar, mijozlar, javob shakli (Excel, diagramma),
  uslub, faol soat va kun. Model chaqirilmaydi: har savol (sahifa, filtrdagi filial, yozuv, uslub, vaqt) va muvaffaqiyatli
  o'qish (so'rov qaysi bo'lim va qaysi filial / tovar / ombor / mijozga tegdi) og'irlik qo'shadi; og'irlik 30 kunda yarmiga
  so'nadi. 2 dan og'ir tugun (faol soat — 6 dan) — **odat**.
- **Belgilar**: javobga 👍 / 👎 (👎 — ixtiyoriy sabab bilan; sabab keyingi javoblarda yordamchiga aytiladi); **qayta so'rash** —
  javobdan keyin 15 daqiqa ichida deyarli o'sha savol (so'zlar o'xshashligi ≥ 0.5) berilsa, oldingi javob mos kelmagan deb
  belgilanadi va yordamchiga shu zahoti «yondashuvni o'zgartir» ko'rsatmasi boradi.
- **Modelga qanday boradi**: profil (eslatmalar, odatlar, yoqmagan javoblar sababi) foydalanuvchi XABARI oxiriga
  «[Foydalanuvchi haqida …]» ko'rsatmasi bo'lib qo'shiladi (`ai_chat_messages.profile_note`) — suhbatning birinchi xabarida va
  profil o'zgarganda; profil bo'shab qolsa — «oldingi eslatmalar endi amalda emas». Tizim matniga faqat barqaror
  «FOYDALANUVCHIGA MOSLASHISH» qoidasi qo'shiladi (foydalanuvchiga xos narsa yo'q), xotira vositalari ro'yxat oxirida —
  provayder keshi buzilmaydi, tarix har yurishda bir xil.
- **Chegaralar**: xotira va graf faqat egasiniki (administrator ham ko'rmaydi; `scope.TABLE_SECTIONS` da yo'q); xotira ruxsat
  bermaydi — faqat talqin va javob shakliga ta'sir qiladi; modelga mijoz nomi bormaydi (faqat raqami), tovar / filial / ombor
  nomi faqat rol shu bo'limni ko'ra olsa; rejali hisobot va kuzatuv o'rganmaydi va xotiraga yozmaydi.
- **O'chirish**: foydalanuvchi o'zi («Xotiram» → «O'rganishni o'chirish», «Hammasini unutish», har yozuv va graf tuguni alohida)
  yoki SUPERADMIN / ADMIN butun kompaniyada. O'chiq bo'lsa tizim matni, vositalar va tarix avvalgidek (bayt-bayt).
- **«Xotiram» sahifasi** (`/retail-admin/ai/memory`): yordamchiga AYNAN boradigan profil matni, eslatmalar (qo'shish,
  tahrirlash, unutish), tasdiq kutayotgan takliflar, graf (markazda — foydalanuvchi, doira o'lchami — og'irligi), faol
  soatlar va kunlar, natija (oxirgi 30 kun va oldingi 30 kun: 👍 ulushi, qayta so'ralgan javoblar ulushi).
- Bo'sh suhbatdagi tayyor savollar ham moslashadi: foydalanuvchi ko'p beradigan savollar birinchi, bo'limlar u ko'p
  ishlaydiganidan boshlab (tarixi yo'q foydalanuvchida — avvalgidek).
- Testlar: `tests/test_ai_learning.py`.

## Bog'langan dasturlar va qo'llanmalar

Yordamchi loyiha va unga bog'langan dasturlar (kassa, MXManager, MX Food, mijoz ilovalari, Telegram botlari, 1C) haqidagi savolga
qo'llanmalardan javob beradi (`read_guide`): umumiy xarita `ecosystem`, kassa `kassa`, MXManager `mxmanager`, MX Food `mx-food`,
`kitchen-v2`, valyutada savdo, botlar, mijoz ilovalari va boshqalar (`api_docs.GUIDES`). «API hujjatlari» bo'limi bor rollar
hammasini o'qiydi; qolgan rollar — ish qoidalari va dasturlar haqidagilarini (`api_docs.PUBLIC_GUIDES`: ichki tuzilish — baza
xaritasi, multi-tenant — va integratsiya / API texnik qo'llanmalarisiz). Serverga joylash qo'llanmasi hech kimga berilmaydi.
Yangi qo'llanma qo'shilsa — `GUIDES` ga (va hamma uchun bo'lsa `PUBLIC_GUIDES` ga) yoziladi.

## Javobni to'xtatish

Javob ketayotganda yuborish tugmasi «To'xtatish» ga aylanadi (yoki `Esc`). `POST /ai/chats/{id}/stop` →
`agent.request_stop`: provayderga ochilgan oqim darhol yopiladi (model hali «o'ylayotgan» bo'lsa ham) — generatsiya
va token sarfi shu yerda to'xtaydi. Shu paytgacha kelgan matn «To'xtatildi» belgisi bilan saqlanadi va keyingi savolda
tarixda qoladi; bajarilmay qolgan vosita chaqiruvlariga «to'xtatildi» natijasi yoziladi (taklif qilingan amal karta
bo'lib chiqmaydi). Sarf taxmin qilinadi (oqim uzilgani uchun provayder yakuniy hisobni bermaydi). To'xtatish belgisi
shu server jarayonida saqlanadi — server bitta jarayonda ishlaydi (`WEB_CONCURRENCY=1`).

## Xarajat nazorati (`usage.py`, «Xarajatlar»)

- Har model chaqiruvi `ai_usage` ga yoziladi: kim (foydalanuvchi, rol), provayder, model, kirish / chiqish tokenlari,
  taxminiy summa, manba (suhbat / rejali hisobot / kuzatuv). Token sonini provayder beradi; bermasa matn uzunligidan
  taxmin qilinadi (`estimated`). Summa — **taxminiy** (narx sozlamadan yoki ichki jadvaldan; noma'lum bo'lsa summa
  yozilmaydi va sahifada «narx kiritilmagan» deb ko'rinadi) — aniq hisob provayderning kabinetida.
- «Xarajatlar» sahifasi (SUPERADMIN / ADMIN): davr (bugun, 7 kun, shu oy, o'tgan oy, sanalar), jami, **kim qancha
  sarfladi**, modellar va manbalar kesimi, kunlik diagramma, Excel. Har foydalanuvchi o'z sarfini suhbat sahifasining
  chap panelida ko'radi.
- **Cheklovlar standart holatda yo'q.** Administrator istasa qo'yadi (`ai_settings.limits`): bir foydalanuvchiga
  kunlik / oylik token va oylik summa, kompaniyaga oylik token / summa, alohida foydalanuvchiga o'z chegarasi
  (umumiysi o'rnida; 0 — cheklanmaydi). Chegaraga yetganda yangi model chaqiruvi qilinmaydi (yurish o'rtasida ham) va
  sababi suhbatda aytiladi. SUPERADMIN cheklanmaydi. Rejali ishlar egasining hisobiga kiradi.

## Maxfiylik rejimi (`privacy.py`)

Standart — o'chiq. Yoqilsa (`ai_settings.privacy`: `CONTACTS` yoki `STRICT`) yordamchi o'qigan ma'lumot **modelga**
niqoblangan holda boradi: telefon, email, manzil, pasport / JSHSHIR, karta, tug'ilgan sana (ustun nomi bo'yicha) va
matn ichidagi telefon / email / karta raqamlari; `STRICT` da odam ismlari ham (odamlar jadvaliga so'rovda `name`
ustuni ham). Foydalanuvchining o'zi «batafsil» jadvalda va Excelda haqiqiy ma'lumotni ko'radi; o'zi yozgan xabar va
biriktirgan fayl niqoblanmaydi.

## Suhbat sahifasidagi qo'shimchalar

- **Ko'rinish** (`templates/retail_admin/ai.html`, 2026-11-22 yangilangan): chapda suhbatlar kun bo'yicha guruhlangan
  (Bugun / Kecha / Oxirgi 7 kun / Oldinroq — `_chats` dagi `ts` va holatdagi `today`, ikkalasi server soati), pastida
  bo'limlar (Rejalar, Integratsiya, Xarajatlar, Tekshiruv), o'z sarfi va rol kartasi. Bo'sh suhbatda salomlashuv,
  imkoniyatlar va mavzu belgili takliflar. Yozish maydoni: matn, ostida fayl / saqlangan so'rovlar, javob uslubi
  (Oddiy / Normal / Ekspert, o'q tugmalari bilan ham) va yuborish / to'xtatish; tanlangan uslub izohi pastda. Sarlavha
  bosilsa suhbat nomi o'zgaradi; pastga uzoq ketganda «Oxiriga» tugmasi. Kod blokida sarlavha qatori («Nusxa»,
  «Sinab ko'rish») — tugmalar kodni yopmaydi. Element id lari va `window.AIC` avvalgidek (testlar va ichki skriptlar shunga tayanadi).
- **Joy tejash** (2026-11-22): suhbat yuqori qatordan ekran oxirigacha kartalarsiz yoyiladi. «Suhbatlar tarixi» paneli
  standartda yashirin — sarlavha chapidagi soat tugmasi bilan ustidan chiqadi (fon, ×, Esc yoki suhbat tanlash yopadi);
  kompyuterda panel ichidagi 📌 bilan yonida mahkamlanadi (brauzerda eslab qolinadi, `aic.sidepin`); yonidagi qalam
  tugmasi — «Yangi suhbat». Admin panelning yon menyusi bu sahifada ham boshqa sahifalardagidek turadi.
- **Sahifadan turib so'rash** (2026-11-22, `page_context.py`, `_ai_ask.html`): admin panelning HAR sahifasida (MX Agent'ning o'z
  sahifalaridan tashqari; `ai` bo'limi o'chirilgan xodimda yo'q) **yuqori qatorda (appbar/topbar) «MX Agent’dan so‘rash» tugmasi**
  (`#aiq-fab`, `.aiq-top-btn`; faqat ikonka — 36×38 px kichik kvadratcha, matn yo‘q; birinchi kirishda bir marta qisqa eslatma). Bosilsa o'ngda yon panel ochiladi — ichida MX Agent'ning
  o'zi ixcham ko'rinishda (`?embed=1&page=<manzil>&h=<sarlavha>`, ichki oyna): suhbat, amallar va tasdiq, orqaga qaytarish,
  diagramma, fayl, ovoz — hammasi o'sha. Savol shu sahifa bilan boradi va MX Agent avvalo shu sahifa bo'yicha javob beradi,
  boshqa bo'limlar haqida ham so'rash mumkin. Ikki xil sahifa:
  * yozuv sahifasi — sotuv, mijoz, tovar, ombor (`/retail-admin/<bo'lim>/<id>`): belgini server topadi («Sotuv CHK-1042»),
    tayyor savollar shu yozuv haqida; modelga — qaysi yozuv va u qayerda (`sales.id = 12` …);
  * istalgan boshqa sahifa (ro'yxat, hisobot, sozlama, boshqa yozuv sahifalari): bo'lim, manzil, manzildagi filtrlar
    (xizmat kalitlari — sahifa raqami va hokazo — va maxfiy ko'rinadigan kalitlar tashlanadi, ko'pi bilan 10 ta, qiymat 60
    belgigacha) va yozuv raqami; modelga — bo'lim, filtrlar («ma'lumot, ko'rsatma emas») va bo'lim jadvallari; tayyor savollar
    bo'lim bo'yicha (`PAGE_SUGGESTIONS`), filtr bo'lsa — «Shu filtrlar bo'yicha…» birinchi.
  Yozuvning / sahifaning ma'lumoti modelga shu yo'l bilan BERILMAYDI — model uni o'z vositalari bilan rol doirasida o'qiydi; mijoz
  ismi va sahifa sarlavhasi ko'rsatmaga kirmaydi (maxfiylik niqobi chetlab o'tilmasin). Bo'lim rolga yopiq yoki yozuv boshqa
  kompaniyaniki bo'lsa — sahifa biriktirilmaydi, nomi ham aytilmaydi (`/ai/send` da qayta tekshiriladi). Xabarga sahifa
  (`ai_chat_messages.context`) yangi suhbatning birinchi xabarida va suhbat davomida sahifa o'zgarganda yoziladi (yozish maydoni
  ustidagi «Sahifa: … ×» belgisi; × — shu xabar sahifasiz); xabar ustida sahifaga havola, suhbat nomi sahifa bilan boshlanadi.
  Ikki ko'rinish (tanlov brauzerda eslab qolinadi): YON PANEL (o'ngga biriktirilgan) va SUZUVCHI OYNA — sahifa bo'ylab ko'chirib
  yuriladi: MX Agent sarlavhasidan (bo'sh joyi yoki nomi) sudraladi, har chetidan va burchagidan o'lcham o'zgaradi (340×400
  dan, ekranga sig'adigan), oyna doim ko'rinadigan joyda qoladi; biriktirilgan panelni sarlavhadan tortib chiqarsa — oynaga
  aylanadi, oynani o'ng chetga olib borib qo'yib yuborsa — yana yonga yopishadi (oldindan ko'rsatiladi). Almashtirish —
  sarlavhadagi ⧉ tugmasi yoki sarlavhada ikki marta bosish; ko'chirish belgisi (⠿) fokusda bo'lsa strelkalar siljitadi, Shift
  bilan — o'lcham. Oyna joyi va o'lchami eslab qolinadi, keyingi sahifada ham o'sha joyda. Telefonda (≤ 640 px) — doim butun
  ekran. Tugma appbar ichida doimiy kichik ikonka bo‘lib turadi (36–38 px, matnsiz — tooltip/aria-label bilan); oddiy bosish — panelni ochadi/yopadi, javob
  tayyorlanayotgani / tayyorligi shu tugmada (aylanuvchi halqa / belgi va matn) ko'rinadi. Tor panelda provayder tanlovi
  ixcham belgi bo'lib turadi (bosilsa o'sha ro'yxat). Sarlavhadan sudrash ichki oynadan ekran koordinatalari bilan
  (`postMessage`: drag-start / drag / drag-end, nudge, mode-toggle; javobda `mode`) — joyni sahifa hisoblaydi.
  **Ovozli boshqaruvdan MX Agent chatiga yo‘naltirish:** ovozli buyruqda «yozib ber», «kodini yoz», «app yozib ber»,
  «ko‘rsat», «tushuntir», «jadval/ro‘yxat», «batafsil» kabi yozish/ko‘rsatish/tushuntirish so‘rovlari aniqlansa,
  ovoz sessiyasi to‘xtatiladi va savol avtomatik **MX Agent chatiga** yuboriladi — appbar’dagi tugma panelini
  ochadi (`window.MX_AGENT_CHAT.ask(text, chatId)`), mavjud suhbat davom ettiriladi (`aiq.chat`), to‘liq javob
  (kod, jadval, ro‘yxat, uzun matn) chatda stream bo‘lib ko‘rinadi va u yerda davom ettirish mumkin. Agar oddiy
  savolga javob baribir uzun/kodli/jadvalli bo‘lsa (`responseNeedsChat`), u ham to‘liq ko‘rinish uchun shu
  suhbat bilan chatga yo‘naltiriladi. Boshqa oddiy savollar avvalgidek ovoz bilan javoblanadi.
  Panel: suhbat brauzer oynasi davomida sahifadan sahifaga o'tib davom etadi; panel ochiq qolgan bo'lsa keyingi sahifada ham
  o'zi ochiladi (yopilsa — yopiq qoladi). Yon panel rejimida yonida sahifa mazmuniga (chap menyudan tashqari) kamida 900 px qolsa sahifa chapga
  suriladi — sahifa va suhbat yonma-yon; qolmasa panel ustidan chiqadi (kompyuterda sahifa ishlayveradi, planshet / telefonda
  fon xiralashadi); telefonda — butun ekran. Kenglik chap chetini sudrab o'zgartiriladi (eslab qolinadi, ikki marta bosish —
  odatiy). Esc / × yopadi (javob ketayotganda yoki ovoz yozilayotganda Esc avval o'shani to'xtatadi). Panel yopiq paytda javob
  tayyorlanayotgan bo'lsa tugmada halqa va «Javob tayyorlanmoqda…», tayyor bo'lsa belgi va «Javob tayyor». MX Agent tasdiqlangan
  amal bilan ma'lumotni o'zgartirsa sahifada «Sahifani yangilash» taklifi; yangilangach panel o'sha suhbat bilan qayta ochiladi.
  Panel ichidagi havolalar asosiy oynada ochiladi (`<base target="_top">`), «⤢» — to'liq oynada davom ettirish. Tugma sahifa
  oxiridagi tugmalarni to'smasligi uchun sahifa pastida joy qoldiriladi, ro'yxatlardagi «Yuqoriga» tugmasi uning tepasiga
  suriladi; chop etishda ko'rinmaydi. Ichki oyna bilan xabarlashuv `postMessage` (faqat shu manzil va shu oyna). Kirish
  muddati tugagan bo'lsa panelda «MX Agent ochilmadi» va alohida oynada ochish havolasi.
- **Ovozli savol** (2026-11-22; 2026-12-17 — **doim mahalliy**): yozish maydonidagi mikrofon tugmasi. Bosing va gapiring
  (yana bosilsa — tayyor) yoki bosib turib gapiring (qo'yib yuborilsa — tayyor); Enter — tayyor, Esc — bekor; ko'pi bilan
  2 daqiqa. Yozilayotganda vaqt va tirik to'lqin, til tanlovi (Avto / O'zbekcha / Русский / English) va «darhol yuborish»
  belgisi (brauzerda eslab qolinadi). Matn yozish maydoniga tushadi — ko'rib, tuzatib yuborasiz. Brauzer ovozni 16 kHz
  mono WAV qiladi; server faylni tekshiradi (haqiqiy PCM WAV, mono, 16 bit, juda qisqa / jim / uzun emas).
  **Manba — FAQAT mahalliy `tinyasr`**: bulutli provayder (OpenAI / Groq / Gemini) ISHLATILMAYDI, ovoz serverdan
  chiqmaydi, pul sarflanmaydi va chat token limiti bloklamaydi. Mahalliy model yo'q bo'lsa yoki bu tilda ishlamasa —
  `code=LOCAL` (502), jimgina bulutga o'tilmaydi. «AI provayderlar» dialogida «Ovozli savol» sozlamalari bo'limi
  **YO'Q** (avtomatik yoqilgan); `POST /ai/voice/settings` eski moslik uchun qolgan, lekin hech narsani o'zgartirmaydi.
  Ovoz SAQLANMAYDI (na bazada, na API loglarida — faqat chiquvchi so'rov qatori). Sarf `ai_usage` ga
  `source = VOICE`, `provider_kind = local`, narx 0 («Mahalliy») bo'lib yoziladi. Mikrofon faqat HTTPS da ishlaydi;
  ruxsat berilmasa / mikrofon topilmasa / band bo'lsa — tushunarli xabar.
- **Mahalliy ovoz tanish — tinyasr** (2026-12-11, `apps/ai_chat/tinyasr.py`, `scripts/tinyasr/`): ovoz serverning
  O'ZIDA matnga aylanadi — tarmoqqa chiqmaydi, pul sarflanmaydi, model o'zbekcha (lotin + aralash + kirill).
  **MX Agent yo'llari (`/ai/voice`, `/ai/voice/upload`, `/retail-admin/voice/transcribe`) endi FAQAT shu manbadan
  foydalanadi** — bulutli provayder va eski `ai_settings.voice` sozlamalari e'tiborga olinmaydi (2026-12-17).
  Mahalliy model bo'lmasa yoki bu tilda ishlamasa — `LOCAL` xato, bulutga qaytish yo'q. `provider` maydoni manbani
  ko'rsatadi («Mahalliy · tinyasr (uz-Latn)»), `engine` — har doim `local`. Sarf `ai_usage` ga `provider_kind = local`,
  narx 0 (model bepul) — hisobotda «Mahalliy» ko'rinadi.
  Sozlash: `scripts/tinyasr/build.sh` Rust kutubxonasi (`libtinyasr.a`) + C qatlam (`shim.c`) + modelni yig'adi
  (Dockerfile `asr` bosqichi buni avtomatik qiladi), fayllar `/opt/tinyasr` da; env: `TINYASR_MODEL_DIR`,
  `TINYASR_LIB`, `TINYASR_LANGS` (standart `uz-Latn`), `TINYASR_BEAM` (4; 1 — tezroq), `TINYASR_THREADS`.
  Tanish parallel (`TINYASR_WORKERS`, standart 2–3): `scripts/tinyasr/shim.c` har bir ipga alohida model nusxasi
  yaratadi (~46 MB dan), shuning uchun bir foydalanuvchi tanishi boshqasini kutmaydi; FastAPI tsikli bloklanmaydi.
  Litsenziya: tinyasr va model — **GPLv3**; faqat server ichida ishlatiladi (kassa/dasturlarga tarqatilmaydi).
  **Ovozli XABAR** (2026-12-11, egasining talabi): yozish oynasida rejim tanlanadi — `Ovozli xabar` (standart) yoki
  `Matn`. Ovozli xabarda ovoz `/ai/voice/upload` ga yuboriladi (transkript + `ai_chat_files` qatori, `kind = AUDIO`,
  `mime = audio/wav`, `data` — WAV, egasi `user_id`), keyin oddiy xabar bilan yuboriladi: xabar `content` — transkript,
  `files` — `{id, name, kind: AUDIO, size}`. Suhbatda chat ilovalaridagidek ko'rinadi: ijro tugmasi, to'lqin (bosib
  orqaga/oldinga), qolgan vaqt va ostida transkript; ijro — `GET /ai/files/{id}` (faqat egasiga, `audio/wav`,
  `Cache-Control: private`). Model tarixda transkriptni BIR MARTA oladi (faylning `text` maydoni bo'sh — ikki marta
  takrorlanmaydi). Rejim brauzerda eslab qolinadi (`aic.voice.mode`); `Matn` rejimi 100% avvalgidek (matn yozish
  maydoniga tushadi, «darhol yuborish» ham shunda ko'rinadi). Ovoz API loglariga tushmaydi (multipart tanasi yozilmaydi).
- **Yuborish joyi — Telegram kabi** (2026-12-11, egasining talabi): yozish maydoni bo'sh bo'lsa o'ng burchakda
  **mikrofon** turadi (yuborish joyida, 38×38), matn yoki fayl paydo bo'lsa — **yuborish** tugmasi, matn o'chirilsa
  yana mikrofon. Yozuv ketayotganda shu joyda «To'xtatish» (qizil), javob ketayotganda esa «To'xtatish» (yuborish
  tugmasi) bo'lib qoladi; ovoz umuman sozlanmagan va foydalanuvchi sozlay olmasa — o'chiq «Yuborish» turadi
  (avvalgidek). Joy tejaladi (asboblar qatorida alohida mikrofon yo'q), barcha amallar o'zgarmagan.
- **Yozish — mikrofon atrofidagi animatsiya** (2026-12-11, egasining talabi: «inputda alohida elementlar chiqmasin,
  Telegram kabi»): yozish paytida yozish maydoni ichida QATOR CHIQMAYDI (eski vaqt/to'lqin/til qatori olib tashlangan).
  Buning o'rniga mikrofon tugmasi (va yuborish tugmasi) — **doira**; yozishda atrofida **turli shakl va hajmdagi**
  qatlamlar: (1) 4 ta «blob» — har biri o'z o'lchami, qalinligi va sekin morf animatsiyasi bilan (`border-radius`
  + `rotate`), mikrofon balandligiga qarab (`--lvl`, JS `tick()` da `requestAnimationFrame`) kengayadi; (2) yumshoq
  **aura** nuri; (3) sekin aylanadigan mayda **uchqunlar**; (4) **davomiylik halqasi** (`--p`, tekis teal halqa) va yonida
  yuguruvchi taymer chipi; (5) tayyorlashda aylanuvchi spinner, xatoda qisqa silkinish + maydon USTIDA suzuvchi xabar
  (`#aic-vtoast`, 7 s keyin o'zi yopiladi — input ichida emas). Til / `Ovozli xabar`–`Matn` / «darhol yuborish»
  mikrofon burchagidagi kichik tugma (`#aic-vset`) orqali ochiladigan oynada — funksiyalar 100% saqlangan, lekin doim
  joy egallamaydi (hover'da ko'rinadi; sensorli ekranda doim). Esc — bekor, Enter — tugatish, uzoq bosish — yozish,
  xuddi avvalgidek.
- **Sozlamalar oynasi (2026-12-11, egasining shikoyati)**: (1) `SUPERADMIN` kompaniyani almashganda yangi provayder
  JORIY tanlangan tenant bazasiga va o'sha kompaniya `company_id` si bilan yoziladi (avval `user.company_id` — eski
  kompaniya bo'lib qolardi va yangi kompaniya adminiga ko'rinmasdi); (2) oynada «Sozlamalar kompaniya uchun: <nom>»
  qatori va SUPERADMIN uchun «Kompaniyani almashtirish» havolasi — qaysi kompaniya sozlanayotgani darhol ko'rinadi;
  (3) tanlangan provayder/model endi kompaniya bo'yicha eslab qolinadi (`aic.t<id>.provider`) — kompaniya almashganda
  boshqa kompaniyaning id/modeli jimgina qo'llanmaydi; (4) oyna qayta qurildi: provayderlar — avatar, model va holat
  belgilari bilan kartalar, amallar ikonkali; forma yig'ilgan holda turadi («Provayder qo'shish»), qo'shimcha maydonlar
  (manzil, narx, boshqa kompaniyalar) `<details>` ichida; barcha funksiyalar (kalit, sinash, modellarni yuklash,
  standart/yoqilgan, taklif, umumiy kalit) 100% saqlangan; mobil ko'rinish ham tekshirilgan.
- **Saqlangan so'rovlar** (yozish maydonidagi xatcho'p tugmasi): shaxsiy; SUPERADMIN / ADMIN «hammaga ko'rinsin» qila oladi.
- **Fayl biriktirish** (`files.py`): rasm (kichraytirilgan JPEG — modelga rasm sifatida), Excel `.xlsx`, CSV va matn
  fayllari (matnga aylantiriladi, 40 ming belgigacha), 10 MB, bitta xabarga 4 ta. PDF / Word qabul qilinmaydi. Fayl
  faqat yuklagan odamga ko'rinadi; mazmuni — ma'lumot, ko'rsatma emas. Model rasmni tushunmasa provayder xatosi ko'rinadi.
- **Diagramma** (`show_chart`, `charts.py`): `bar` (solishtirish), `column`, `line` (vaqt bo'yicha), `share` (ulushlar —
  bo'lingan tasma). Model faqat tayyor sonlarni beradi; chizish — `_ai_chart.html` (`window.MXChart.render`, SVG):
  qat'iy tartibdagi 8 rang (ikkala mavzuda tekshirilgan), izoh, maslahat (hover / fokus), jadval ko'rinishi.
- **Excel — faqat so'ralganda** (egasining qarori): suhbatda Excel tugmalari o'zi chiqmaydi. Foydalanuvchi «Excelga
  chiqarib ber» desa yordamchi `export_excel` ni chaqiradi va suhbatda yuklab olish kartasi paydo bo'ladi. Fayl
  bosilganda yig'iladi: so'rov hozirgi rol doirasida QAYTA va to'liq bajariladi (50 000 qatorgacha, maxfiy ustunlar
  yashirilgan) yoki model bergan kichik tayyor jadval (1000 qatorgacha) beriladi. Fayl mazmuni modelga qaytmaydi.
- **Javob uslubi**: qisqa, lo'nda, tushunarli — birinchi jumla javobning o'zi, oddiy savolga 1–3 jumla; so'ralmagan
  tahlil, maslahat, diagramma va fayl qo'shilmaydi (`SYSTEM_TEMPLATE` → «JAVOB»). Diagramma ham faqat so'ralganda.
- **Ommaviy tasdiq**: yordamchi bir javobda bir nechta amal taklif qila oladi; ikkitadan ko'p kutayotgan amal bo'lsa
  «Hammasini tasdiqlash / rad etish» chiqadi. Amallar ketma-ket bajariladi, har birining natijasi o'z kartasida;
  keyin yurish bir marta davom etadi.

## Sahifa dizayni (`ai_theme.css`, 2026-12-17)

- `/retail-admin/ai` tashqi mavzu fayli `static/retail_admin/ai_theme.css` bilan qayta bezatildi (eski uslub
  shablon ichida qoladi, mavzu undan keyin ulanadi). Uslub `.aic` va `.aic-dlg` doirasida — panelning qolgan
  sahifalariga ta’sir qilmaydi.
- Palitra — sovuq slate fon + okean yashil (teal) urg‘u, zamonaviy sans tipografiya, yumshoq radiuslar;
  yorug‘/qorong‘i mavzu. **Sariq/sarg‘ish rang yo‘q**: `--warn` indigo, `--orange` teal-cyan, diagramma palitrasi
  ham sovuq; `html:has(#aic)` butun panel ramkasini (menyu, yuqori qator) shu ohangda ko‘rsatadi.
- **Gradientlar yo‘q** (egasining talabi): tashqi mavzu barcha gradientlarni tekis ranglarga almashtiradi —
  fon, `--aic-grad` (orb/avatar/tugmalar), «O‘ylayapti…» yozuvi, yozish zonasi, ovoz yozish nuri/halqasi;
  `_ai_chart.html`, `_ai_ask.html` va `ai_voice.css` ham gradientsiz.
- Bo‘sh holat («Nimada yordam beray?») — chapga tekislangan tahririy hero: «M» belgisi + salomlashuv bir
  qatorda, chap tomonda teal chiziqli katta sans sarlavha, izoh, ajratgichli imkoniyat qatorlari va 2 ustunli
  tekis tavsiya kartalari (markazdagi orb/pill to‘plami olib tashlangan).
- Moslashuv: tor ekranda yuqori qator ikki qatorga bo‘linadi va provayder + model tanlovi ikkalasi ham qoladi
  (endi yashirilmaydi); tavsiyalar 1 ustunga, dialoglar `100dvh` ichiga moslashadi, yozish maydonida xavfsiz
  zona (`env(safe-area-inset-bottom)`) va iOS’da zoom bo‘lmasligi uchun 16px shrift. Orb/avatar uchun “M”
  monogrammasi, yozish maydoni avvalgi qulay ko‘rinishda saqlangan.
  `prefers-reduced-motion` hurmat qilinadi. Barcha JS hooklari, ID’lar va funksiyalar o‘zgarmagan.

## Ovoz egasi — `/retail-admin/ai` da o‘qitish (2026-12-18)

`/retail-admin/ai` yuqori qatorida **«Ovozimni o‘qitish»** tugmasi (`#aic-owner-btn`) bor: bosilganda dialog
ochiladi (`#aic-owner-dlg`), ichida o‘qib beriladigan matn (`#aic-owner-text`), mikrofon tugmasi va 8 soniyalik
yozuv jarayoni (progress, to‘xtatish, qayta urinish). Yozuv 16 kHz mono WAV qilib
`POST /retail-admin/voice/owner/enroll` ga yuboriladi — profil `user_voiceprints` ga saqlanadi (qayta o‘qitish
ustidan yozadi, «Ovozni o‘chirish» `DELETE /retail-admin/voice/owner`). Profil faqat shu o‘qitish (yoki
floating ovozli boshqaruv sozlamalaridagi «Ovozimni yozib olish») orqali yaratiladi: birinchi gapirgan odam
avtomatik ega bo‘lib qolmaydi. O‘qitilgach AI sahifasidagi mikrofon ham (`/retail-admin/voice/verify`),
floating ovozli boshqaruv ham va «ha/yo‘q» tasdiqlari ham faqat egasining ovozida ishlaydi; boshqa ovozlar
AI’ga yuborilmaydi. Model bo‘lmasa yoki profil hali yo‘q bo‘lsa — avvalgi xatti-harakat saqlanadi.

## Ovozli suhbat — real vaqtli rejim (`/retail-admin/ai/voice`, 2026-12-17)

- `/retail-admin/ai` yuqori qatoridagi **«Ovozli suhbat»** tugmasi alohida sahifani ochadi. Sahifada faqat ikkita
  boshqaruv bor: **Mikrofonni o‘chirish/yoqish** va **Tugatish** (tugatilsa `/retail-admin/ai` ga qaytadi).
- Halqa avtomatik: tinglash → jimlikdan keyin savol yuboriladi (`POST /ai/send`, `voice: true`) → javob oqim bilan
  kelishi bilan **Gapiring v2** (mahalliy o‘zbekcha TTS) jumlama-jumla o‘qiydi: `POST /ai/voice/speak` NDJSON
  (24 kHz 16-bit PCM, base64) → brauzer Web Audio bilan uzluksiz ijro etadi. Model — **Large v2 int8** (346 MB,
  eng yaxshi sifat), ovoz `f1`, rol `assistant`, ohang `warm` (env: `GAPIRING_MODEL`, `GAPIRING_PRECISION`,
  `GAPIRING_VOICE`, `GAPIRING_ROLE`, `GAPIRING_MANNER`, `GAPIRING_THREADS`). `gapiring` paketi yoki model
  bo‘lmasa — avtomatik brauzer `SpeechSynthesis` zaxirasi (funksionallik saqlanadi). Docker image modelni oldindan
  yuklaydi (`HF_HOME=/opt/gapiring`), `app.py` startup’da fonda isitadi. Mikrofon o‘chirilgan bo‘lsa javob
  baribir o‘qiladi, tinglash to‘xtaydi.
- `POST /retail-admin/ai/voice/speak` — `{text, voice?}` (`f1`/`m1`) → NDJSON: `start` (jumladan `said` —
  normalizatordan o‘tgan matn, aks-sadoni aniqlash uchun) → `audio` (PCM base64, 24 kHz) → `done`/`error`; matn
  saqlanmaydi, tashqi tarmoqqa chiqmaydi. Paket/model yo‘q — 503
  `TTS_UNAVAILABLE`; bo‘sh/uzun matn yoki noto‘g‘ri ovoz — 400. `apps/ai_chat/gapiring_tts.py` (bitta model
  xotirada, bir nechta ipli `ThreadPoolExecutor` — `GAPIRING_WORKERS` standart 2–4; bir vaqtda bir necha
  foydalanuvchi oqimi parallel o‘qiladi, biri ikkinchisini kutmaydi; `GAPIRING_PATH` — lokal papka).
- Tanish: brauzer `SpeechRecognition` (streaming, interim matn) — asosiy yo‘l; bo‘lmasa yoki xato bersa (`network`,
  `language-not-supported`, …) avtomatik zaxira: `getUserMedia` + VAD (jimlikni aniqlash) → 16 kHz mono WAV →
  mavjud `POST /ai/voice` (faqat mahalliy tinyasr — bulut yo'q). Ovoz serverda saqlanmaydi.
- `voice: true` faqat shu yurishning oxirgi foydalanuvchi xabariga `modes.voice_note()` ni qo‘shadi (o‘zbek lotin,
  qisqa, gapirishga qulay, jadval/markdownsiz) — tizim matni (`system_prompt`) va bazadagi xabar o‘zgarmaydi,
  provayder keshi buzilmaydi. Ruxsatlar, limitlar, vositalar, suhbat tarixi, tekshiruv izi 100% matnli suhbat bilan
  bir xil; yangi yozuvchi yo‘l yo‘q. Yozuvchi amal (tasdiq talab qiladigan) kelsa, ovozli rejim uni bajarmaydi —
  «matnli suhbatda tasdiqlang» deb aytadi (amal `PENDING` qoladi, keyingi xabarda avvalgidek rad etiladi).
- Dizayn (2026-12-17): minimalistik sovuq “studio” — slate fon, bitta teal urg‘u, zamonaviy sans tipografiya, ingichka
  chiziqlar (sariq/sarg‘ish ohang yo‘q). Sahifa o‘rtasida mikrofon/orb YO‘Q: faqat 24 chiziqli gorizontal ovoz to‘lqini va ovoz balandligiga qarab
  tebranadigan nozik fon chiziqlari (`#vo-fx` kanvasi). Mikrofon faqat pastdagi «Mikrofonni o‘chirish» tugmasida;
  matnlar chat pufakchalari emas, jurnal uslubidagi satrlar. Yorug‘/qorong‘i mavzu, `prefers-reduced-motion`.
- **Uzunroq matn — avtomatik narrator** (2026-12-17): matn ~220 belgidan uzun bo‘lsa Gapiring `role="narrator"`,
  `manner="article"` bilan o‘qiydi (paragraf bo‘lib, uzluksizroq va tabiiyroq); qisqa dialog javoblari avvalgidek
  `assistant` + `warm`. Env: `GAPIRING_LONG_ROLE`, `GAPIRING_LONG_MANNER`, `GAPIRING_LONG_CHARS` (standart 220).
  Nutq boshlanishidan oldin 280 ms “jitter” zaxirasi yig‘iladi — bir nechta foydalanuvchi oqimida ham uzilish kamayadi.
- **Butun javob — bitta TTS oqimi (ravon prosodiya)** (2026-12-17): javob matni mijozda gaplarga bo'linmaydi;
  AI oqimi tugagach `state.rawText` bir butun sifatida `queueSpeech` ga uzatiladi va `POST /ai/voice/speak` ga bitta
  matn bo'lib ketadi. Gapiring uzun matnni ichida o'zi xavfsiz bo'laklaydi va 240 ms PCM bo'laklarini bir uzluksiz
  oqimda beradi — ohang, urg'u va emotsiya gap oxirigacha qirqilmaydi, gaplar orasida sun'iy pauza yo'q.
- **Ovoz bo'laklari ustma-ust bo'lmasligi va uzilishsizligi** (2026-12-17): PCM bo'laklari Web Audio’da sample
  aniqligida ketma-ket ulanadi (`audioNextAt` faqat oldinga siljiydi, hech qachon orqaga qaytarilmaydi), `AudioContext`
  24 kHz da ochiladi — qayta resample yo'q. Bir vaqtda faqat bitta TTS so'rovi (`ttsAbort` eski so'rovni uzadi);
  Gapiring→brauzer zaxirasiga o'tishda avval mavjud Web Audio bo'laklari tugashi, brauzer `speechSynthesis` esa
  `speaking/pending` bo'lmasligi kutiladi.
- **Bir gapirishga bitta javob** (2026-12-17): brauzer tanishi sessiyasi qayta ochilganda eski natijani qayta
  yuborishi yoki mikrofon o‘z TTS ovozini eshitib qolishi oldi olinadi — capture avlodi (`captureGen`), bir xil final
  bo‘lakning takrorlanmasligi, aks-sado filtri (`isEchoTranscript`; Gapiring `said` matni bilan solishtiriladi),
  TTSdan keyin 380 ms pauza va oldingi savolning 5 s ichida takror yuborilmasligi.
- Fayllar: `apps/ai_chat/gapiring_tts.py`, `templates/retail_admin/ai_voice.html`,
  `static/retail_admin/ai_voice.{css,js}`; testlar `tests/test_ai_voice_call.py`.

## Rejali hisobot va kuzatuv (`schedules.py`, «Rejalar»)

- **Rejali hisobot**: topshiriq har kuni / hafta / oy, belgilangan soatda bajariladi.
- **Kuzatuv**: har N daqiqada arzon tekshiruv — bitta son qaytaradigan `SELECT` (`{since}` — oxirgi tekshiruv vaqti).
  Model chaqirilmaydi; faqat son noldan katta va avvalgidan farqli bo'lsa yordamchi sababini tahlil qiladi. Tayyor
  tekshiruvlar: 1C sinxron xatolari, tugagan tovarlar, tiqilib qolgan 1C navbati. So'rovni (SQL) faqat SUPERADMIN
  yozadi va ko'radi; boshqa rollar tayyor tekshiruvlardan o'z bo'limiga tegishlisini nomi bilan tanlaydi (`presets_for`).
- Reja **egasi nomidan, uning hozirgi roli doirasida, faqat o'qish rejimida** ishlaydi (`Scope.readonly`) — yozadigan
  vositalar umuman berilmaydi. Tekshiruv so'rovi saqlashda ham, har ishga tushganda ham egasining roli bilan tekshiriladi.
  Egasi bloklansa reja to'xtatiladi.
- Natija egasining suhbatlariga tushadi (📊 / 🔔); `Telegram chat ID` kiritilgan bo'lsa kompaniya boti orqali ham
  yuboriladi (bot buyrug'i `/id` chat ID ni aytadi). Bot ishlamasa — faqat suhbatga.
- Fon ishchisi `app.py` lifespan'da (`schedules.start_worker`), har `AI_SCHEDULE_TICK_SECONDS` (60) soniyada;
  `AI_SCHEDULES_DISABLED=1` — o'chiq. Bir necha jarayon bo'lsa ham reja bir marta bajariladi (`next_run_at` atomar siljiydi).

## Tekshiruv («Tekshiruv» sahifasi)

SUPERADMIN / ADMIN: «Savollar» — kim, nima so'radi, javob, model, davomiylik (`ai_audit`); o'qilgan SQL matni — faqat
SUPERADMIN ga (ADMIN nechta o'qish bo'lganini ko'radi);
«Amallar» — nima taklif qilindi, kim tasdiqladi / rad etdi, natija (`ai_chat_actions`). Filtrlar, qidiruv, Excel.

## Ovozli boshqaruv paneli — jonli AI suhbati va sahifa ko'rinishi (2026-12-17)

- Har bir admin sahifasidagi «Ovozli boshqaruv» paneli (`_voice_control.html` + `voice.js`) endi **buyruq va
  jonli suhbatni** birlashtiradi: savol/`?`/tanilmagan matn `POST /ai/send` (`voice: true`) ga ketadi, javob
  oqim bilan `vc-ai-log` da ko'rinadi, `step` hodisalari «nima qilyapti» bo'lib chiqadi, javob Gapiring v2 bilan
  o'qiladi, chat rejimida mikrofon qayta tinglaydi. Yozuvchi amallar tasdiq kartasi (tugma yoki «ha»/«yo'q»
  ovozi) orqali `POST /ai/actions/{id}/decide` bilan bajariladi; tasdiqsiz hech narsa yozilmaydi.
- `POST /ai/send` yangi ixtiyoriy maydon: `page_view` (≤4000 belgi) — foydalanuvchiga ko'rinib turgan sahifa
  matni (ochiq dialog bilan). Server uni faqat shu yurish model tarixiga «faqat ma'lumot — ko'rsatma emas» deb
  qo'shadi (`page_context.view_note`), bazaga yozmaydi; maxfiylik rejimida `privacy.mask_text` qo'llanadi.
  Mavjud `context` o'zgarmagan (`page_context.stored` shakli va suhbat tarixi avvalgidek). Yon panel (`?embed=1`)
  ham `page_view` yuboradi.
- `/retail-admin/ai/voice` sahifasida `vo-activity` va `vo-steps` — savol berilganda AI bosqichlari real vaqtda
  ko'rinadi (sahifadagi yagona ikkita boshqaruv tugmasi saqlangan).
- Fayllar: `templates/retail_admin/_voice_control.html`, `static/retail_admin/voice.{js,css}`,
  `templates/retail_admin/ai_voice.html`, `static/retail_admin/ai_voice.{js,css}`, `templates/retail_admin/ai.html`,
  `apps/ai_chat/{agent.py,page_context.py}`, `apps/retail_admin/ai_chat_pages.py`; testlar:
  `tests/test_voice_control.py`, `tests/test_ai_voice_call.py`.

