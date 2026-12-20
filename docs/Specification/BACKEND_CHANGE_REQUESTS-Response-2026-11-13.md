# To'langan stolni bo'shatish: `UNFINISHED_ITEMS` — bajarilgan ish (javob)

Sana: 2026-11-13. Talab hujjati: `BACKEND_CHANGE_REQUESTS.md` (2026-11-12).
Holat: **backendda bajarildi, real PostgreSQL'da avtomatik testlar o'tdi, `new` branch'ga push qilindi**
(`market.mxsoft.uz` o'zi deploy qiladi). Haqiqiy MX Food client bilan sinalmagan.

## Nima o'zgardi

`POST /api/v1/kitchen/v2/orders/{id}/release`:

| Hisob | Ochiq porsiya bor (waiting / preparing / ready > 0) | Natija |
|---|---|---|
| `PAID` | ha | **200.** Qolgan porsiyalar shu so'rovda «berildi» ga o'tadi, buyurtma yopiladi, joy bo'shaydi |
| `UNPAID` | ha | **409 `UNFINISHED_ITEMS`** — avvalgidek, `details.item_ids` bilan; hech narsa yozilmaydi |
| `PAID` | yo'q | 200 — avvalgidek |
| `UNPAID`, hech narsa berilmagan, hisob 0 | — | 200, `financial_status: CANCELLED` — avvalgidek |
| `UNPAID`, qolgan hollar | yo'q | 409 `ORDER_UNPAID` — avvalgidek |

To'langan hisobda har ochiq qator uchun: `waiting`, `preparing`, `ready` nolga tushadi, yig'indisi `handed` ga qo'shiladi;
qator kunlik porsiyaga bog'langan va kun ochiq bo'lsa — `handover` dagi kabi `CONSUME` harakati (rezerv → sarf); ticket
`COMPLETED`. So'rov, huquq (`places.release`), `expected_version`, `customer_departed: true` va `Idempotency-Key` o'zgarmagan.
Sxema, migratsiya, yangi manzil yo'q.

## Kontraktga qo'shilgani (hammasi qo'shimcha, eski client buzilmaydi)

1. Javobda yangi maydon **`auto_served`** — bo'shatishda yopilgan porsiyalar; hech narsa yopilmagan bo'lsa `[]`:
   ```json
   {"id": 321, "status": "CLOSED", "financial_status": "PAID", "kitchen_status": "COMPLETED",
    "occupancy_status": "RELEASED", "place_status": "FREE",
    "auto_served": [{"item_id": 9001, "quantity": "2.000"}, {"item_id": 9002, "quantity": "1.000"}],
    "items": [{"id": 9001, "waiting_quantity": "0.000", "preparing_quantity": "0.000",
               "ready_quantity": "0.000", "handed_quantity": "2.000"}]}
   ```
2. Hodisalar (HTTP `/events` va WebSocket bir xil):
   - har yopilgan ticketga `ticket.changed`, `payload: {"status": "COMPLETED", "item_ids": [...], "auto_served": true}` —
     oshpaz navbatidan ticket chiqadi;
   - `order.changed` `payload` ida, faqat porsiya yopilgan bo'lsa, qo'shimcha `kitchen_status` va `auto_served` (javobdagi ro'yxat);
   - `occupancy.changed` — avvalgidek.
3. Kunlik harakat sababi: `Buyurtma #<id> (to'langan hisob bo'shatildi)`, `actor_id` — bo'shatgan xodim. Hisobotda oddiy
   handover'dan shu matn bilan ajraladi.

## Talabdan farqlar

- **Olib ketish (stolsiz) buyurtma ham.** Talab stol haqida edi; qoida `PAID` ga bog'langan, shuning uchun to'langan olib
  ketish buyurtmasi ham release bilan yopiladi (`occupancy_status` `NOT_APPLICABLE` qoladi). Aks holda oshpaz bosmagan
  to'langan buyurtma ochiq qolib, kunni yopishni to'sardi (`UNFINISHED_KITCHEN_ITEMS`).
- **Qulf tartibi.** Taklif qilingan kodda kun balansi ticketdan oldin qulflanardi; loyiha qoidasi buyurtma → ticket → kun balansi,
  yordamchi shu tartibda yozildi.
- **`auto_served`** maydoni va hodisa belgilari qo'shildi (talabda yo'q edi) — client xohlasa «N ta taom berildi deb
  yopildi» deb ko'rsatishi uchun.
- **Admin panel** (`/retail-admin/kitchen/orders/{id}` → «Joyni bo'shatish») shu yo'ldan yuradi: tasdiq matni yangilandi,
  natijada nechta taom yopilgani aytiladi.

## Client uchun

- O'zgartirish shart emas: kassir yoki ofitsiant to'langan stolni bo'shatganda endi 409 o'rniga 200 keladi.
- **Release'ni to'lovdan keyin avtomatik chaqirmang.** U endi to'langan buyurtmaning ochiq taomlarini «berildi» deb yopadi —
  faqat xodim «mijoz ketdi» deb tasdiqlaganda yuboring.
- F17 dagi OWNER kompoziti (`completeKitchenAndRelease`) ishlayveradi; endi bitta `release` yetarli, soddalashtirish mumkin.
- To'lanmagan hisobdagi `UNFINISHED_ITEMS` va «to'lovsiz bo'shatilmaydi» qoidasi o'zgarmagan — clientdagi xabarlar qoladi.

## Tekshirilgani

`tests/test_kitchen_release_autocomplete.py` (real PostgreSQL), 7 ta holat:

1. To'langan, oshpaz hech narsa bosmagan — kassir bo'shatadi: qatorlar `handed`, ticketlar `COMPLETED`, joy `FREE`,
   `CONSUME` yozilgan, kunni yopishga to'siq yo'q; o'sha `Idempotency-Key` bilan takror — o'sha javob, ikkinchi `CONSUME` yo'q.
2. To'lanmagan, ochiq porsiya bor — WAITER / CASHIER / MANAGER / OWNER uchun 409 `UNFINISHED_ITEMS`; bucketlar, ticketlar,
   harakatlar, buyurtma versiyasi o'zgarmagan.
3. To'langan, yarim yo'lda (waiting 1, preparing 1, ready 1, handed 1) — faqat ochiq 3 tasi yopiladi, `CONSUME` 1 + 3.
4. To'langan, hammasi berilgan — avvalgidek, `auto_served: []`.
5. To'langan olib ketish buyurtmasi — yopiladi.
6. Bo'sh buyurtma (mijoz buyurtma bermay ketdi) — avvalgidek `CANCELLED`.
7. Admin panel — to'lanmaganda rad, to'langanda nechta taom yopilgani xabarda.

Kod: `apps/kitchen/v2/routes_orders.py` (`_serve_remaining`, `release`). Hujjat: `docs/KITCHEN_V2.md` (E47 va 3-bo'lim).
