"""MXManager qurilmalarini admin paneldan masofadan boshqarish (egasining talabi 2026-12-09).

MXManager — do'kondagi lokal etiketka/tarozi dasturi; u `127.0.0.1:8580` da JSON HTTP API ko'taradi.
Brauzer to'g'ridan-to'g'ri unga ura olmaydi (u foydalanuvchining o'z kompyuteriga uradi), shuning uchun
server ko'prik bo'ladi: `bridge.call` qurilma manziliga murojaat qiladi va API kalitni o'zi qo'shadi.

  * `models.MxManagerDevice` — markaziy `mxmanager_devices`: nom, manzil, shifrlangan kalit, filial;
  * `bridge` — ruxsat etilgan yo'llar, vaqt chegarasi, odam tilidagi xatolar;
  * `routes` — panel sahifasi va uning API'si (`/api/mxmanager/...`);
  * `pages` — «MX Manager» sahifasi (dasturning O'Z dizayni: yon panel, tablar, kartalar).
"""
