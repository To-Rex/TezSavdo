# MXBridge

Zaldagi yuz terminali (Hikvision) bilan TezSavdo backend orasidagi ko'prik.
Fonda Windows xizmati bo'lib ishlaydi; boshqaruv oynasi xizmatga ulanadi.

## Bitta nusxa — asosiy qoida

Ko'prikni faqat **bitta** jarayon yuritadi («dvigatel», `mxbridge/instance.py` — OS qulfi `mxbridge.lock`).

| Nima ishga tushdi | Natija |
|---|---|
| Xizmat ishlayapti, oyna ochildi | Oyna **xizmatga ulanadi** (ikkinchi ko'prik tug'ilmaydi). Oynani yopsangiz xizmat ishlashda davom etadi |
| Xizmat yo'q, oyna ochildi | Oyna o'zi dvigatel bo'ladi (yuqorida «Oyna rejimi» yozuvi). Oyna yopilsa ko'prik to'xtaydi |
| Oyna ochiq, keyin xizmat ishga tushdi | Xizmat oyna yopilguncha **kutadi**, keyin o'zi davom etadi |
| Tray | Dvigatel bo'lmasa o'zi bo'ladi, bo'lsa uning holatini ko'rsatadi; «Boshqaruv oynasi» alohida jarayonda ochiladi |

Panel manzili va tokeni `panel.json` da (sozlama papkasida). Sirlar DPAPI bilan **mashina darajasida**
shifrlanadi — xizmat (SYSTEM) ham, oyna (foydalanuvchi) ham o'qiy oladi, boshqa kompyuter — yo'q.

Reja va to'liq talablar: [`docs/FITNESS_FACE_TERMINAL.md`](../docs/FITNESS_FACE_TERMINAL.md)
(5-bo'lim — shu dastur).

## Nega alohida loyiha

Bu papka — backenddan **mustaqil Python loyihasi**. O'z `pyproject.toml`, o'z bog'liqliklari,
o'z testlari. Backend uni import qilmaydi, u ham backendni import qilmaydi: ikki tomon faqat
HTTP / WebSocket orqali gaplashadi.

Shu sabab:

- ildizdagi `uv sync` bu papkaga tegmaydi;
- `Dockerfile` va backend deploy'i o'zgarmaydi (`.github/workflows` da yo'l filtri bor);
- ko'prik uchun kerakli paketlar backend obraziga tushmaydi.

## Ishga tushirish (ishlab chiqish)

```bash
cd bridge
uv sync --extra dev --extra desktop
uv run python -m mxbridge                   # desktop oyna (dastur oynasi) — asosiy rejim
uv run python -m mxbridge --ui              # brauzer paneli (oyna ishlamasa; imkoniyatlar bir xil)
uv run python -m mxbridge --check           # server va terminal aloqasini tekshirish
uv run pytest -q                            # testlar (tashqi tarmoqqa chiqmaydi)
```

**Argument berilmasa** — dastur oynasi ochiladi (`.exe` ni bosish bilan bir xil). Oyna
`pywebview` orqali OS'ning o'z veb-hovuzasida chiziladi: Windows'da **WebView2** (Edge,
Windows 10/11 da tayyor), macOS'da **WKWebView** — qo'shimcha brauzer o'rnatilmaydi.

## Birinchi o'rnatish — besh daqiqa

1. `MXBridge.exe` ni bosing (yoki `python -m mxbridge`) — **dastur oynasi** ochiladi.
   Oyna faqat shu kompyuterdan ko'rinadi va har ochilishda yangi token oladi.
2. **Terminal qo'shish**: terminalning IP manzili, logini va parolini kiriting → «Tekshirib qo'shish».
   Dastur qurilmani o'zi so'rab **seriya raqamini** yozib oladi. Parol faqat shu kompyuterda,
   DPAPI bilan shifrlangan holda qoladi — serverga **hech qachon** yuborilmaydi.
   SADP (tarmoq qidiruvi) ishlamasa ham bu yo'l ishlaydi — shuning uchun u asosiy yo'l.
3. Saytda `/retail-admin/fitness/terminals/pending` → shu **seriya raqamini** kiritib, kompaniyani
   tanlang → «Ro'yxatga qo'shish».
4. Ko'prik kartasida «Bog'lash». Kalitni ko'prik o'zi oladi (brauzerga chiqmaydi).
5. Saytda «Terminallar» → terminal «Sinash» → «Qayta sinxron». Tayyor.

Seriya raqami saytga kiritilmasa bog'lash **ataylab** rad etiladi: tasdiq kodi yo'q, shuning uchun
yagona ishonchli belgi — ko'prik aynan siz kiritgan qurilmani ko'rgan bo'lishi (Q12).

## Yig'ish va ishga tushirish (Windows)

```powershell
.\build.ps1                                 # dist\MXBridge.exe (uv sync + pyinstaller)
.\run.ps1                                   # dastur oynasi
.\run.ps1 -Mode check                       # server va terminal aloqasini tekshirish
.\build.ps1 -Clean                          # build\ va dist\ ni tozalab qayta yig'ish
.\run.cmd check                             # cmd.exe / ikki marta bosish uchun qisqa yo'l
```

`run.ps1 -Mode`: `window` (standart), `browser`, `tray`, `run`, `check`, `discover`, `version`,
`probe`, `events`, `install-service`, `remove-service`; qo'shimcha argumentlar `-Extra` bilan.

Qo'lda:

```bash
uv sync --extra all --extra windows          # pywebview + tray + pywin32
uv run --with pyinstaller pyinstaller mxbridge.spec
```

`MXBridge.exe` — **bitta fayl, desktop dastur**: bosilganda o'z oynasi ochiladi (konsol yo'q),
Dock/taskbar'da bitta ilova bo'lib turadi. Oyna Windows'ning **WebView2**sida chiziladi (Edge,
Windows 10/11 da tayyor) — alohida brauzer o'rnatilmaydi.

**Xizmat sifatida** (zaldagi kompyuter yonganda o'zi ishga tushsin, oynasiz):

```bash
MXBridge.exe --install-service      # administrator sifatida: o'rnatadi, avtomatik ishga tushadi, yiqilsa
                                    # Windows qayta ko'taradi; natija xabar oynasida ko'rinadi
MXBridge.exe --remove-service       # olib tashlash
MXBridge.exe --run                  # NSSM / systemd ishlatadigan yo'l
```

Xizmat menejeri dasturni `MXBridge.exe --service-host` bilan chaqiradi (argumentsiz `.exe` — oyna).
**Diqqat:** Windows qismi (`.exe`, xizmat, WebView2 oyna) macOS'da yig'ib bo'lmaydi va hali haqiqiy
Windows kompyuterda sinalmagan — birinchi o'rnatishda tekshiring: `--install-service`, «Xizmatlar»da
«MXBridge — Ishlamoqda», oynani ochganda yuqorida «Xizmat» yozuvi.

**Hodisa kodlarini tekshirish** (bir marta, haqiqiy terminalda):

```bash
MXBridge.exe --events 192.168.1.64 --login admin --password …
```

Xom hodisalarni (kod, xodim raqami, tasdiqlash usuli) va `mxbridge/codes.py` dagi ma'nosini ko'rsatadi.
«UNKNOWN» chiqqan kod bo'lsa — `codes.py` ga qo'shiladi (panel tarixi ham, serverga ketadigan tashrif ham
shu bitta jadvaldan).

`.exe` yangilanishi «Dastur yangilanishlari» orqali (`app=mxbridge`) — dastur o'zi tekshiradi.

## Terminal boshqaruvi

Panelda ham, saytda ham (`/retail-admin/fitness/terminals/access`) mavjud — haqiqiy
DS-K1T343EFWX V4.48.0 da sinalgan:

| Amal | Qanday |
|---|---|
| **Eshikni ochish** | Qabulxonadan turib, bir tugma (ISAPI `RemoteControl/door/1`, XML) |
| **Kirish · chiqish** | Terminal tarixi: kim, qachon, yuz/karta, o'tdi/rad etildi — har qatorda terminal olgan **surat** |
| **Notanishlar** | Ro'yxatga olinmagan yuz urinishlari — **suratli kartalar**, bosilsa kattalashadi (←/→, Esc) |
| **Odamlar** | Terminaldagi hamma odam — yuz rasmi, muddati, yuz / barmoq / karta, «sayt a'zosi» yoki «qo'lda qo'shilgan»; qidiruv |
| **Hafta jadvali** | Qaysi kun, qaysi soatda kirish mumkin (o'qish va yozish) |
| **Qurilma holati** | Model, proshivka, soat, odamlar soni, yuz kutubxonalari |
| **Qayta yuklash / soat** | Terminalni rebooting, soatni tenglashtirish |

`notSupport` qaytargan imkoniyatlar (yuz ball chegarasi, `Door/status`) panelda **ko'rsatilmaydi** —
soxta sozlama yozilmaydi.

## Tuzilma


| Papka | Nima qiladi |
|---|---|
| `mxbridge/config.py` | sozlamalar va ularni shifrlangan saqlash (Windows DPAPI) |
| `mxbridge/store.py` | mahalliy kichik baza: yetkazilmagan hodisalar navbati, oxirgi `serialNo` |
| `mxbridge/ws.py` | stdlib WebSocket mijozi (qo'shimcha paket yo'q) |
| `mxbridge/server.py` | backend bilan aloqa: ro'yxatga yozilish, ish kaliti, WSS, buyruqlar |
| `mxbridge/hikvision.py` | terminal drayveri (ISAPI): Digest, odam, rasm, hodisalar, eshik, jadval |
| `mxbridge/control.py` | eshik, holat, tarix, notanishlar, hafta jadvali (haqiqiy qurilmada sinalgan) |
| `mxbridge/driver.py` | drayver interfeysi — Hikvision birinchi, Dahua/ZKTeco keyin |
| `mxbridge/sync.py` | ishlarni bajarish: tartib, `rev`, qayta urinish |
| `mxbridge/events.py` | terminal hodisalari oqimi va uzilishga chidamli navbat |
| `mxbridge/discover.py` | terminalni tarmoqdan topish (SADP) va seriya raqamini parolsiz o'qish |
| `mxbridge/update.py` | «Dastur yangilanishlari» orqali yangilanish |
| `mxbridge/service.py` | Windows xizmati, sekinlashuvchi qayta ishga tushish |
| `mxbridge/desktop.py` | **desktop oyna** (`--desktop` / argumentsiz): `pywebview`, OS veb-hovuzasi |
| `mxbridge/ui.py` | panel: terminal qo'shish, holat, navbat, jurnal (oyna ichida ham shu) |
| `mxbridge/tray.py` | tray ikonkasi: holat, panel, jurnal, qayta ulanish |
| `mxbridge/__main__.py` | buyruq qatori: (bo'sh)=oyna, `--ui`, `--tray`, `--check`, `--run`, `--version` |

## Chegaralar (majburiy)

Docs 5-bo'lim, K1: jim turganda **CPU < 1 %**, **xotira < 60 MB**, diskka doimiy yozmaydi,
so'rab turish (polling) yo'q. Har o'zgarish shu o'lchov bilan tekshiriladi
(`tests/test_budget.py`).
