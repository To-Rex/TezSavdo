# Fitnes: yuz terminali (Face ID) — bajariladigan ishlar

**Holat (2026-12-01): REJA. Bu hujjatdagi hech narsa hali qilinmagan** — kodda Face ID yo'q
(`docs/FITNESS.md` 17-bo'lim: «rejada bor, hozir qo'shilmaydi»). Hujjat ikki qismning to'liq ish ro'yxati:
backenddagi o'zgarishlar va zalga o'rnatiladigan kichik dastur («ko'prik»). Ish shu fayl bo'yicha yuritiladi,
tugagan band `[x]` qilinadi. Ish tugagach `docs/FITNESS.md` 17-bo'limi va `CLAUDE.md` dagi «Face ID — rejada»
yozuvlari yangilanadi.

Qurilma: Hikvision **DS-K1T343EFWX** (MinMoe: yuz, barmoq izi, karta; Wi-Fi yoki kabel).

**Egasining qarorlari (2026-12-02)** hujjatga kiritilgan: ko'prik bir marta o'rnatiladi va qolgan hamma narsa
saytdan boshqariladi; bog'lanmagan ko'prik saytda ko'rinadi va uni faqat SUPERADMIN kompaniya filialiga
bog'laydi; tasdiq kodi yo'q — asosiy belgi terminal seriya raqami; terminal paroli serverdan bir marta
o'tadi; turniket — qulaylik, qulf emas (Q6, Q11–Q13, 4.7a-bo'lim).

> **Muhim ogohlantirish.** Terminalga oid har bir so'rov nomi va maydoni (3-bo'lim) Hikvision ISAPI
> hujjatlaridan va ochiq manbalardan olingan — **haqiqiy qurilmada hali sinalmagan**. Kod yozishdan oldin
> 3-bo'limdagi tekshiruv o'tkaziladi; natija shu faylga yoziladi. Taxmin bilan kod yozilmaydi.

---

## 1. Qanday ishlaydi

```
 Admin panel (brauzer)              Server (backend)                    Zal — mahalliy tarmoq
 ─────────────────────              ────────────────                    ─────────────────────
 a'zo + rasm saqlanadi ──HTTPS──►  ruxsatni hisoblaydi ──WSS (doim ochiq)──► Ko'prik dastur ──ISAPI──► Terminal
 «kim kirdi» jonli     ◄─────────  tashrifni yozadi    ◄──HTTPS (hodisalar)── (resepshn kompyuteri) ◄─hodisalar─┘
```

- **Yuzni terminalning o'zi taniydi.** Server yuz vektori bilan ishlamaydi, faqat a'zoning rasmini saqlaydi.
  (`FUNKSIONALLIK` §15 dagi «yuz vektori, 1:N qidiruv» serverda QILINMAYDI — o'sha bo'limdagi
  «apparat turniket webhook orqali ulanadi» yo'li tanlangan.)
- **Nega ko'prik kerak:** server terminalga yeta olmaydi (terminal mahalliy tarmoqda), brauzer ham yeta olmaydi
  (`https` sahifa mahalliy `http` qurilmaga so'rov yubora olmaydi, qurilma begona saytga javob bermaydi).
  Ko'prik terminal bilan bitta tarmoqda turadi va serverga **o'zi** ulanadi — zalda statik IP, VPN yoki port
  ochish kerak emas.
- **Eshikni terminal o'zi ochadi** (1-bosqich). Shuning uchun asosiy qoida: **terminal xotirasida faqat hozir
  kira oladigan odamlar ochiq turadi**, va ma'lum bo'lgan har bir kelajak to'siq (abonement tugashi, qarz
  muddati, muzlatish) terminalning o'zidagi amal qilish muddatiga oldindan yoziladi — internet yoki kompyuter
  o'chiq bo'lsa ham terminal muddati o'tgan odamni o'tkazmaydi.
- **Bir marta o'rnatiladi, qolgani saytdan** (egasining qarori). Zaldagi kompyuterda faqat o'rnatuvchi ishga
  tushiriladi — hech narsa terilmaydi. Ko'prik serverga o'zi ulanib «bog'lanmagan» bo'lib ko'rinadi; bog'lash,
  terminalni sozlash (manzil, login, parol), sinash, qayta sinxronlash, qayta ishga tushirish, yangilash,
  jurnalni ko'rish va uzish — hammasi saytda (4.7a).
- **Turniket — nazorat va qulaylik vositasi, qulf emas** (egasining qarori: ustidan o'tish ham mumkin).
  Shuning uchun reja «bino xavfsizligi» talablari bilan og'irlashtirilmaydi. Himoya qilinadigan narsa —
  a'zolarning ismi va yuz rasmi; audit esa kim nimani o'zgartirganini ko'rish va nizolarni hal qilish uchun.

### Tezlik maqsadlari (qabul sinovida o'lchanadi, 7-bo'lim)

| Amal | Maqsad |
|---|---|
| Yangi a'zo rasmi bilan saqlandi → terminal taniydi | ≤ 3 soniya |
| A'zo bloklandi / abonement bekor qilindi → terminal o'tkazmaydi | ≤ 3 soniya |
| Odam o'tdi → tashrif admin panelda ko'rinadi | ≤ 1 soniya |
| Ko'prik dastur jim turganda | protsessor < 1 %, xotira < 60 MB |

Bu raqamlar **maqsad** — haqiqiy terminalda hali o'lchanmagan.

---

## 2. Asosiy qarorlar

| # | Qaror | Sabab |
|---|---|---|
| Q1 | **STANDART O'CHIQ.** `fitness_settings` da `face_enabled` yoqilmaguncha hech narsa o'zgarmaydi | Mavjud funksionallik 100 % saqlanadi; magazin va oshxonaga umuman tegilmaydi |
| Q2 | Ruxsat hisobi **bitta manbadan** — `rules.evaluate_checkin` (16 pog'ona). Terminal uchun alohida qoida yozilmaydi | `FUNKSIONALLIK` §15: «baholash check-in bilan aynan bir xil» |
| Q3 | Sinxronlash «buyruqlar navbati» emas, **«kerakli holat ↔ qo'llangan holat»** jadvali. Ko'prikka ketadigan odam bo'yicha «ish» (`job`) alohida saqlanmaydi — har safar shu jadvaldan hosil qilinadi (B28) | Aloqa uzilib tiklanganda faqat oxirgi holat qo'llanadi; takror va tartib xatosi bo'lmaydi |
| Q4 | Terminaldagi odam uch holatda: **OCHIQ** (muddat ichida), **YOPIQ** (yozuv va rasm turadi, muddati o'tgan qilib qo'yilgan), **YO'Q** (o'chirilgan) | YOPIQ ↔ OCHIQ — bitta kichik so'rov, rasm qayta yuklanmaydi (tez); YO'Q — sig'imni bo'shatadi |
| Q5 | Ko'prik faqat **o'zi qo'shgan** yozuvlarni boshqaradi (xodim raqami `mx` + mijoz id, masalan `mx1532`) | Terminalga qo'lda qo'shilgan xodimlar (direktor, farrosh) o'chib ketmasin |
| Q6 | Terminal paroli **saytda kiritiladi** va serverdan **bir marta o'tadi**: server uni saqlamaydi va jurnalga yozmaydi, faqat ko'prikka uzatadi; ko'prik kompyuterda shifrlab saqlaydi (B63) | Egasining qarori: saytdan to'liq boshqarish. «Brauzer shifrlaydi» varianti olinmadi — buzilgan serverdan baribir himoya qilmaydi |
| Q7 | Ko'prik kaliti **faqat ko'prik yo'llarida** ishlaydi; `get_current_user` uni qabul qilmaydi | `kitchen/v2/delegation.py` naqshi: tor ruxsatli kalit |
| Q8 | Yuz rasmi **ochiq manzilda turmaydi** (tovar rasmidan farqli) | Biometrik shaxsiy ma'lumot |
| Q9 | Terminal hodisasi serverda **hech qachon mazmuni uchun 4xx bilan rad etilmaydi** | Aks holda ko'prik o'sha hodisani abadiy qayta yuborardi (`POST /fiscal/events` qoidasi) |
| Q10 | Tashrif **terminaldagi hodisa vaqti** bilan yoziladi (server qabul qilgan vaqt bilan emas) | Kompyuter o'chiq bo'lib, hodisalar kechikib kelsa ham vaqt to'g'ri bo'ladi |
| Q11 | **Bir marta o'rnatiladi, qolgan hamma boshqaruv saytdan.** Ko'prikda sozlash oynasi yo'q | Egasining qarori: zalga borish va kompyuterda kalit terish kerak emas |
| Q12 | Bog'lanmagan ko'prik saytda ko'rinadi; uni **faqat SUPERADMIN** kompaniya va filialga bog'laydi. **Tasdiq kodi yo'q.** Asosiy belgi — **terminal seriya raqami** (saytga oldindan kiritiladi, server o'zi moslaydi; mos kelmasa bog'lab bo'lmaydi). Joylashuv — **qo'shimcha signal**, himoya emas | Egasining qarori. Seriya raqamini ko'prikning o'zi yuboradi — kuchli amaliy belgi, lekin kriptografik dalil emas (qoladigan xavf — 4.7a) |
| Q13 | Turniket — qulaylik, qulf emas; reja jismoniy xavfsizlik talabi bilan og'irlashtirilmaydi | Egasining qarori. Himoya qilinadigan narsa — a'zolarning ismi va rasmi |

Q4, Q5 va 9-bo'limdagi ochiq savollar — **egasi tasdiqlashi kerak** bo'lgan tanlovlar. Q6, Q11, Q12, Q13 —
egasining qarorlari (2026-12-02).

---

## 3. 0-bosqich — haqiqiy terminalda tekshirish (kod yozishdan oldin)

Maqsad: quyidagi har so'rov shu modelda va shu proshivkada ishlashini ko'rish, javob shaklini yozib olish.
Bitta sinov skripti yetarli (kompyuter terminal bilan bitta tarmoqda; kirish — HTTP Digest).

| Ish | So'rov (ISAPI) | Tekshiriladi |
|---|---|---|
| Qurilma ma'lumoti | `GET /ISAPI/System/deviceInfo` | model, seriya raqami, proshivka |
| Imkoniyatlar | `GET /ISAPI/AccessControl/UserInfo/capabilities?format=json`, `GET /ISAPI/Intelligent/FDLib/capabilities?format=json` | eng ko'p odam / yuz soni, rasm hajmi chegarasi, xodim raqami uzunligi va harf qabul qilishi |
| Odam qo'shish | `POST /ISAPI/AccessControl/UserInfo/Record?format=json` | `employeeNo`, `name`, `Valid.beginTime/endTime`, eshik huquqi |
| Odamni o'zgartirish | `PUT /ISAPI/AccessControl/UserInfo/Modify?format=json` (yoki `…/UserInfo/SetUp`) | faqat muddatni o'zgartirish qancha vaqt oladi |
| Odamni o'chirish | `PUT /ISAPI/AccessControl/UserInfo/Delete?format=json` | yuz rasmi ham o'chadimi |
| Ro'yxat va son | `POST /ISAPI/AccessControl/UserInfo/Search?format=json`, `GET …/UserInfo/Count?format=json` | sahifalash |
| Yuz rasmi qo'shish | `POST /ISAPI/Intelligent/FDLib/FaceDataRecord?format=json` (multipart: JSON + JPEG) yoki `PUT …/FDLib/FDSetUp?format=json` | qaysi biri ishlaydi; `FPID` = xodim raqamimi; yomon rasmga qaytadigan xato kodi |
| Yuz rasmini o'chirish | `PUT /ISAPI/Intelligent/FDLib/FDSearch/Delete?format=json&FDID=1&faceLibType=blackFD` | |
| Terminalda suratga olish | `POST /ISAPI/AccessControl/CaptureFaceData` | **Tekshirildi (2026-12-03):** tana XML shart (`<CaptureFaceDataCond><captureInfrared>false</captureInfrared><dataType>url</dataType></CaptureFaceDataCond>`; bo'sh POST — `badXmlFormat`); terminal odamni ~15 s kutadi, javob `faceDataUrl` + `captureProgress=100` (rasm `/LOCALS/pic/web_face_enrollpic.jpg`, ~13 KB JPEG); yuz ko'rinmasa — 400 `captureTimeout` (Device Error); jarayon `…/CaptureFaceData/Progress`. Olingan rasm bilan odam qo'shish → yuz yuklash → muddat → yopish → o'chirish zanjiri haqiqiy qurilmada sinaldi |
| Hodisalar — jonli | `GET /ISAPI/Event/notification/alertStream` (uzoq ochiq ulanish) | «yuz o'tdi» hodisasi qancha kechikib keladi; maydonlar: `employeeNoString`, `serialNo`, vaqt, turi (`major`/`minor`) |
| Hodisalar — tarixdan | `POST /ISAPI/AccessControl/AcsEvent?format=json` | `serialNo` bo'yicha o'tkazib yuborilganlarni olish |
| Hodisani manzilga yuborish (zaxira yo'l) | `/ISAPI/Event/notification/httpHosts` | faqat `alertStream` ishlamasa kerak bo'ladi |
| Eshikni ochish | `PUT /ISAPI/AccessControl/RemoteControl/door/1` | keyingi bosqich uchun |
| Vaqt | `GET` / `PUT /ISAPI/System/time` | terminal soati va vaqt mintaqasi |
| Masofadan tasdiqlash | `/ISAPI/AccessControl/AcsCfg?format=json`, `…/AccessControl/remoteCheck?format=json` | keyingi bosqich (10-bo'lim); proshivka yangilanish yozuvida «remote verification» bor |

**Albatta aniqlanadigan savollar:**

- [ ] **Vaqtincha yopish usuli.** Muddatni o'tgan sanaga qo'yilganda terminal rad etadimi va hodisada odam
      raqami keladimi? **Tuzoq:** `Valid.enable = false` odatda «muddat cheklanmagan», ya'ni odam DOIM
      ochiq degani — yopish uchun ishlatilmaydi. Aniq xatti-harakat qurilmada ko'riladi.
- [ ] Xodim raqamida harf (`mx1532`) qabul qilinadimi. Qilinmasa — Q5 uchun boshqa belgi (masalan, raqamli
      oraliq yoki alohida bo'lim / guruh) tanlanadi.
- [ ] Rasm talablari: format (JPEG), eng katta hajm, eng kichik o'lcham; qaysi rasmni rad etadi.
- [ ] Bir odamni qo'shish (yozuv + rasm) va faqat muddatni o'zgartirish **qancha vaqt oladi** (20 martadan).
- [ ] Sig'im: yuzlar soni (hujjatda shu oilada 1500), hodisalar xotirasi.
- [ ] Rad etilgan urinishlar (notanish yuz, muddati o'tgan odam) hodisa bo'lib keladimi, qaysi `minor` kod bilan.
- [ ] Terminal o'chib yonganda `alertStream` qayta ulanishi va `serialNo` uzluksizligi.
- [x] **Aloqa shakli — haqiqiy DS-K1T343EFWX V4.48.0 da (2026-12-03, egasining shikoyati «bir marta
      ishlaydi, keyin ulanmay qoladi»).** `alertStream` — `multipart/mixed; boundary=MIME_boundary`: JSON
      qism (`eventType: AccessControllerEvent`, ichida `majorEventType`/`subEventType`/`serialNo`/
      `employeeNoString`, vaqt tashqi `dateTime` da), yuz o'tganda ketidan JPEG qism, har ~25 s yurak urishi
      (`eventType: videoloss`); major 3 (masofadan kirish/chiqish 121/122, soat 1028) ham keladi — tashrif
      emas. `AcsEvent` standart tartibi ENG ESKISIDAN, sahifada 30 tadan — `timeReverseOrder: true` bilan
      eng yangisidan o'qiladi. `UserInfo/Count` → `{"UserInfoCount": {"userNumber": N}}`. `System/time` —
      `<timeZone>CST-5:00:00</timeZone>`, `localTime` mintaqa siljishi bilan. 403 — «amal
      qo'llab-quvvatlanmaydi» (`Invalid Operation`), parol emas. Ko'prikdagi qoidalar (yumshatma):
      so'rovlar navbat bilan, har so'rov yangi Digest «challenge» bilan (ko'p ipli umumiy holat 401 → IP
      qulfi); oqim alohida ulanishda, 90 s jimlikdan keyin qayta ulanadi, har qayta ulanishdan oldin tarix
      kursordan to'ldiriladi, bitta terminalga bitta oqim ipi, to'xtatilgan oqim soketi darhol uziladi; rasm
      qismlari buferga olinmaydi. Testlar `bridge/tests/test_terminal_link.py`.
- [ ] Wi-Fi da ishlash barqarorligi (kabel tavsiya etiladi).
- [x] **Seriya raqamini olish — HOZIRCHA QO'LDA (2026-12-03).** SADP (UDP 37020) bu tarmoqda javob
      bermadi (`--discover` bo'sh qaytardi) — VLAN/firewall yoki qurilma sozlamasi. Shu sabab asosiy yo'l
      **MXBridge boshqaruv paneli** (`mxbridge --ui`): IP + login + parol kiritiladi, ko'prik qurilmani
      `GET /ISAPI/System/deviceInfo` orqali o'zi so'rab seriya raqamini, modelini va mikrodasturini oladi.
      Bu yo'l ishonchli — IP ma'lum bo'lsa ishlaydi. SADP qayta sinaladi (qulaylik uchun, majburiy emas):
      panelda «Tarmoqni qidirish» tugmasi bor va topilganini bir bosishda qo'shadi.

Natija shu bo'limga jadval bo'lib yoziladi. Biror majburiy imkoniyat bo'lmasa — reja shu yerda qayta ko'riladi.

---

## 4. Backend — ishlar ro'yxati

Yangi kod `apps/fitness/` ichida alohida modullarda; sahifalar `apps/retail_admin/fitness_terminal_pages.py`
(`fitness_pages.py` ga qo'shilmaydi — u allaqachon ~1950 qator). Hamma yangi yo'l **faqat FITNES
kompaniyasida** va faqat `face_enabled` yoqilganda ishlaydi.

### 4.1 Sozlamalar

- [ ] B1. `apps/fitness/settings.py` ga kalitlar (standartlari bilan), `fitness_settings.values` da saqlanadi:
      `face_enabled` (**false**), `face_keep_days` (yopiq turgan odam terminalda necha kun saqlanadi, keyin
      o'chiriladi; 30), `face_event_days` (hodisalar jurnali necha kun saqlanadi; 90).
- [ ] B2. «Fitnes sozlamalari» sahifasida alohida «Yuz terminali» bloki; yoqish / o'chirish faqat
      ADMIN / SUPERADMIN. O'chirilganda: hamma odam terminaldan olib tashlanadi (ko'prik ulangan bo'lsa),
      hodisalar tashrif yaratmaydi, rasmlar serverda qoladi.

### 4.2 Jadvallar

Kompaniya bazasi (Alembic migratsiya; `uv run alembic heads` bitta bo'lsin; modellar `apps/fitness/models.py`
da — `apps/__init__.py` allaqachon import qiladi):

- [ ] B3. `fitness_terminals` — har terminal bitta qator: nom, `branch_id` (ixtiyoriy), `bridge_id`,
      seriya raqami, model, proshivka, mahalliy manzil (faqat ko'rsatish uchun), yo'nalish (`IN` / `OUT`),
      faol-emasligi, sig'im, terminaldagi odamlar soni, oxirgi aloqa vaqti, oxirgi hodisa `serialNo`,
      to'liq sinxron so'ralgan vaqt (`RESYNC` belgisi, B28), oxirgi to'liq sinxron vaqti, oxirgi xato.
- [ ] B4. `fitness_terminal_people` — «kerakli ↔ qo'llangan» (terminal + mijoz — noyob juftlik):
      xodim raqami; **kerakli:** holat (`OPEN` / `CLOSED` / `ABSENT`), ism, amal qilish boshi va oxiri,
      rasm versiyasi, sabab kodi (nega yopiq), `rev` (har o'zgarishda +1), `next_check_at`;
      **qo'llangan:** `applied_rev`, vaqt, holat (`PENDING` / `SYNCED` / `ERROR`), xato kodi va matni, urinishlar soni.
- [ ] B5. `fitness_terminal_events` — terminal hodisalari jurnali: terminal, `serial_no` (terminal bilan birga
      noyob — takror yozilmaydi), hodisa vaqti, qabul vaqti, turi (`FACE_OK`, `FACE_DENIED`, `STRANGER`,
      `CARD_OK`, …), xodim raqami, mijoz (bo'lmasa bo'sh), yaratilgan tashrif, baho (yashil / sariq / qizil),
      sabab kodi, xom hodisa (qisqartirilgan JSON).
- [ ] B6. Mavjud jadvallarga ustunlar (har biri `config/tenancy.py` `RUNTIME_COLUMNS` ga ham):
      `fitness_members.photo_key`, `fitness_members.face_consent_at`, `fitness_members.face_consent_by`
      (`photo_updated_at` allaqachon bor — rasm versiyasi shu); `fitness_visits.terminal_id`,
      `fitness_visits.terminal_event_id` (ikkalasi standart NULL).
- [ ] B6a. `fitness_access_marks` — «qayta hisoblash kerak» belgilari: mijoz (bo'sh bo'lsa — hamma a'zo:
      sozlama yoki tarif o'zgarganda), sabab, vaqt. Asosiy amalning tranzaksiyasida yoziladi, hisobdan keyin
      o'chiriladi (B16–B17).

Markaziy baza (Alembic yo'q — `config/tenancy.py` dagi `CREATE TABLE … IF NOT EXISTS` /
`ALTER … IF NOT EXISTS`):

- [ ] B7. `fitness_bridges` — ko'priklar ro'yxati: holat (`PENDING` — bog'lanmagan / `ACTIVE` / `REVOKED`),
      kompaniya va filial (bog'languncha bo'sh), nom; ro'yxatga olish siri **xeshi** (B57) va ish kaliti
      **xeshi** (sha256; xom qiymat saqlanmaydi), kalitning bosh qismi (ko'rsatish uchun); kompyuter nomi,
      tizim, dastur versiyasi; birinchi va oxirgi internet manzili va shu bo'yicha taxminiy joy (B61);
      ko'prik ko'rgan terminallar (model, seriya raqami); qachon ulangan, oxirgi aloqa, kim va qachon
      bog'lagan, kutish muddati tugash vaqti. Markaziy bazada turishi sababi: ko'prik bog'languncha
      kompaniyasi yo'q, bog'langach esa kalit bo'yicha kompaniya topilmaguncha kompaniya bazasi ochilmaydi
      (`api_keys`, `kitchen_bot_delegations` kabi).
- [ ] B7a. `fitness_terminal_serials` — kutilayotgan terminallar: seriya raqami (**butun tizimda noyob** —
      bitta terminal bitta kompaniyaniki), kompaniya, filial, nom, kim kiritgan, mos kelgan ko'prik. Seriya
      raqamini faqat SUPERADMIN kiritadi (B60). Markaziy bazada — bog'lanmagan ko'prikni kompaniyasiz ham
      moslash uchun.

### 4.3 A'zo rasmi va rozilik

Hozir `fitness_members.photo_updated_at` ustuni bor, lekin **rasm yuklash yo'li yo'q** — qo'shiladi.

- [ ] B8. `apps/fitness/photos.py`: rasm qabul qilish (fayl yoki veb-kamera kadri) → tekshirish (haqiqiy rasm,
      hajm chegarasi) → **JPEG** ga keltirish, terminal chegarasiga sig'dirish (o'lcham va hajm — 3-bo'lim
      natijasidan) → MinIO da **yopiq** kalitda (`fitness/{kompaniya}/members/{mijoz}/face-{versiya}.jpg`).
      Testlarda `MemoryImageStore` naqshi (`apps/product/images.py`).
- [ ] B9. Rasm faqat ruxsat bilan beriladi: admin panel (fitnes bo'limi ko'radigan rollar) va shu kompaniyaning
      ko'prigi. Ochiq manzil, `sig` siz havola, mobil API orqali boshqa odamning rasmi — yo'q.
- [ ] B10. Rozilik: rasm saqlash paytida «a'zo yuz rasmidan kirish uchun foydalanishga rozi» belgisi majburiy
      (`face_consent_at`, kim belgiladi). Rozilik olib tashlansa: odam hamma terminaldan o'chiriladi **va**
      rasm fayli serverdan o'chiriladi. A'zo o'chirilsa (`customers.deleted_at`) — xuddi shunday.
- [ ] B11. Rasm olishning uch yo'li (a'zo kartochkasida): veb-kamera (brauzer), fayl yuklash,
      «Terminalda suratga olish» (ko'prik orqali, 4.7 `CAPTURE`). Mobil ilovadan selfi — yo'q (9-bo'lim).

### 4.4 Ruxsat hisobi — bitta manba

- [ ] B12. `apps/fitness/access.py` (sof funksiya, bazasiz test): `rules.evaluate_checkin` natijasidan
      terminal holatini chiqaradi:

      | Check-in bahosi | Terminalda |
      |---|---|
      | 🟢 / 🟡 (kirish mumkin) | `OPEN`, muddat = hozirdan eng yaqin ma'lum to'siqgacha |
      | 🔴 vaqtinchalik (muzlatilgan, boshlanmagan, chegirma tasdiqlanmagan, vaqt oynasidan tashqari, qarz) | `CLOSED` |
      | 🔴 uzoq muddatli (abonement yo'q / bekor / tugagan, tashriflar tugagan) | `CLOSED`, `face_keep_days` dan keyin `ABSENT` |
      | A'zo bloklangan, o'chirilgan, rasmi yoki roziligi yo'q, `face_enabled` o'chiq | `ABSENT` |

- [ ] B13. **Muddat oldindan yoziladi.** `OPEN` odamning terminaldagi oxirgi vaqti = shularning eng ertasi:
      abonement oxirgi kuni (kun oxiri), qarz muddati, muzlatish boshlanishi, «birinchi tashrifdan»
      kutish muddati, tarif vaqt oynasining bugungi oxiri, tashriflar tugagan bo'lsa takroriy kirish oynasi
      (`repeat_visit_hours`) oxiri. Boshlanish vaqti — kelajakda boshlanadigan abonement yoki bugungi vaqt
      oynasi boshi. Shunda ko'prik o'chiq bo'lsa ham terminal muddati o'tganni o'tkazmaydi.
- [ ] B14. «Birinchi tashrifdan» boshlanadigan abonement: a'zo birinchi kirishgacha `OPEN` turadi; birinchi
      o'tish hodisasi abonementni faollashtiradi (mavjud `record_visit` — `activates`), keyin muddat yangilanadi.
- [ ] B15. Sig'im: terminaldagi odamlar soni sig'imdan oshmasin. Joy yetmasa — eng uzoq yopiq turganlar
      birinchi o'chiriladi; baribir sig'masa admin sahifada aniq ogohlantirish («1 500 / 1 500 — … a'zo sig'madi»).

### 4.5 Qachon qayta hisoblanadi

- [ ] B16. **Amaldan keyin** — SQLAlchemy hodisalari bilan, yo'lma-yo'l qo'lda chaqirish emas (yangi yo'l
      qo'shilganda unutilmasin). `apps/realtime/emitter.py` dagi uch qadam AYNAN takrorlanadi:
      1. `after_flush` — qaysi a'zolar o'zgarganini yig'adi (hech narsa yozmaydi);
      2. `after_flush_postexec` — «qayta hisoblash kerak» belgisini **shu tranzaksiyaning o'zida** bazaga
         yozadi (`fitness_access_marks`, B6a): asosiy amal saqlansa belgi ham saqlanadi, bekor bo'lsa belgi
         ham yo'qoladi. Savepoint bekor bo'lsa — faqat shu savepoint ichida yozilgan belgi yo'qoladi, undan
         oldingilari qoladi (buni bazaning o'zi ta'minlaydi; xotirada yig'ilgan ro'yxat `emitter._discard`
         kabi tozalanadi);
      3. `after_commit` — faqat **fon vazifani uyg'otadi** (`spawn`); o'zi hech narsa hisoblamaydi va bazaga
         murojaat qilmaydi (bu paytda sessiya tranzaksiyasi tugagan).

      Kuzatiladigan o'zgarishlar: `customers` (ism, balans, `deleted_at`), `fitness_members`
      (blok, rasm, rozilik), `fitness_subscriptions`, `fitness_freezes`, `fitness_visits`, `fitness_tariffs`
      (vaqt oynasi, faollik), `fitness_settings`. Bu quyidagi hamma amalni qamraydi: a'zo qo'shish / tahrirlash /
      bloklash, abonement sotish, chegirmani tasdiqlash / rad etish, muzlatish / ochish, bekor qilish va
      qaytarish, qarzni to'lash (kassa, admin forma), qarzga sotuv (POS), tashrif yozish / bekor qilish,
      sozlama va tarif o'zgarishi, 1C dan kelgan mijoz o'zgarishi.
- [ ] B17. Hisobning o'zi **fonda, alohida sessiya va tranzaksiyada**: belgilarni o'qiydi → har a'zoni qayta
      hisoblaydi (B12–B15) → `rev` ni oshiradi (B19) → belgini o'chiradi. So'rov (sotuv, to'lov, saqlash) uni
      **kutmaydi** — asosiy amal sekinlashmaydi; hisob xatosi asosiy amalni buzmaydi (loyiha qoidasi).
      Server belgi yozilgandan keyin, hisobdan oldin o'chib qolsa — belgi bazada turadi va fon ishchi (B18)
      keyingi daqiqada bajaradi: **o'zgarish yo'qolmaydi**. Magazin va oshxona kompaniyasida hodisa
      ishlovchisi birinchi qatorda chiqib ketadi.
- [ ] B18. **Vaqt o'tishi bilan** — fon ishchi `apps/fitness/terminal_worker.py` (`app.py` da boshqa ishchilar
      qatorida): kun almashganda hamma a'zoni qayta hisoblaydi (bugungi vaqt oynalari, muzlatish chegaralari,
      `face_keep_days`), har daqiqada `next_check_at` o'tgan qatorlarni va bajarilmay qolgan belgilarni
      (B17); `face_event_days` dan eski hodisalarni
      tozalaydi; uzoq vaqt aloqaga chiqmagan ko'prikni belgilaydi.
- [ ] B19. Holat o'zgarsa `fitness_terminal_people.rev` oshadi va ko'prikka darhol signal ketadi (4.7).
      Tartib: avval yopish / o'chirish (xavfsizlik), keyin yangi odamlar, keyin o'zgartirishlar.

### 4.6 Hodisa → tashrif

- [ ] B20. `POST /api/v1/fitness/bridge/events` — hodisalar to'plami (ko'pi bilan 200 ta). Har hodisa
      `(terminal, serial_no)` bo'yicha bir marta yoziladi; takror kelgani jim o'tkaziladi va «qabul qilindi»
      deb javob beriladi.
- [ ] B21. «O'tdi» hodisasi (yuz; karta va barmoq izi — bo'lsa): xodim raqamidan mijoz topiladi →
      `fsvc.evaluate` (hodisa vaqti bilan) → `fsvc.record_visit(method="FACE")` → tashrifga terminal va hodisa
      bog'lanadi. Takroriy kirish va tashrif ayirish — mavjud qoida (bir tashrif bir marta ayiriladi).
- [ ] B22. Terminal o'tkazgan, lekin server bahosi 🔴 (ro'yxat eskirgan payt): tashrif 🔴 bo'lib yoziladi,
      tashrif limitidan **ayirilmaydi**, resepshnga ogohlantirish chiqadi, odam terminalda darhol yopiladi.
      (Mening taklifim — 9-bo'lim, 2-savol.)
- [ ] B23. Rad etilgan urinish va notanish yuz: faqat jurnalga (tashrif yaratilmaydi); resepshn jonli
      ro'yxatida sababi bilan ko'rinadi («Ali Valiyev — abonement muddati tugagan»).
- [ ] B24. `OUT` yo'nalishli terminal hodisasi ochiq tashrifni yopadi (`checked_out_at`); yangi tashrif yaratmaydi.
- [x] B24a. **«Kirish va chiqish» — bitta terminal ikkala tomonga** (egasining talabi va qarori 2026-12-03: zalda
      bitta terminal, odam kirganda ham, chiqqanda ham unga qaraydi; **ikkinchi o'quvchi qo'shilmaydi**). Terminal
      yo'nalishni bilmaydi (haqiqiy qurilmada: hodisada faqat `cardReaderNo: 1`, «Keldim/Ketdim» rejimi yo'q —
      `AttendanceMode` 404). Yo'nalish `fitness_terminals.direction = BOTH` (saytda «Sozlash» → «Kirish va chiqish»,
      yoki ko'prik panelida terminal qo'shishda — faqat YANGI qatorga o'tadi, keyin sayt egasi; ko'prik saytdagi
      qiymatni `hello` dan oladi). Qoida — sof funksiya `apps/fitness/passage.py`:
      * zalda ochiq tashrifi bor (kirgan, chiqmagan, `auto_checkout_hours` o'tmagan) → **chiqish** (`checked_out_at`,
        yangi tashrif yo'q, limit ayirilmaydi); yo'q → **kirish** (oddiy yo'l: baho, tashrif, limit);
      * kirgandan / chiqqandan keyin `passage_gap_minutes` (standart 1, 0–30; «Fitnes sozlamalari → Yuz terminali»)
        ichidagi skaner — **takroriy**, faqat jurnalga (`reason = repeat_scan`);
      * chiqishda skaner qilinmagan eski ochiq tashrif keyingi skanerni «chiqish» qilmaydi — u avtomatik chiqish
        qoidasi bilan yopiladi (`checked_in_at + auto_checkout_hours`) va skaner yangi kirish bo'ladi;
      * jurnalda aniqlangan yo'nalish (`IN` / `OUT`) yoziladi — hisobotlar avvalgidek; rad etilgan urinish zalda
        turgan odamda `OUT` («chiqolmadi» — xodim ko'rsin), notanish yuzda `BOTH` (noma'lum);
      * saytda `BOTH` bo'lsa ko'prik eski bo'lib «IN» yuborsa ham `BOTH` deb olinadi (`bridge_routes._direction`).
      **Zaldagi odam doim chiqa oladi** (`access.exit_open`): bitta terminal faqat ruxsati bor odamga eshik ochadi,
      shuning uchun zalda turganida abonementi tugagan / oxirgi tashrifi ayirilgan / tarif vaqti tugagan odam
      shu terminalda avtomatik chiqish vaqtigacha OCHIQ qoladi (`reason = inside`); chiqqach (`checked_out_at` —
      `access_hooks` belgisi) qayta hisoblanib yopiladi. Bu faqat `BOTH` terminalga — `IN`/`OUT` juftligida hammasi
      avvalgidek. Yo'nalish o'zgarsa hamma qayta hisoblanadi. Cheklov (egasiga aytilgan): odam chiqishda skaner
      qilmasa va avtomatik chiqishdan oldin qaytsa, o'sha skaner «chiqish» bo'ladi — avtomatik chiqish vaqtida o'zi
      to'g'rilanadi. Yong'in xavfsizligi uchun ichkaridan erkin ochiladigan eshik / chiqish tugmasi baribir kerak.
      Testlar `tests/test_fitness_passage.py` (bazasiz), `tests/test_fitness_terminal.py` (+6, real Postgres),
      ko'prikda `bridge/tests/test_direction.py`.
- [x] B24b. **Hodisa suratlari** (egasining talabi 2026-12-03: panelda va saytda notanishlar va o'tganlarning
      surati). Terminal har o'tishda surat saqlaydi (haqiqiy qurilmada: `pictureURL`, JPEG ~30–55 KB, bir necha kun
      turadi; jonli oqimda manzil yo'q — surat hodisa raqami bo'yicha `AcsEvent` `beginSerialNo = endSerialNo`
      bilan topiladi). **Panel (MXBridge):** «Tarix» qatorlarida kichik surat, «Notanishlar» — suratli kartalar,
      kattalashtirish oynasi; surat terminaldan to'g'ridan-to'g'ri (`GET /api/picture`, token bilan) — kompyuterdan
      chiqmaydi, ko'prikda saqlanmaydi; so'rov faqat sozlangan terminalga, faqat surat yo'liga, javob surat bo'lishi
      shart; surat o'z ulanishida (`HikvisionTerminal._picture_request`) — eshik ochish uning ortida kutmaydi.
      **Sayt:** `POST /fitness/bridge/events` javobida `pictures` — server qaysi hodisaning suratini xohlaydi
      (`apps/fitness/event_photos.py`, sozlama `event_photo_mode`: 0 — olinmaydi, **1 — notanish va rad etilgan
      (standart)**, 2 — barcha o'tishlar); ko'prik suratni alohida ipda (`PictureSender`, navbat `pending_pictures`:
      1 daqiqa → 1 soat oraliq, 2 kun / 8 urinishdan keyin tashlanadi, bo'sh navbat diskka tegmaydi) terminaldan
      olib `POST /fitness/bridge/events/photo?terminal=&serial_no=` (tana — JPEG) bilan yuklaydi; server mazmun
      uchun 4xx bermaydi (`{"ok": false, "skipped": …}`), faqat ombor ishlamasa 503. Surat qayta kodlanadi
      (EXIF yo'q, ≤ 800 px + 160 px kichik nusxa), yopiq MinIO kaliti `fitness/{kompaniya}/events/{hodisa}.jpg`
      (`fitness_terminal_events.photo_key`, migratsiya `fh5c6d7e8f9a`), `event_photo_days` (standart 30) dan keyin
      o'chadi, hodisa o'chganda surati ham (`terminal_worker.cleanup`). Ko'rish — FAQAT SUPERADMIN / ADMIN /
      MANAGER (`event_photos.VIEW_ROLES`, `GET /retail-admin/fitness/terminals/events/{id}/photo[?size=thumb]`);
      «Kirish va chiqishlar» sahifasida «Notanish yuzlar» galereyasi, qatorda kichik surat, kattalashtirish oynasida
      a'zoning ro'yxatdagi rasmi yonida. Notanish odamning yuzi — shaxsiy ma'lumot: barcha o'tishlar standart
      emas, muddat va ko'ruvchilar cheklangan — buni yumshatma. Testlar `tests/test_fitness_event_photos.py`,
      `tests/test_fitness_terminal.py` (+5), ko'prikda `bridge/tests/test_pictures.py`.
- [x] B24c. **Terminaldagi odamlar** (egasining talabi 2026-12-03: terminaldagi odamlarni rasmi bilan ko'rish).
      Haqiqiy qurilma: `UserInfo/Search` har yozuvda `faceURL` (`/LOCALS/pic/enrlFace/…`, ~20 KB), `numOfFace` /
      `numOfFP` / `numOfCard`, `Valid` — va `password` ham (u HECH QACHON olinmaydi: `hikvision._person_row`);
      bir so'rovda 30 kishi, `fuzzySearch` ism bo'yicha. **Panel:** «Odamlar» tabi (`TERMINAL_PEOPLE`) — rasmli
      kartalar, qidiruv, «Yana yuklash», belgi «Sayt a'zosi» / «Qo'lda qo'shilgan», holat (kira oladi / yopiq /
      muddati o'tgan), yuz / barmoq / karta soni; rasm terminaldan `/api/picture` orqali (kompyuterdan chiqmaydi).
      **Sayt:** «Terminaldagi odamlar» (`/retail-admin/fitness/terminals/people`, `terminal_people.html`) — sayt
      o'zi yozgan a'zolar bazadan (`fitness_terminal_people`): rasm (a'zo rasmi saytda bor), holat va sababi odam
      tilida (`roster.REASON_LABELS`), qachongacha, yetkazilgan / kutilmoqda / xato; filtrlar va sahifalash.
      «Terminal bilan solishtirish» (faqat `may_manage`): `TERMINAL_ROSTER` → `GET /people/compare/{id}`
      (`apps/fitness/roster.py`, sof): ortiqcha (qo'lda qo'shilgan — tegilmaydi; saytda yozuvi yo'q `mx…`;
      sayt olib tashlagan-u qolgan), terminalda yo'q, muddat farqi va **yopiq bo'lishi kerak-u ochiq** (xavfli,
      tepada); «Qayta yuborish» — `POST /people/requeue` (`rev` oshadi, faqat sayt qatorlari). Qo'lda qo'shilgan
      odamning rasmi faqat bosilganda (`TERMINAL_FACE` → `GET /commands/{id}/face`) — BIR MARTA ko'rsatiladi va
      buyruq natijasidan o'chiriladi, holat so'rovida (`/commands/{id}`) rasm ham, katta ro'yxat ham yurmaydi;
      natijalar 1 kunda tozalanadi (`READ_ONLY_COMMANDS`), ro'yxat maydonlari va rasm hajmi cheklangan
      (`_clean_result`). Testlar `tests/test_fitness_roster.py`, `tests/test_fitness_terminal.py` (+4),
      ko'prikda `bridge/tests/test_people.py`.
- [x] B24d. **Nega a'zo terminalda yo'q** (egasining shikoyati 2026-12-03: «a'zolar terminalga yuklanmayapti»).
      Sayt a'zoni yubormasa sababi hech qayerda ko'rinmasdi (rasm + rozilik + faol abonement + yuz terminali yoqilgan —
      bittasi bo'lmasa yuborilmaydi). Endi: a'zo kartasida sabab va nima qilish kerakligi («Faol abonement yo'q —
      abonement soting» …), «Terminaldagi odamlar»da «Rasmi bor, lekin terminalda yo'q» ro'yxati, «Qayta tekshirish
      va yuborish» (`POST /retail-admin/fitness/terminals/members/{id}/sync`) — a'zo darhol hisoblanadi, kerak bo'lsa
      ko'prikka bir soniyada boradi. Hisoblash xatosi bo'lsa — sababi ko'rinadi («Hisoblashda xato»).
      Ro'yxat (60 tagacha a'zo) kirish faktlarini bir martada yuklaydi (`fsvc.FactsSource.prefetch`, 2026-12-04):
      59 a'zoga 442 emas 9 so'rov; hisob o'sha `compute_state` (test natijani oddiy yo'l bilan solishtiradi).
- [ ] B25. Vaqt: hodisa vaqti mintaqa bilan keladi; server uni Fitnes moduli ishlatadigan soatga keltiradi
      (`fitness_pages._now()` — `datetime.now()`). **Tekshirilsin:** serverdagi konteyner soati va terminal
      soati bir mintaqadami; kelajakdagi yoki juda eski vaqtli hodisa belgilab qo'yiladi.

### 4.7 Ko'prik API

Prefiks `/api/v1/fitness/bridge` (`apps/fitness/bridge_routes.py`, `apps/routes.py` dagi `main_router` ga
ulanadi — fitnes portali kabi). Kirish: `Authorization: Bearer mxfb_live_…`.

- [ ] B26. Kirish tekshiruvi (alohida dependency): kalit xeshi bo'yicha `fitness_bridges` → kompaniya; holat
      `ACTIVE`, kompaniya faol va FITNES, `face_enabled` yoqilgan. Bekor qilingan kalit — 401 va ochiq
      WebSocket darhol yopiladi. Kalit boshqa hech bir yo'lda ishlamaydi. Kalitni odam ko'rmaydi va
      termaydi — u bog'lash paytida ko'prikka beriladi (B58).
- [ ] B27. `WSS /ws` — doimiy aloqa (`kitchen/v2/routes_ws.py` naqshi): `hello` (server vaqti, terminallar,
      sozlamalar) → kutayotgan ishlar → jonli. Server → ko'prik: `job`, `ping`. Ko'prik → server: `ack`,
      `status`, `pong`. Uyg'otish signali mavjud `apps/realtime/bus.py` orqali.
- [ ] B28. `job` **ikki xil** — aralashtirilmasin:
      - **Holat ishlari:** `UPSERT` (xodim raqami, ism, muddat boshi / oxiri, rasm versiyasi), `CLOSE`
        (muddatni o'tgan qilish), `DELETE`. Bular **alohida navbatda saqlanmaydi**: server har safar
        `fitness_terminal_people` dan `applied_rev < rev` bo'lgan qatorlarni o'qib, odamning HOZIRGI kerakli
        holatini yuboradi (Q3). Shuning uchun aloqa uzilgan paytdagi o'nta o'zgarish — bitta ish. Ish
        `(terminal, mijoz, rev)` bilan belgilanadi; bir necha marta bajarilsa ham natija bir xil.
      - **Bir martalik buyruqlar** (holat emas, `rev` yo'q): `CAPTURE` (terminalda suratga olish) — so'rov
        raqami va vaqt chegarasi bilan; ko'prik aloqada bo'lmasa yoki javob kelmasa resepshnga darhol xato,
        keyinga saqlab qo'yilmaydi (resepshn qayta bosadi). `RESYNC` (to'liq solishtirish) —
        `fitness_terminals` dagi belgi, bajarilguncha turadi. `SET_TIME` — ko'prik buni o'zi ham qiladi
        (K20); yo'qolsa zarar yo'q. Saytdan boshqaruv buyruqlari (B62) ham shu turga kiradi.
- [ ] B29. `GET /jobs` — WebSocket ishlamaganda zaxira (uzoq kutadigan so'rov, 25 soniya).
- [ ] B30. `POST /jobs/ack` — natijalar to'plami: muvaffaqiyat yoki xato kodi + matn (masalan terminal
      «yuz aniqlanmadi» degan). Server `applied_rev` ni qo'yadi; admin sahifa shuni ko'rsatadi.
- [ ] B31. `GET /photos/{mijoz}?v=` — terminal uchun JPEG; faqat shu ko'prik terminallarida `OPEN` / `CLOSED`
      bo'lishi kerak bo'lgan odamniki.
- [ ] B32. `POST /terminals/report` — ko'prik tarmoqda ko'rgan terminallarini bildiradi (seriya, model,
      proshivka, mahalliy manzil, sig'im). Faqat seriya raqami shu kompaniya uchun oldindan kiritilgan
      terminal (B7a) `fitness_terminals` da ishga tushadi; notanish terminal ro'yxatda «kiritilmagan» bo'lib
      ko'rinadi va ishlatilmaydi.
- [ ] B33. `POST /terminals/{id}/inventory` — terminaldagi `mx…` raqamlar ro'yxati → server farqni qaytaradi
      (nima qo'shilsin, nima o'chirilsin). To'liq solishtirish: birinchi ulanishda, terminal almashganda,
      administrator tugmasi bilan, kuniga bir marta.
- [ ] B34. `POST /captures/{so'rov}` — terminalda olingan rasm (multipart) → a'zo rasmi bo'lib saqlanadi.
- [ ] B35. Holat: ko'prik versiyasi, har terminal aloqada / yo'q, **serverga hali yetkazilmagan hodisalar
      soni** (K29; odamlar bo'yicha kutayotgan ishlarni server jadvaldan o'zi sanaydi — ko'prik yubormaydi),
      oxirgi xato — `status` xabari yoki `POST /heartbeat` (har 5 daqiqada, zaxira).
- [ ] B36. Cheklovlar: so'rovlar tezligi, to'plam hajmi, rasm hajmi; `apps/api_log` da kalit va rasm
      jurnalga tushmasligi tekshiriladi.

### 4.7a Ko'prikni ulash va saytdan boshqarish (egasining qarorlari, 2026-12-02)

Maqsad: zaldagi kompyuterda faqat o'rnatuvchi ishga tushiriladi; qolgan hammasi saytda.

**Ulanish tartibi:** o'rnatildi → ko'prik o'zi ro'yxatga yoziladi (`PENDING`) → saytda «bog'lanmagan» bo'lib
ko'rinadi → SUPERADMIN kompaniya va filialga bog'laydi → ko'prik ish kalitini oladi → terminal saytdan sozlanadi.

- [ ] B57. `POST /api/v1/fitness/bridge/enroll` (ochiq yo'l). Ko'prik birinchi ishga tushganda o'zi yaratgan
      raqam va maxfiy sirni yuboradi (server faqat xeshini saqlaydi) + kompyuter nomi, tizim, versiya →
      `fitness_bridges` da `PENDING` qator. Server ulanish manzilini va taxminiy joyni o'zi yozadi (B61).
- [ ] B58. `POST /api/v1/fitness/bridge/enroll/status` (kirish — o'sha sir bilan). `PENDING` ko'prik faqat ikki
      narsa qila oladi: «meni bog'lashdimi?» deb so'rash va tarmoqda ko'rgan terminallarini bildirish (seriya,
      model). A'zo, rasm, hodisa, ish — hech biri unga ochiq emas. Bog'langach javobda ish kaliti
      (`mxfb_live_…`) **bir marta** beriladi va ro'yxatga olish siri bekor bo'ladi; kalitni odam ko'rmaydi.
- [ ] B59. Kutish ro'yxati cheklovlari: `PENDING` qator 72 soatdan keyin o'zi o'chadi (taklif; ko'prik ishlab
      tursa qayta yoziladi); bir manzildan ro'yxatga olish tezligi va jami kutayotganlar soni cheklangan;
      maydonlar uzunligi kesiladi.
- [ ] B60. **Bog'lash qoidasi.** Faqat SUPERADMIN. Tasdiq kodi yo'q (egasining qarori). Terminal seriya
      raqami saytga oldindan kiritiladi (B7a); server shu raqamni ko'rgan `PENDING` ko'prikni o'zi topib,
      kompaniya va filiali bilan bog'lashga taklif qiladi. Kutilayotgan seriya raqamini ko'rmagan ko'prikni
      **bog'lab bo'lmaydi**. Bog'lash oynasida qo'shimcha signallar ko'rinadi: kompyuter nomi, qachon ulangani
      («2 daqiqa oldin»), internet manzili va taxminiy joyi.
- [ ] B61. **Joylashuv — qo'shimcha signal, himoya emas.** Manzilni server o'zi ko'radi (ko'prik yozib
      bermaydi; Traefik uzatgan sarlavhadan, faqat ishonchli proksidan). Taxminiy joy (shahar, provayder) —
      serverdagi mahalliy ma'lumotnomadan; manzil tashqi xizmatga yuborilmaydi; ma'lumotnoma bo'lmasa faqat
      manzil ko'rsatiladi. Aniqligi shahar darajasida, VPN bilan yashirilishi mumkin. Bog'langan ko'prik
      keyin boshqa shahar yoki provayderdan ulansa — «Terminallar» sahifasida ogohlantirish (ish to'xtatilmaydi).
- [ ] B62. **Saytdan boshqaruv buyruqlari** (bir martalik buyruqlar, B28: so'rov raqami + vaqt chegarasi;
      ko'prik aloqada bo'lmasa darhol xato): `CONFIGURE_TERMINAL` (manzil, login, parol), `TEST_TERMINAL`,
      `DISCOVER` (tarmoqdan terminallarni qidirish), `RESYNC`, `RESTART` (ko'prikni qayta ishga tushirish),
      `UPDATE_NOW`, `SEND_LOGS` (oxirgi jurnal qatorlari), `UNLINK`. Har buyruq natijasi (bajarildi / xato
      matni) saytda ko'rinadi. Kim bera oladi: kompaniya ADMIN'i va SUPERADMIN (taklif — 9-bo'lim, 12-savol);
      bog'lash va seriya raqami — faqat SUPERADMIN. `RESTART` faqat ko'prik tirik bo'lsa ishlaydi — yiqilgan
      ko'prikni Windows xizmati o'zi turg'izadi (K2).
- [ ] B63. **Terminal paroli siyosati** (Q6). Parol saytdagi formadan serverga keladi va shu zahoti ko'prikka
      uzatiladi: bazaga **yozilmaydi**, `apps/api_log` da niqoblanadi (maydon nomi maxfiylar ro'yxatida
      bo'lsin — test bilan), audit yozuviga kirmaydi, MX Agent orqali o'tmaydi (`actions.EXCLUDED`). Ko'prik
      aloqada bo'lmasa forma xato qaytaradi (keyinga saqlab qo'yilmaydi). Saytda parol hech qachon qayta
      ko'rsatilmaydi — faqat «kiritilgan / kiritilmagan».
- [ ] B64. **Audit.** Bog'lash, uzish va har bir boshqaruv buyrug'i yoziladi: kim, qachon, qaysi ko'prik /
      terminal, nima, natija (`sync_logs` dagi `CUSTOMER_KIND` naqshi). Maqsad — xato izlash va nizolarni hal
      qilish.
- [ ] B65. **Uzish** (`UNLINK` yoki saytdan «Uzish»): ish kaliti bekor bo'ladi, ochiq WebSocket yopiladi.
      Ko'prik kalit va terminal parolini o'chiradi va yana `PENDING` bo'lib ro'yxatga yoziladi — qayta
      bog'lash ham saytdan. Uzishdan oldin «terminaldagi a'zolarni tozalash» tanlovi (faqat `mx…` yozuvlar).
- [x] B65a. **Ko'chirish (2026-12-04, egasining talabi)** — «Uzish»siz boshqa filial yoki kompaniyaga
      (`apps/fitness/bridge_move.py`, «Terminallar» → «Ko'chirish»). Ko'prik ISHLASHDA qoladi: kalit ham, terminal
      parollari ham o'zgarmaydi. **Filial** (o'sha kompaniya; ADMIN ham) — darhol: ko'prik, terminallar va seriya
      yozuvlari yangi filialga. **Boshqa kompaniya** (faqat SUPERADMIN) — ikki bosqich, xavfsizlik uchun: avval shu
      kompaniya odamlari qurilmadan O'CHIRILADI (`fitness_terminals.leaving_at`: yangi odam yozilmaydi, hamma qator
      ABSENT, faqat o'chirish ishlari ketadi), ko'prik o'chirib bo'lgach (`jobs/ack` → `maybe_finish`) o'zi o'tadi:
      `fitness_bridges.tenant_id/branch_id` va seriyalar yangi kompaniyaga, eski terminallar nofaol (hodisa tarixi
      qoladi), ko'prikka `RESYNC` — terminallari yangi kompaniyada `terminals/report` bilan yaratiladi. Ochiq WebSocket
      kalit tekshiruvida kompaniya o'zgarganini ko'rib `4410` bilan yopiladi, ko'prik yangisiga ulanadi. Sabab: `mx15`
      yozuvi qurilmada qolsa, yangi kompaniyada 15-raqamli BOSHQA mijoz bo'lib eshikdan o'tardi — shu tartibni
      yumshatma. Qurilma aloqada bo'lmasa — «Kutmasdan o'tkazish» (`force`; eski yozuvlarni terminalning o'zida
      o'chirish kerakligi oynada aytiladi); «Bekor qilish» — terminal avvalgidek. Markaziy ustunlar
      `fitness_bridges.move_*` (`ensure_control_schema`), migratsiya `fp3e4f5a6b7c`. Testlar
      `tests/test_fitness_terminal.py` (`test_move_*`).

**Qoladigan xavf (tasdiq kodisiz yo'l tanlangani uchun).** Kimdir aynan shu terminalning seriya raqamini
bilib, o'sha paytda soxta ko'prik ulasa va SUPERADMIN uni bog'lasa — soxta ko'prik a'zolarning ismi va
rasmlarini oladi. Seriya raqami sir emas (qurilma ustida yozilgan), lekin begona odam uni odatda bilmaydi;
qo'shimcha signallar (ulangan vaqt, kompyuter nomi, joy) shu xatoning oldini olish uchun. Aloqaning o'zi
shifrlangan (`https` / `wss`, K14) — bu yo'lda o'qib olishdan saqlaydi, soxta ko'prikdan emas.

### 4.8 Admin panel (faqat FITNES, `fitness_app` darvozasi)

- [ ] B37. **«Terminallar» sahifasi** (`/retail-admin/fitness/terminals`) — ko'prik va terminalni saytdan
      **to'liq boshqarish**: holat (aloqada / yo'q, oxirgi aloqa, versiya, proshivka, odamlar soni / sig'im,
      kutayotgan ishlar, yetkazilmagan hodisalar, oxirgi xato, internet manzili va taxminiy joy, joy
      o'zgargani haqida ogohlantirish); terminalni sozlash (manzil, login, parol — B63), «Sinash»,
      «Tarmoqdan qidirish», nomlash / yo'nalish / filial / o'chirib-yoqish, «To'liq qayta sinxronlash»,
      ko'prikni qayta ishga tushirish, hozir yangilash, jurnalni ko'rish, «Uzish» (B62, B65). Kalit hech
      qayerda ko'rsatilmaydi.
- [ ] B67. **«Bog'lanmagan ko'priklar»** — umumiy sahifa, **faqat SUPERADMIN** (hamma kompaniya bo'yicha,
      «Hamma kassalar» sahifasi kabi): kutayotgan ko'priklar — kompyuter nomi, versiya, qachon ulangan,
      internet manzili va taxminiy joy, ko'rgan terminallari (model, seriya raqami), mos kelgan kompaniya va
      filial; «Bog'lash» (faqat seriya mos kelsa, B60), «Rad etish». Shu sahifada kutilayotgan terminal
      seriya raqamini kiritish (B7a).
- [ ] B38. **A'zo kartochkasi:** rasm bloki (veb-kamera, fayl, «Terminalda suratga olish», o'chirish), rozilik
      belgisi, har terminal bo'yicha holat nishoni («Terminalda ✓ 12:03:05», «Kutilmoqda…», «Xato: yuz
      aniqlanmadi — rasmni qayta oling», «Yopiq: qarz muddati o'tgan»), «Qayta yuborish». Holat sahifani
      yangilamasdan o'zgaradi.
- [ ] B39. **Check-in sahifasi:** terminal hodisalarining jonli ro'yxati (o'tganlar rangi bilan, rad etilganlar
      sababi bilan). Mavjud qo'lda check-in o'zgarmaydi.
- [ ] B40. **A'zolar ro'yxati:** «rasmi yo'q» va «terminalda xato» tez filtrlari.
- [ ] B41. Hisobotlar: tashriflar kirish usuli bo'yicha (`FACE` / `MANUAL` / …); Excel — loyiha qoidasi (CSV yo'q).
- [ ] B42. Navigatsiya: «Fitnes zal» guruhiga «Terminallar» (faqat `face_enabled` yoqilgan bo'lsa).
- [ ] B43. Uslub: `templates/retail_admin/fitness/_style.html` va `_icons.html`; inline rang yo'q, qorong'i
      mavzuda ham to'g'ri.

### 4.9 Loyiha qoidalari bo'yicha majburiy ishlar

- [ ] B44. «Dastur yangilanishlari»ga ko'prik dasturi: `apps/desktop_update/models.py` `APP_KINDS` +
      `APP_TITLES` va `routes.DESKTOP_APP_TABS` (yangi `app` kaliti — `mxbridge`). Mavjud kalitlar
      (`pos`, `godex`, `food`) va ularning yo'llari o'zgarmaydi.
- [ ] B45. MX Agent: yangi jadvallar `apps/ai_chat/scope.py` `TABLE_SECTIONS` ga (bo'lim `fitness`);
      `fitness_bridges`, `fitness_terminal_serials`, ko'prikni bog'lash / uzish va terminal parolini kiritish
      yo'llari `actions.EXCLUDED` da (kalit va parollar yordamchi orqali o'tmaydi); rasm maydonlari modelga
      bormaydi.
- [ ] B46. Hujjatlar: `docs/FITNESS.md` (17-bo'lim va yangi bo'lim), `docs/DATABASE_MAP.md`,
      `docs/ECOSYSTEM.md` (yangi dastur), `docs/API_CHANGELOG.md`, `docs/API_ERRORS.md` (yangi xato kodlari),
      `apps/retail_admin/api_docs*.py`, `CLAUDE.md`.
- [ ] B47. MX Fit landing (`templates/landing_fit.html`): «Face ID» da'vosi faqat ish haqiqiy terminalda
      qabul sinovidan o'tgach, uch tilda qo'shiladi (hozir yozilmaydi).
- [ ] B48. Xato matnlari va sharhlar o'zbekcha; `error.code` barqaror: `BRIDGE_KEY_INVALID`, `BRIDGE_REVOKED`,
      `FACE_DISABLED`, `TERMINAL_NOT_FOUND`, `PHOTO_REQUIRED`, `FACE_CONSENT_REQUIRED`, `PHOTO_REJECTED`,
      `TERMINAL_FULL`, `BRIDGE_PENDING`, `BRIDGE_OFFLINE`, `TERMINAL_SERIAL_UNKNOWN`, `TERMINAL_SERIAL_TAKEN`.

### 4.11 Xodimlar terminalda (egasining talabi, 2026-12-04)

«Xodimlar» (`users`) ham terminaldan o'tadi — **ko'prik dasturiga tegilmagan** (qayta o'rnatish shart emas).

- **Raqam** — `apps/fitness/people.py` (BITTA joy): a'zo `mx{customer_id}`, xodim `mx{3 000 000 000 + user_id}`.
  `customers.id` INTEGER (eng ko'pi ~2,147 mlrd) — oraliqlar to'qnashmaydi; ko'prik `mx` + raqamni «o'ziniki» deb
  biladi (Q5) va rasmni `GET /fitness/bridge/photos/<son>` bilan so'raydi — server son oralig'idan xodim rasmini beradi.
  Oraliqlar orasidagi son — hech kim (404). Raqamni boshqa joyda yasama / o'qima.
- **Jadval**: `fitness_staff_faces` (rasm, rozilik, `on_terminal`); `fitness_terminal_people` qatori a'zo YOKI xodim
  (`customer_id` bo'sh bo'lishi mumkin, `user_id` — FK ATAYLAB yo'q: xodim o'chirilsa qator qolib ABSENT bo'ladi va
  terminaldan olinadi), noyob `(terminal_id, user_id)`; hodisada `user_id`. Migratsiya `fo2d3e4f5a6b`.
- **Qoida** — `access.staff_state`: biriktirilgan + rasm + rozilik + faol → OCHIQ (o'n yil, a'zoning cheksiz
  abonementi kabi); bloklangan / nofaol → YOPIQ (`face_keep_days` dan keyin olinadi); biriktirilmagan, o'chirilgan, rasm
  yoki rozilik yo'q, yuz terminali o'chiq → ABSENT.
- **Qachon hisoblanadi**: `access_hooks` — `FitnessStaffFace` va `User` (`user_status`, `deleted_at`, ism, login;
  faqat FITNES kompaniyasida) o'zgarsa `staff:<id>` belgisi; `take_marks` uchinchi qiymat qaytaradi (xodimlar);
  `run_due` xodim qatorlarini ham oladi (avval `int(None)` bilan yiqilardi).
- **Hodisa**: xodim o'tishi tashrif YARATMAYDI — faqat jurnal (`user_id`, `reason=staff`); «Kirish va chiqish»
  terminalida yo'nalish xodimning oxirgi o'tishidan (zalda bo'lsa chiqdi), `passage_gap_minutes` ichida — takroriy.
  «Kirish · chiqish» sahifasida «xodim» belgisi va «Xodimlar» filtri; «Terminaldagi odamlar» da ham.
- **Ruxsat**: biriktirish, rasm, rozilik, terminalda suratga olish (`CAPTURE` buyrug'i `user_id` bilan) — faqat
  ADMIN / SUPERADMIN; rasmni ko'rish — `event_photos.VIEW_ROLES`.
- **Regressiya himoyasi**: «Rasmi bor, lekin terminalda yo'q» ro'yxati `customer_id IS NOT NULL` bilan — aks holda
  xodim qatori paydo bo'lishi bilan `NOT IN (…, NULL)` ro'yxatni butunlay bo'shatardi.

Testlar `tests/test_fitness_staff_guests.py`.

### 4.10 Backend testlari

- [ ] B49. Sof qoidalar (`tests/test_fitness_access.py`, bazasiz): 16 pog'onaning har biri uchun terminal
      holati; muddat eng erta to'siqqa teng; `evaluate_checkin` bilan **bir xil** javob (ikki funksiya
      ajralib ketmasligi qo'riqlanadi).
- [ ] B50. Haqiqiy Postgres (`MXS_TEST_POSTGRES_URL`): migratsiya, `RUNTIME_COLUMNS`, markaziy jadval;
      magazin / oshxona kompaniyasida yangi yo'llar 404 va jadvallar bo'sh.
- [ ] B51. Standart o'chiq: `face_enabled = false` da mavjud testlar natijasi o'zgarmaydi, hech bir ish yaratilmaydi.
- [ ] B52. Hodisalar: takror hodisa — bitta tashrif; noma'lum odam — tashrif yo'q; `OUT` — yopadi; 🔴 holat;
      buzuq / uzun maydon — 4xx emas.
- [ ] B53. Kalit: boshqa yo'llarda ishlamaydi; bekor qilingan — 401; boshqa kompaniyaning rasmi va terminali
      ko'rinmaydi; rasm kalitsiz ochilmaydi.
- [ ] B54. Sinxronlash: har 4.5 amalidan keyin `rev` oshadi; ketma-ket ikki o'zgarish — bitta oxirgi holat;
      `ack` — `SYNCED`; xato — `ERROR` va qayta urinish; sig'im to'lganda tartib. Belgilar (B16–B17):
      so'rov hisobni kutmaydi; bekor qilingan tranzaksiya belgi qoldirmaydi; belgi yozilib hisob bajarilmay
      qolsa (jarayon o'chdi) — fon ishchi bajaradi.
- [ ] B55. Rozilik olib tashlanganda rasm fayli o'chadi (`MemoryImageStore`).
- [ ] B56. Testlar tashqi tarmoqqa chiqmaydi (soxta ko'prik); to'liq to'plam avvalgidek o'tadi.
- [ ] B68. Ulash va boshqaruv (4.7a): `PENDING` ko'prik a'zo / rasm / hodisa yo'llariga kira olmaydi; faqat
      SUPERADMIN bog'laydi; kutilayotgan seriya raqamini ko'rmagan ko'prik bog'lanmaydi; bir seriya raqami
      ikki kompaniyaga kiritilmaydi; ish kaliti bir marta beriladi; kutish muddati; uzilgach kalit
      ishlamaydi; terminal paroli bazada, API jurnalida va auditda **yo'q**; ko'prik aloqada bo'lmasa
      buyruq darhol xato; har buyruq auditda; joy o'zgarsa ogohlantirish.

---

## 5. Ko'prik dastur — ishlar ro'yxati

Shu repo ichidagi `bridge/` papkasi — **mustaqil Python loyihasi** (egasining qarori, 2026-12-02).
Nomi **MXBridge** (dastur, xizmat va `.exe` — `MXBridge`; `app` kaliti `mxbridge`). Oynasi yo'q, fonda ishlaydigan Windows xizmati.

> **Monorepo, lekin izolyatsiya.** `bridge/` o'z `pyproject.toml` iga ega: backendning
> bog'liqliklariga hech narsa qo'shilmaydi, ildizdagi `uv sync` bu papkaga tegmaydi. Ikki tomon
> bir-birini **import qilmaydi** — faqat HTTP / WebSocket orqali gaplashadi. `Dockerfile` va backend
> deploy'i o'zgarmaydi (`.dockerignore` da `bridge/`, workflow'da `paths-ignore`). Bu qoidalarni
> `bridge/tests/test_isolation.py` qo'riqlaydi.

### 5.1 Talablar

- [ ] K1. **Kompyuterga sezilmasin:** jim turganda protsessor < 1 %, xotira < 60 MB; diskka doimiy yozmaydi;
      so'rab turish (polling) yo'q — ikkala tomon ham «itarib beradi» (server WebSocket, terminal hodisalar
      oqimi). Zaxira so'rov faqat aloqa uzilganda, 3 soniyadan tez emas.
- [ ] K2. Kompyuter yonganda o'zi ishga tushadi (foydalanuvchi tizimga kirmagan bo'lsa ham), yiqilsa o'zi
      qayta turadi.
- [ ] K3. Bitta ko'prik — bir nechta terminal (kirish va chiqish); bitta kompaniyada bir nechta ko'prik (filiallar).
- [ ] K4. Internet, server yoki terminal uzilsa — ma'lumot yo'qolmaydi (5.6, 6-bo'lim).

### 5.2 Texnologiya va tuzilma

- [x] K5. Til — **Python 3.10+ (asyncio)**, PyInstaller bilan bitta `.exe` (`bridge/mxbridge.spec`;
      MXManager tajribasi:
      `mx_manager/scale/ws.py` stdlib WebSocket mijozi, qayta ulanish, yangilanish oqimi qayta ishlatiladi).
      K1 dagi chegaralar majburiy — o'lchanadi; sig'masa Go ko'rib chiqiladi (9-bo'lim, 8-savol).
- [ ] K6. Qismlar: `config` (sozlama, shifrlangan), `server` (WebSocket + HTTPS mijoz), `terminal` (qurilma
      drayveri), `sync` (ishlarni bajarish), `events` (hodisalar oqimi va navbat), `store` (mahalliy kichik
      baza), `service` (Windows xizmati), `update` (yangilanish), `enroll` (birinchi ulanish va bog'lanishni
      kutish), `control` (saytdan kelgan buyruqlar), `discover` (terminalni tarmoqdan topish).
- [ ] K7. Qurilma drayveri **interfeys** ortida (`add/close/delete person`, `set face`, `list people`,
      `stream events`, `fetch events`, `capture face`, `set time`, `info`) — Hikvision birinchi drayver;
      Dahua / ZKTeco keyin shu interfeysga qo'shiladi (backend o'zgarmaydi).

### 5.3 O'rnatish va sozlash

- [ ] K8. O'rnatuvchi: bitta fayl; xizmatni ro'yxatdan o'tkazadi, avtomatik ishga tushish va «yiqilsa qayta
      turish» ni yoqadi.
- [x] K9. ~~Sozlash oynasi yo'q~~ — **egasining qarori (2026-12-03) bilan o'zgardi:** boshqaruv oynasi bor
      (terminal qo'shish — SADP javob bermagani uchun seriya raqami shu yerda olinadi; eshik, tarix, jadval).
      Oyna ko'prikning ikkinchi nusxasi EMAS: xizmat ishlayotgan bo'lsa unga ulanadi (`bridge/mxbridge/instance.py`,
      bitta nusxa qulfi). Avvalgi matn: Server manzili dasturga yozilgan (standart
      `https://market.mxsoft.uz`; boshqa server uchun — o'rnatuvchi parametri). Birinchi ishga tushishda
      ko'prik o'ziga raqam va sir yaratadi, serverda ro'yxatga yoziladi va bog'lanishni kutadi (K39).
      Terminal manzili, login va paroli saytdan keladi (K40).
- [ ] K10. Ro'yxatga olish siri, ish kaliti va terminal paroli kompyuterda **shifrlangan** saqlanadi (Windows
      DPAPI); jurnalga yozilmaydi, serverga qaytarib yuborilmaydi.
- [ ] K11. **Terminalni tarmoqdan o'zi topadi** (majburiy — Q12): model, seriya raqami, mahalliy manzil;
      bog'lanmasdan oldin ham (parolsiz, 3-bo'limdagi tekshiruv natijasi bo'yicha) va saytdan `DISCOVER`
      buyrug'i bilan. Terminalga doimiy mahalliy manzil (routerda band qilish) — o'rnatish yo'riqnomasida;
      manzil o'zgarsa ko'prik terminalni seriya raqami bo'yicha qayta topadi.
- [ ] K12. **Ochiq port yo'q:** ko'prik hech qanday kiruvchi ulanish qabul qilmaydi (mahalliy veb-sahifa ham
      yo'q). Tarmoqdan qidirish — ko'prik o'zi yuborgan so'rovga javoblarni o'qish, xizmat ochish emas.
- [ ] K39. **Birinchi ulanish:** ro'yxatga yozilish (B57) → har 5 soniyada holatni so'rash (uzoq kutsa oraliq
      60 soniyagacha o'sadi) va ko'rgan terminallarini bildirish (B58) → bog'langach ish kalitini olib,
      shifrlab saqlaydi va doimiy aloqaga o'tadi. Server «bunday ko'prik yo'q» desa (muddati o'tgan, rad
      etilgan, uzilgan) — qaytadan ro'yxatga yoziladi. Bog'lanmagan holatda terminalga hech narsa yozmaydi.
- [ ] K40. **Saytdan kelgan buyruqlar** (B62): terminalni sozlash (parolni shifrlab saqlaydi, darhol sinaydi
      va natijani qaytaradi), sinash, tarmoqdan qidirish, to'liq solishtirish, qayta ishga tushish, hozir
      yangilanish, oxirgi jurnal qatorlarini yuborish, uzish. Har buyruq so'rov raqami bilan; takror kelsa
      ikkinchi marta bajarilmaydi; natija (bajarildi / tushunarli xato) qaytariladi.
- [ ] K41. **Uzish:** ish kaliti va terminal parolini o'chiradi; so'ralgan bo'lsa avval terminaldagi `mx…`
      yozuvlarni tozalaydi; keyin yana bog'lanmagan bo'lib ro'yxatga yoziladi (K39).
- [ ] K42. Joylashuvni ko'prik **o'zi yubormaydi** — uni server ulanish manzilidan aniqlaydi (B61). Ko'prik
      faqat kompyuter nomi, tizim, versiya va ko'rgan terminallarini bildiradi.

### 5.4 Server bilan aloqa

- [ ] K13. Doimiy `WSS` ulanish; uzilsa 1 → 30 soniya oralig'ida qayta ulanadi; qayta ulangach kutayotgan
      ishlarni oladi. WebSocket uch marta ketma-ket o'tmasa — `GET /jobs` (uzoq kutadigan so'rov).
- [ ] K14. Faqat `https` / `wss`, sertifikat tekshiriladi — ko'prik va server orasidagi hamma ma'lumot
      shifrlangan. Server 401 qaytarsa (kalit bekor qilingan) — ko'prik ishni to'xtatadi, terminalga
      tegmaydi, sababini jurnalga yozadi va K41 bo'yicha qayta ro'yxatga yoziladi.
- [ ] K15. Bitta doimiy HTTPS ulanish qayta ishlatiladi (rasm yuklab olish va hodisalar uchun) — har so'rovda
      qayta ulanmaydi.

### 5.5 Terminal bilan aloqa

- [ ] K16. HTTP Digest bilan kirish; bitta doimiy ulanish; har so'rovga vaqt chegarasi.
- [ ] K17. Amallar (3-bo'lim natijasi bo'yicha): odam qo'shish / yangilash (yozuv + muddat + rasm), yopish
      (faqat muddat), o'chirish, ro'yxatni sahifalab o'qish, suratga olish, soatni to'g'rilash.
- [ ] K18. Faqat `mx…` raqamli yozuvlarga tegadi (Q5). Boshqa yozuvlar o'qiladi, lekin o'zgartirilmaydi va
      o'chirilmaydi.
- [ ] K19. Terminal xatolari tushunarli kodga o'giriladi: `PHOTO_REJECTED` (yuz aniqlanmadi / sifat past),
      `TERMINAL_FULL`, `TERMINAL_OFFLINE`, `AUTH_FAILED` (parol o'zgargan), `UNKNOWN` (xom javob bilan).
- [ ] K20. Terminal soati: ishga tushganda va kuniga bir marta tekshiradi; farq 30 soniyadan oshsa to'g'rilaydi.

### 5.6 Ishlarni bajarish

- [ ] K21. Har holat ishi `(terminal, mijoz, rev)`: bajarildi → `ack`. Eski `rev` kelsa — tashlab yuboriladi.
      Bir martalik buyruq (B28) so'rov raqami bilan keladi; takror kelsa ikkinchi marta bajarilmaydi.
- [ ] K22. Tartib: yopish / o'chirish → yangi odam → o'zgartirish. Bir terminalga ishlar ketma-ket (qurilmani
      yuklamaslik uchun), turli terminallarga parallel.
- [ ] K23. Rasm faqat versiyasi o'zgarganda yuklab olinadi; muddat o'zgarishi — rasmsiz bitta so'rov.
- [ ] K24. Xato: tarmoq xatosi — qayta urinish (oraliq o'sib boradi); terminal rad etgan (masalan rasm) —
      qayta urinmaydi, `ack` xato bilan (resepshn yangi rasm oladi).
- [ ] K25. Terminal o'chiq bo'lsa ishlar kutadi; yonganda avval to'liq solishtirish (K26), keyin navbat.
- [ ] K26. To'liq solishtirish: terminaldagi `mx…` ro'yxatini o'qiydi → serverga yuboradi → farqni qo'llaydi.
      Birinchi ishga tushishda, terminal almashganda (seriya raqami boshqa), administrator buyrug'ida, kuniga
      bir marta (tunda).

### 5.7 Hodisalarni yetkazish

- [ ] K27. Terminal bilan uzoq ochiq hodisalar oqimi; uzilsa 1 → 30 soniyada qayta ulanadi.
- [ ] K28. Faqat kerakli hodisalar yuboriladi (o'tdi, rad etildi, notanish; xizmat hodisalari tashlanadi).
- [ ] K29. Hodisa avval **mahalliy navbatga** yoziladi, keyin serverga; server «qabul qildi» demaguncha
      navbatdan o'chirilmaydi. Yetkazish darhol (to'plab kutmaydi), aloqa yo'q bo'lsa navbatda turadi.
- [ ] K30. Ko'prik o'chiq bo'lgan vaqt: yonganda oxirgi qabul qilingan `serialNo` dan keyingi hodisalarni
      terminal tarixidan o'qib, yetkazadi. Oxirgi `serialNo` faqat server tasdig'idan keyin saqlanadi.
- [ ] K31. Bir hodisa ikki marta yuborilishi mumkin — server takrorni o'zi tashlaydi (B20).

### 5.8 Yangilanish, jurnal, diagnostika

- [ ] K32. Yangilanish «Dastur yangilanishlari» orqali: `GET /api/v1/app/version?app=<kalit>` (ishga tushganda
      va bir necha soatda bir marta), `sha256` tekshiriladi, navbat bo'sh paytda almashadi, xizmat qayta
      turadi; yangi versiya ishga tushmasa — eskisiga qaytadi.
- [ ] K33. Jurnal: aylanadigan fayl (masalan 5 MB × 3); parol, kalit va rasm yozilmaydi; a'zo ismi o'rniga raqami.
- [ ] K34. Holat serverga: versiya, har terminal aloqada / yo'q, **serverga hali yetkazilmagan hodisalar
      soni**, oxirgi xato — admin «Terminallar» sahifasida ko'rinadi (zalga bormasdan muammoni ko'rish uchun).
- [ ] K35. `--check` buyrug'i: server va terminal aloqasini tekshirib, natijani chiqaradi (o'rnatuvchi uchun).

### 5.9 Testlar

- [ ] K36. **Soxta terminal** (3-bo'limda yozib olingan haqiqiy javoblar asosida ISAPI simulyatori) va soxta
      server — hamma test shularda, haqiqiy server va qurilmaga ulanmaydi.
- [ ] K37. Sinovlar: har ish turi; `rev` tartibi; takror ish; aloqa uzilishi va tiklanishi (server, terminal);
      hodisalar navbati (qayta yuklashdan keyin saqlanadi, takror yuborilmaydi / tashlanadi); `mx` bo'lmagan
      yozuvlarga tegilmasligi; bekor qilingan kalit; to'liq solishtirish; birinchi ulanish va bog'lanishni
      kutish; saytdan kelgan har buyruq; uzish va qayta ro'yxatga yozilish; parol va kalit jurnalga
      tushmasligi.
- [ ] K38. Resurs o'lchovi: 24 soat jim turganda va 1 500 kishilik to'liq sinxronda protsessor / xotira.

---

## 6. Uzilish holatlari — nima bo'ladi

| Holat | Kirish | Ma'lumot |
|---|---|---|
| Internet uzildi | Terminal xotirasidagi OCHIQ odamlarni o'tkazaveradi; muddati tugagan o'tmaydi | Hodisalar ko'prik navbatida; yangi a'zo / bloklash aloqa tiklanguncha terminalga yetmaydi |
| Resepshn kompyuteri o'chiq | Xuddi shunday | Hodisalar terminal xotirasida; kompyuter yonganda o'qib olinadi |
| Terminal o'chib yondi | Xotirasi saqlanadi | Ko'prik qayta ulanadi, to'liq solishtiradi |
| Server ishlamayapti | Xuddi internet uzilgandek | Ko'prik qayta urinadi |
| Terminal almashtirildi | Yangi terminal bo'sh | Ko'prik seriya raqami o'zgarganini ko'radi → to'liq sinxron |
| Ko'prik saytdan uzildi | Terminal bor ro'yxat bilan ishlayveradi (uzishda «tozalash» tanlanmagan bo'lsa) | Ko'prik kalit va parolni o'chiradi, yana «bog'lanmagan» bo'lib ko'rinadi — qayta bog'lash saytdan |
| Ko'prik boshqa joydan ulandi | O'zgarmaydi | «Terminallar» sahifasida ogohlantirish (signal — ish to'xtatilmaydi) |
| Terminal rasmni qabul qilmadi | A'zo terminalda yo'q | Kartochkada «Xato: … rasmni qayta oling» (≈ 2 soniyada) |
| Sig'im to'ldi | Sig'maganlar o'tmaydi | «Terminallar» sahifasida ogohlantirish |

**Eng muhim cheklov:** bloklash va bekor qilish terminalga faqat aloqa bor paytda yetadi. Aloqa yo'q paytda
bloklangan odam o'z muddati ichida o'ta oladi — buni butunlay yopish faqat «server tasdiqlaydi» rejimida
(10-bo'lim) mumkin.

---

## 7. Qabul sinovi — haqiqiy terminalda

Har biri kamida 20 marta, natija (o'rtacha va eng yomon) shu yerga yoziladi.

- [ ] Ko'prik o'rnatildi → saytda «bog'lanmagan» bo'lib ko'rindi (≤ 10 s); kompyuterda hech narsa terilmadi.
- [ ] Seriya raqami oldindan kiritilgan terminal: ko'prik topildi → bog'landi → terminal paroli saytdan
      kiritildi → «Sinash» o'tdi. Seriya raqami mos kelmagan ko'prikni bog'lab bo'lmadi.
- [ ] Terminal paroli bazada, API jurnalida va auditda yo'q (qidirib tekshiriladi).
- [ ] Saytdan: qayta sinxronlash, qayta ishga tushirish, yangilash, jurnalni ko'rish, uzish va qayta bog'lash.
- [ ] Yangi a'zo + rasm → terminal taniydi: ≤ 3 s.
- [ ] Yomon rasm (yuz ko'rinmaydi) → kartochkada tushunarli xato.
- [ ] Abonement sotildi (avval yopiq turgan a'zo) → ochildi: ≤ 3 s.
- [ ] Bloklash / abonementni bekor qilish → terminal o'tkazmaydi: ≤ 3 s.
- [ ] Qarz to'landi → ochildi; muzlatish boshlandi → yopildi; muzlatish tugadi → ochildi.
- [ ] Muddat tugagan kuni yarim tundan keyin (ko'prik **o'chiq** holda) terminal o'tkazmaydi.
- [ ] O'tdi → tashrif check-in sahifasida: ≤ 1 s; ikki marta ketma-ket o'tish — bitta ayirish.
- [ ] «Birinchi tashrifdan» abonement birinchi o'tishda faollashadi.
- [ ] Internet 10 daqiqa uzildi: o'tishlar yo'qolmadi, tartibi va vaqti to'g'ri.
- [ ] Kompyuter 1 soat o'chiq: yonganda hamma o'tish tashrif bo'lib yozildi, takror yo'q.
- [ ] Terminal o'chirib yoqildi: ro'yxat joyida, hodisalar davom etadi.
- [ ] Qo'lda qo'shilgan xodim to'liq sinxrondan keyin ham terminalda.
- [ ] 1 500 kishilik to'liq sinxron: vaqti o'lchanadi; shu paytda kompyuter ishi sezilmaydi.
- [ ] Ko'prik 24 soat: protsessor < 1 %, xotira < 60 MB, o'sib bormaydi.
- [ ] Magazin va oshxona kompaniyalarida hech narsa o'zgarmagan (to'liq test to'plami + qo'lda ko'rik).

---

## 8. Ish tartibi

1. **0-bosqich** — terminalda tekshirish (3-bo'lim). Natijasiz keyingi bosqich boshlanmaydi.
2. **Backend asosi** — B1–B19 (sozlama, jadvallar, rasm, ruxsat hisobi, qayta hisoblash).
3. **Ko'prik API va hodisalar** — B20–B36, ulash va saytdan boshqarish B57–B65; soxta ko'prik bilan testlar.
4. **Ko'prik dastur** — K1–K42; soxta terminal va soxta server bilan.
5. **Admin panel** — B37–B43, B67.
6. **Birlashtirish** — haqiqiy terminal + sinov serveri; qabul sinovi (7-bo'lim).
7. **Chiqarish** — B44–B48, o'rnatish yo'riqnomasi, birinchi zalda bir hafta kuzatuv.

---

## 9. Egasi hal qiladigan savollar

1. **Kim qaror qiladi:** 1-bosqichda eshikni terminal o'zi ochadi (taklif — internetga bog'liq emas). «Har
   o'tishda server tasdiqlaydi» rejimi keyinga (10-bo'lim).
2. Terminal o'tkazgan, lekin server «qizil» degan holat: tashrif qizil yoziladi, limitdan ayirilmaydi,
   resepshn ogohlantiriladi (taklif) — yoki oddiy tashrif sifatida ayirilsinmi?
3. Rasm manbalari: veb-kamera, fayl, terminal. Mobil ilova / Telegram orqali a'zoning o'zi yuborgan selfi
   **qabul qilinmaydi** (taklif — birovning rasmini yuborish xavfi).
4. Rozilik matni va rasmni saqlash muddati. Yuz rasmi biometrik shaxsiy ma'lumot — huquqshunos bilan
   kelishilsin (bu hujjat huquqiy maslahat emas).
5. ~~Terminal paroli faqat ko'prikda saqlanadi.~~ **Hal qilindi (2026-12-02):** parol saytda kiritiladi,
   serverdan bir marta o'tadi, saqlanmaydi (Q6, B63).
6. Terminalga qo'lda qo'shilgan odamlarga ko'prik tegmaydi (taklif) — ular sig'imdan joy oladi.
7. Sig'im yetmasa kim birinchi: faol abonementlilar, ular ichida oxirgi kelganlar (taklif). 1 500 dan ko'p
   faol a'zo bo'lsa ikkinchi terminal kerak.
8. Ko'prik dastur: nomi, tili (taklif Python), qayerda turadi — resepshn kompyuteri yoki doim yoniq mini-kompyuter.
9. ~~Ko'prik kalitini kim yaratadi.~~ **Hal qilindi (2026-12-02):** kalitni odam yaratmaydi va ko'rmaydi;
   ko'prikni faqat SUPERADMIN bog'laydi — tasdiq kodisiz, terminal seriya raqami bo'yicha (Q12, B60).
10. Chiqish terminali bo'ladimi (chiqish vaqti aniq yoziladi) yoki faqat kirish (hozirgi avtomatik chiqish qoladi).
11. Kartasi / barmoq izi ham shu terminal orqali ishlatiladimi (`fitness_members.card_uid` allaqachon bor).
12. Saytdan boshqaruv buyruqlarini kim bera oladi: kompaniya ADMIN'i va SUPERADMIN (taklif) yoki faqat
    SUPERADMIN (B62).
13. Bog'lanmagan ko'prik kutish ro'yxatida necha soat turadi (taklif: 72 soat, B59).

---

## 10. Keyingi bosqichga qoldirilgan (bu rejaga kirmaydi)

- **«Server tasdiqlaydi» rejimi** — terminal yuzni tanib, eshikni ochishdan oldin so'raydi (masofadan
  tasdiqlash). Bloklash darhol va aloqasiz ham ishonchli bo'ladi, lekin har o'tish ko'prik va internetga
  bog'lanadi; proshivkada borligi 0-bosqichda ko'riladi.
- Tarif vaqt oynasini terminalning hafta rejasi bilan berish (hozir — har kuni muddat yangilanadi).
- Admin paneldan «Eshikni ochish» tugmasi (sabab va audit bilan).
- Karta va barmoq izini sinxronlash.
- Boshqa ishlab chiqaruvchilar (Dahua, ZKTeco) — K7 interfeysi orqali.
- Ko'prik orqali turniket / elektron qulfni to'g'ridan-to'g'ri boshqarish.

---

## 10a. Nima yozildi (2026-12-02)

| Qism | Fayl | Holati |
|---|---|---|
| Sof qoidalar | `apps/fitness/access.py` (check-in → terminal holati, muddat, qayta baholash vaqti) | ✅ 34 test |
| Rasm | `apps/fitness/photos.py` (JPEG, yopiq kalit, versiya) | ✅ |
| Jadvallar | `apps/fitness/models.py` (4 ta), `control_models.py` (3 ta markaziy) | ✅ migratsiya `fg4b5c6d7e8f` |
| Holat hisobi | `apps/fitness/bridge_sync.py` (belgi → qayta hisoblash, `rev`) | ✅ |
| Kalitlar | `apps/fitness/bridge_service.py` (enroll, link, unlink, TTL) | ✅ |
| Kirish | `apps/fitness/bridge_auth.py` (tor ruxsatli kalit, `PENDING`) | ✅ |
| API | `apps/fitness/bridge_routes.py` (11 yo'l: enroll, jobs, ack, events, photos, status) | ✅ |
| WebSocket | `apps/fitness/bridge_ws.py` (`hello` → ishlar → jonli) | ✅ |
| Fon ishchi | `apps/fitness/terminal_worker.py` (belgilar, muddatlar, tozalash) | ✅ |
| Admin sahifa | `apps/retail_admin/fitness_terminal_pages.py` + `templates/…/fitness/terminals*.html` | ✅ |
| A'zo rasmi API | `apps/retail_admin/fitness_face_pages.py` (yuklash, rozilik, o'chirish) | ✅ |
| Belgilar | `apps/fitness/access_hooks.py` (ORM o'zgarishi → belgi → fon ishchi darhol) | ✅ |
| Parol | `apps/fitness/bridge_secrets.py` (faqat xotirada, bir marta) | ✅ |
| Ko'prik | `bridge/` (MXBridge, 299 test: oyna, tray, xizmat, bitta nusxa qulfi, haqiqiy qurilma oqimi, «Kirish va chiqish», hodisa suratlari, terminaldagi odamlar) | ✅ |

**2026-12-02 tekshiruvdan keyingi tuzatishlar** (avvalgi nusxada zanjir boshidan oxirigacha ishlamasdi —
testlar yo'llarni kompaniya qatlamisiz chaqirgani uchun ko'rinmagan; endi `tests/test_fitness_terminal.py`
HTTP orqali, haqiqiy `TenantMiddleware` bilan tekshiradi):

- so'rov kalit egasi kompaniyasiga boradi (`mxfb_` — `TenantMiddleware`); ilgari standart yoki `X-Tenant-Id`
  dagi kompaniyaga ketardi — hodisalar «qabul qilinib» yo'qolardi, begona rasm o'qilishi mumkin edi;
- kalit ko'prikka yetadi: bog'lashda kalit YARATILMAYDI, ko'prik `enroll/status` da o'z siri bilan oladi
  (sir kalit birinchi ishlatilganda o'chadi; javob yo'qolsa — yangi kalit, eskisi bekor);
- ko'prik tarmoqda ko'rgan terminallarni yuboradi (SADP XML so'rovi — eski 4 bayt so'rovga qurilma javob bermasdi);
- ishlar ko'prikka yetadi: WebSocket har soniyada `applied_rev < rev` va buyruqlarni tekshiradi (ilgari
  faqat Redis'siz ishlaydigan uyg'otishni kutardi — prodda hech narsa kelmasdi); buyruq javoblari qabul qilinadi;
- faol a'zo hisoblanadi (`state_for` ga baho emas, faktlar beriladi); abonement / qarz / blok o'zgarishi
  belgi qo'yadi; yopiq odam qayta ochiladi (kunlik / vaqt oynasi bo'yicha), vaqt siljishi `rev` oshirmaydi;
- terminal paroli bazaga tushmaydi; ro'yxatga yozilishda boshqa sir bilan egallab olish va cheksiz yozuv yo'q;
- vaqtinchalik xato (terminal o'chiq, sozlanmagan) ishni «bajarildi» qilmaydi — qayta yuboriladi;
- ko'prik uzilishda o'zi qayta ulanadi (1→30 s), saytdan qayta ishga tushirish / kalit bekor bo'lishi uni
  to'xtatmaydi, bitta 401 parollarni o'chirmaydi; chiqish terminali hodisalari ham o'qiladi;
- rasm yuklash / rozilik tugmalari endi 500 bermaydi va a'zo kartochkasida ko'rinadi; sayt tugmalari
  to'g'ri manzilga boradi;
- mustaqil tekshiruvdan keyin: tozalangan qator qayta yaratilsa `rev` vaqtdan olinadi (a'zo qaytganda terminalga
  tushadi); o'chiq terminal butun ko'prikni to'xtatmaydi (ishlar alohida ipda, bir partiyada bir urinish);
  kompaniya vaqtincha bloklansa ko'prik kalitini o'chirmaydi (403); saytdagi buyruq faqat shu kompaniya
  ko'prigiga; sobiq a'zolar terminalga «yopiq» bo'lib qaytarilmaydi; ombor javob bermasa rasm qayta so'raladi;
  bitta ko'prikka bitta WebSocket ulanishi.

**Haqiqiy qurilmada tasdiqlandi (0-bosqich, DS-K1T343EFWX V4.48.0):**
`deviceInfo` ISAPI namespace — `isapi.org` (hikvision.com emas; parser shunga moslandi);
`FDRecordDataMaxNum: 1500`, `faceLibType: blackFD`, `supportFDFunction: post,delete,get,put,setUp`;
vaqt mintaqasi `+05:00` (O'zbekiston). SADP o'shanda javob bermagan — lekin u paytdagi so'rov noto'g'ri
edi (4 ta nol bayt); yangi XML so'rov (`python -m mxbridge --discover`) qayta sinalishi kerak. Javob bermasa —
bog'lash seriya raqamisiz ishlamaydi (Q12), egasi bilan yo'l kelishiladi.

**Hali tekshirilmagan (haqiqiy terminalda):** SADP XML javobi; hodisa kodlari (`minor` 75 — yuz bilan o'tdi,
1 — karta, 76 — yuz mos kelmadi, 6–9 — karta rad etildi); qabul sinovi (7-bo'lim) — bir hafta kuzatuv.
B40 (a'zolarda `face` filtri) va B41 (hisobotda kirish usuli) — bajarildi.

## 11. Bog'liq joylar va manbalar

Kodda: `apps/fitness/rules.py` (`evaluate_checkin`), `apps/fitness/service.py` (`evaluate`, `record_visit`),
`apps/fitness/models.py` (`FitnessMember`, `FitnessVisit`), `apps/retail_admin/fitness_pages.py`,
`apps/realtime/` (`bus.py`, `emitter.py`), `apps/kitchen/v2/routes_ws.py` va `delegation.py` (naqshlar),
`apps/desktop_update/`, `config/tenancy.py`. Spetsifikatsiya: `docs/FitnesSpecification/FUNKSIONALLIK.md` §15.

Qurilma:
- DS-K1T343EFWX ma'lumot varag'i — https://assets.hikvision.com/prd/normal/all/doc/m000048814/DS-K1T343EFWX_Datasheet_20260507.pdf
- DS-K1T343EFWX-B ma'lumot varag'i (sig'im: 1 500 yuz) — https://assets.hikvision.com/prd/normal/all/doc/m000120625/DS-K1T343EFWX-B_Datasheet_20260507.pdf
- DS-K1T343 proshivka yangilanish yozuvi V4.48.0 (masofadan tasdiqlash, ISAPI) — https://assets.hikvision.com/prd/normal/all/files/202602/releasenote%5CDS-K1T343_Series_MinMoe_Terminal_Release_Note_V4.48.0_build260128.pdf
- Hikvision ISAPI (shaxs asosidagi kirish nazorati) hujjati — https://pinfo.hikvision.com/hkwsen/unzip/20240201150721_74009_doc
- To'liq va yangi ISAPI hujjati Hikvision hamkorlar portalida (`tpp.hikvision.com`, ro'yxatdan o'tish bilan).
