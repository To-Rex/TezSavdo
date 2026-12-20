# Fitnes zal (FITNESS) — backend moduli

Uchinchi faoliyat turi: **magazin** (RETAIL), **oshxona** (KITCHEN) va **fitnes zal** (FITNESS).
Magazin va oshxonaga **hech qanday ta'sir yo'q** — modul `business_type` darvozasi bilan izolyatsiya
qilingan, mavjud kod o'zgarmagan.

Manba spetsifikatsiya: `docs/FitnesSpecification/FUNKSIONALLIK.md` (egasining qarorlari §17 — invariants).
Frontend dizayni: `/Users/to-rex/Projects/Backend/MXFitnes/fitnes` (React demo — sahifalar va oqimlar shundan).

## 1. Tamoyil — mavjudga tayangan

| Fitnes obyekti | Mavjud manba | Izoh |
|---|---|---|
| **A'zo** | `customers` | **Bitta mijoz bazasi** — 1C sync, mobil ilova, keshbek, qarz shu yerga bog'lanadi |
| **To'lov** | `sales` + `payments` | Har abonement sotuvi ODDIY SOTUV — ombor, qarz, fiskal, 1C navbati, keshbek mavjud yo'li bilan |
| **Tovar sotuvi (POS)** | `products` + `sales` | Fitnes tovarlari oddiy mahsulot (oziq-ovqat, jihoz) |
| **Ombor** | `warehouses` + `stock` | Mavjud, atomar kamaytirish |
| **Smena** | `fitness_shifts` | Fitnesga xos (magazin smenasi `station.ShiftReport` — alohida) |
| **Qarz** | `customers.balance` | Manfiy balans = qarz, mavjud `debt_ledger` bilan bir xil |
| **Audit** | `apps.audit` | Mavjud |

Ya'ni: 10 obyektdan **7 tasi allaqachon bor**. Fitnes faqat ustiga qo'shimcha qatlam qo'shadi.

## 2. Fayl tuzilishi

```
apps/fitness/
  models.py     # 15 jadval: tariffs, subscriptions, visits, freezes, shifts, approvals (eski, faqat tarix),
                #            members, trainers, schedules, sessions, attendance, salaries,
                #            expenses, settings, tariff_requests
  rules.py      # SOF biznes-qoidalar (baza yo'q): check-in 16 pog'ona, holat, chegirma, muzlatish,
                #            smena kassa, maosh, hisobot
  settings.py   # 12 sozlama + standartlar + validatsiya (§16)
  service.py    # Baza bilan ishlovchi qatlam (commit qilmaydi — chaqiruvchi qiladi)
apps/retail_admin/
  fitness_pages.py          # 11 sahifa + POST amallar (darvoza: FITNES emas — 404)
templates/retail_admin/fitness/
  _style.html  # umumiy uslub (mavjud admin panel CSS o'zgaruvchilari)
  home.html, checkin.html, members.html, member_detail.html, tariffs.html,
  pos.html, cashbox.html, requests.html, schedule.html, session.html,
  trainers.html, my_clients.html, expenses.html, reports.html, settings.html
migrations/versions/ff3a4b5c6d7e_fitness.py   # jadvallar + sales/payments ustunlari
```

## 3. Izolyatsiya — magazin va oshxona buzilmaydi

**Uch qatlam himoya:**

1. **Darvoza (`apps/retail_admin/fitness_pages.py`)** — `fitness_app` dependency:
   ```python
   if btype != "FITNESS":
       raise HTTPException(404, "Bu bo'lim faqat fitnes zal kompaniyasida")
   ```
   MARKET/KITCHEN kompaniyasida `/retail-admin/fitness/*` — **404**.

2. **Navigatsiya (`templates/retail_admin/base.html`)** — guruh faqat `biz.is_fitness` bo'lsa:
   ```jinja
   {% if biz and biz.is_fitness and 'fitness' in allowed %}
     <div class="sect">Fitnes zal</div> …
   {% endif %}
   ```
   Magazinda navbatda ko'rinmaydi; yorliqlar avvalgidek («Tovarlar», «Mijozlar»).

3. **Sxema** — barcha `fitness_*` jadvallar har tenant bazasida **bo'sh** turadi (magazin/oshxona
   ularga hech qachon yozmaydi). `sales.fitness_shift_id` / `payments.cash_shift_id` — `NULL`
   standart; mavjud sotuvlarga ta'sir yo'q.

**Tekshirilgan (demo server, brauzer):**
- FITNES kompaniyasi — 11 sahifa 200, navbatda «Fitnes zal» guruhi;
- MARKET kompaniyasi — `/retail-admin/fitness` **404**, navbatda guruh yo'q;
- MARKET `products`, `sales`, `customers`, `cashboxes`, `kitchen`, `/` — **200** (o'zgarmagan).

## 4. Check-in — 16 pog'ona (`rules.evaluate_checkin`)

Ustuvorlik tartibi (`FUNKSIONALLIK` §4 bilan bir xil):

| # | Shart | Natija | Kod |
|---|---|---|---|
| 1 | Abonement yo'q | 🔴 | `no_active_subscription` |
| 2 | A'zo bloklangan | 🔴 | `member_inactive` |
| 3 | Abonement bekor qilingan | 🔴 | `cancelled` |
| 4 | `repeat_visit_hours` ichida qayta kirish | 🟢 takroriy, **ayirilmaydi** | — |
| 5 | ~~Chegirma tasdiqlanmagan~~ — **olib tashlangan** (2026-12-04, §8) | — | — |
| 6 | Muzlatilgan | 🔴 | `frozen` |
| 7 | `start_date` kelajakda | 🔴 | `not_started` |
| 8 | «Birinchi tashrifdan» + `first_visit_wait_days` o'tdi | 🔴 | `first_visit_expired` |
| 9 | «Birinchi tashrifdan» + qarz limitdan oshdi | 🔴 | `debt` |
| 10 | Birinchi tashrif — **abonement faollashadi** | 🟢/🟡 | — |
| 11 | Tashriflar tugagan | 🔴 | `visits` |
| 12 | Muddati o'tgan | 🔴 | `expired` |
| 13 | Tarif vaqt oynasidan tashqarida | 🔴 | `time` |
| 14 | Qarz muddati o'tgan **yoki** qarz > `debt_allow_percent` | 🔴 | `debt` |
| 15 | Qarz (chegara ichida) | 🟡 | — |
| 16 | Aks holda | 🟢 | — |

**Override:** 🔴 holatda faqat direktor PIN + majburiy sabab bilan. Bunday tashrif 🔴 saqlanadi,
auditga yoziladi, **tashrif limitidan ayirilmaydi**.

**Avtomatik chiqish:** `auto_checkout_hours` dan oshgan ochiq tashrif `service.auto_checkout` bilan
yopiladi (sahifa ochilganda lazy).

## 5. Abonement holati — hisoblanadi, saqlanmaydi

`rules.subscription_status` tartibi: `cancelled → frozen → pending(boshlanmagan) → exhausted → expired → active`
(«tasdiq kutadi» holati yo'q — §8).

Ro'yxatdagi qo'shimcha: `expiring` (kun/tashrif tugayapti), `debtor` (qarz > 0), `no_sub`.

Ustun (`fitness_subscriptions.status`) — faqat **tez filtr kesh**; har o'qishda
`service.refresh_status` qayta hisoblaydi.

## 6. To'lov oqimi — mavjud sotuv orqali

```
POST /retail-admin/fitness/subscribe
  ├── tariff, member tekshiriladi
  ├── rules.quote_subscription  → chegirma / jami / to'langan / qarz (chegirma TASDIQSIZ — §8)
  ├── ochiq smena shart (paid_now > 0)
  └── sale + sale_items + payment  ← mavjud `sales`/`payments` jadvallari
        └── qarz → customers.balance (manfiy) — mavjud qarz tizimi
```

**Abonement «xizmat» tovari:** `sale_items.product_id` majburiy, shuning uchun bitta
`__FITNESS_SUBSCRIPTION__` tovari (nom «Abonement», `is_active=False`, ombor qoldig'iga
tegmaydi — SALE harakati yozilmaydi), qator `product_name` = «Abonement: <tarif>».

## 7. Smena va kassa

- Bir vaqtda **bitta** ochiq smena (`fitness_shifts.is_open`).
- `expected = opening_cash + Σ naqd to'lovlar + Σ naqd sotuv − boshqa smenada to'langan qaytarish`.
- `difference = actual − expected` — kamomad/ortiqcha.
- Smena yopilgach o'sha smenadagi to'lovlar o'zgarmaydi.
- **Qarzni to'lash** (2026-12-03) — a'zo kartasidagi «Qarzni to'lash» (`POST /retail-admin/fitness/members/{id}/pay-debt`,
  `apps/fitness/debts.py`): mavjud qarz undirish yo'li (`customer/debt.py` qoidalari — summa qolgan qarzdan oshmaydi,
  kassa faol, to'lov turi kassa turidan; `record_customer_transaction` — balans, 1C navbati), faqat **ochiq smenada**;
  to'lov smenaga bog'lanadi (`customer_transactions.cash_shift_id`, migratsiya `fi6d7e8f9a0b`) va naqd qismi
  kutilgan naqdga qo'shiladi (`service.shift_cash_totals`); «Kassa · smena» da «shundan qarz to'lovlari».

## 8. Chegirma tasdiqsiz · ilovadan so'rovlar

**Chegirma tasdiqlash BUTUNLAY olib tashlangan** (egasining qarori 2026-12-04). Avval resepshn
`reception_discount_limit` dan katta chegirma bersa abonement «tasdiq kutadi» (PENDING) bo'lib qolar, a'zo kira
olmas va direktor «Tasdiqlar» sahifasida hal qilardi. Endi:

- istalgan rol, istalgan chegirma — abonement **darhol** sotiladi va amalda; sabab ixtiyoriy (kiritilsa
  `fitness_subscriptions.discount_reason` da saqlanadi); `fitness_approvals` ga yozilmaydi;
- `reception_discount_limit` endi faqat **sotuv (POS)** chegirmasini cheklaydi (`apps/fitness/pos.py` — limitdan
  oshsa bloklanadi, rahbardan boshqasiga);
- kirish va yuz terminali eski `awaiting_discount_approval` belgisini **o'qimaydi** (migratsiya yetib kelmagan
  bazada ham a'zo kiradi); ustun va `fitness_approvals` jadvali ma'lumot yo'qolmasligi uchun qoldi (tarix);
- migratsiya `fj7e8f9a0b1c`: kutayotgan chegirma so'rovlari «tasdiqlandi», boshqa kutayotganlar «rad etildi» (to'lovga
  tegilmaydi — storno kerak bo'lsa kassadagi «Bekor qilish»), tasdiq kutgan abonementlar ochiladi (holat sanalardan,
  CANCELLED tegilmaydi), terminal uchun qayta hisoblash belgisi;
- eski manzil `/retail-admin/fitness/approvals` → 307 bilan «Ilovadan so'rovlar» ga.

**«Ilovadan so'rovlar»** (`/retail-admin/fitness/requests`, `requests.html`) — a'zo ilovasidan kelgan tarif
so'rovlari (`fitness_tariff_requests`; 2026-12-03 gacha admin panelda hech qayerda ko'rinmasdi): holat Yangi /
Sotildi / Rad etildi / Barchasi, bosh sahifada «Ilovadan so'rovlar» plitkasi. «Sotish» — a'zo kartasi shu tarif va
boshlanish tanlangan holda ochiladi (`?tariff=&start=`), kartada «A'zo ilovadan so'radi» eslatmasi; abonement
sotilgach shu a'zo + tarif bo'yicha yangi so'rov o'zi `ACCEPTED` bo'ladi (`_create_subscription_sale`). «Rad
etish» — `POST /retail-admin/fitness/requests/{id}/decline` (sabab izohga yoziladi).

**Ikki marta chegirma (2026-12-04 da topildi va tuzatildi):** a'zo kartasidagi «Abonement sotish» formasida avtomatik
hisoblangan «Chegirma summa» ham `discount_amount` bo'lib yuborilardi, server esa chegirmani `foiz + summa` deb oladi —
40% chegirma aslida 80% bo'lardi (2026-12-03 dagi o'zgarishdan beri). Endi summa maydoni faqat ko'rsatish uchun
(`name` yo'q). Ta'sirlangan eski abonementlarni topish:
`SELECT id, customer_id, price_snapshot, discount_percent, discount_amount FROM fitness_subscriptions
WHERE discount_percent > 0 AND discount_amount > round(price_snapshot * discount_percent / 100) AND created_at >= '2026-12-03'`.
«Yangi a'zo» formasi ta'sirlanmagan (u yerda summa — qo'shimcha chegirma, ikkalasi ataylab qo'shiladi).

**Chegirma narxni oshirmaydi (2026-12-04):** manfiy chegirma summasi yoki foizi, 100% dan katta foiz va manfiy to'lov
rad etiladi (`DISCOUNT_INVALID` / `PAYMENT_INVALID`, «Yangi a'zo» formasida a'zo ham yaratilmaydi); formalar manfiy
qiymatni yubormaydi, `rules.quote_subscription` ham qisadi (ikkinchi himoya). Avval `-500000` 1 000 000 lik
abonementni 1 500 000 qilardi.

Testlar `tests/test_fitness_approvals.py`, `tests/test_fitness_debt_requests.py`.

## 9. Sozlamalar (§16)

| Kalit | Standart | Nima boshqaradi |
|---|---:|---|
| `expiring_days` | 3 | «Tugayotgan» — kun |
| `expiring_visits` | 2 | «Tugayotgan» — tashrif |
| `reception_discount_limit` | 10% | Sotuv (POS) chegirma chegarasi — abonement chegirmasiga ta'sir qilmaydi (§8); administrator (ADMIN / SUPERADMIN, `pos.DIRECTOR_ROLES`) ozod |
| `freeze_min_days` / `freeze_max_days` | 3 / 30 | Bir martada muzlatish |
| `freeze_total_days` | 60 | Jami muzlatish |
| `debt_term_days` | 14 | Qarz muddati |
| `debt_allow_percent` | 50% | Qarz bilan kirish chegarasi |
| `repeat_visit_hours` | 3 | Takroriy kirish |
| `auto_checkout_hours` | 3 | Avtomatik chiqish |
| `first_visit_wait_days` | 30 | «Birinchi tashrifdan» kutish |

`fitness_settings.values` (JSONB), bitta qator. Yo'q kalit — standart; noto'g'ri qiymat — 400.

## 10. Invariantlar (§17) — testlar qo'riqlaydi

1. **To'lov o'chirilmaydi** — faqat holati (`sales.status`).
2. Chek raqami noyob — `sales.external_id`.
3. To'lov taqsimoti = to'langan summa.
4. **Qarz = total_price − paid_amount** (≥ 0) — `quote_subscription` clamp.
5. **Tashrif faqat bir marta ayiriladi** — takroriy kirishda ayirilmaydi.
6. Bekor qilingan tashrif faqat haqiqatan ayirilgan bo'lsa qaytariladi.
7. Yopilgan smenadagi to'lov o'zgarmaydi.
8. **Chegirma rad etilsa** narx va to'lov izchil holatga qaytadi.
9. Muzlatish erta tugatilsa faqat **kelmagan** kunlar qaytariladi.
10. Ombor manfiy bo'lmaydi — mavjud sotuv yo'li ta'minlaydi.
11. Mijoz faqat o'z ma'lumotini ko'radi (`customers` mavjud cheklovi).
12. Audit — mavjud `apps.audit`.

## 11. Testlar

| Fayl | Nima |
|---|---|
| `tests/test_fitness_rules.py` | 35 test — sof qoidalar (baza kerak emas): holat, 16 pog'ona, chegirma, muzlatish, hisobot, maosh, sozlama |
| `tests/test_fitness_module.py` | Faoliyat turi, darvoza, sxema (jadvallar bor, magazin joyida), a'zo = `customers`, to'lov = `sales`, holat hisoblanadi |

```bash
uv run python -m unittest tests.test_fitness_rules            # bazasiz
MXS_TEST_POSTGRES_URL=... uv run python -m unittest tests.test_fitness_module
```

## 12. POS — mahsulot sotuvi (§9)

`apps/fitness/pos.py` + `templates/retail_admin/fitness/pos.html` (`/retail-admin/fitness/pos`):

- katalog (faol, narxi bor tovarlar; filial narxi ustun), qidiruv, kategoriya;
- savat, miqdor, chegirma;
- **qoldiq atomar** — bitta tovar yetmasa BUTUN sotuv bloklanadi (`out_of_stock`, qismiy sotuv yo'q);
- `sum(splits) == total` (±1) — `amount_mismatch`;
- chegirma resepshn limitidan oshsa **bloklanadi** (tasdiqqa yuborilmaydi — §9);
- ochiq smena shart (`no_shift`, hech narsa yozilmaydi);
- yozuv — `create_sale_idempotent` (ombor, qarz, fiskal, 1C navbati, keshbek), `origin='FITNESS'`,
  `sales.fitness_shift_id` va `payments.cash_shift_id` — smena kassasi hisobi uchun;
- bekor qilish — `cancel_sale` orqali (faqat dirектор/admin/superadmin, sabab majburiy, ombor qaytadi).

### 12a. Veb-kassa (2026-12-04)

Egasining talabi: «saytdagi kassa huddi kassa dasturidek bo'lsin — dizayn ham, funksiyalar ham; keyinchalik magazin
kassirlari uchun ham». `/retail-admin/fitness/pos` endi TO'LIQ EKRANLI veb-kassa: `templates/webpos/till.html` +
`static/webpos/webpos.{js,css}` (shriftlar `static/webpos/fonts/` — kassa dasturining o'zi: Manrope, Space Grotesk,
Space Mono, SIL OFL), server — o'sha `apps/retail_admin/fitness_pos_api.py`. Avvalgi panel ichidagi sahifa —
`?classic=1`.

Kassa dasturining («NaqdSavdoMobile», Klassik ko'rinish) nusxasi: ranglar `app_palette.dart` dan (kunduzgi / tungi,
admin panel bilan bir `mx-theme` kaliti), salomlashuv + «Skaner tayyor» + Onlayn holati, asboblar qatori, mijoz
tablari (bir nechta savat, brauzerda saqlanadi), ichki qidiruv (8 ta natija, kirill → lotin), skaner (klaviatura
emulyatsiyasi — fokussiz ham), savat qatori (nom, summa, «Kod», qolgan dona, `−`/son/`+`, tanlangan qator, lazer),
o'ng panel (jami, smena, «TEZ KIRITISH» klaviaturasi: Tez / ShK / Kod / Miqdor, ABC rejimi; maydon tanlansa klaviatura
o'shanga yozadi), «Sotish» → pastda to'lov paneli: «To'lanishi kerak» (yakuniy summa — chegirma, To'landi / Qaytim /
Qarz), «Ko'p usulda to'lov» (Naqd / Karta / O'tkazma, «Qolgani», «Mijoz berdi» tezkor summalari, keshbek), izoh;
qaytim oynasi, chek (chop etish), sotuvlar jurnali (bugun / 7 / 30 kun, kvitansiya, bekor qilish), mijoz tanlash,
katalog oynasi, pul sanash, smena ochish, «Bir martalik mijoz». Klaviatura: F2 qidiruv, F4 mijoz, F8 sotuvlar, F9 sotish,
Del, `+`/`−`. Tor ekranda — pastda «dok» (kassa telefon ko'rinishi).

Qoidalar SERVERDA, avvalgidek (`pos.py`): smena, atomar qoldiq, chegirma chegarasi, `sum(splits) == total`. Yangi:
- **nasiya** (`pay_debt`) va **keshbek** (`pay_bonus`) — faqat mijoz bilan (`customer_required`); qarzga sotuvda
  kompaniya sozlamasi `debt_due_required` yoqilgan bo'lsa sana shart (`due_date_required`) — kassa qoidasi;
- `cash_given` — mijoz bergan naqd (chekda «Olindi» / «Qaytim»; to'lov qatorida sof summa);
- `client_ref` — sahifa har sotuvga beradigan kalit: tugma ikki marta bosilsa / javob kelmay qayta yuborilsa ikkinchi
  sotuv YO'Q (qoldiq tekshiruvidan oldin mavjud sotuv qaytadi);
- yangi yo'llar: `GET /pos/api/boot`, `POST /pos/api/shift/open`, `GET /pos/api/sales`, `GET /pos/api/sales/{id}`.

Kassa dasturidan farqi (brauzer): oflayn navbat, E-POS (fiskal modul), tarozi, markirovka va qisman qaytarish yo'q
(sotuvni butun bekor qilish bor). Magazin uchun yoqish — `fitness_pages.webpos_context` bilan boshqa `api`.
Testlar `tests/test_fitness_pos_api.py`.

## 12b. Bir martalik (kunlik) mijoz (2026-12-04)

Egasining talabi: «bir kun keladi, shug'ullanadi, ketadi — abonement ham, ro'yxatdan o'tkazish ham kerak emas, lekin
hisobi yuritilsin, belgilangan summani to'lasin, yuz terminali notanish deb suratga olsin». `apps/fitness/guests.py`,
sahifa `/retail-admin/fitness/guests` (`fitness_guest_pages.py`), jadval `fitness_guest_visits` (migratsiya
`fo2d3e4f5a6b`).

- **Narxlar** sozlamada (`fitness_settings.values.guest_prices`, ko'pi bilan 8 ta) — kassir summani o'zi yozmaydi, faqat
  tanlaydi (hisobot aniq). Narx yo'q — sotuv yopiq.
- **Pul** — mavjud sotuv yo'li (`create_sale_idempotent`, xizmat tovari `__FITNESS_GUEST__`, `origin='FITNESS'`), ochiq
  smenaga bog'lanadi (`fitness_shift_id`, `payments.cash_shift_id` — smena kutilgan naqdi). Mijoz bazasiga YOZILMAYDI.
- **Terminal surati**: mehmon terminalda yo'q — terminal uni NOTANISH (STRANGER) deb suratga oladi
  (`event_photo_mode` standarti shu). Hodisa kelganda to'lovdan keyin 20 daqiqa (yoki oldin 10 daqiqa) ichida to'lagan,
  surati hali bog'lanmagan eng eski mehmonga bog'lanadi (`on_stranger`); xato bog'lansa — qo'lda tanlanadi (bitta surat
  — bitta mehmon). Surat hodisaning o'zida — ko'rish faqat `event_photos.VIEW_ROLES`.
- **Eshik**: mehmon terminalda yo'q, shuning uchun to'lovdan keyin eshik masofadan ochiladi (`POST /guests/{id}/door`,
  sabab o'zi yoziladi; faqat to'lagan, hali chiqmagan mehmon uchun, 12 soat ichida). Bu yo'l resepshnga ham ochiq.
- **Bekor qilish** — faqat administrator (POS qoidasi), sabab majburiy, pul storno (`cancel_sale`) bilan qaytadi.
- Hisobot: «Bir martalik mijozlar» sahifasi (kun bo'yicha, to'lov turi, Excel), bosh sahifa («Hozir zalda» — a'zo va
  mehmon), «Hisobotlar» plitkasi, veb-kassadagi «Bir martalik mijoz» tugmasi.

Testlar `tests/test_fitness_staff_guests.py`.

## 12c. Xodimlar yuz terminalida (2026-12-04)

Egasining talabi: «Foydalanuvchilar» (endi «Xodimlar») ham terminaldan o'tsin. Xodim kartasida (`/retail-admin/users/{id}`)
«Yuz terminali» bloki va alohida «Xodimlar terminalda» sahifasi (`/retail-admin/fitness/staff`,
`fitness_staff_pages.py`). Qoida — `access.staff_state`: biriktirilgan + rasm + rozilik + FAOL xodim — OCHIQ (muddatsiz);
bloklangan — YOPIQ; biriktirish olib tashlansa / o'chirilsa — terminaldan olinadi. Yozish faqat ADMIN / SUPERADMIN
(kirish nazorati — menejer o'ziga eshik ocholmasin). Batafsil — `docs/FITNESS_FACE_TERMINAL.md` 4.11.

## 13. Trener: «Mening mijozlarim» (§10)

`/retail-admin/fitness/my-clients` — o'z mijozlari: abonement holati, qolgan kun, qarz, oxirgi tashrif,
bu oy tashrifi, trener bilan darslar. **Trener faqat o'z mijozlarini ko'radi** (serverda ham);
rahbar rollar trenerni tanlay oladi.

## 14. Mijoz kabineti (portal) — §14

`apps/fitness/portal.py`, prefiks `/api/v1/mobile/fitness/*` (mavjud mobil autentifikatsiya ustida):

| Metod | Yo'l | Nima |
|---|---|---|
| `GET` | `/home` | bosh sahifa: faol abonement, qarz, tashriflar, keyingi dars |
| `GET` | `/subscription` | hamma abonementlar (holat, qolgan kun) |
| `GET` | `/payments` | to'lovlar tarixi (faqat o'zi) |
| `GET` | `/visits` | tashriflar (maks 100) |
| `GET` | `/freezes` | muzlatishlar |
| `GET` | `/tariffs` | faol tariflar |
| `GET` | `/schedule` | yaqin 14 kun darslar |
| `GET` | `/trainers` | faol trenerlar |
| `POST` | `/tariff-request` | tarifga **so'rov** (abonement YARATILMAYDI; takroriy — 409) |
| `PATCH` | `/profile` | faqat ism va telefon |

**Xavfsizlik (§14):** `memberId` faqat sessiyadan; hech bir endpoint `member_id` qabul qilmaydi;
mijoz abonement sotib ololmaydi — faqat so'rov (`fitness_tariff_requests`, resepshn nav'ida).

## 15. Xavfsizlik va biznes-qoidalar (`apps/fitness/safety.py`)

2026-12-01 da topilgan yettti jiddiy xato tuzatildi — har biri `tests/test_fitness_safety.py` da qo'riqlanadi:

| # | Xato | Tuzatish |
|---|---|---|
| 1 | Direktor PIN `1234` **kodda qotib qolgan**, xato matnida ochiq | PIN **sozlamada xesh bilan** (`pbkdf2_sha256`, 200 000 iteratsiya, `secrets` salt); **PIN o'rnatilmagan bo'lsa override butunlay yopiq**; 5 xato → 15 daqiqa qulf; PIN faqat ADMIN/SUPERADMIN o'rnatadi (Sozlamalar sahifasi) |
| 2 | **0 so'm to'lovda qarz yo'qoladi** (`paid_amount > 0` sharti sotuvni o'tkazib yuborardi) | Sotuv **har doim** `create_sale_idempotent` orqali; qolgan qism **`DEBT` qatori** — balans, `customer_balances`, `customer_transactions` mavjud yo'li bilan |
| 3 | Chegirma rad etilganda qarz **ikkinchi marta** ayiriladi | Chegirma tasdig'i **butunlay olib tashlangan** (2026-12-04, §8) — rad etish yo'li yo'q |
| 4 | Menejer **o'z** chegirma so'rovini o'zi tasdiqlaydi | Chegirma tasdig'i **butunlay olib tashlangan** (2026-12-04, §8) |
| 5 | Muzlatish **tugamaydi** (FROZEN da qoladi) + **kelajak sanada** darhol bloklaydi | `freeze_state` — tugagani o'zi ochiladi, kelajakdagisi kutadi; `refresh_status_for` har safar haqiqiy holatni tekshiradi |
| 6 | Qaytarishda qarz **qaytmaydi** (`paid_amount = 0` keyin qo'shilardi → 0) | Tasdiq orqali qaytarish yo'li olib tashlangan (2026-12-04); storno — `pos.void_sale` → `cancel_sale` |
| 7 | Bekor qilingan abonement `FROZEN`/`ACTIVE` da qoladi | `CANCELLED` **hamma narsadan ustun** (`next_status`) |

**Qo'shimcha:** `active_subscription` endi **hozir amaldagi** abonementni tanlaydi — keyingi oy uchun
sotilgan abonement bugungi kirishga hukm qilmaydi (`not_started` xatosi shundan chiqardi).

## 16. Sahifalar dizayni (qayta ishlangan, 2026-12-01)

Barcha fitnes sahifalari yagona dizayn tizimiga o'tkazildi — **funksionallik o'zgarmagan**, faqat ko'rinish:

- **`_style.html`** — bitta uslub fayli: karta, tugma, holat nishoni, forma, jadval, POS, ko'rsatkich
  kartasi. Hammasi panelning CSS o'zgaruvchilaridan (`--card`, `--accent`, `--ok`, …) — **qorong'i va
  kunduzgi mavzuda ham to'g'ri** (inline rang yo'q).
- **`_icons.html`** — 30 ta inline SVG ikonka makrosi (`ico('checkin')`), `chip()` va `card_head()` —
  sarlavhalar ikonka bilan, sahifalar orasida bir xil til.
- **Ko'rsatkich kartalari** (`.ft-tile`) — bosh sahifa va har sahifa tepasida: katta raqam, izoh, rang
  (yashil — yaxshi, sariq — diqqat, qizil — muammo).
- **Check-in** — natija rangli chegara bilan ajratiladi (yashil/sariq/qizil), a'zo kartasi va amallar bir joyda.
- **A'zolar / trenerlar / xarajatlar** — jadval ustunlari `nowrap`/`ft-num` bilan (raqamlar o'ngga,
  sanalar bir qatorda), kichik ekranda gorizontal suriladi.
- **A'zo kartochkasi** — ikki ustun: chapda forma + sotish + muzlatish, o'ngda abonementlar/tashriflar/muzlatishlar.
- **POS** — katalog plitkalari (qoldiq 0 bo'lsa xira, narxsiz ko'rinadi), savat, uch usulli to'lov, jonli
  hisob (`ftRecalc`); smena yopiq bo'lsa yakunlash tugmasi qulflangan.
- **Sozlamalar** — 11 qiymat mantiqiy guruhlarga bo'lingan (abonement, chegirma/qarz, muzlatish, check-in),
  PIN bo'limi alohida.

Tekshirilgan: 14 sahifa 200 (xatosiz), kunduzgi va qorong'i mavzu, 816px (bir ustun) va keng ekran.

## 17. Yuz terminali (Face ID)

Reja va to'liq shartlar — **`docs/FITNESS_FACE_TERMINAL.md`** (B1–B68, K1–K42). Qisqasi:

- **STANDART O'CHIQ** — `fitness_settings.values.face_enabled` yoqilmaguncha hech narsa o'zgarmaydi
  (kassa, 1C, mobil API, `fitness_*` ishi avvalgidek). O'chiq kompaniyada rasm yo'li 403, hodisalar qabul
  qilinadi lekin yozilmaydi, ishlar — faqat odamlarni terminaldan olib tashlash.
- **Terminal** — Hikvision DS-K1T343EFWX (yuz + karta), zaldagi kompyuterga o'rnatilgan **MXBridge**
  dasturi orqali backend bilan gaplashadi. Ko'prik terminal parolini **bir marta** oladi va serverda
  **saqlanmaydi**; yuz rasmi yopiq MinIO kalitida (`fitness/{tid}/members/{cid}/face-{versiya}.jpg`),
  ochiq manzil yo'q.
- **Ruxsat qoidasi yozilmaydi** — `access.py` mavjud check-in bahosini (`rules.evaluate_checkin`, 16 pog'ona)
  terminal holatiga o'giradi: `OPEN` / `CLOSED` / `ABSENT`. Terminal va check-in hech qachon ajralib
  ketmaydi (`tests/test_fitness_access.py` qo'riqlaydi).
- **Muddat oldindan yoziladi** — `OPEN` odamning terminaldagi `valid_to` si eng erta to'siq (abonement oxiri,
  qarz muddati, muzlatish, tarif oynasi). Ko'prik o'chiq bo'lsa ham terminal muddati o'tgan odamni
  o'tkazmaydi.
- **Belgi → fon hisobi** — kirishga ta'sir qiladigan HAR o'zgarish (abonement, muzlatish, tashrif, qarz —
  `customers.balance`, blok, rasm, rozilik, tarif, sozlama; qaysi yo'ldan yozilganidan qat'i nazar, 1C yuki
  ham) `access_hooks.py` ORM ilgaklari orqali o'sha tranzaksiyada «qayta hisoblash kerak» belgisini yozadi
  (`fitness_access_marks`, faqat FITNES kompaniyasida), commitdan keyin fon ishchi darhol uyg'onadi
  (`terminal_worker.kick`) — so'rov kutmaydi, o'zgarish yo'qolmaydi. Yopiq odam har kuni (vaqt oynasi
  tarifida — oyna ochilganda) qayta baholanadi. Fon ishchi faqat FITNES kompaniyalariga ulanadi.
- **Kompaniya kalitdan** — `TenantMiddleware` `mxfb_` kalitidan kompaniyani aniqlaydi; so'rov faqat kalit
  egasining bazasiga boradi (`X-Tenant-Id` / standart kompaniya hisobga olinmaydi, `get_bridge` yana tekshiradi).
- **`employee_no` = `mx<id>`** — faqat shu prefiksli yozuvlar tegadi; qo'lda kiritilgan yozuvlarga hech
  qachon tegilinmaydi.
- **Hodisalar hech qachon 4xx emas** — mazmuni buzilgan hodisa ham 200 bo'lib qabul qilinadi, aks holda
  ko'prik abadiy qayta yuborardi.
- **Saytdan boshqarish** — `/retail-admin/fitness/terminals`: yoqish/o'chirish, terminal IP/login/parol,
  «Sinash», «Qayta sinxron», «Jurnal», ko'prikni qayta ishga tushirish/uzish (buyruq 2 daqiqada bajarilmasa —
  «ko'prik aloqada emas»). Bog'lash (`/retail-admin/fitness/terminals/pending`, faqat SUPERADMIN)
  **oldindan kiritilgan seriya raqami** bo'yicha (to'liq yoki oxirgi kamida 9 belgisi) — tasdiq kodi yo'q.
  Ish kaliti saytga CHIQMAYDI: ko'prik uni o'z siri bilan o'zi oladi. A'zo kartochkasida «Yuz terminali»
  bo'limi: rozilik, rasm yuklash (telefonda — kamera), terminalda suratga olish, har terminaldagi holat.
- **MXBridge** — `bridge/` papkasida **alohida loyiha** (o'z `pyproject.toml`, o'z testlari, backend uni
  import qilmaydi; faqat HTTP/WSS). Tray ikonkasi (`--tray`) holat/jurnal/qayta ulanish bilan; xizmat
  rejimida oynasiz. Yangilanishlar «Dastur yangilanishlari» orqali (`app=mxbridge`).
- **Hali qilinmagan / tekshirilmagan:** qabul sinovi (bir hafta real terminal bilan kuzatuv); SADP qidiruvi
  va hodisa kodlari (`minor` 75 — yuz, 1 — karta, 76 — yuz mos emas) haqiqiy terminalda tasdiqlanishi kerak.
  B41/B40 — bajarildi (hisobotda kirish usuli, a'zolarda `face` filtrlari).

## 17a. Mijoz fikridan keyingi tuzatishlar (2026-12-03)

Admin roli bilan ishlagan mijoz beshta kamchilikni aytdi — hammasi hal qilindi:

| # | Shikoyat | Yechim |
|---|---|---|
| 1 | Trenerni tahrirlash / ishdan bo'shatish yo'q | «Tahrirlash» modali (ism, telefon, mutaxassislik, model, stavka) va «Ishdan bo'shatish / Qaytarish» (`is_active`, o'chirilmaydi) + `?include_inactive=1` filtri |
| 2 | Tasdiqlar sahifasida so'rov ko'rinmaydi | O'shanda: ADMIN/SUPERADMIN direktor — so'rov chiqmasdi. 2026-12-04 dan chegirma tasdig'i butunlay olib tashlangan (§8) |
| 3 | Chegirma % → summa avtomatik emas | Kartochkadagi «Abonement sotish» da: % kiritilsa summa **avtomatik**, maydon `readonly`, live hisob (narx · chegirma · to'lov · qarz) |
| 4 | Vaqt tanlash noqulay (`dan/gacha`) | `.ft-time` chiplari: 12 tayyor vaqt (07:00–21:00), bosilsa maydon to'ladi; `type=time` saqlanadi (server shakli o'zgarmaydi) |
| 5 | Mijozni o'chirib bo'lmaydi | `POST /fitness/members/{id}/delete` — faqat ADMIN/SUPERADMIN, soft-delete, **ochiq abonement / qarz bo'lsa rad**, terminaldan ham olib tashlanadi; ro'yxatda ✕ tugmasi |

**Yon topilma (haqiqiy bag):** `_redirect` xabar matnini URL-kodlamasdi — apostrof (`A'zo o'chirildi`)
manzilni buzib **500** berardi. Endi `quote` qo'llanadi; `banner_pages` allaqachon kodlagani uchun
ikki marta kodlanmaydi.

Testlar: `tests/test_fitness_member_delete.py` (8), `tests/test_fitness_approvals.py`.

## 17b. Dizayn tizimi (2026-12-04)

Egasining talabi: admin panelga kirgan odam **premium** ishdan zavqlansin, elementlar simmetriyasi
mukammal bo'lsin. Barcha funksiyalar 100% saqlandi — faqat ko'rinish.

**O'lchov tizimi.** `_style.html` boshida tokenlar bir marta e'lon qilinadi va hamma joyda shular
ishlatiladi: `--ft-gap` (14px), `--ft-pad` (18px), `--ft-r` (16px), `--ft-ctl` (38px — maydon va tugma
bir balandlikda), `--ft-lift` (soya). Yangi sahifa yozganda qo'lda piksel yozilmaydi.

**Qo'riqlanadigan qoidalar (test bilan):**

- `.ft-card` da global `height:100%` **yo'q** — kartalar faqat to'r ichida teng balandlikda bo'ladi;
  vertikal oqimda u har kartani cho'zib sahifani buzadi.
- Gorizontal plitka faqat `.ft-tiles .ft-tile` — `.ft-tile` o'zi bir joyda (`display:block`).
- Forma ichidagi `.btn` klassisiz tugmalar ham urg'u (yashil) rangida — avval qora qolib «chala» ko'rinardi.
- Chekbox maydon o'lchamini olmaydi.
- Jadval havolalari yashil **emas** — matn oddiy rangda, hover'da urg'u.

**Yangi elementlar:** `.ft-quick` (bosh sahifada 6 ta tezkor amal — Check-in asosiy, yashil), `.ft-tr-card`
(trenerlar kartochka ko'rinishida — tor ustunda jadval ustunlari kesilmaydi), `.ft-salary` (maosh ro'yxati),
`.ft-inline`/`.ft-field` (check-in override bir qatorda), `.ft-row-actions` (jadvaldagi tugma + maydon + ✕
bir balandlikda), `.ft-section-label`. Qorong'i mavzu ham tekshirilgan.

Testlar: `tests/test_fitness_hidden_sections.py` `BusinessThemeTests` (25).

## 17c. Resepshn paneli (2026-12-04)

Egasining talabi: «sahifalar osonroq, premium, ishlatgan odam qulaylik his qilsin». Bosh sahifa va Check-in tepasida
«hero» (`.ft-hero`): salom + sana + smena holati, katta qidiruv (karta / telefon / ism) va uchta asosiy amal (Check-in,
Bir martalik mijoz, Kassa). Bosh sahifada «Hozir zalda» (a'zo va mehmon, kirgan vaqti), «Diqqat» qatorlari a'zo
kartasiga olib boradi. Chap menyu guruhlangan: Fitnes zal · A'zolar · Mashg'ulotlar · Moliya · Yuz terminali — har
bandning o'z ikonkasi (avval 16 ta bir xil doira edi).

Mavjud xato tuzatildi: «Sozlamalar»ni saqlash direktor override PIN xeshini o'chirib yuborardi (`normalize` faqat
sonli qoidalarni qaytarardi) — endi `settings.keep_extra`.

## 18. Hali qo'shilmagan (kelgusi ish)

- **Excel import** — `import/template` va `import/members` (`mavjud openpyxl` naqshida).
- **1C integratsiyasi** — abonement 1C ga chiqmaydi (faqat sotuv — `origin='FITNESS'`).
- **Chek chop etish oynasi** — POS sotuv cheki mavjud magazin chek oynasidan ochiladi.
