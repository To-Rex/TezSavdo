---
type: "query"
date: "2026-10-14T18:52:42.107187+00:00"
question: "Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?"
contributor: "graphify"
outcome: "useful"
---

# Q: Nega company reset sahifasida TRUNCATE xatosi chiqadi (cannot truncate a table referenced in a foreign key constraint)?

## Answer

apps/company/reset.py TRUNCATE ro'yxatlarida FK beruvchi jadvallar yetishmaydi. PostgreSQL TRUNCATE ni bo'sh jadvalda ham rad etadi va ON DELETE CASCADE buni saqlamaydi. products scope: promotion_categories (FK -> promotions, product_categories) ro'yxatda yo'q. full scope: yana branch_settings va receipt_templates (FK -> branches) yo'q. Fix: jadvallarni ro'yxatlarga qo'shish yoki ular uchun DELETE ishlatish.

## Outcome

- Signal: useful