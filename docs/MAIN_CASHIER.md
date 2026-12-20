# Asosiy kassir — qaytarish va chekni bekor qilish

Rol emas, **belgi**: `users.is_main_cashier`. Bir nechta kassirga qo'yish mumkin.

Kim qo'yadi: admin panel (xodim tahrirlash formasi / xodim sahifasi — «Asosiy kassir» belgisi;
ro'yxatda ustun va filtr) yoki menejer kassa dasturidagi Xodimlar bo'limidan
(`PATCH /api/v1/user-manager/{id}` `{"is_main_cashier": true}`). Profil javobida (`/authentication/profile`,
`/user-manager`) `is_main_cashier` keladi.

Huquqlar:

| Amal | Oddiy kassir / sotuvchi | Asosiy kassir | Menejer / admin / CEO |
|---|---|---|---|
| Qaytarish (`POST /returns/`, POS push `returns`) | bir martalik rahbar tasdig'i bilan (pastda); tasdiqsiz — 403 | ha | ha |
| Chekni bekor qilish (`POST /sales/{id}/cancel`) | faqat o'z cheki, 30 daqiqa ichida (avvalgidek) | filialdagi istalgan chek, muddatsiz | ha |
| Smena ochish/yopish (`POST /stations/{id}/open`, `/close`) — o'z kassasi ham, filialdagi boshqa kassa ham | 403 | ha (o'z filiali) | ha |
| Jonli ko'rinish (`GET /stations/live`) | 403 | ha (o'z filiali) | ha |
| X hisobot (`GET /stations/{id}/reports/x`) | rahbar tasdig'i bilan (kassa dasturida) | ha, o'zi | ha |
| Z hisobot (`POST /stations/{id}/reports/z`) | faqat `X-Supervisor-Grant` bilan | ha, o'zi (grant shart emas) | ha |
| `POST /authentication/verify-supervisor` | 403 | ha — `scope: "shift"` (smena, X/Z va qaytarish uchun; sozlamalar, kiosk, sotuv nuqtasi uchun emas) | ha — `scope: "full"` |

Kassa dasturida asosiy kassir smena va X/Z uchun rahbarni chaqirmaydi — **o'z parolini** tasdiqlaydi
(blok ekranidagi kabi). Kirishda smena yopiq bo'lsa kassir bosh sahifaga emas, «Kassa yopiq» sahifasiga
tushadi; u yerdagi «Smenani ochish» ni asosiy kassir o'z paroli bilan, oddiy kassir esa asosiy kassir,
menejer, admin yoki superadmin login-paroli bilan (rahbar darvozasi, `X-Supervisor-Grant`) ochadi. Profil → «Kassalar va smenalar» bo'limida filialdagi kassalar ro'yxati:
har birini ochish/yopish, yopishdan oldin o'sha kassaning cheklar soni, kim ishlayotgani va oxirgi
chek vaqti ko'rsatiladi. Smena yopiq ekranida «Smenani ochish» tugmasi chiqadi. Boshqa qurilmaning
bandligini majburan olib tashlash (`release force`) avvalgidek menejerda.

## Rahbar tasdig'i — bir martalik

Kassa dasturi tasdiqni **aniq amal uchun** so'raydi: `POST /authentication/verify-supervisor`
`{"login", "password", "action"}` — `return`, `shift_open`, `shift_close`, `x_report`, `z_report`,
`branch_report`, `settings`, `kiosk`, `station`, `launcher`. Javobdagi grant shu amalga bog'langan
(`act`) va **bir martalik** (`once`): amal bajarilgach grant raqami (`jti`) `supervisor_grant_uses`
jadvaliga yoziladi (kim tasdiqladi, kassir, qaysi amal, nima uchun — hech narsa o'chirilmaydi), o'sha
grant qayta ishlamaydi («Bu tasdiq allaqachon ishlatilgan»), boshqa amalga ham yaramaydi («boshqa amal
uchun berilgan»). Kassa dasturi tasdiqni har safar so'raydi — avvalgi «2 daqiqa ochiq turish» yo'q;
tasdiq faqat o'z amali davomida turadi (filial hisoboti yoki X/Z oynasi ochiq turganda davr / kun
almashtirish shu tasdiq bilan qayta yuklanadi), oyna yopilgach unutiladi.

| Amal | Server tomonida |
|---|---|
| `return` | bir marta: qaytarish bilan bitta tranzaksiyada ishlatiladi (qaytarish rad etilsa — kuymaydi; takror yuborilgan o'sha qaytarish — dublikat, qayta ishlatmaydi) |
| `shift_open`, `shift_close`, `z_report` | bir marta (smena ochiq/yopiq bo'lsa ham ishlatilgan hisoblanadi) |
| `x_report`, `branch_report` | faqat shu hisobot uchun; oyna ochiq turganda qayta yuklanadi |
| `settings`, `kiosk`, `station`, `launcher` | faqat kassa dasturida (serverga bormaydi) |

`action` siz so'ralgan grant (eski kassa versiyalari) avvalgidek 10 daqiqa amal qiladi — o'rnatilgan
kassalar yangilanmaguncha ishlayveradi; qaytarishni esa bunday grant ochmaydi.

**Oddiy kassirning qaytarishi:** kassa dasturida «Qaytarish» (va chek raqami bilan qidirish) oddiy kassirda
ham chiqadi (qulf belgisi bilan). Qaytarish yuborilayotganda tasdiq oynasi chiqadi — chek raqami va summa
bilan; **asosiy kassir, SUPERVISOR, MANAGER, ADMIN, CEO yoki SUPERADMIN** login-parolini kiritadi
(`action: "return"`; boshqa amallarda supervayzer va CEO tasdiqlay olmaydi — avvalgidek). Grant qaytarish
bilan birga yuboriladi: POS push `returns[].supervisor_grant` yoki `POST /returns/` da `supervisor_grant` /
`X-Supervisor-Grant`. Qaytarishda kassir — o'sha oddiy kassir, `approved_by` / `approved_by_name` — kim
tasdiqlagani (javobda ham, admin panelda «Qaytarishlar» ro'yxati va chek sahifasida «Tasdiqladi»).
Tasdiq internet bilan ishlaydi (server tekshiradi). Chekni bekor qilish (storno) avvalgidek asosiy kassir
va rahbarlarda.

Chek raqami bilan: `GET /api/v1/sales/lookup/{raqam}` — TezSavdo id, POS `external_id` yoki 1C hujjat raqami.
Har qatorda `returned_quantity` (allaqachon qaytarilgan) bor; qolgan = `quantity − returned_quantity`.
Qoidalar: bir tovardan sotilganidan ko'p qaytarib bo'lmaydi (400), bekor qilingan chekdan qaytarib
bo'lmaydi (400), hammasi qaytarilsa chek `RETURNED`, qismi — `PARTIAL_RETURN`. Qaytarish va bekor qilish
1C navbatiga tushadi (`ONEC_SYNC_URL` sozlanganda yuboriladi).

Tarozi (kasr miqdorli) tovar sotuvda kg da yoziladi (`quantity` 0.224, `price` — 1 kg narxi) va
qaytarishda ham shu birlikda keladi: `quantity` — qaytayotgan og'irlik (kg, 3 xonagacha), `price` — 1 kg
narxi (chegirmali qatorda — 1 kg uchun to'langan pul), `amount` — pul. Kassa jurnalida bunday qator bitta
«porsiya» bo'lib ko'rinadi; eski kassa versiyalari uni `quantity: 1`, `price = amount` (qator puli) qilib
yuborardi — 1 kg dan yengil qator rad etilardi («qolgan 0.224, so'ralgan 1»), og'irrog'i esa 1 kg deb
yozilardi. Endi server shunday qatorni sotuvdagi o'z qatoriga aniq mos kelganda (shu tovarning kasr miqdorli
qatori, summa ±1 so'm) haqiqiy og'irlik va kg narxiga aylantiradi; mos kelmasa yoki noaniq bo'lsa (shu
tovarning butun miqdorli qatori ham shu narxda) — yuborilganicha qoladi. Dona tovarlarga ta'sir yo'q.


## Chegirma huquqi (`can_discount`)

Xuddi asosiy kassir kabi belgi, rol emas: `users.can_discount` (sukut `false`). Kassir/sotuvchi kassada
satr chegirmasi, dona narxini pasaytirish va jami summa chegirmasini **faqat shu belgi bilan** qila oladi;
belgisiz kassada bu maydonlar qulflangan ko'rinadi (yetkazib beruvchi yoki aksiya olib kelgan chegirma
kassirniki emas, u avvalgidek qo'llanadi). Boshqa rollarga ta'sir qilmaydi.

Kim qo'yadi: admin panel (foydalanuvchi tahriri / sahifasi, «CHEGIRMA» badge, «Chegirma» filtri) va menejer
kassa dasturidan `PATCH /api/v1/user-manager/{id}` `{"can_discount": true}`. Profil javobida `can_discount`.


## Sotish huquqi (`can_sell`)

Belgi, rol emas: `users.can_sell` — **sukut `true`** (mavjud va yangi xodimlar avvalgidek sotadi). Faqat kassir /
sotuvchiga (CASHIER, SALESMAN, EXTERNAL_SELLER) tegadi; menejer, admin, CEO — doim sota oladi.

O'chirilsa:
- **kassada** «Sotish» tugmasi (va to'lov oynasidagi tasdiq) yopiq, yonida «Sotish huquqi o'chirilgan»; savat, qidiruv,
  mijozlar bilan ishlash (QR bilan kompaniya / filialga biriktirish, mijoz qo'shish), hisobotlar va boshqa ishlar qoladi;
- **onlayn sotuv yo'llari** — `POST /sales/`, oshxona hisobini yopish (`POST /kitchen/orders/{id}/close`, v2
  `POST /kitchen/v2/orders/{id}/settle`) va mijoz buyurtmasini qabul qilish (`POST /orders/{id}/accept`) — 403
  `SALE_NOT_ALLOWED`;
- **offline navbat** (`POST /sync/pos`) sotuvni RAD ETMAYDI: navbatdagi sotuv kassada allaqachon bo'lib o'tgan (pul olingan,
  tovar ketgan), rad etilsa yo'qolardi. Huquqi o'chiq kassirdan kelgan to'plam sinxronizatsiya jurnalida
  «DIQQAT: sotish huquqi o'chirilgan kassir» deb belgilanadi. Kassa huquq o'zgarishini jonli xabar (`{"type": "user"}`)
  bilan darhol oladi — ulangan kassa «Sotish» ni shu zahoti yopadi.

Kim qo'yadi: admin panel («Foydalanuvchilar» → yaratish / tahrirlash → «Sotish huquqi» ulagichi, batafsil sahifasi,
«Sotish o'chiq» belgisi, «Sotish» filtri) va menejer `PATCH /api/v1/user-manager/{id}` `{"can_sell": false}`. Xodim o'ziga
bera olmaydi. Admin formasida ATAYLAB alohida `sell_present` belgisi — uni yubormagan (eski) forma huquqni o'zgartirmaydi,
yaratishda esa xodim sota oladi. Profil (`GET /authentication/profile`) va `/user-manager` javoblarida `can_sell`.
