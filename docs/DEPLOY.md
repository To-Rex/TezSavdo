# Deploy — Dokploy + Railpack

Ilova Dokploy'da Railpack build turi bilan yig'iladi (`railpack.json`), konteyner
`python app.py` bilan ishga tushadi. Bu hujjat deploy'ga tegishli sozlamalar va
"nega shunday" larni yig'adi. Dokploy/Traefik sozlamalari bu yerda emas.

## Startup nimani kutadi, nimani kutmaydi

Konteyner ko'tarilganda `app.py` (lifespan) ketma-ket:

1. bazaga ulanadi, Alembic migratsiyalarini qo'llaydi, indekslarni ta'minlaydi;
2. AppStore admin, Firebase, Redis (yo'q bo'lsa kesh o'chadi, ilova ishlayveradi);
3. **PostgreSQL mijoz asboblari** — faqat bor-yo'qligini tekshiradi, o'rnatmaydi, kutmaydi (pastda);
4. 1C sync worker.

Hech qaysi bosqich tashqi tarmoqqa bog'liq holda ilovani ushlab turmaydi.
Deploy'dan keyin ilova bir necha soniyada javob beradi.

## PostgreSQL mijoz asboblari (`pg_dump`, `pg_restore`)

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
