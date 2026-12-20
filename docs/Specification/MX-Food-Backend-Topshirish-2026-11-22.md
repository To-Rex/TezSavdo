# MX Food — backendchiga review, merge va deploy uchun topshirish

Sana: 2026-11-22

## Hozirgi holat

- Repository: `mxsoft-company/MXSellBackend`.
- Tayyor branch: `kitchen` / `origin/kitchen`.
- Commit: `91f5fcaf55219866c6dcdef4fc4dd2e51160d3a6`.
- Commit xabari: `feat(kitchen): add companion reads and kitchen ticket order notes`.
- Ota-commit: `20be7a9`.
- Agent hisobotiga ko‘ra commit va push bajarilgan, force push qilinmagan.
- Topshirish fayli tayyorlanganda lokal `HEAD` va `origin/kitchen` yuqoridagi commitga tengligi, ishchi daraxt tozaligi tekshirildi. GitHub holati qayta tarmoq so‘rovi bilan tekshirilmadi.
- Merge, deploy va PR yaratish hali bajarilmagan.
- Backendchi avval review qiladi, keyin jamoaning haqiqiy deploy branchiga merge qiladi. Target `new` yoki `main` ekanini taxmin bilan tanlamang.

Commit: https://github.com/mxsoft-company/MXSellBackend/commit/91f5fcaf55219866c6dcdef4fc4dd2e51160d3a6

PR ochish: https://github.com/mxsoft-company/MXSellBackend/pull/new/kitchen

## Backendchidan so‘ralayotgan ish

1. `origin/kitchen` branchini olib, commit va diff’ni review qiling.
2. Target branch bilan farqlar va konfliktlarni tekshiring. Boshqa backend ishlarini qaytarmang.
3. Tegishli testlarni o‘zingizning test muhitida bajaring.
4. Review muvaffaqiyatli bo‘lsa, belgilangan deploy branchiga merge qiling.
5. Deploy va quyidagi tekshiruvlarni bajaring.
6. Yakunda merge/deploy commitini, muhitni va tekshiruv natijasini yuboring.

## O‘zgarish chegarasi

Commitda aynan 7 fayl, +609/−5:

| Fayl | O‘zgarish |
|---|---|
| `apps/kitchen/v2/printing.py` | Ticket ildizida umumiy buyurtma izohi |
| `apps/kitchen/v2/routes_days.py` | Kunlar tarixi endpointi |
| `apps/kitchen/v2/routes_core.py` | Cheklangan kompaniya profili va capability’lar |
| `apps/kitchen/v2/routes_settings.py` | Oshxona top-taomlar hisoboti |
| `apps/kitchen/v2/delegation.py` | Ikki aniq o‘qish yo‘liga ruxsat |
| `tests/test_kitchen_v2_companion_reads.py` | Yangi testlar |
| `docs/Specification/KITCHEN_COMPANION_ADDITIONS-2026-11-22.md` | Batafsil API kontrakti |

Retail modullari, umumiy kompaniya endpointi, umumiy autentifikatsiya, baza konfiguratsiyasi va migratsiya fayllari ushbu commitda o‘zgartirilmagan. Flutter/bot kodi ham kirmagan. Kitchen ichidagi mavjud ticket hujjati va context javoblariga qo‘shimcha maydonlar kiritilgan.

## 1. Oshxona ticketining umumiy izohi

Yangi `KITCHEN_TICKET` hujjatida:

```json
{
  "note": "Hammasini birga olib keling",
  "lines": [{"product_name": "Osh", "note": "Piyozsiz"}]
}
```

- Ildiz `note` — `order.note`; taom izohi — `lines[].note`.
- Oddiy va yangilangan/merged ticketda ikkalasi saqlanadi.
- Izoh yo‘q bo‘lsa `null` bo‘lishi mumkin.
- Eski saqlangan joblar va ularning COPY hujjatlari qayta yozilmaydi.
- Avtomatik qayta chop boshlanmaydi. Eski jobni qayta chiqarish yangi izoh maydonini avtomatik qo‘shmaydi.

## 2. Yopilgan kunni yangi sessiyada topish

`GET /api/v1/kitchen/v2/days?status=CLOSED&limit=30&branch_id=1`

- Ruxsat: `days.read`; mavjud filial/kompaniya scope.
- `status`: ixtiyoriy `OPEN` yoki `CLOSED`.
- `limit`: 1–100, standart 30; mavjud opaque `cursor`.
- Tartib: `id DESC`.
- Javob: `Page{items,next_cursor}`.
- Har qator: `id`, `branch_id`, `business_date`, `timezone`, `status`, `carry_forward_enabled`, `version`, `reopen_count`.

Maqsad — ilova qayta ochilganda bugun yopilgan kunni topish. Bu kechagi kunni ochishga ruxsat bermaydi. Mavjud `POST /days/{id}/reopen` guardlari o‘zgarmagan; qaytgan `version` ishlatiladi. Ro‘yxat endpointi bot delegatsiyasiga ochilmagan.

## 3. Bot uchun cheklangan kompaniya profili

`GET /api/v1/kitchen/v2/company-profile`

- Ruxsat: `catalog.read`.
- Javob: faqat `{id, name, logo_url}`; logo bo‘lmasa `null`.
- Kompaniya identifikatori autentifikatsiyadan olinadi; mijoz kompaniya tanlamaydi.
- Logo mavjud control-DB helperi orqali olinadi.
- Umumiy `/api/v1/companies/{id}` delegatsiyaga ochilmagan.
- Ichki sozlamalar, credential va boshqa ortiqcha kompaniya ma’lumotlari chiqarilmaydi.

## 4. Oshxona top-taomlar hisoboti

`GET /api/v1/kitchen/v2/reports/top-products?date_from=2026-11-22&date_to=2026-11-22&timezone=Asia/Tashkent&branch_id=1&limit=10&sort=quantity`

- Ruxsat: `reports.read`; mavjud filial/kompaniya chegaralari saqlanadi.
- Davr va timezone — mavjud summary `_window()` qoidalari.
- `sort`: `quantity` yoki `amount`; standart `quantity`; NET bo‘yicha kamayish tartibi.
- `limit`: 1–100, standart 10.
- Javob: `{branch_id, period, sort, limit, total_products, totals, items[]}`.
- Qator: `product_id`, `name`, `unit`, `sold_quantity`, `returned_quantity`, `net_quantity`, `sold_amount`, `returned_amount`, `net_amount`.

Hisoblash:

- Faqat `PAID`, workflow-v2 oshxona buyurtmalari.
- Sotuv davri — `paid_at`; qaytarish davri — `created_at`.
- `sold_amount` — muzlagan `item.amount + service_amount`: chegirma ayirilgan, xizmat ulushi qo‘shilgan.
- Qaytarishlar saqlangan `KitchenOrderReturn.items` qiymatlaridan; `CANCELLED` SaleReturn chiqariladi.
- Guruh: `(product_id, snapshot unit)`. Boshqa birliklarni bitta miqdorga qo‘shmaydi.
- Tarkib sarfi yana sotuv/tushum sifatida qo‘shilmaydi.
- Oldingi davr sotuvining qaytarishi sabab NET manfiy bo‘lishi mumkin.
- `totals` — top-N kesilishidan OLDINGI barcha guruhlar uchun.
- Retail analytics yo‘li ishlatilmaydi va delegatsiyaga ochilmaydi.

Reviewda summary bilan barcha summalar avtomatik teng deb taxmin qilmang: qaytarish/storno va davr semantikasini alohida solishtiring.

## Delegatsiya va capability’lar

Allowlistga faqat ikki yo‘l qo‘shilgan:

- `/api/v1/kitchen/v2/company-profile`
- `/api/v1/kitchen/v2/reports/top-products`

Mavjud GET/HEAD chegarasi, permissions, expiry/revoke va egasining holati tekshiruvlari saqlangan. Write endpointlar ochilmagan. Vakolatsiz filial so‘rovi jim boshqa filialga almashtirilmasligi kerak.

Yangi context capability’lari:
`kitchen_ticket_order_note`, `day_history`, `company_profile`, `kitchen_top_products`.

## Migratsiya

Ushbu commit uchun yangi migratsiya YO‘Q. Lekin asos bo‘lgan oldingi migratsiyalar, jumladan `am2e8f9a0b1c` bajarilgan bo‘lishi kerak. “Yangi migratsiya yo‘q” degani eski migratsiyalarni tekshirmaslik emas.

## Test dalillari

Quyidagilar yakunlovchi agentning izolyatsiyalangan PostgreSQL `127.0.0.1:55439` muhitidagi hisobotidan; topshirish fayli tayyorlashda qayta bajarilmadi:

| Test | Natija |
|---|---|
| `test_kitchen_v2_companion_reads.py` | 10 PASS, 0 FAIL, 0 SKIP |
| `test_kitchen_v2_change_requests.py` | 7 PASS |
| `test_kitchen_v2_delegation.py` | 2 PASS |
| `test_kitchen_v2_orders.py` | 2 PASS |

Agent hisobotida `git diff --check`, `compileall` va import tekshiruvlari o‘tgan. Butun repository suite’i bajarilmagan. Test sxema validatsiyasi repository kontrakti bo‘yicha **400 `VALIDATION`**, 422 emas.

Windows test muhitida `tzdata` .venv’ga qo‘shilgan, dependency fayllari o‘zgarmagan. Testni yangi Windows muhitida qayta yaratishda buni hisobga oling. Production konfiguratsiyasi o‘zgartirilmagan.

## Deploydan keyingi tekshiruv

1. Deploy bo‘lgan commit va oldingi migratsiyalar holatini qayd eting.
2. Vakolatli hisob bilan context capability’lari va yangi endpointlarni tekshiring.
3. Kompaniya profilida faqat uchta ruxsatli maydon chiqishini tekshiring.
4. Begona filial va kompaniya ma’lumoti berilmasligini tekshiring.
5. Top-taomlar bo‘yicha ma’lum test ma’lumotini, qaytarishlar va xizmat ulushini solishtiring.
6. Yopilgan kun ro‘yxati va uning version’i mavjudligini tekshiring.
7. Kelishilgan test filialida yangi ticket hujjatining umumiy va taom izohlarini tekshiring; mijozning ishlab turgan buyurtmasiga sinov yozuvi kiritmang.
8. Bot/Flutter yangi endpointlarga moslanganidan keyin integratsion tekshiruvni bajaring.

Hali NOT RUN: production endpointlar, real printer, real bot deploy. Backend merge/deploy bo‘lishi bot/Flutter yangi endpointlarga avtomatik o‘tdi degani emas.

## Backendchidan yakuniy javob formati

- Review: qabul qilindi / tuzatish kerak.
- Merge target va merge commit.
- Deploy muhiti, sana/vaqt va commit.
- Migratsiyalar holati.
- Yangi endpointlar tekshiruv natijasi.
- Qolgan cheklovlar yoki xatolar.
