# Retail admin — ovozli boshqaruv

Admin panelning har bir sahifasida (login qilgan har bir foydalanuvchi uchun) suzuvchi **«Ovozli boshqaruv»**
tugmasi va `Alt+V` klaviatura yorlig'i. Maqsad — panelni ovoz bilan tez va aniq boshqarish; mavjud
funksiyalar 100% saqlanadi, yangi yozuvchi yo'l yo'q.

Ko‘rinish: suzuvchi tugma 60 px (mobil 54 px) aksent rangli dumaloq ikonka (matni tooltip va `Alt+V` da),
panel 392 px; jonli animatsiyalar — tugma orqasidagi yirik bloblar ayniqsa nutq kelganda kuchayadi, mikrofon
halqalari, skaner chizig‘i, tanlov kartalari va panelning yumshoq ochilishi (`prefers-reduced-motion` hurmat qilinadi).

## Qanday ishlaydi

```
Mikrofon
  ├─ Brauzer SpeechRecognition (streaming: interim natija darhol)  ← standart, eng tez
  └─ yoki MediaRecorder → 16 kHz WAV → POST /retail-admin/voice/transcribe
                                         (mavjud `apps.ai_chat.voice`: tinyasr / provayder)
        ↓ matn
POST /retail-admin/voice/parse  (deterministik parser, `apps/voice_control/commands.py`)
        ↓ tuzilgan amal (JSON)
Brauzer amalni mavjud DOM orqali bajaradi: havola, qidiruv maydoni, mavjud tugma/dialog, mavzu, scroll
```

- **Tanish manbai** — sozlamalardagi `Avto` (brauzer bo'lsa brauzer, bo'lmasa server), `Brauzer` yoki `Server`.
  Server rejimi mavjud `/ai/voice` bilan bir xil manbadan foydalanadi (`ai_settings.voice`: mahalliy tinyasr yoki
  kompaniya provayderi), lekin AI bo'limi huquqi talab qilmaydi. Ovoz saqlanmaydi; sarf `ai_usage` ga `VOICE`
  manbasi bilan yoziladi.
- **Til** — o'zbekcha (standart), ruscha, inglizcha. Parser uchala tildagi nomlar, kirill/lotin va imlo
  xatolariga chidamli (fuzzy moslik + ko'p tilli sinonimlar lug'ati).
- **Reaktivlik** — brauzer tanishida gapirilayotgan paytda qisman matn va taxminiy maqsad ko'rinadi; yakuniy matn
  kelgach buyruq darhol bajariladi (yoki ishonch past bo'lsa 1–4 raqamli variantlar taklif qilinadi).
- **Jimlikda avtomatik o‘chish** — sessiya ochiq bo‘lganda jimlik (`no-speech`, natijasiz `onend`, server
  rejimidagi jimlik yoki bo‘sh natija) aniqlansa, tinglash qayta TIKLANMAYDI: ovozli boshqaruv sessiyasi
  avtomatik o‘chadi, tugma mikrofonga qaytadi va holat `localStorage`/`sessionStorage` dan tozalanadi. Qisqa
  bosib qo‘lda o‘chirish va qayta yoqish avvalgidek ishlaydi.
- **Tarix** — oxirgi 8 buyruq brauzerda (`localStorage`), panelda qayta bajarish uchun ko'rinadi.
- **Ovozli javob** — ixtiyoriy (`speechSynthesis`), standart o'chiq.
- **Xavfsizlik** — parser hech narsa yozmaydi; faqat foydalanuvchiga ko'rinadigan bo'limlar (serverda
  `di.access_of(user)` bilan yana tekshiriladi) va mavjud tugmalar/dialoglar ishlatiladi. Yangi tovar/mijoz
  oynasi ochilganda ma'lumot saqlanmaydi — foydalanuvchi to'ldirib o'zi saqlaydi. `history.back`, mavzu, scroll,
  qidiruv — mavjud panellar.

## Buyruqlar (namunalar)

| Maqsad | O'zbekcha | Ruscha | Inglizcha |
|---|---|---|---|
| Sahifaga o'tish | «Tovarlar sahifasini och», «Sotuvlar», «Kassalar», «Restoran hisoboti» | «Открой товары», «Продажи», «Клиенты» | «Open products», «Sales» |
| Qidirish | «Mijozlardan Ali Valiyevni qidir», «Tovarlardan non top», «Sotuvdan S-123 ni top» | «Найди клиента Али», «Товары хлеб» | «Search customers Ali» |
| Yangi yozuv oynasi | «Yangi tovar», «Yangi mijoz», «Yangi xodim», «Yangi aksiya» | «Новый товар», «Добавить клиента» | «New product» |
| Panel amallari | «Qorong'i mavzu», «Kunduzgi rejim», «Yuqoriga», «Eng pastga», «Orqaga», «Yangila», «Yop», «To'xta», «Yordam» | «Темная тема», «Наверх», «Назад», «Обновить», «Закрыть» | «Dark mode», «Scroll top», «Back», «Refresh», «Close» |

**Aniqlashtirish:** «kassa» kabi bir nechta bo'limga mos so'zda panel variantlarni ko'rsatadi; foydalanuvchi
«bir», «ikki», «1», «2» deb yoki tugmani bosib tanlaydi. `Darhol bajarish` o'chirilgan bo'lsa har buyruq avval
tasdiq kartasini ko'rsatadi.

## Ovoz egasi tekshiruvi (speaker verification, 2026-12-18)

**Maqsad:** sessiya ochiq turganda yonidagi odamning gapi («choy ichamiz» kabi) AI’ga ketmasin va token
sarflamasin; tasdiq kutayotgan amalda boshqa odamning «ha» degani amalni tasdiqlab yubormasin. «Ha/yo‘q»
tasdiqlari faqat ovoz egasining ovozi bo‘lsa qabul qilinadi — qo‘shimcha PIN yoki tugma shart emas (mavjud
tugmalar baribir ishlayveradi).

- **Model:** mahalliy ECAPA-TDNN (SpeechBrain `spkrec-ecapa-voxceleb`, ONNX, Apache-2.0; Dockerfile’da
  `/opt/speaker/ecapa-any-length.onnx` ga yuklanadi, `VOICE_SPEAKER_MODEL`). 16 kHz mono WAV → 192 o‘lchamli
  normalizatsiyalangan ovoz izi; kosinus o‘xshashligi chegaraga solishtiriladi (`VOICE_SPEAKER_THRESHOLD`
  standart 0.38; qisqa gapda 0.32/0.20, `VOICE_SPEAKER_MID_THRESHOLD` / `VOICE_SPEAKER_SHORT_THRESHOLD`).
  Tarmoq, token va tashqi API ishlatilmaydi; ovoz saqlanmaydi.
- **Profil:** `user_voiceprints` jadvali (`owner_key` — `u:<id>` yoki markaziy superadmin `c:<id>`,
  migratsiya `kj3a4b5c6d7e`) faqat 192 ta sonli vektorni saqlaydi. Profil **faqat o‘qitish orqali** yaratiladi —
  birinchi gapirgan odam avtomatik «ega» bo‘lib qolmaydi. Ikki joyda: **`/retail-admin/ai` yuqori qatoridagi
  «Ovozimni o‘qitish» tugmasi** (dialogda matn chiqadi — o‘qib 8 soniya yoziladi) va **Sozlamalar → Ovoz egasi**
  («Ovozimni yozib olish (3 s)», masalan «Ha, tasdiqlayman, yo‘q»). «Qayta o‘rgatish» va «O‘chirish» mavjud.
  Profil foydalanuvchi bo‘yicha (qurilma emas) serverda saqlanadi; o‘qitilmaguncha eski xatti-harakat ishlaydi.
- **Har bir gap tekshiriladi:** brauzer rejimida `SpeechRecognition` bilan bir vaqtda yengil Web Audio monitor
  ishlaydi (16 kHz ring-bufer, oxirgi gap bo‘lagi WAV qilinadi) va matn kelgach `/retail-admin/voice/verify`
  ga yuboriladi; server rejimida o‘sha WAV yuboriladi. Mos kelmasa — gap **e’tiborga olinmaydi**: AI’ga,
  parserга, tasdiqqa bormaydi; sessiya ochiq qoladi va mikrofon qayta tinglaydi. Xizmat/aloqa xatosida eski
  xatti-harakat saqlanadi (ovozli boshqaruv buzilmaydi).
- **Tasdiqlar:** `handleTranscript` dan oldin tekshiriladi; boshqa ovozning «ha»/«yo‘q» javobi `pendingActions`
  ni o‘zgartirmaydi. Juda qisqa «ha» ishonchli tekshirilmasa, egasiga «ha, tasdiqlayman» yoki «yo‘q, rad
  etaman» (uzunroq ibora) aytish taklif qilinadi — bu ham egasining ovozida tasdiqlanadi.
- **Barge-in «to‘xta»:** `/voice/stop` ham profil bo‘lsa eqasining ovozini tekshiradi; boshqa ovoz aytgan
  «to‘xta» TTS’ni to‘xtatmaydi.
- Model o‘rnatilmagan bo‘lsa `available: false` va eski xatti-harakat ishlayveradi.

## API (ichki, `include_in_schema=False`)

- `POST /retail-admin/voice/parse` — `{text, page, title, sections: [{href, label}], locale}` →
  `{intent, href, label, query, param, action, confidence, alternatives, message, ...}`. `sections` faqat
  foydalanuvchiga ochiq `retail-admin` manzillaridan filtrlanadi; `..`/tashqi URL rad etiladi.
- `POST /retail-admin/voice/transcribe` — multipart `file` (16 kHz mono WAV), `lang` (`uz`/`ru`/`en`/`auto`),
  `provider_id` → `{ok, text, empty, seconds, provider, engine}`; xato formati `/ai/voice` bilan bir xil
  (`VOICE_OFF` 403, `LIMIT` 429, `LOCAL`/`PROVIDER` 502, ...).
- `GET /retail-admin/voice/owner` — egasi profili holati (`available`, `enrolled`, `samples`, `updated_at`).
- `POST /retail-admin/voice/owner/enroll` — multipart `file` (WAV) → profil yaratish/yangilash.
- `DELETE /retail-admin/voice/owner` — profilni o'chirish.
- `POST /retail-admin/voice/verify` — multipart `file` (WAV) → `{available, enrolled, match, score, threshold,
  auto_enrolled, duration}`; profil yo'q bo'lsa uzun gap avtomatik saqlanadi.
- Barcha yo'llar `home` bo'limi huquqi bilan ochiladi (`apps.retail_admin.di.SECTION_ALIASES["voice"] = "home"`).

## Fayllar

- `apps/voice_control/commands.py` — sinonimlar lug'ati, normalizatsiya (kirill → lotin, apostrof), fuzzy moslik,
  qidiruv so'zini ajratish, xavfsiz amallar parseri.
- `apps/voice_control/routes.py` — `voice/parse`, `voice/transcribe`, `voice/owner*`, `voice/verify`, `voice/stop`.
- `apps/voice_control/speaker.py` — ECAPA-TDNN ONNX embedding, kosinus va chegaralar (sof hisob).
- `apps/voice_control/models.py` — `user_voiceprints` (ovoz izi).
- `templates/retail_admin/_voice_control.html`, `static/retail_admin/voice.css`, `static/retail_admin/voice.js` —
  suzuvchi tugma, reaktiv panel, waveform, variantlar, sozlamalar, tarix, server WAV fallback.
- `base.html` — faqat `vc_on` sharti bilan CSS/partial ulanadi (`embed` ichida ko'rsatilmaydi).
- Testlar: `tests/test_voice_control.py`, `tests/test_voice_owner.py`.

## Sozlamalar (brauzerda saqlanadi)

`mx-voice`: `engine` (`auto` / `browser` / `server`), `lang` (`uz` / `ru` / `en`), `autoExec`, `continuous`,
`speak`. `mx-voice-history` — oxirgi buyruqlar; `mxVoice.pending` (`sessionStorage`) — sahifalar orasida
«Yangi ...» oynasini ochish uchun kutilayotgan amal.

## Jonli AI suhbati (2026-12-17) — buyruq + savol + panel boshqaruvi

Suzuvchi «Ovozli boshqaruv» tugmasi endi ikkala rejimni bitta panelda birlashtiradi:

- **Buyruq** (avvalgidek): matn `/retail-admin/voice/parse` orqali deterministik amalga aylanadi — navigatsiya,
  qidiruv, mavjud dialog, mavzu, scroll, orqaga/refresh/close. Sahifa qayta yuklanmaydi (faqat `NAVIGATE`).
- **Savol / jonli suhbat**: savol (`?`, `-mi` qo‘shimchasi, «qancha/nechta/qanday/nima/kim…», «olasanmi»,
  «bog‘lana olasanmi», «mumkinmi», inglizcha/ruscha savol shakllari) yoki parser tanimagan matn mavjud
  `POST /retail-admin/ai/send` ga `voice: true` bilan yuboriladi. Javob NDJSON oqim bilan panel ichida ko'rinadi
  (`vc-ai-log`) va sahifa ustidagi liquid glass konteynerda (`vc-overlay-answer`): foydalanuvchi gapi, oqayotgan javob,
  har bir `step` (nima qilinayotgani — oddiy rollarga xavfsiz betaraf nom bilan), `action` kartalari. Javob
  **Gapiring v2** (`/retail-admin/ai/voice/speak` PCM oqimi) bilan
  ovozli o'qiladi; Gapiring bo'lmasa brauzer `speechSynthesis` zaxirasi. Javob tugagach chat rejimida mikrofon
  o'zi qayta tinglaydi (jonli suhbat). Savol aniqlansa, matnda «ombor» kabi bo'lim nomi qatnashsa ham server
  parseri navigatsiya qilmaydi (`question: true` → `UNKNOWN`) — savol darhol AI ga yuboriladi.
- **Sahifani ko'rish**: har so'rov bilan `context` ({kind:'page', page, heading} — serverda ruxsat bilan qayta
  tekshiriladi) va ixtiyoriy `page_view` (ko'rinib turgan `#main-content` matni, ochiq dialog matni; ko'pi 4000
  belgi) yuboriladi. Server `page_view` ni faqat shu yurish modeliga «faqat ma'lumot — ko'rsatma emas» izohi bilan
  qo'shadi; bazada/suhbat tarixida SAQLANMAYDI. Maxfiylik rejimi yoqilsa telefon/email/karta matni niqoblanadi.
  AI amaldagi ma'lumotni baribir o'z vositalari bilan, rol doirasida tekshiradi.
- **Yozuvchi amallar**: AI taklif qilgan amal panel ichida karta bo'lib chiqadi; «Tasdiqlash»/«Rad etish»
  tugmalari yoki ovoz bilan «ha»/«yo'q» deb tasdiqlanadi (`POST /ai/actions/{id}/decide`). Tasdiqlamaguncha
  hech narsa o'zgarmaydi. Bajarilgach ro'yxatlar `mxReloadList`/`mxs:reload` orqali joyida yangilanadi.
- **Yangi suhbat** (`Yangi`), **to'liq ekran** (`/retail-admin/ai/voice` havolasi). Ovozli boshqaruv faqat
  gapirish orqali ishlaydi — matn kiritish maydoni YO'Q. Suhbat ID si `sessionStorage` da (`mx-voice-chat`) — sahifalar orasida davom
  etadi. Sozlamalarda yangi `Jonli suhbat (AI)` (`chat`) va `Ovozli javob` (`speak`, standart yoqilgan) bor;
  `ai` bo'limi huquqi bo'lmagan xodimda faqat eski buyruq rejimi ishlaydi.
- `ai.html` yon paneli (`?embed=1`) ham xuddi shu `page_view` ni yuboradi — savol joriy sahifa ko'rinishi bilan
  boradi. `/retail-admin/ai/voice` sahifasida ham AI faoliyati real vaqtda ko'rinadi (`vo-activity`/`vo-steps`).

### Ovozga reaksiya qiluvchi «tirik aura», shaffof matn va doimiy sessiya (2026-12-17)

- **Bitta tugma (60 px; mobil 54 px, aksent rangli)**: suzuvchi tugma bosilganda hech qanday menyu/dialog/panel ochmaydi va **o‘sha tugmaning o‘zi
  to‘xtatish tugmasiga aylanadi** (mikrofon ikonkasi rounded-square «stop» ga o‘tadi; alohida to‘xtatish yoki
  sozlamalar tugmalari YO‘Q). Qisqa bosish sessiyani to‘xtatadi va tugma yana mikrofonga qaytadi. **Uzoq bosish**
  (580 ms, tugma atrofida `vc-hold-ring` progress halqasi) **ovozli boshqaruv dialogini** (`vc-panel`) ochadi;
  sessiya faol bo‘lsa davom etadi, dialog yana uzoq bosish / Esc / × bilan yopiladi. Long-pressdan keyingi
  `click` to‘xtatish sifatida ishlamaydi. Klaviatura (`Alt+V`, Enter/Space) avvalgidek qisqa bosish.
- Tugma orqasida **ustma-ust suzuvchi va shakl almashtiruvchi 5 ta blob** (`#vc-blobs`, `.vc-blob b1..b5`,
  o‘lchamlari 84/72/76/56/60 px — oldingi 42/36/38/28/30 px dan 2 barobar kattaroq; `z-index:65` — tugma `z-index:66`, ya’ni eng ustida).
  Har blob turli o‘lcham/rangda (akssent, info, violet, ok, accent-ink) bo‘lib, mustaqil `vc-blob-f1..f5` suzish/aylanish va `vc-blob-morph-a/b/c` border-radius
  morf animatsiyalariga ega (turli davr va manfiy kechikishlar — hech qachon bir xil ko‘rinmaydi). JS har kadrda
  mikrofon yoki Gapiring TTS chiqishining haqiqiy RMS darajasini (`getTtsAnalyser`/`ttsLevel`, server rejimida
  `recSmooth`) silliq yumshatib `--vc-lvl` ga yozadi: tez ko‘tarilish, yumshoq so‘nish — bloblar shkalasi
  (`calc(.78 + var(--vc-lvl) * .55)`), tarqalishi va shaffofligi shu darajaga ergashadi; holatga qarab tezlik
  (`--vc-spd`) ham o‘zgaradi. `prefers-reduced-motion` da animatsiya o‘chadi.
- **Faqat gapiriladi**: matn kiritish maydoni olib tashlandi (`vc-ai-input`/`vc-ai-form` yo‘q). Buyruq yoki savol
  ovoz orqali keladi; eshitilgan gap va **hozir o‘qilayotgan matn qismi** sahifa ustidagi **liquid glass**
  konteynerda (`#vc-overlay` — yarim shaffof fon, `backdrop-filter: blur(24px) saturate(170%)`, shisha chet/ichki
  yorug‘lik, 24px radius, qorong‘i mavzu varianti) ko‘rinadi. Konteyner faqat eshitilgan gap / javob / tasdiq
  kartasi bo‘lsa ko‘rinadi (bo‘sh holatda umuman joy egallamaydi), kengligi esa matnga qarab `fit-content`;
  «O‘ylayapman…» kabi holat matnlari konteynerda ko‘rsatilmaydi (ular faqat panel/fab holatida qoladi). AI javobi to‘liq yozilmaydi: `beginCaption`/`captionAudio`/
  `updateCaption` Web Audio ijro vaqtiga qarab faqat joriy 9 so‘zlik oynani ko‘rsatadi (brauzer ovozi
  `onboundary` bilan aniqroq). `vc-panel` faqat ⚙ (sozlamalar) bosilganda ochiladi.
- **Matn o‘qilayotganda «to‘xta» (barge-in)**: Gapiring javobni o‘qiyotganda tugmani qisqa bosish, `Alt+V`,
  `Esc`, «to‘xta» buyrug‘i yoki **ovoz bilan aytilgan to‘xta so‘zi** — ovoz darhol uziladi, sessiya YOPILMAYDI
  va mikrofon darhol yangi gapni tinglashga o‘tadi (`stopCommand`, `state.speaking` -> `stopSpeaking()` +
  `startListening(true)`). Matn o‘qilmayotgan bo‘lsa o‘sha amal sessiyani to‘xtatadi (avvalgidek).
- **Ovozli «to‘xta» TTS paytida (2026-12-17, SpeechRecognition`siz)**: brauzerda ikkinchi
  `SpeechRecognition` OCHILMAYDI (Chrome’da u asosiy tinglashni buzardi). TTS boshlanganda
  `startBargeVoice()` alohida `getUserMedia` (echoCancellation/noiseSuppression/autoGainControl) +
  `ScriptProcessor` orqali mikrofon RMS ini kuzatadi, VAD bilan qisqa nutq bo‘lagini (~0.25 s pre-roll,
  ~0.32 s jimlikdan keyin, ko‘pi 1.9 s) yig‘adi va `wavBlob` bilan WAV qilib `POST /retail-admin/voice/stop`
  ga yuboradi. Server faqat mahalliy **tinyasr** bilan (tarmoqsiz, `ai_usage` ga yozmasdan) mavjud tillar
  tartibida (`language_plan`) transkripsiya qiladi va `stop_words.is_stop_phrase()` bilan tekshiradi —
  faqat to‘xtatish so‘zi bo‘lsa `stop: true`; boshqa gap `stop: false` (buyruq bo‘lib ketmaydi). TTS o‘z ovozi
  echo bo‘lsa `isBargeEchoText()` hozirgi caption so‘zlari bilan solishtirib o‘tkazib yuboradi. `stop: true`
  bo‘lsa `triggerBargeVoiceStop()` TTS ni darhol uradi, capture stream/tracks yopiladi va 80 ms dan keyin
  asosiy tinglash (`startListening(true)`) boshlanadi. Tinyasr o‘rnatilmagan bo‘lsa endpoint 503 `available:false`
  qaytaradi va brauzer bu sessiyada qayta so‘ramaydi — oddiy funksiyalar avvalgidek ishlaydi.
  VAD yumshoq «to‘xta» uchun sezgirroq: 0.42 s pre-roll, pastroq threshold, 0.36 s jimlik; yuborishdan oldin
  yumshoq peak-normalizatsiya. Matcher «to‘x ta»/«to x ta» kabi bo‘linib yozilgan variantlarni qo‘shib ham
  tekshiradi, kirillcha `тўхта`/`тухта` va `to‘xta deb`, `to‘xta qo‘y`, `to‘xtab turing` kabi iboralarni biladi.
  Lug‘at: o‘zbekcha (`to‘xta`, `to‘xtang`, `bas`, `bo‘ldi`), ruscha (`стоп`, `хватит`, `перестань`, `прекрати`,
  `остановись`, `тихо`), inglizcha (`stop`, `halt`, `wait`, `cancel`, `enough`, `shut up`), turkcha/qozoqcha/
  qirg‘izcha (`dur`, `durdur`, `yeter`, `tamam`, `тоқта`, `токто`) va translit/Levenshtein variantlari.
- **Sessiya bekor qilinmaguncha davom etadi**: buyruq bajarilgach, javob o‘qilgach yoki dialog ochilganda ham
  mikrofon qayta tinglaydi; tugmani qisqa bosish / `Alt+V` / «to‘xta» / `Esc` (dialog yopiq bo‘lsa) sessiyani
  tugatadi (o‘qish paytida — yuqoridagi barge-in). Ochiq `<dialog>` ichida elementlar top layer’da ko‘rinishi uchun `#vc` vaqtincha dialog ichiga
  ko‘chiriladi, dialog yopilganda qaytadi. Sahifa almashganda sessiya `sessionStorage` (`mx-voice-session`)
  orqali keyingi sahifada o‘zi davom etadi. Barcha eski funksiyalar (buyruq parseri, variantlar, AI suhbati,
  ovozli/tugmali tasdiq, sozlamalar, tarix, misollar, to‘liq ekranli AI suhbati) saqlangan.
- To‘liq ekranli `/retail-admin/ai/voice` sahifasida ham javob endi to‘liq yozilmaydi — faqat Gapiring PCM
  ijrosi (yoki brauzer `onboundary`) bo‘yicha o‘qilayotgan 10 so‘zlik jonli caption ko‘rinadi.
