# Deploy — Dokploy + Railpack

Ilova GitHub Actions'da Docker image sifatida yig'ilib serverga yuboriladi (pastda);
Railpack yo'li zaxira sifatida qoladi. Konteyner `python app.py` bilan ishga tushadi. Bu hujjat deploy'ga tegishli sozlamalar va
"nega shunday" larni yig'adi. Dokploy/Traefik sozlamalari bu yerda emas.

## GitHub Actions orqali deploy (tavsiya etilgan yo'l)

Provayder tarmog'i Docker Hub (CloudFront), ghcr.io va apt mirror'lariga
sekin/yopiq bo'lgani uchun build **serverda emas, GitHub'da** qilinadi:

```
git push (main yoki new)
  → GitHub Actions: Dockerfile bo'yicha image yig'adi (python:3.10-slim, uv, pg_dump 18)
  → docker save | ssh | docker load — image serverga SSH orqali boradi
  → serverdagi lokal registry (127.0.0.1:5000) ga push: 127.0.0.1:5000/tezsavdo-backend:latest
  → Dokploy webhook → Dokploy o'zi deploy qiladi (docker pull lokal registry'dan, internetsiz)
  → https://market.mxsoft.uz/retail-admin/login 200 tekshiruvi
```

Lokal registry (`registry:2`, konteyner `tezsavdo-registry`, faqat 127.0.0.1:5000,
ma'lumot `tezsavdo-registry-data` volume'da) workflow tomonidan o'zi ko'tariladi —
Dokploy "Docker image" turidagi ilova uchun `docker pull` qiladi, u internetga
chiqmasdan shu yerdan oladi. Webhook secret'i bo'lmasa workflow swarm servisini
to'g'ridan-to'g'ri yangilaydi.

Serverdan tashqi tarmoqqa hech qanday so'rov bo'lmaydi; deploy 1–2 daqiqa.
Fayllar: `Dockerfile`, `.dockerignore`, `.github/workflows/deploy.yml`.

**Bir martalik sozlash**

1. Serverda (bajarilgan, 2026-09-09): `ubuntu` foydalanuvchisi `docker`
   guruhida, `~/.ssh/authorized_keys` da deploy kaliti
   (`github-actions-tezsavdo-deploy`). Maxfiy kalit ishlab chiquvchi
   kompyuterida: `~/.ssh/tezsavdo_deploy`.
2. GitHub → repo → Settings → Secrets and variables → Actions → New secret:

   | Secret | Qiymat |
   |---|---|
   | `SERVER_HOST` | `95.182.117.242` |
   | `SERVER_USER` | `ubuntu` |
   | `SERVER_SSH_KEY` | `~/.ssh/tezsavdo_deploy` faylining TO'LIQ matni (`-----BEGIN OPENSSH PRIVATE KEY-----` dan oxirigacha) |
   | `DOKPLOY_WEBHOOK_URL` | Dokploy → ilova → Deployments → Webhook URL (o'rnatilgan) |
   | `SERVICE_NAME` | (ixtiyoriy) webhook bo'lmasa: swarm servisi, standart `mx-sell-mx-sell-backend-n6vt8r` |

3. Dokploy'da ilova: Provider/Build type → **Docker image**, image nomi
   `127.0.0.1:5000/tezsavdo-backend:latest`, registry login bo'sh. Shundan
   keyin Dokploy build qilmaydi; har deploy (webhook yoki "Deploy" tugmasi)
   lokal registry'dan pull qilib konteynerni qayta ko'taradi. Env:

   ```
   CONTROL_DATABASE_URL=postgresql+asyncpg://postgres:toor@95.182.117.242:5433/MXMarket
   DEFAULT_TENANT_ID=17
   REDIS_URL=redis://:<parol>@data-base-mxsale-a1noot:6379/0
   TZ=<+05>-5   # ixtiyoriy: ilova o'zi APP_TIMEZONE (sukut Asia/Tashkent) ni o'rnatadi — datetime.now() va Postgres now() shu zonada (config/timezone.py)
   ```

4. Birinchi deploy: GitHub → Actions → "Deploy to server" → Run workflow
   (yoki oddiy push). Secrets bo'lmasa workflow faqat image yig'ib
   tekshiradi, serverga yubormaydi.

Yangi deploy'lar Dokploy orqali (webhook); env, domen, Traefik sozlamalari
Dokploy'da qoladi. Eski image'lardan oxirgi 5 tasi serverda qoladi (orqaga qaytish:
`docker service update --image tezsavdo-backend:<eski sha> --resolve-image never <servis>`).

## Joriy server (2026-09-25): market.mxsoft.uz — Dokploy, Postgres va Redis bitta hostda

Ilova, Postgres (`:5432`) va Redis (`:5434`) `market.mxsoft.uz` (95.211.44.115) da; Dokploy `:3000`,
webhook `http://market.mxsoft.uz:3000/api/deploy/<token>` (format pastdagi bilan bir xil). MinIO
(tovar rasmlari, desktop relizlari, baza nusxalari) boshqa hostda — unga yetib bo'lmasa ham ilova
ko'tariladi (yuqoridagi `MINIO_*` chegaralari). Dokploy'da domen «Container Port» `.env` dagi
`PORT` bilan bir xil bo'lsin (Dockerfile `EXPOSE 8002`, `.env` da boshqa bo'lsa o'shani yozing).

## Domenlar va ommaviy landing

Bitta ilovaga bir necha domen ulangan — hammasi shu servisga keladi, admin panel, API, kassa va 1C yo'llari
har domenda bir xil ishlaydi. Domenga faqat bosh sahifa (`GET /`) qaraydi (`apps/landing.py`):

| Domen | Bosh sahifa |
|---|---|
| `market.mxsoft.uz`, `tezsavdo.uz` va boshqa har qanday domen / IP | TezSavdo — `templates/landing.html` |
| `mxfood.uz`, `www.mxfood.uz` | MX Food (restoran / oshxona) — `templates/landing_food.html` |
| `fit.mxsoft.uz`, `www.fit.mxsoft.uz` | MX Fit (fitnes zal) — `templates/landing_fit.html` |

- Domen `Host` dan va proksi qo'ygan `X-Forwarded-Host` dan o'qiladi; port, `www.` va harf kattaligi hisobga
  olinmaydi. Traefik (Dokploy) `Host` ni o'zgartirmaydi — qo'shimcha sozlama kerak emas.
- Yangi domen Dokploy'da ulansa — o'zi TezSavdo sahifasini oladi. Sahifani boshqa domenda ham ko'rsatish:
  `.env` da `LANDING_FOOD_HOSTS=mxfood.uz,boshqa-domen.uz` yoki `LANDING_FIT_HOSTS=fit.mxsoft.uz,boshqa-domen.uz`
  (vergul bilan, `www.` yozilmaydi; berilmasa `mxfood.uz` / `fit.mxsoft.uz`). `off` — o'sha sahifa o'chadi.
  Bitta domen ikkala ro'yxatda bo'lsa — MX Food sahifasi ustun turadi.
- **Yangi domen 404 qaytarsa** — bu ilova emas, Dokploy/Traefik: sertifikat `CN=TRAEFIK DEFAULT CERT` bo'lsa,
  domen routeri qo'shilmagan (`Domains → Add Domain`, port `8002`, HTTPS). Kod tomonda domen cheklovi yo'q —
  ilova har qanday `Host` da `/` ni 200 qaytaradi.
- Ikkala sahifa ham statik HTML (uch tilda, kun / tun mavzusi), shriftlar `/static/fonts` dan — tashqi manba yo'q.
  Fayl o'zgarsa qayta ishga tushirmasdan yangilanadi (`mtime` bo'yicha kesh).
- Server oldida bosh sahifani keshlaydigan qatlam (CDN) qo'yilsa — kesh domen bo'yicha ajratilsin.
- Kirish (cookie) har domenda alohida: `mxfood.uz` da kirgan foydalanuvchi `market.mxsoft.uz` da qayta kiradi.

Tekshirish: `curl -s https://mxfood.uz/ | grep -o '<title>[^<]*'` → «MX Food — …»; `fit.mxsoft.uz` da
«MX Fit — …»; `market.mxsoft.uz` va `tezsavdo.uz` da «TezSavdo — …». Testlar: `tests/test_landing.py` (baza kerak emas).

### SEO (qidiruv tizimlari)

Kod: `apps/landing_seo.py`. Sahifa matni brauzerda emas, serverda tayyorlanadi — qidiruv tizimi skriptni kutmaydi.

| Narsa | Qanday |
|---|---|
| Tillar | Har til o'z manzilida: `/` o'zbekcha, `/ru`, `/en` (`/uz` → `/` ga 301). Matn sahifaning o'z lug'atidan olinadi |
| `<head>` | Sarlavha, tavsif, `canonical`, `hreflang` (uz / ru / en / x-default), Open Graph va Twitter kartasi (til bo'yicha rasm), ikonkalar, shrift `preload` |
| Tuzilgan ma'lumot | JSON-LD: `Organization`, `WebSite` (sayt nomi), `WebPage`, `FAQPage` — savol-javoblar sahifada ko'rinib turganining o'zi |
| `robots.txt` | Qoidalar avvalgidek, oxirida `Sitemap:` — shu sahifaning asosiy manzilidagi xarita |
| `sitemap.xml` | Uch til manzili, har birida `hreflang` havolalari |
| Asosiy manzil | TezSavdo — `https://tezsavdo.uz` (`LANDING_SELL_URL`), MX Food — `https://mxfood.uz` (`LANDING_FOOD_URL`). `market.mxsoft.uz` o'sha sahifani ko'rsatadi, lekin `canonical` bilan `tezsavdo.uz` ga ishora qiladi — qidiruvda bitta manzil chiqadi |
| Rasm va ikonkalar | `static/landing/` — `<kalit>-og-<til>.jpg` (1200×630), `<kalit>.svg`, `-48/-180/-192/-512.png` |

Manzillar (`canonical`, `og:url`, xarita) so'rov domenidan emas, yuqoridagi sozlamadan yig'iladi — soxta `Host` bilan
kelgan so'rov sahifaga begona manzil yoza olmaydi.

**Egasi bir marta qiladigan ishlar** (koddan qilib bo'lmaydi):

1. Google Search Console va Yandex Webmaster'da `tezsavdo.uz` va `mxfood.uz` ni qo'shing. Tasdiqlashning uch yo'li:
   - **fayl** (eng oson): qidiruv tizimi bergan `google….html` / `yandex_….html` faylini `static/verify/` ga qo'yib push
     qiling — u sayt ildizidan (`https://<domen>/google….html`), hamma domenda ochiladi. Qo'yilgan fayllar — `static/verify/` papkasining
     o'zida (2026-11-19: Google'niki bitta, Yandex'niki uchta — Yandex har domenga alohida fayl beradi). Papkaga
     istalgancha fayl qo'yiladi — har biri hamma domenda ochiladi, qaysi domenga berilgani muhim emas. Fayllar
     o'chirilmasin — qidiruv tizimi vaqti-vaqti bilan qayta tekshiradi;
   - **meta teg**: kodni `.env` ga yozing — `SEO_GOOGLE_VERIFICATION=…`, `SEO_YANDEX_VERIFICATION=…`
     (`SEO_BING_VERIFICATION` ham bor; bir nechta kod — vergul bilan). Teg hamma domenning bosh sahifasiga chiqadi;
   - **DNS yozuvi** — kodga bog'liq emas.
2. Ikkalasida `https://tezsavdo.uz/sitemap.xml` va `https://mxfood.uz/sitemap.xml` ni yuboring.
3. `www.tezsavdo.uz` va `www.mxfood.uz` HTTPS'da ochilmayapti (2026-11-19): Dokploy'da shu domenlarni ham qo'shing
   (sertifikat olinadi) yoki DNS'dan olib tashlang — ochilmaydigan manzil qidiruvda xato bo'lib ko'rinadi.

Matnni o'zgartirish: sarlavha va tavsif — sahifa skriptidagi `var meta` / `var META` (uch til; sarlavha 60 belgigacha,
tavsif 110–165), qolgan matn — `data-i18n` kaliti va lug'at. Ulashish rasmidagi matn sahifa sarlavhasidan olingan —
sarlavha o'zgarsa rasmlar qayta chizilishi kerak. Rasm va ikonka nomlari `apps/landing_seo.py` dagi `Site.key` dan.

## Avvalgi server (83.149.105.190): Dokploy o'zi build qiladi, avto-deploy webhook orqali

Yevropa serverida tarmoq muammosi yo'q — Dokploy repo'ni o'zi tortib build
qiladi (Dockerfile/Railpack), yuqoridagi image-yuborish yo'li shart emas.
Avtomatik deploy uchun GitHub har push'da Dokploy webhook'ini chaqirishi kerak:

```
git push (branch: new)
  → GitHub repo webhook (push, application/json)
  → http://83.149.105.190:3000/api/deploy/<token>   (Dokploy → ilova → Deployments → Webhook URL)
  → Dokploy: body.ref == refs/heads/<ilova branch'i> bo'lsa build + deploy
```

**Sozlash (bir marta):** GitHub → repo → Settings → Webhooks → Add webhook:
Payload URL = Dokploy ko'rsatgan Webhook URL, Content type = `application/json`,
Secret bo'sh, «Just the push event», Active. Dokploy ilovasida «Auto Deploy»
yoqiq bo'lsin va branch `new` bo'lsin.

Dokploy GitHub-manbali ilovada webhook **GitHub push formatini** kutadi:
bo'sh POST yoki `ref` siz so'rov `301 {"message":"Branch Not Match"}` qaytaradi
(deploy bo'lmaydi); `{"ref":"refs/heads/new"}` bilan `200 Application deployed
successfully`. Shuning uchun workflow'dagi webhook chaqiruvi ham shu formatda
(`.github/workflows/deploy.yml`, "Deploy" qadami). Qo'lda tekshirish:

```bash
curl -X POST -H "Content-Type: application/json" -d '{"ref":"refs/heads/new"}' <WEBHOOK_URL>
```

Push'dan keyin GitHub → Settings → Webhooks → Recent Deliveries'da javob 200
bo'lishi kerak; Dokploy → ilova → Deployments'da yangi qator paydo bo'ladi.
GitHub Actions workflow bu serverga tegmaydi (SSH/registry secrets eski
serverniki; `DEPLOY_ENABLED` variable yo'q — push'da faqat image yig'ib tekshiradi).

## Startup nimani kutadi, nimani kutmaydi

Konteyner ko'tarilganda `app.py` (lifespan) ketma-ket:

1. bazaga ulanadi, Alembic migratsiyalarini qo'llaydi, indekslarni ta'minlaydi;
2. Firebase, Redis (yo'q bo'lsa kesh o'chadi, ilova ishlayveradi);
3. **PostgreSQL mijoz asboblari** — faqat bor-yo'qligini tekshiradi, o'rnatmaydi, kutmaydi (pastda);
4. 1C sync worker.

Hech qaysi bosqich tashqi tarmoqqa bog'liq holda ilovani ushlab turmaydi.
Deploy'dan keyin ilova bir necha soniyada javob beradi.

## Ishlash rejimi va chegaralar (tezlik, katta ma'lumot)

`python app.py` endi prod rejimida ishlaydi: **reload yo'q** (fayl kuzatuvchisi yo'q),
uvloop + httptools (o'rnatilgan), javoblar gzip bilan (1 KB dan katta JSON/HTML;
fayl yuklab olish yo'llari va `Range` so'rovlari siqilmaydi). Loop'ni bloklaydigan
ishlar alohida oqimda: psutil o'lchovlari (`/system-monitor`), MXIK Excel import
(openpyxl), parol hash/tekshiruv (argon2), Firebase push yuborish.

| Env | Standart | Ma'nosi |
|---|---|---|
| `UVICORN_RELOAD` | `0` | `1` — dev rejimi (avto-reload, bitta jarayon) |
| `WEB_CONCURRENCY` | `1` | worker jarayonlari soni. `>1` qo'yishdan oldin: C2 jonli kuzatuv (`managers/c2_manager.py`, xotirada websocket ro'yxati) va Activity JSON fayl ombori bitta jarayonga mo'ljallangan — ular Redis/qulfga ko'chirilgach oshiriladi. Ko'p jarayonda tenant pool'lari o'zi kichrayadi (3+5) — Postgres `max_connections` (100) ga sig'sin |
| `DB_STATEMENT_TIMEOUT_MS` | `60000` | bitta SQL bayonoti uchun eng ko'p vaqt; osilgan/og'ir so'rov 60 s dan keyin bekor bo'ladi, ulanish bo'shaydi. `0` — chegarasiz. Indeks qurish, migratsiya, kompaniya/filial tozalash va nusxadan tiklash o'z ulanishida `0` qiladi |
| `API_MAX_PAGE` | `5000` | ro'yxat endpointlari `limit` uchun shift (katta son rad etilmaydi, jimgina shu chegaraga tushiriladi). Ilgari chegarasiz bo'lgan ro'yxatlar (bildirishnomalar, ish sessiyalari, GPS tarixi) endi `skip`/`limit` oladi: standart 1000 / 5000 / 20000 |
| `TENANT_POOL_SIZE` / `TENANT_POOL_OVERFLOW` | `5` / `10` (1 worker) | har tenant bazasi uchun ulanishlar pool'i |
| `ONEC_SYNC_TENANT_CONCURRENCY` | `4` | 1C navbati worker'i bir vaqtda nechta kompaniyani yuboradi (bitta sekin 1C boshqalarni kutdirmaydi) |
| `MINIO_CONNECT_TIMEOUT_S` / `MINIO_READ_TIMEOUT_S` / `MINIO_RETRIES` | `5` / `120` / `1` | MinIO (tovar rasmlari, desktop relizlari, baza nusxalari) HTTP chegaralari. minio kutubxonasining standarti 5 daqiqa × 5 urinish edi — MinIO'ga yetib bo'lmagan serverda bu so'rovlar 25 daqiqagacha osilardi (Traefik 502) |
| `TINYASR_MODEL_DIR` | `/opt/tinyasr` | mahalliy ovoz tanish (MX Agent «ovozli savol») fayllari: `libtinyasr_ffi.so`, model `*.tzf`, `silero_vad.onnx`. Image'da Dockerfile `asr` bosqichi tayyorlaydi — qo'lda aralashuv kerak emas |
| `TINYASR_LIB` / `TINYASR_ASR` / `TINYASR_VAD` | bo'sh | kutubxona / model / VAD fayli yo'li (odatda kerak emas — papkadan topiladi) |
| `TINYASR_LANGS` | `uz-Latn` | model tili (bir nechta: `uz-Latn,uz-Latin-Russian` — sekinroq). `uz-Cyrl` — kirill |
| `TINYASR_BEAM` | `4` | beam kengligi; `1` — eng tez, sifat biroz past |
| `TINYASR_THREADS` | `0` | model iplari (0 — chaqiruvchi ipning o'zi). Kichik serverda 0/1 — qolgan so'rovlar uchun yadro qoladi |
| `TINYASR_WORKERS` | 2–3 (CPU bo'yicha) | parallel tanish oqimlari; `shim.c` har bir ipga alohida model nusxasini yuklaydi (model ~46 MB dan; 1 qo'yilsa bitta navbat) |

Boshqa ichki himoyalar: kassa sotuvi/qaytarish/bekor qilishda qoldiq qatorlari
`product_id` tartibida qulflanadi (ikki kassa bir xil tovarlarni teskari tartibda
sotsa deadlock bo'lmaydi); 1C hujjatlari (`_shift_stock`) ham qatorni `FOR UPDATE`
bilan oladi — kassa bilan bir vaqtda kelganda o'zgarish yo'qolmaydi; fon vazifalari
(`config/tasks.spawn`) GC yig'ib ketmasligi uchun havolasi saqlanadi; MXIK indeks
qurish va o'rganish `pg_try_advisory_lock` bilan — bir vaqtda bitta jarayon.
Yangi indekslar (`locations(user_id, created_at)`, `working_sessions(user_id, session)`,
`notifications(company_id|user_1c_id, created_at)`) `SCALE_INDEXES` orqali startda
fon rejimida, `CONCURRENTLY` quriladi.

## Mahalliy o‘zbekcha matn → ovoz (Gapiring v2) — image ichida

MX Agent’ning ovozli suhbati (`/retail-admin/ai/voice`) o‘zbekcha javobni mahalliy **Gapiring Large v2** (int8,
346 MB) bilan o‘qiydi (`apps/ai_chat/gapiring_tts.py`, `POST /retail-admin/ai/voice/speak`). `gapiring>=0.2.1`
`pyproject.toml`/`uv.lock` da; Dockerfile `uv sync` dan keyin modelni `.venv/bin/python -c "from gapiring import
fetch; fetch('large', 'int8')"` bilan `HF_HOME=/opt/gapiring` ga yuklaydi. Yuklab bo‘lmasa build yiqilmaydi —
sahifa brauzer `SpeechSynthesis` ovoziga qaytadi. Model fayllari CC BY 4.0 (Gapiring by Gapi, Kyutai Pocket TTS
asosida), kod MIT. `app.py` startup’da modelni fonda isitadi (`GAPIRING_WARMUP=0` — o‘chirish). Env:
`GAPIRING_MODEL` (standart `large`), `GAPIRING_PRECISION` (`int8`), `GAPIRING_VOICE` (`f1`/`m1`),
`GAPIRING_ROLE`, `GAPIRING_MANNER`, `GAPIRING_THREADS`, `GAPIRING_WORKERS` (parallel TTS oqimlari, standart 2–4),
`GAPIRING_PATH` (lokal papka); uzun matn uchun
`GAPIRING_LONG_ROLE` (`narrator`), `GAPIRING_LONG_MANNER` (`article`), `GAPIRING_LONG_CHARS` (standart 220).

## Mahalliy ovoz tanish (tinyasr) — image ichida

MX Agent'ning ovozli savoli serverning O'ZIDA taniladi (`docs/AI_CHAT.md`, «Mahalliy ovoz tanish»): Rust
kutubxonasi statik `.a` beradi, shuning uchun `scripts/tinyasr/shim.c` uni `ctypes` uchun umumiy kutubxonaga
o'raydi; model (o'zbek, ~37 MB) shu bosqichda yuklanadi.

- **Deploy BUZILMAYDI:** `build.sh` biror qadamda yiqilsa (tarmoq, cargo) 0 bilan chiqadi, `/opt/tinyasr`
  bo'sh qoladi va ilova avvalgidek bulutli provayderga murojaat qiladi. Log: `/tmp/tinyasr-build.log`.
- Image ~40 MB kattaroq, build ~1–3 daqiqa sekinroq (Rust bosqichi keshlanadi). Boshqa commit'ga o'tish —
  Dockerfile'dagi `REF` ni almashtirish.
- Litsenziya: tinyasr va model — **GPLv3** (`/opt/tinyasr/LICENSE`, `NOTICE`). Faqat server ichida ishlaydi;
  mijozga tarqatiladigan dasturlarga (kassa, MXManager, MXBridge) qo'shilmaydi.
- Mahalliy modelni o'chirish: `TINYASR_MODEL_DIR` bo'sh papkaga ko'rsatiladi yoki `ai_settings.voice.engine`
  `provider` bo'ladi — xatti-harakat avvalgi (bulutli) holatga qaytadi.
- **Railpack (zaxira) yo'li** Rust bosqichini bilmaydi — u yerda model yig'ilmaydi va ovoz avvalgidek bulutli
  provayderda ishlaydi (`nixpacks.toml` ga `rust` qo'shilmaguncha). Asosiy yo'l — Dockerfile.

## PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`)

> **GitHub Actions image'ida** `postgresql-client-18` o'rnatilgan — zaxira nusxa
> to'liq ishlaydi. Quyidagi "o'rnatilmaydi" qarori faqat Railpack yo'liga tegishli.

**Hozircha o'rnatilmaydi** (2026-09-08 qarori) — na build paytida, na
runtime'da. Ular faqat admin paneldagi **zaxira nusxa** uchun kerak
(`GET /api/v1/database/export`, `POST /api/v1/database/import`); ilova ularsiz
to'liq ishlaydi. Asbob topilmasa bu ikki endpoint tushunarli xato qaytaradi,
boshqa hech narsaga ta'sir qilmaydi. `GET /api/v1/database/tools` (SUPERADMIN)
asbob qayerda topilgani yoki topilmaganini ko'rsatadi.

Nega: serverdagi PostgreSQL 18, demak `pg_dump` ham 18 bo'lishi shart — bu
pgdg repozitoriysidan keladi. Provayder tarmog'i apt/pgdg mirror'lariga sekin.
Ilgari `config/database.py` import paytida `apt install` qilar edi: har
konteyner starti 10–20 daqiqa, ba'zan `Killed` bo'lib asbobsiz qolar edi.
Build paytida o'rnatish ham sinab ko'rildi (`scripts/pg_tools.sh`, ishlaydi),
lekin deploy'ni o'sha sekin tarmoqqa bog'lab qo'yadi — shuning uchun
hozircha o'chirilgan.

Keyinroq yoqish uchun (tarmoq tuzalganda), ikki yo'l:

1. **Build paytida** (tavsiya): loyiha ildiziga `railpack.json`:

   ```json
   {
     "$schema": "https://schema.railpack.com",
     "steps": {
       "build": {
         "commands": ["...", "bash /app/scripts/pg_tools.sh /app/pgtools"]
       }
     }
   }
   ```

   Skript pgdg dan `postgresql-client-18` olib, `pg_dump`/`pg_restore`/`psql`
   ni **o'z kutubxonalari bilan** `/app/pgtools/{bin,lib}` ga yig'adi (14 MB);
   runtime image'dagi paketlar ahamiyatsiz. Muvaffaqiyatsiz bo'lsa build
   yiqilmaydi. Umumiy muddat `PG_TOOLS_MAX_SECONDS` (standart 600 s).

2. **Runtime'da fonda**: Dokploy env'ga `PG_TOOLS_AUTO_INSTALL=1`. Asbob
   topilmasa o'sha skript fonda, past ustuvorlik bilan bir marta ishlaydi;
   ilova kutmaydi, o'rnatish ketayotganda export/import `503` + `Retry-After`.

Ilova asbobni tartib bilan qidiradi: `PG_TOOLS_DIR` (standart `/app/pgtools`)
→ `PATH` → `/usr/lib/postgresql/<eng yangi>/bin`; to'plamdan bo'lsa
`LD_LIBRARY_PATH` o'zi qo'shiladi. Boshqa env: `PG_CLIENT_VERSION` (standart 18).

`nixpacks.toml` dagi `aptPkgs` eski Nixpacks build turi uchun; Railpack uni
o'qimaydi.

## Bazalar (multi-tenant)

Ilova **markaziy baza** (`CONTROL_DATABASE_URL`) bilan ishga tushadi; har
kompaniyaning ma'lumotlari o'sha serverdagi `company_<id>_db` bazasida.
Startup'da hamma tenant bazalari tekshiriladi va Alembic migratsiya qilinadi.
Dokploy env:

```
CONTROL_DATABASE_URL=postgresql+asyncpg://postgres:toor@95.182.117.242:5433/MXMarket
DEFAULT_TENANT_ID=17          # tokensiz (ommaviy) so'rovlar va eski /admin uchun
```

`DATABASE_URL` berilsa va `CONTROL_DATABASE_URL` bo'lmasa — `DATABASE_URL`
markaziy baza sifatida ishlatiladi. Tafsilot va eski bazadan ko'chirish:
[MULTI_TENANT.md](MULTI_TENANT.md).

## Redis

`REDIS_URL` berilmasa ilova `localhost:6379` ga urinadi va "Redis init failed"
deb kesh/API-logsiz ishlayveradi. Dokploy'da Redis alohida servis bo'lsa, uning
servis nomi va paroli bilan `REDIS_URL=redis://:<parol>@<servis-nomi>:6379/0`
ko'rinishida beriladi.

## Tarmoq

Build ghcr.io (Railpack image'lari), PyPI (uv) va apt mirror'lariga chiqadi.
Provayder tarmog'i sekin bo'lsa deploy cho'ziladi yoki TLS timeout bilan
yiqiladi — bu ilova xatosi emas, "Redeploy" qayta uriniladi. Ilova ishga
tushishi endi bu tarmoqqa bog'liq emas.
