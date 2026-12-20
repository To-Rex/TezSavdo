# MX Food — B01–B03 tuzatish hisoboti

Sana: 2026-11-07 · So'rov: `MX-Food-Backend-B01-B03-Fix-Request.md` (2026-11-06) · To'liq kontrakt: `docs/MX_FOOD_BACKEND.md` 5-bo'lim.

Umumiy: uchala band **kodda tayyor**, testlar bilan yopilgan, `new` branch'iga push qilingan (deploy avtomatik).
**Deploy qilingan / deploydan keyin tekshirilgan** holatlari pastda alohida.

## B01 — qarzdan ortiq PAYMENT

1. **Tasdiq:** joriy kodda muammo bor edi — `record_customer_transaction` summani qarz bilan solishtirmasdi (kassa API va admin forma).
2. **O'zgargan fayllar:** `apps/customer/debt.py` (yangi: `collection_amount`, `outstanding_debt`, `check_debt_collection`),
   `apps/customer/routes.py` (`create_customer_transaction`), `apps/retail_admin/routes.py` (`customer_add_tx` + kassa tanlovi,
   `templates/retail_admin/customer_detail.html`), `apps/base/errors.py` (`error.details`).
3. **Route:** `POST /api/v1/customers/transactions`, PAYMENT. So'rov/javob avvalgidek (MX_FOOD_BACKEND.md 1-bo'lim). Ruxsat:
   SUPERADMIN, ADMIN, MANAGER, CASHIER, SALESMAN; mijoz o'z kompaniyasidan; kassa — o'z filiali yoki umumiy.
   Balans ishorasi hujjatlashtirildi: manfiy = qarz; `outstanding = max(−balance, 0)` shu valyuta bo'yicha.
4. **Idempotency:** tartib — mijoz qulfi → kalit replay → hisob → qarz tekshiruvi → yozuv (bitta tranzaksiya). Muvaffaqiyatli
   so'rovning replay'i qarz 0 bo'lsa ham `200 REPLAYED`. Kodlar: `409 DEBT_EXCEEDED`, `409 NO_OUTSTANDING_DEBT`,
   `422 AMOUNT_INVALID`; `error.details = {outstanding_debt, requested_amount, currency}`.
5. **Testlar** (`tests/test_debt_collection_rules.py`, real PostgreSQL, hammasi OK):
   `test_collection_never_exceeds_outstanding_debt` — 60 000 / 0.25 / qolgan qarz / 100 000.01 rad / qarz 0 rad / haqdor rad /
   0, −5, 10.005 rad / USD qarzi yo'q — rad / replay o'tadi / rad etilganda balans, ledger, 1C navbati o'zgarmagan;
   `test_parallel_collections_with_different_keys_only_one_fits` — 70 000 + 60 000 parallel: 1 qabul, 1 `DEBT_EXCEEDED`, avans yo'q;
   `test_admin_form_follows_the_same_rules` — admin forma: qarzdan ortiq rad, kassasiz PAYMENT rad, to'g'ri yozuv; BONUS avvalgidek.
   Mavjud `tests/test_mx_food_contracts.py` (idempotency, by-key, parallel bir xil kalit) o'zgarishsiz o'tadi.
6. **Backward compatibility:** NaqdSavdoMobile qarz to'lovi (kalitsiz, `payment_type`siz, kassa ixtiyoriy) avvalgidek yoziladi;
   faqat qarzdan ortiq summa endi `409` (kassa server matnini toast qilib ko'rsatadi; kassa UI ham summani qarz bilan cheklaydi).
   Admin formada PAYMENT uchun kassa tanlovi majburiy bo'ldi (boshqa turlar o'zgarmagan).
7. **Migratsiya/backfill:** yo'q. Eski avans yozuvlari tegilmaydi (B03 ularni taqsimotda to'g'ri hisoblaydi).

## B02 — aniq to'lov hisobi

1. **Tasdiq:** `debt_ledger.DEFAULT_ACCOUNT_TYPE = "CASH"`, `Collection.account()` noma'lumni CASH + sotuv kassasiga olardi;
   to'lov yo'lida kassa turi tekshirilmasdi, nofaol kassa qabul qilinardi.
2. **Fayllar:** `apps/customer/debt.py` (`resolve_payment_account`), `apps/customer/routes.py`, `apps/retail_admin/routes.py`,
   `apps/kitchen/v2/debt_ledger.py` (`UNKNOWN_ACCOUNT`, `cashbox_type`, `collected_unattributed`),
   `apps/kitchen/v2/routes_settings.py` (`debt_collected_unattributed`, «Noma'lum hisob (legacy)» qatori),
   `apps/retail_admin/customer_payment_pages.py` + `templates/retail_admin/customer_payments.html` (backfill).
3. **Kontrakt:** Naqd/Uzcard/Humo — uchta kassa `id` (`GET /cashboxes/`: `type` CASH/CARD/CARD); klient `cashbox_id` yuboradi,
   `payment_type` ixtiyoriy — serverda kassa turidan olinadi; mos kelmasa `400 PAYMENT_TYPE_MISMATCH`; nofaol kassa
   `400 PAYMENT_ACCOUNT_INACTIVE`; kassa majburiy (kalitli) `400 CASHBOX_REQUIRED` (= PAYMENT_ACCOUNT_REQUIRED, kod saqlandi);
   yo'q/begona `400 CASHBOX_NOT_FOUND`, boshqa filial `400 CASHBOX_BRANCH_MISMATCH`. `TRANSFER`/`OTHER` saqlanadi.
4. **Legacy:** `payment_type=null` + kassa turi yo'q → ledgerda `UNKNOWN` (kassa `null`): alohida hisob, boshqa hisob cap'ini
   oshirmaydi, `collected = known + unattributed`; hisobotda alohida qator va `debt_collected_unattributed`.
   Manual resolution: admin «Mijoz to'lovlari» → «Biriktirish» (`POST /retail-admin/customer-payments/{id}/account`):
   faqat bo'sh maydon, izoh + `sync_logs` `PAYMENT_ACCOUNT`, PENDING 1C payload yangilanadi, biriktirilgani qayta yozilmaydi.
   Ommaviy backfill qilinmadi — ishonchli mapping manbasi yo'q; kerak bo'lsa shu route orqali qator-qator, auditli.
5. **Testlar:** `test_account_truth_inactive_mismatch_canonical_and_legacy` (CARD kassa + CASH rad; tur kassadan; nom o'zgarsa
   ishlaydi; nofaol rad; legacy tursiz kassada kelgan tur / null), `test_admin_backfill_of_unattributed_payment_is_audited`,
   `test_unknown_account_is_separate_and_cashbox_type_fills_missing_payment_type` (ledger), yangilangan
   `test_kitchen_v2_debt_ledger` (UNKNOWN kutilmalari), `test_mx_food_contracts` (umumiy TRANSFER kassaga tur kassadan).
6. **Backward compatibility:** eski kassa `payment_type` yubormaydi — mos kelmaslik bo'lmaydi; turi bor kassada to'lov turi
   to'ldiriladi (yaxshilanish). Kitchen v2 qaytarishlarida avval «CASH + sotuv kassasi» deb hisoblangan noma'lum undirishlar
   endi cap bermaydi — bu aynan so'ralgan o'zgarish; hal qilish yo'li — biriktirish.
7. **Migratsiya:** yo'q.

## B03 — avans va boshlang'ich POS to'lov

1. **Tasdiq:** replay `issued += SALE` → `absorb_pool` → keyin `POS to'lov` ayirilardi; 100 000/100 000/60 000 misolida
   hovuzdan 100 000 biriktirilib, 60 000 ortiqcha sotuvga yopishib qolardi.
2. **Fayllar:** `apps/kitchen/v2/debt_ledger.py` (`replay`: POS to'lovlari oldindan yig'iladi, hujjat ochilganda hovuzdan
   oldin ayiriladi; POS yozuvi keyin kelsa o'tkazib yuboriladi; tartib `(created_at, id)`, `until` oldindan qo'llanadi).
3. **Natija:** misolda sotuvga 40 000 (asl Naqd kassasi, vaqti saqlanadi), hovuzda 60 000, qarz 0, sotuvga 100 000;
   keyingi 60 000 sotuv hovuz bilan yopiladi; `refundable_accounts` hovuz bo'lagini asl hisobi bilan ko'radi.
4. **Testlar:** `test_prepaid_pool_covers_only_the_net_debt` (misol + keyingi sotuv + `until`),
   `test_pos_payment_zero_partial_full_and_same_timestamp_order` (POS 0/30 000/100 000/80 000, teng vaqt, id tartibi, avanssiz
   nasiya regressiyasi), mavjud `test_documents_fifo_and_accounts`, `test_r1_r2_*`, `test_r3_*` (R2 cap, R3 hisobot, filial) OK.
5. **Backward compatibility:** `Customer.balance` va yozuvlar o'zgarmaydi; faqat per-sale taqsimot/cap/hisobot. Kassa va 1C
   kontraktlari tegilmagan.
6. **Migratsiya:** yo'q.

## Holat

| | B01 | B02 | B03 |
|---|---|---|---|
| Kodda tayyor | ✅ | ✅ | ✅ |
| Testlar | ✅ 8 yangi + mavjud to'plam | ✅ | ✅ |
| Deploy qilingan | `cbdedc9` → `new` push qilindi, server avtomatik deploy qiladi | `cbdedc9` | `cbdedc9` |
| Deploydan keyin tekshirilgan | ❌ hali yo'q — tekshiruv: qarzdan ortiq PAYMENT `409 DEBT_EXCEEDED`; `GET /kitchen/v2/reports/summary` da `debt_collected_unattributed` | ❌ | ❌ |

Commit: backend `cbdedc9` (`new`); kassa UI chegarasi — NaqdSavdoMobile `oziq-ovqat` (keyingi commit).
