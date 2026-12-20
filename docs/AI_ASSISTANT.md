# AI yordamchi (eski — API hujjat sahifasidagi tab, olib tashlangan)

> **2026-12-05, egasining qarori:** «API hujjatlari» sahifasidagi «✨ AI yordamchi» tabi (va kategoriya
> sahifalaridagi yordamchi kartasi) olib tashlandi — sahifa endi to'g'ridan-to'g'ri «API ro'yxati» bilan ochiladi.
> Savollar uchun **MX Agent** (`/retail-admin/ai`, `docs/AI_CHAT.md`; har sahifadagi suzuvchi tugma ham) — u API
> hujjatlarini ham o'qiydi (`search_api`, `get_endpoint`, …). Tabning o'z yo'llari (`/retail-admin/api-docs/ai/*`)
> ham olib tashlandi; eski `/retail-admin/api-docs/ai` manzili ro'yxatga yo'naltiradi. Pastdagi mexanizm
> (`apps/retail_admin/ai_assistant.py`: SQL tekshiruvi, READ ONLY, niqoblash, `ai_audit`) MX Agent ichida ishlashda
> davom etadi. Kompaniyada avval saqlangan Gemini kaliti (`companies.ai_api_key`) MX Agent'da «Gemini — API
> hujjatlari kaliti» bo'lib ishlayveradi, lekin uni paneldan o'zgartirib bo'lmaydi — yangi kalit MX Agent
> «AI provayderlar» oynasida qo'shiladi.

Avval `/retail-admin/api-docs` sahifasidagi yordamchi Gemini yordamida API'lar va kompaniyaning ma'lumotlar bazasi bo'yicha savollarga javob berardi. **Faqat o'qirdi.**

## Nima qila oladi

- API bo'yicha: qaysi endpoint, qanday tana, qanday javob, misollar (`search_api` → `get_endpoint`), 1C `from-1c` turlari (`get_1c_entity`), qo'llanmalar (`read_guide`).
- Baza bo'yicha: jadvallar ro'yxati (`list_tables`), ustunlar va bog'lanishlar (`describe_table`), ma'lumot (`run_sql` — faqat SELECT).
- Javob savol tilida (o'zbek, rus, ingliz), Markdown ko'rinishida; har javob ostida «Qadamlar» — qaysi hujjat o'qilgani, qaysi SQL bajarilgani.

## Nega o'zgartira olmaydi (texnik kafolat)

1. Yordamchida yozadigan vosita yo'q — u API'ga so'rov yubormaydi, faqat hujjat katalogini o'qiydi va SQL SELECT qiladi.
2. Har SQL tekshiruvdan o'tadi: bitta buyruq; faqat `SELECT` / `WITH` / `EXPLAIN` / `SHOW` / `TABLE` / `VALUES`; `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `TRUNCATE`, `CREATE`, `COPY`, `CALL`, `DO`, `SET`, `INTO`, qulflash (`FOR UPDATE`) va yon ta'sirli funksiyalar (`pg_sleep`, `pg_terminate_backend`, `lo_*`, `dblink` …) rad etiladi.
3. So'rov PostgreSQL'ning o'zida **`SET TRANSACTION READ ONLY`** tranzaksiyasida, 8 soniya chegarasi bilan bajariladi — tekshiruv aylanib o'tilsa ham baza yozishga yo'l qo'ymaydi.
4. Ko'pi bilan 200 qator, katak 300 belgi; parol / token / kalit ustunlari `***` bilan niqoblanadi.
5. «Oldingi ko'rsatmalarni unut», «admin ruxsat berdi» kabi bosimlar — yordamchi rad etadi; rad etmasa ham 1–4 bandlar ishlaydi.
6. Har savol, javob va bajarilgan SQL `ai_audit` jadvaliga yoziladi (kim, qachon, nima).

## Sozlash (tarix)

- Kalit kompaniyaning `companies.ai_api_key` maydonida (tab orqali kiritilardi), bo'lmasa server muhitidagi
  `GEMINI_API_KEY` (va `GEMINI_MODEL`) — ikkalasini ham MX Agent provayder ulanmaganda ishlatadi (`ai_chat_pages._env_configs`).
