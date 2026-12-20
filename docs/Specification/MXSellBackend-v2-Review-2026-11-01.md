# MXSellBackend Kitchen v2 — qayta ko‘rik

Sana: 2026-11-01. Usul: lokal manba kodini specification v2 bilan statik solishtirish.

**Xulosa:** oldingi ko‘p bo‘shliqlar yopilgan, lekin barcha blockerlar yopilmagan. Ayniqsa qarz/qaytarish, filial hisoboti va printer recovery bo‘yicha quyidagi tuzatishlar kerak.

Bu tekshiruv deploy yoki real ishlash tasdig‘i emas. Backend testlari, build, migratsiya va xizmatlar ishga tushirilmadi. `C:\dev\savdo` ichidagi hech bir fayl o‘zgartirilmadi. Quyidagi yo‘llar `C:\dev\savdo\MXSellBackend` ga nisbatan berilgan.

## Kodda mavjud bo‘lgan yangi imkoniyatlar

| Qism | Dalil | Xulosa |
|---|---|---|
| Station a’zolari versiyasi | `apps/kitchen/v2/routes_stations.py:32,116–123,140` | O‘qish javobida `members_version` bor; biriktirishdagi oldingi kontrakt bo‘shlig‘i yopilgan. |
| Nofaol joylar | `apps/kitchen/v2/routes_places.py:230–265` | `GET /places?include_inactive=true` va detail mavjud; boshqaruv permissioni tekshiriladi. |
| Map pagination | `apps/kitchen/v2/routes_places.py:291–297` | Tartiblash kalitiga bog‘langan cursor qo‘shilgan. |
| Katalog va mijoz yozuvlari | `apps/kitchen/v2/routes_catalog.py` | V2 category/product/customer create/edit, external lookup, versiyali narx va narx tarixi qo‘shilgan. |
| Menyu proyeksiyasi | `apps/kitchen/v2/routes_catalog.py:357` | Narx, availability, oshxona sozlamasi va rasm uchun umumiy menyu route mavjud. |
| Restoran sozlamalari | `apps/kitchen/v2/routes_settings.py:40,51` va `pricing.py` | Xizmat haqi, komissiya, carry-forward sozlamalari va narxlash hisoblari qo‘shilgan. |
| To‘langan, topshirilmagan taom | `apps/kitchen/v2/routes_orders.py:867` | Alohida reversal endpoint mavjud; quyidagi moliyaviy xatolar unga ham taalluqli. |
| WASTE/NO_RESTOCK | `apps/kitchen/v2/finance.py:174` atrofida; `apps/sale/services.py:968–973` | Retail return endi berilgan restock xaritasiga qarab omborni oshiradi. |
| Smena va sale bog‘lanishi | `apps/kitchen/v2/routes_orders.py:960–1078` | Smena tekshiruvlari va oldindan mavjud sale bilan noto‘g‘ri bog‘lashga qarshi tekshiruvlar qo‘shilgan. |

Endpoint mavjudligi uning barcha edge-case’lari tekshirilganini bildirmaydi. Flutter yangi kontraktlarga moslashtirilgach fixture tekshiruvlari, keyinchalik alohida real tekshiruv kerak.

## Qolgan topilmalar

### R1 — Yuqori: qaytarishda buyurtma qarzi mijozning umumiy qarzi bilan aralashadi

**Dalil:** `apps/kitchen/v2/finance.py:79–90`, `debt_state()`.

Buyurtmaning dastlabki qarzidan avvalgi qaytarishlar ayriladi, keyin `Customer.balance` bilan cheklanadi. Customer.balance shu buyurtmaning qolgan qarzi emas.

**Misol:** A buyurtmada 40 000 qarz bo‘lgan va to‘liq undirilgan. Keyin B buyurtmada shu mijoz yana 40 000 qarz olgan. A dan 20 000 qaytarilsa, kod hozirgi umumiy qarzga qarab uni qarzdan ayiradi; A bo‘yicha pul qaytarish o‘rniga B qarzini kamaytiradi.

**Kerak:** qarz undirish va qaytarishni sale/orderga ajratadigan ledger/allocation. Qaytarish faqat shu buyurtmaning haqiqiy outstanding debt qiymatiga tayanishi kerak.

**Qabul testi:** bitta mijoz, ikki buyurtma; birinchisi qarzi yopilgan, ikkinchisi ochiq. Birinchining qaytarishi ikkinchisining qarzini o‘zgartirmasligi kerak. Bir nechta filial holati ham tekshirilsin.

### R2 — Yuqori: undirilgan qarzning to‘lov hisobi aniq kuzatilmaydi

**Dalil:** `apps/kitchen/v2/finance.py:120–142,170–172`, `check_allocations()` va `paid_refund()`.

`collected_debt` real undirish yozuvlaridan emas, dastlabki qarz va joriy umumiy balans farqidan taxmin qilinadi. Ushbu «hovuz» asl payment account limitidan ortiq summani boshqa hisobdan qaytarishga ruxsat beradi.

**Oqibat:** naqd undirilgan qarzni aynan shu sotuv uchun tushum bo‘lmagan terminal/karta hisobidan qaytarish mumkin; boshqa buyurtma to‘lovi ham hovuz hisobiga aralashishi mumkin.

**Kerak:** undirilgan qarzni ham order/sale + payment account kesimida saqlash. Har bir hisob bo‘yicha asl tushum + shu buyurtmaning haqiqiy qarz undirishlari − avvalgi qaytarishlar chegarasi ishlasin. Hisoblar orasidagi transfer kerak bo‘lsa, u alohida tasdiqlangan amal bo‘lsin.

### R3 — Yuqori: filial restoran hisobotiga boshqa qarzlar qo‘shiladi

**Dalil:** `apps/kitchen/v2/routes_settings.py:172–188`.

`debt_collected` filial kassalaridagi barcha CustomerTransaction PAYMENT yozuvlarini jamlaydi; oshxona order/sale bilan bog‘lamaydi. `outstanding_debt` filialda oshxona qarzi bo‘lgan mijozlarni topib, keyin ularning barcha tranzaksiyalarini yig‘adi — ikkinchi so‘rovda filial yoki oshxona buyurtmasi filtri yo‘q.

**Misol:** mijoz A filial oshxonasidan 100 000 va B filialdan 200 000 qarzdor. A hisobotida 300 000 ko‘rinishi mumkin. Retail qarzi ham aralashishi mumkin.

Qo‘shimcha: `accounts.received` (160–163-qatorlar) faqat sotuv Payment yozuvlaridan yig‘iladi; keyinchalik qarz undirilgan tushum bu account kesimiga qo‘shilmaydi.

**Kerak:** hisobotni filial/order bo‘yicha ajratilgan qarz ledgeridan hisoblash; qarz undirishni to‘g‘ri hisob kesimiga ham qo‘shish. Ikki filial + retail + bir mijoz kombinatsiyasida test yozish.

### R4 — Muhim: printer uzilganda SENDING avtomatik UNKNOWN bo‘lmaydi

**Dalil:** `apps/kitchen/v2/routes_print.py:209–218,463–478,521–533`.

Heartbeat faqat agent vaqtini/printer holatini yangilaydi. Claim muddati tugagan LEASED topshiriqlarni oladi, SENDING’ni olmaydi. Agent revoke (172–186) SENDING’ni UNKNOWN qiladi, lekin agent o‘zi yiqilib, revoke qilinmasa avtomatik recovery ko‘rinmadi.

**Kerak:** serverda stale SENDING aniqlash mexanizmi; muddat/heartbeat shartiga ko‘ra UNKNOWN, audit va operatorga ko‘rinadigan holat. Avtomatik qayta chop etilmasin. Kechikkan agent result bilan recovery poygasi ham hisobga olinsin.

**Qabul testi:** claim → begin → agent uzilishi → vaqt o‘tishi → UNKNOWN; topshiriq qayta avtomatik chop qilinmasin. Manager resolve/COPY alohida nazoratli amal bo‘lsin.

### R5 — Muhim: ketma-ket qisman qaytarishda yaxlitlash qator summasidan oshishi mumkin

**Dalil:** `apps/kitchen/v2/finance.py:62–75`, `refund_value()`.

Oxirgi qism uchun qolgan summa olinadi, ammo oraliq qaytarishlar `total - done_amt` bilan cheklanmaydi.

**Arifmetik misol:** to‘langan qator qiymati 0.02, settled_qty=4. Har safar 1 qaytarish 0.005 → HALF_UP → 0.01 beradi. Uch qaytarish 0.03 bo‘ladi, asl qiymat 0.02; oxirgi qismni 0 qilish oldingi ortiqcha qaytarishni tiklamaydi. Bu yordamchi funksiya bo‘yicha statik misol, serverda bajarilgan test emas.

**Kerak:** kumulyativ qaytarilgan miqdor uchun target summani hisoblab, oldingi qaytarilgan summani ayirish yoki deterministik qoldiq taqsimoti; har bosqichda summa 0 dan qatorning qolgan qiymatigacha bo‘lsin. Chegirma bilan juda kichik net qiymat va kasr miqdorlar test qilinsin.

## Tavsiya etiladigan davom

1. Flutterda station assignment, nofaol joylar, yangi v2 katalog/mijoz/narx tarixi va menyu proyeksiyasini moslashtirishni davom ettirish mumkin.
2. Restoran hisoboti ekrani yangi kontraktga ulanayotganda qarz maydonlari uchun R3 yopilgani alohida tekshirilsin.
3. Qaytarish/reversal moliyasini R1/R2/R5 yopilmaguncha to‘liq tayyor deb belgilamaslik; avtomatik printer worker uchun R4 hal qilinsin.
4. Backendchi test natijalarini va deploy qilingan revision/migratsiyalarni bersin. Lokal kodda mavjud route avtomatik ravishda `market.mxsoft.uz` da deploy qilingan degani emas.

**Tekshiruv chegarasi:** bu source review; exhaustive audit yoki real server testi emas. Yuqoridagi yangi imkoniyatlarni “LIVE VERIFIED” deb belgilashga asos yo‘q.


---

## Yopilish holati — 2026-11-03 (backend)

| Topilma | Holat | Nima qilindi |
|---|---|---|
| R1 | YOPILDI | `apps/kitchen/v2/debt_ledger.py` — `customer_transactions` jurnalini sotuv hujjati kesimida qayta o'ynatadi; `finance.debt_state/paid_refund` endi faqat SHU sotuvning qolgan qarzidan ayiradi (`Customer.balance` ishlatilmaydi). Qabul testi: `tests/test_kitchen_v2_debt_ledger.py::test_r1_r2_…` — A qarzi undirilgan, B ochiq; A qaytarishi B qarzini o'zgartirmaydi |
| R2 | YOPILDI | Undirishlar hujjat + hisob (to'lov turi, kassa) kesimida (`DebtDoc.collections`); `refundable_accounts` = sotuv tushumi + shu sotuv uchun shu hisobga undirilgan − avvalgi qaytarishlar; `check_allocations` qat'iy, «hovuz» olib tashlandi. Test: kartaga undirilgan 40 000 dan ortig'i kartadan qaytmaydi, naqd o'z chegarasida |
| R3 | YOPILDI | `GET /reports/summary`: `debt_collected`/`outstanding_debt` — faqat shu filialning oshxona hujjatlari (`debt_ledger`, `until = davr oxiri`); undirish `accounts[].received` ga va yangi `accounts[].debt_collected` ga qo'shiladi. Test: retail (boshqa filial) qarzi va kassasiz to'lov hisobotga kirmaydi |
| R4 | OCHIQ | Bu bosqichda qilinmadi (buyurtma bo'yicha) |
| R5 | YOPILDI | `finance.refund_value` kumulyativ: `q2(total × (qaytarilgan + q) / settled) − avval qaytarilgan`, 0 ≤ qadam ≤ qolgan; test 0.02/4 → 0.01, 0.00, 0.01, 0.00 |

Hamma o'zgarish additive: mavjud endpointlar, kassa/1C/retail yo'llari va jadvallar o'zgarmagan (yangi jadval/migratsiya yo'q); javoblarga `debt_outstanding` (returns/reversals) va `accounts[].debt_collected` (hisobot) maydonlari qo'shildi.
