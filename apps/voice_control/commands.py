"""Ovozli buyruqlarni aniqlash — admin panel navigatsiyasi va xavfsiz amallar uchun deterministik parser.

Maqsad: tez, tushunarli va barqaror. Buyruq matni serverda emas, shu modulda (sof funksiya) tahlil qilinadi;
mijoz (brauzer) faqat qaytgan `intent` ni ruxsat etilgan DOM elementlari orqali bajaradi. Yangi yozuvchi yo'l
yo'q: parser hech qanday bazaga murojaat qilmaydi va mavjud bo'limlardan tashqariga chiqmaydi.

Qo'llab-quvvatlanadi:
  * NAVIGATE — ruxsat etilgan sahifaga o'tish (o'zbekcha, ruscha, inglizcha nomlar, imlo/fonetik xatolarga chidamli);
  * SEARCH — joriy yoki ko'rsatilgan bo'limda qidiruv (mahsulot, mijoz, sotuv raqami va h.k.);
  * OPEN_DIALOG — «Yangi tovar», «Yangi mijoz» kabi mavjud tugma/dialogni ochish (sahifa ochilgach ham);
  * THEME / SCROLL / BACK / REFRESH / CLOSE / STOP / HELP — panelning odatiy xavfsiz amallari;
  * — tanilmagan buyruq: UNKNOWN + yaqin variantlar (birining nomini aytsa — o'sha ochiladi).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Iterable, Optional

# Kirill → lotin (o'zbek va ruscha nutqni bir xil normallashtirish uchun)
_CYR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j", "з": "z",
    "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
    "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh",
    "ъ": "", "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya", "ў": "o", "қ": "q", "ғ": "g", "ҳ": "h",
}
_APOS = "'’‘`ʻʼʹ"

_NAV_STOP = {
    "och", "oching", "ochib", "ber", "bering", "menga", "bizga", "iltimos", "sahifa", "sahifasi", "sahifasini",
    "sahifaga", "bolim", "bolimi", "bolimini", "bolimiga", "ga", "gacha", "ot", "keling", "kerak", "kerakli",
    "korsat", "korsating", "korsatib", "kor", "korib", "ko", "qil", "qilib", "kerak", "bugungi", "bugun",
    "hozir", "hozirgi", "royxat", "royxati", "royxatini", "royxatiga", "royxatidan", "royxatlar", "list", "open", "goto", "go", "page", "show", "please", "need",
    "me", "today", "now", "to", "the", "otkroy", "otkryt", "stranicu", "pereydi", "pokaji", "открой",
    "страницу", "перейди", "покажи", "мне", "сегодня", "нужно", "список", "га", "саҳифа", "саҳифаси",
    "булим", "булими",
}
_QUERY_STOP = {
    "dan", "da", "dagi", "boyicha", "ichidan", "ichida", "uchun", "nomli", "deb", "haqida",
    "ni", "ning", "ga", "gacha", "larni", "larini", "lardan", "lar", "nomi", "ismli", "bilan",
    "va", "the", "of", "for", "in", "from", "by", "with", "po", "dlya", "na", "iz", "u", "i",
    "yoki", "ёки", "или",
}
_QUERY_SUFFIXES = ("larini", "lardan", "ning", "larni", "dagi", "dan", "ga", "da", "ni", "si", "sini")
_SEARCH_WORDS = {
    "qidir", "qidirish", "qidiring", "qidirib", "qidiruv", "izla", "izlash", "izlang", "izlab",
    "top", "toping", "topib", "topish", "search", "find", "lookup", "poisk", "naydi", "naydite",
    "poishchi", "искать", "найди", "найдите", "поиск", "поищи",
}
_THEME_WORDS = {"mavzu", "tema", "theme", "rejim", "mode", "тема", "режим"}
_DARK_WORDS = {"tungi", "tun", "qora", "qorongi", "qorong", "dark", "night", "темный", "темная", "темное", "ночной"}
_LIGHT_WORDS = {"kunduzgi", "kun", "yorug", "yorug", "light", "day", "светлый", "светлая", "дневной"}
_SCROLL_TOP = {"yuqori", "yuqoriga", "tepa", "tepaga", "boshiga", "bosh", "up", "верх", "наверх", "вверх"}
_SCROLL_BOTTOM = {"past", "pastga", "quyi", "quyiga", "oxiri", "oxiriga", "down", "bottom", "вниз", "низ", "донизу"}
_SEARCHABLE_HREFS = {
    "/retail-admin/products", "/retail-admin/customers", "/retail-admin/sales", "/retail-admin/returns",
    "/retail-admin/warehouses", "/retail-admin/promotions", "/retail-admin/users", "/retail-admin/branches",
    "/retail-admin/companies", "/retail-admin/cashboxes", "/retail-admin/marking", "/retail-admin/fiscal",
    "/retail-admin/sync", "/retail-admin/devices", "/retail-admin/sessions", "/retail-admin/notifications",
}

# Bo'lim kalitlari (href ning `/retail-admin/` dan keyingi qismi) uchun ko'p tilli sinonimlar.
# DOMdagi haqiqiy yorliq va href ham qo'shiladi; bu lug'at nutqda tez-tez ishlatiladigan so'zlarni qamraydi.
SECTION_ALIASES: dict[str, list[str]] = {
    "home": ["bosh sahifa", "sahifa", "asosiy", "home", "dashboard", "main", "glavnaya", "главная"],
    "products": ["tovarlar", "tovar", "mahsulotlar", "mahsulot", "mahsulot", "products", "product", "goods",
                 "tovary", "товары", "товар", "продукты", "продукт"],
    "catalog": ["kategoriya", "kategoriyalar", "brend", "brendlar", "kategoriya brend", "catalog", "categories",
                "brands", "kategorii", "brendy", "категории", "бренды", "kategoriya va brend"],
    "promotions": ["aksiya", "aksiyalar", "chegirma", "chegirmalar", "promotions", "promo", "discounts",
                   "aktsii", "скидки", "акции"],
    "banners": ["banner", "bannerlar", "баннеры", "banners"],
    "cashback": ["keshbek", "kashbek", "cashback", "кэшбэк", "кешбек"],
    "sales": ["sotuv", "sotuvlar", "savdo", "chek", "cheklar", "sales", "sale", "receipts", "prodaji",
              "продажи", "чеки"],
    "returns": ["qaytarish", "qaytarishlar", "vozvrat", "возвраты", "returns"],
    "cart-removals": ["savatdan ochirilganlar", "savat", "ochirilganlar", "removals", "корзина"],
    "customers": ["mijoz", "mijozlar", "mijozlar bazasi", "customer", "customers", "klienty", "клиенты",
                  "покупатели", "клиент"],
    "customer-payments": ["mijoz tolovlari", "tolovlar", "mijoz tolovi", "customer payments", "платежи клиентов",
                          "customer-payments"],
    "debt-due": ["qarz muddatlari", "qarzlar", "qarz", "debt due", "долги", "сроки долгов"],
    "customer-orders": ["mobil buyurtmalar", "buyurtmalar", "customer orders", "заказы", "мобильные заказы"],
    "delivery-reports": ["fotohisobotlar", "foto hisobotlar", "fotohisobot", "delivery reports", "фотоотчеты"],
    "warehouses": ["ombor", "omborlar", "sklad", "sklady", "warehouses", "склады", "склад"],
    "analysis": ["qoldiq analizi", "qoldiq", "analiz", "analysis", "ostatki", "остатки", "анализ"],
    "cashboxes": ["kassalar", "kassa", "kassalar royxati", "cashboxes", "kassy", "кассы", "касс"],
    "stations": ["sotuv nuqtalari", "sotuv nuqtasi", "nuqtalar", "stansiyalar", "stations", "кассовые точки"],
    "currency": ["valyuta", "valyuta kurslari", "kurslar", "currency", "valyutnye kursy", "валюты", "курсы валют"],
    "kitchen": ["oshxona", "kitchen", "kuhnya", "кухня", "restoran"],
    "fitness": ["fitnes", "fitnes zal", "fitness", "zal", "фитнес", "спортзал"],
    "companies": ["kompaniyalar", "kompaniya", "companies", "company", "компании", "компания"],
    "branches": ["filial", "filiallar", "branches", "филиалы", "филиал"],
    "users": ["xodim", "xodimlar", "foydalanuvchi", "foydalanuvchilar", "users", "staff", "employees",
              "sotrudniki", "сотрудники", "пользователи"],
    "superadmins": ["superadmin", "superadminlar", "superadmins", "суперадмины"],
    "api-keys": ["api kalit", "api kalitlar", "kalitlar", "api keys", "ключи api"],
    "sync": ["1c", "1с", "sinxronizatsiya", "sinxron", "sync", "synchronization", "синхронизация", "обмен 1с"],
    "marking": ["markirovka", "marking", "маркировка", "belgilar"],
    "fiscal": ["fiskal", "fiskal cheklar", "fiscal", "фискальные", "фискальные чеки", "чеки"],
    "sessions": ["ish sessiyalari", "sessiyalar", "sessions", "сессии", "смены"],
    "devices": ["qurilmalar", "qurilma", "devices", "ustroystva", "устройства"],
    "api-logs": ["api loglar", "api log", "loglar", "api logs", "логи api", "логи"],
    "till-logs": ["kassa xatolari", "xatolar", "till logs", "ошибки кассы"],
    "system": ["tizim holati", "tizim", "system", "sostoyanie", "состояние системы", "система"],
    "notifications": ["bildirishnomalar", "bildirishnoma", "notifications", "уведомления"],
    "telegram": ["telegram", "kuryer bot", "telegram bot", "телеграм бот", "курьер бот"],
    "customer-bot": ["mijoz bot", "telegram bot mijoz", "shop bot", "бот магазина", "customer bot"],
    "customer-app": ["mobil ilova", "mijoz ilovasi", "customer app", "приложение клиента"],
    "sms": ["sms", "sms shlyuzi", "sms gateway", "смс шлюз"],
    "apps": ["mobil ilovalar", "ilovalar", "apps", "приложения", "мобильные приложения"],
    "desktop-updates": ["dastur yangilanishlari", "yangilanishlar", "desktop updates", "обновления программ"],
    "ai": ["mx agent", "agent", "ai", "yordamchi", "ии агент", "ассистент"],
    "api-docs": ["api hujjatlari", "api hujjat", "hujjatlar", "api docs", "документация api", "документация"],
    "mxmanager": ["mx manager", "mxmanager", "etiketka", "tarozi", "этикетки", "весы", "менеджер"],
    "profile": ["profil", "profil va passkey", "passkey", "sozlamalar profili", "profile", "профиль"],
    "kassa": ["veb kassa", "kassa dasturi", "web kassa", "webpos", "касса"],
}

PATH_ALIASES: dict[str, list[str]] = {
    "/retail-admin/kitchen/floors": ["qavatlar", "qavat", "этажи", "floors"],
    "/retail-admin/kitchen/orders": ["oshxona buyurtmalari", "buyurtmalar", "заказы кухни", "kitchen orders"],
    "/retail-admin/kitchen/reservations": ["bronlar", "bron", "брони", "reservations"],
    "/retail-admin/kitchen/stations": ["bolimlar", "oshxona bolimlari", "taomlar", "bolimlar va taomlar", "станции"],
    "/retail-admin/kitchen/days": ["oshxona kuni", "kunlar", "kun", "дни кухни", "kitchen days"],
    "/retail-admin/kitchen/attendance": ["davomat", "gps", "davomat gps", "посещаемость"],
    "/retail-admin/kitchen/print": ["chop", "printerlar", "printer", "oshxona chop", "kitchen print", "печать", "принтеры"],
    "/retail-admin/kitchen/report": ["restoran hisoboti", "oshxona hisoboti", "restaurant report", "отчет ресторана"],
    "/retail-admin/kitchen/settings": ["oshxona sozlamalari", "кухня настройки"],
    "/retail-admin/fitness/checkin": ["check in", "chekin", "checkin", "чекин"],
    "/retail-admin/fitness/guests": ["bir martalik mijozlar", "mehmonlar", "гости"],
    "/retail-admin/fitness/pos": ["fitnes kassa", "fitnes pos", "pos", "касса фитнес"],
    "/retail-admin/fitness/cashbox": ["smena", "kassa smenasi", "смена"],
    "/retail-admin/fitness/members": ["azo", "azolar", "a'zolar", "члены", "members"],
    "/retail-admin/fitness/tariffs": ["tarif", "tariflar", "тарифы"],
    "/retail-admin/fitness/requests": ["ilovadan sorovlar", "sorovlar", "заявки"],
    "/retail-admin/fitness/schedule": ["dars jadvali", "jadval", "расписание"],
    "/retail-admin/fitness/trainers": ["trener", "trenerlar", "тренеры"],
    "/retail-admin/fitness/my-clients": ["mening mijozlarim", "mijozlarim", "мои клиенты"],
    "/retail-admin/fitness/expenses": ["xarajatlar", "расходы"],
    "/retail-admin/fitness/reports": ["fitnes hisobotlari", "hisobotlar", "отчеты фитнес"],
    "/retail-admin/fitness/terminals": ["terminallar", "terminal", "терминалы"],
    "/retail-admin/fitness/terminals/people": ["terminaldagi odamlar", "terminal odamlar", "люди на терминале"],
    "/retail-admin/fitness/staff": ["xodimlar terminalda", "staff", "сотрудники терминала"],
    "/retail-admin/fitness/terminals/access": ["kirish chiqish", "kirish va chiqish", "доступ"],
    "/retail-admin/fitness/settings": ["fitnes sozlamalari", "настройки фитне��а"],
    "/retail-admin/products/image-jobs": ["rasmlarni topish", "rasm topish", "image jobs"],
    "/retail-admin/fiscal/problems": ["epos muammolari", "fiskal muammolar", "проблемы епос"],
    "/retail-admin/fiscal/tills": ["hamma kassalar", "fiskal kassalar", "все кассы"],
    "/retail-admin/fiscal/codes": ["tovar kodlari", "ikpu kodlari", "коды товаров"],
    "/retail-admin/fiscal/sold-codes": ["sotilgan kodlar", "проданные коды"],
}

SEARCH_PARAMS = {
    "/retail-admin/products": "search",
    "/retail-admin/customers": "search",
}

DIALOG_ACTIONS: list[dict[str, Any]] = [
    {"action": "new_product", "href": "/retail-admin/products", "label": "Yangi tovar",
     "button_texts": ["Yangi tovar", "Yangi mahsulot"],
     "phrases": ["yangi tovar", "yangi mahsulot", "tovar qoshish", "tovar qosh", "mahsulot qoshish",
                 "mahsulot qosh", "tovar yaratish", "новый товар", "добавить товар", "new product"]},
    {"action": "new_customer", "href": "/retail-admin/customers", "label": "Yangi mijoz",
     "button_texts": ["Yangi mijoz"],
     "phrases": ["yangi mijoz", "mijoz qoshish", "mijoz qosh", "yangi klient", "новый клиент",
                 "добавить клиента", "new customer", "добавить клиент"]},
    {"action": "new_user", "href": "/retail-admin/users", "label": "Yangi xodim",
     "button_texts": ["Yangi xodim", "Yangi foydalanuvchi"],
     "phrases": ["yangi xodim", "yangi foydalanuvchi", "xodim qoshish", "xodim qosh", "foydalanuvchi qoshish",
                 "новый сотрудник", "новый пользователь", "добавить сотрудника", "new user", "new employee"]},
    {"action": "new_promotion", "href": "/retail-admin/promotions", "label": "Yangi aksiya",
     "button_texts": ["Yangi aksiya"],
     "phrases": ["yangi aksiya", "aksiya yaratish", "aksiya qoshish", "новая акция", "создать акцию", "new promotion"]},
    {"action": "new_branch", "href": "/retail-admin/branches", "label": "Yangi filial",
     "button_texts": ["Yangi filial"],
     "phrases": ["yangi filial", "filial qoshish", "филиал куш", "новый филиал", "new branch"]},
    {"action": "new_cashbox", "href": "/retail-admin/cashboxes", "label": "Yangi kassa",
     "button_texts": ["Yangi kassa"],
     "phrases": ["yangi kassa", "kassa qoshish", "новая касса", "new cashbox"]},
    {"action": "new_company", "href": "/retail-admin/companies", "label": "Yangi kompaniya",
     "button_texts": ["Yangi kompaniya", "Kompaniya qo'shish"],
     "phrases": ["yangi kompaniya", "kompaniya qoshish", "новая компания", "new company"]},
    {"action": "new_banner", "href": "/retail-admin/banners", "label": "Yangi banner",
     "button_texts": ["Yangi banner"],
     "phrases": ["yangi banner", "banner qoshish", "новый баннер", "new banner"]},
]

EXAMPLES = [
    "Tovarlar sahifasini och",
    "Mijozlardan Ali Valiyevni qidir",
    "Yangi tovar",
    "Yangi mijoz",
    "Sotuvlar",
    "Kassalar",
    "Qorong'i mavzu",
    "Yuqoriga",
    "Orqaga",
    "Yangi sahifani yangila",
]


@dataclass
class NavItem:
    href: str
    label: str
    candidates: list[str]


def display_normalize(text: Any) -> str:
    """Kichik harf, kirill → lotin, apostroflar bir xil, tinish belgilari bo'shliqqa."""
    s = unicodedata.normalize("NFKC", str(text or "")).lower()
    out: list[str] = []
    for ch in s:
        ch = _CYR.get(ch, ch)
        if ch in _APOS:
            out.append("'")
        elif ch.isalnum() or ch == "'":
            out.append(ch)
        else:
            out.append(" ")
    return " ".join("".join(out).split())


def norm(text: Any) -> str:
    """Solishtirish uchun kalit: apostroflarsiz normallashtirilgan matn."""
    return display_normalize(text).replace("'", "")


def _token_key(token: str) -> str:
    return token.replace("'", "")


def _lev(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _ratio(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return 1.0 - _lev(a, b) / max(len(a), len(b))


def _token_sim(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    # «1C» (lotin C) va «1С» (kirill С → 1s) bir xil brend nomi
    if {a, b} == {"1c", "1s"}:
        return 1.0
    # qo'shimchali shakl: mijozlardan ↔ mijozlar, tovarlarga ↔ tovarlar
    if len(a) >= 4 and len(b) >= 4 and (a.startswith(b) or b.startswith(a)):
        return 0.92
    return _ratio(a, b)


def _phrase_score(query: str, candidate: str) -> float:
    q, c = norm(query), norm(candidate)
    if not q or not c:
        return 0.0
    if q == c:
        return 1.0
    if len(q) >= 3 and len(c) >= 3 and (q in c or c in q):
        lo, hi = sorted((len(q), len(c)))
        return 0.86 + 0.12 * (lo / hi)
    qt, ct = q.split(), c.split()
    if not qt or not ct:
        return 0.0
    matched = 0.0
    for a in qt:
        best = max((_token_sim(a, b) for b in ct), default=0.0)
        if best >= 0.78:
            matched += best * len(a)
    token_score = matched / max(1, sum(len(a) for a in qt))
    return 0.45 * _ratio(q, c) + 0.55 * token_score


def _label_parts(label: str) -> list[str]:
    text = str(label or "").strip()
    parts = [text]
    # "Chop (printerlar)" → "Chop (printerlar)", "Chop", "printerlar"
    parts.extend(p.strip() for p in re.split(r"[()\[\]·/|,;—–-]+", text) if p.strip())
    return parts


def _slug_key(href: str) -> str:
    path = (href or "").split("?", 1)[0].split("#", 1)[0].rstrip("/")
    if not path.startswith("/retail-admin"):
        return ""
    rest = path[len("/retail-admin"):].strip("/")
    return rest or "home"


def _build_item(href: str, label: str) -> Optional[NavItem]:
    href = str(href or "").strip()
    if not href.startswith("/") or href.startswith("//"):
        return None
    path = href.split("?", 1)[0].split("#", 1)[0].rstrip("/") or "/retail-admin"
    if any(part in (".", "..") for part in path.split("/")):
        return None
    if not (path == "/retail-admin" or path.startswith("/retail-admin/") or path == "/trade" or path.startswith("/trade/")):
        return None
    base = path
    label = str(label or "").strip()[:120] or base.rsplit("/", 1)[-1]
    cands: list[str] = []
    seen: set[str] = set()

    def add(value: str) -> None:
        value = norm(value)
        if value and value not in seen:
            seen.add(value)
            cands.append(value)

    for part in _label_parts(label):
        add(part)
    # 1) `Kategoriya · Brend` — ikkala qismini alohida ham qidiramiz
    if "·" in label:
        for part in label.split("·"):
            add(part)
    slug = _slug_key(base)
    if slug in SECTION_ALIASES:
        for alias in SECTION_ALIASES[slug]:
            add(alias)
    for alias in PATH_ALIASES.get(base, []):
        add(alias)
    # path ning oxirgi qismi (masalan image-jobs) — kamroq og'irlikda, lekin foydali
    if slug and "/" in slug:
        add(slug.split("/")[-1].replace("-", " "))
    return NavItem(href=href, label=label, candidates=cands)


def build_catalog(sections: Iterable[dict[str, Any]]) -> list[NavItem]:
    """Klientdan kelgan (faqat ruxsat etilgan navigatsiya) ro'yxatini normallashtiradi."""
    out: list[NavItem] = []
    seen: set[str] = set()
    for raw in sections or []:
        if not isinstance(raw, dict):
            continue
        href = str(raw.get("href") or "").strip()
        if not href:
            continue
        item = _build_item(href, str(raw.get("label") or ""))
        if item is None or item.href in seen:
            continue
        # faqat /retail-admin yoki /trade havolalari (boshqa tashqi manzillar qabul qilinmaydi)
        p = item.href.split("?", 1)[0]
        if not (p.startswith("/retail-admin") or p.startswith("/trade")):
            continue
        seen.add(item.href)
        out.append(item)
    if not any(_slug_key(i.href.split("?", 1)[0]) == "profile" for i in out):
        prof = _build_item("/retail-admin/profile", "Profil va passkey")
        if prof:
            out.append(prof)
    return out


def _clean_nav_tokens(tokens: list[str]) -> list[str]:
    out = []
    for t in tokens:
        k = _token_key(t)
        if k in _NAV_STOP or not k:
            continue
        out.append(k)
    return out


def _score_nav(query_keys: list[str], catalog: list[NavItem]) -> list[dict[str, Any]]:
    if not query_keys or not catalog:
        return []
    q = " ".join(query_keys)
    ranked: list[dict[str, Any]] = []
    for item in catalog:
        best = 0.0
        for cand in item.candidates:
            best = max(best, _phrase_score(q, cand))
        if best <= 0.05:
            # ba'zi hollarda foydalanuvchi nomni noto'g'ri eshitgan bo'lsa ham tokenlar kesishadi
            ct = [t for c in item.candidates for t in c.split()]
            if ct:
                matched = sum(max((_token_sim(a, b) for b in ct), default=0.0) for a in query_keys) / max(1, len(query_keys))
                best = max(best, matched * 0.68)
        if best > 0:
            ranked.append({"href": item.href, "label": item.label, "score": round(best, 4)})
    ranked.sort(key=lambda x: (-x["score"], x["label"]))
    # bir xil href takrorlanmasin
    uniq: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in ranked:
        if row["href"] in seen:
            continue
        seen.add(row["href"])
        uniq.append(row)
        if len(uniq) >= 5:
            break
    return uniq


def _find_mention(tokens: list[str], catalog: list[NavItem]) -> tuple[Optional[dict[str, Any]], set[int], float]:
    """Matn ichidagi bo'lim nomini topadi: eng uzun/sifatli mos keluvchi sinonim, egallagan token indekslari."""
    keys = [_token_key(t) for t in tokens]
    best: tuple[float, Optional[NavItem], set[int], str] | None = None
    for item in catalog:
        for cand in item.candidates:
            cand_tokens = cand.split()
            if not cand_tokens or len(cand_tokens) > 4:
                continue
            n = len(cand_tokens)
            for start in range(0, max(0, len(keys) - n + 1)):
                window = keys[start:start + n]
                if len(window) != n:
                    continue
                sims = []
                ok = True
                for a, b in zip(window, cand_tokens):
                    s = _token_sim(a, b)
                    if s < 0.82:
                        ok = False
                        break
                    sims.append(s)
                if not ok:
                    continue
                avg = sum(sims) / n
                # ko'p so'zli aniq nom (masalan "mijoz tolovlari") bir so'zli nomdan ustun
                score = avg * (0.86 + 0.035 * min(n, 4))
                if best is None or score > best[0] or (score == best[0] and len(cand_tokens) > len(best[3].split())):
                    best = (score, item, set(range(start, start + n)), cand)
    if best is None:
        return None, set(), 0.0
    return {"href": best[1].href, "label": best[1].label}, best[2], min(1.0, best[0])


def _clean_query_token(token: str) -> str:
    k = display_normalize(token)
    if not k:
        return ""
    if len(k) > 4:
        for suffix in _QUERY_SUFFIXES:
            if k.endswith(suffix) and len(k) > len(suffix) + 2:
                k = k[:-len(suffix)]
                break
    return k


def _looks_like_code(display_tokens: list[str], query_tokens: list[str]) -> str:
    """«S 123» / «R 45» kabi aytilgan hujjat raqamini «S-123» ko'rinishiga keltiradi."""
    if len(query_tokens) == 2 and len(query_tokens[0]) == 1 and query_tokens[0].isalpha() and query_tokens[1].isdigit():
        return f"{query_tokens[0]}-{query_tokens[1]}"
    joined = " ".join(query_tokens)
    m = re.match(r"^([a-z])\s*(\d{2,})$", joined)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    return " ".join(query_tokens)


def _theme_result(tokens: list[str]) -> Optional[dict[str, Any]]:
    tset = set(tokens)
    has_theme = bool(tset & _THEME_WORDS) or any(w in tset for w in ("tungi", "kunduzgi", "qorongi"))
    if not has_theme:
        return None
    if tset & _DARK_WORDS:
        mode = "dark"
        msg = "Tungi mavzu yoqiladi"
    elif tset & _LIGHT_WORDS:
        mode = "light"
        msg = "Kunduzgi mavzu yoqiladi"
    elif "toggle" in tset or "almashtir" in tset or "mavzu" in tset or "tema" in tset or "theme" in tset:
        mode = "toggle"
        msg = "Mavzu almashtiriladi"
    else:
        mode = "toggle"
        msg = "Mavzu almashtiriladi"
    return {"intent": "THEME", "mode": mode, "label": mode, "confidence": 0.97, "message": msg}


def _search_result(tokens: list[str], catalog: list[NavItem], page: str) -> Optional[dict[str, Any]]:
    keys = [_token_key(t) for t in tokens]
    verb_idx = {i for i, k in enumerate(keys) if k in _SEARCH_WORDS or k.startswith(("qidir", "izla", "poisk", "ищ"))}
    if not verb_idx:
        return None
    mention, used_idx, mscore = _find_mention(tokens, catalog)
    target_href = mention["href"] if mention else (page or "")
    base_path = (target_href or "").split("?", 1)[0].rstrip("/") or page
    consumed = set(verb_idx) | used_idx
    rest_display: list[str] = []
    for i, tok in enumerate(tokens):
        if i in consumed:
            continue
        k = _token_key(tok)
        if not k or k in _NAV_STOP or k in _QUERY_STOP:
            continue
        if k in _SEARCH_WORDS or k.startswith(("qidir", "izla")):
            continue
        rest_display.append(tok)
    query_tokens = [_clean_query_token(t) for t in rest_display]
    query_tokens = [q for q in query_tokens if q and _token_key(q) not in _QUERY_STOP]
    query = _looks_like_code(rest_display, query_tokens).strip()
    if not query:
        target_href = mention["href"] if mention else (page or "")
        return {
            "intent": "SEARCH",
            "query": "",
            "focus": True,
            "href": target_href,
            "label": mention["label"] if mention else "",
            "param": SEARCH_PARAMS.get((target_href or "").split("?", 1)[0].rstrip("/"), "q"),
            "confidence": 0.9,
            "message": "Qidiruv maydoni ochiladi — nima qidirishni ayting",
        }
    label = mention["label"] if mention else ""
    param = SEARCH_PARAMS.get(base_path, "q")
    if mention and mscore:
        conf = min(0.99, 0.82 + 0.15 * mscore)
    else:
        conf = 0.84
    where = f"«{label}» bo'limida" if label else "shu sahifada"
    return {
        "intent": "SEARCH",
        "query": query,
        "href": target_href,
        "param": param,
        "label": label,
        "confidence": round(conf, 3),
        "message": f"{where} «{query}» qidiriladi",
    }


def _dialog_result(raw: str, tokens: list[str], catalog: list[NavItem]) -> Optional[dict[str, Any]]:
    raw_n = norm(raw)
    keys = [_token_key(t) for t in tokens]
    has_new = any(k in {"yangi", "new", "novyy", "novaya", "novoe", "добав", "qosh", "qoshish", "qoshing", "yaratish"} for k in keys) or \
        any(k.startswith(("qosh", "добав")) for k in keys)
    best: Optional[tuple[float, dict[str, Any]]] = None
    for entry in DIALOG_ACTIONS:
        for phrase in entry["phrases"]:
            p = norm(phrase)
            if not p:
                continue
            if p in raw_n:
                score = 0.97 + min(0.03, len(p) / max(1, len(raw_n)) * 0.03)
            elif raw_n in p:
                # «kassa» ni «yangi kassa» deb tushunmaslik: qisqa so'z bo'lsa «yangi/qo'sh» so'zi ham aytilsin
                if not has_new:
                    continue
                score = 0.94 + min(0.04, len(raw_n) / max(1, len(p)) * 0.04)
            else:
                score = _phrase_score(raw_n, p)
                if score < 0.84:
                    continue
            if best is None or score > best[0]:
                best = (score, entry)
    if best is not None:
        entry = best[1]
        return {
            "intent": "OPEN_DIALOG",
            "action": entry["action"],
            "label": entry["label"],
            "href": entry["href"],
            "button_texts": entry["button_texts"],
            "confidence": round(min(1.0, best[0]), 3),
            "message": f"{entry['label']} oynasi ochiladi",
        }
    # Umumiy «yangi <bo'lim>» — bo'limni topib, o'sha sahifadagi «Yangi ...» tugmasini bosishga harakat qiladi.
    if has_new:
        cleaned = [k for k in keys if k not in {"yangi", "new", "novyy", "novaya", "novoe", "qosh", "qoshish", "qoshing",
                                                "yaratish", "och", "oching", "ochib", "open", "добав"} and not k.startswith(("qosh", "добав"))]
        ranked = _score_nav(cleaned, catalog)
        if ranked and ranked[0]["score"] >= 0.72:
            item = ranked[0]
            return {
                "intent": "OPEN_DIALOG",
                "action": "new_generic",
                "label": f"Yangi — {item['label']}",
                "href": item["href"],
                "button_texts": ["Yangi", "+", "Yaratish"],
                "confidence": round(min(0.94, item["score"] * 0.95), 3),
                "message": f"«{item['label']}» bo'limida yangi yozuv oynasi ochiladi",
            }
    return None


def _nav_result(tokens: list[str], catalog: list[NavItem], *, original: str = "") -> dict[str, Any]:
    cleaned = _clean_nav_tokens(tokens)
    # ba'zi buyruqlarda sinonimlar bir nechta so'z bo'ladi; tozalangan tokenlar bo'sh bo'lsa — asl tokenlar
    qkeys = cleaned or [_token_key(t) for t in tokens if _token_key(t)]
    ranked = _score_nav(qkeys, catalog)
    if ranked:
        top = ranked[0]
        conf = top["score"]
        alts = ranked[1:4] if len(ranked) > 1 and ranked[1]["score"] >= 0.45 else []
        if conf >= 0.74:
            return {
                "intent": "NAVIGATE",
                "href": top["href"],
                "label": top["label"],
                "confidence": round(min(1.0, conf), 3),
                "alternatives": alts,
                "message": f"«{top['label']}» sahifasi ochiladi",
            }
        if conf >= 0.48:
            return {
                "intent": "UNKNOWN",
                "message": "Qaysi bo'limni nazarda tutdingiz?",
                "confidence": round(conf, 3),
                "alternatives": ranked[:4],
            }
    return {
        "intent": "UNKNOWN",
        "message": f"«{original.strip()}» buyrug'i tushunilmadi. Masalan: «Tovarlar sahifasini och» yoki «Mijozlardan Ali qidir».",
        "confidence": 0.0,
        "alternatives": ranked[:3] if ranked else [],
    }


_QUESTION_WORDS = {
    "qancha", "nechta", "necha", "qanday", "qanaqa", "nima", "nimada", "nimani", "nimaga", "nimalar",
    "kim", "kimlar", "qayerda", "qayerga", "qayerdan", "qachon", "nega", "nimauchun", "bormi", "yoqmi",
    "buldimi", "kerakmi", "mumkinmi", "qaysi", "tushuntir", "tushuntirib", "tahlil", "solishtir",
    "hisobot", "aytib", "boglan", "boglana", "boglanish", "ulan", "ulana", "ulanish",
    "olasan", "olasiz", "olaman", "mumkin", "ishlaydi", "ishlayapti",
    "bilasan", "bilasiz", "tushunasan", "tushunasiz",
    "what", "how", "why", "when", "where", "which", "who", "whom",
    "can", "could", "do", "does", "did", "is", "are", "am", "was", "were",
    "will", "would", "should", "may", "might", "have", "has", "had",
}
_QUESTION_RU = re.compile(
    r"(^|[^а-яё])(сколько|как|кто|что|где|когда|почему|зачем|какой|какая|какие|какое|чем|можно|ли|"
    r"связан[а-яё]*|связаться|подключ[а-яё]*|работает|расскажи|покажи|отч[её]т)([^а-яё]|$)"
)


def looks_like_question(text: Any) -> bool:
    """Savolmi? — «ombor» kabi bo'lim nomi qatnashsa ham navigatsiya qilmaslik uchun."""
    raw = str(text or "").strip().lower()
    if not raw:
        return False
    if "?" in raw:
        return True
    if _QUESTION_RU.search(raw):
        return True
    not_question_mi = {"bolimi", "hajmi", "qismi", "ismi", "rasmi", "hukmi", "ilmi", "tuzumi"}
    words = norm(raw).split()
    for w in words:
        if not w:
            continue
        if w in _QUESTION_WORDS:
            return True
        if len(w) >= 3 and w.endswith("mi") and w not in not_question_mi:
            return True
    return False


def parse_command(text: Any, *, page: str = "", title: str = "", sections: Optional[list[dict[str, Any]]] = None) -> dict[str, Any]:
    """Ovozli buyruq matnini tuzilgan amalga aylantiradi. Sof funksiya — bazaga murojaat qilmaydi."""
    original = str(text or "").strip()
    raw = display_normalize(original)
    if not raw:
        return {"intent": "UNKNOWN", "message": "Buyruq eshitilmadi", "confidence": 0.0, "alternatives": []}
    catalog = build_catalog(sections or [])
    display_tokens = raw.split()
    keys = [_token_key(t) for t in display_tokens]
    joined = " ".join(keys)

    # 1) to'xtatish
    if joined in {"toxta", "toxtat", "toxtating", "stop", "bekor qil", "bekor", "cancel", "bas", "стоп",
                  "остановись", "отмена"} or \
            (len(keys) <= 3 and any(k in {"toxta", "toxtat", "toxtating", "stop", "остановись"} for k in keys)):
        return {"intent": "STOP", "confidence": 1.0, "message": "To'xtatildi"}

    # 2) yordam
    if (set(keys) & {"yordam", "help", "komandalar", "buyruqlar", "помощь", "команды", "справка"}) or \
            "nima qila olasan" in joined or "что ты умеешь" in joined or "what can you do" in joined:
        return {"intent": "HELP", "confidence": 1.0,
                "message": "Ovozli buyruqlar: sahifaga o'tish, qidirish, yangi yozuv oynasini ochish, mavzu, aylantirish.",
                "examples": EXAMPLES}

    # 3) savol — bo'lim nomi («ombor») qatnashsa ham navigatsiya emas, MX Agent javob bersin
    if looks_like_question(original):
        return {"intent": "UNKNOWN", "question": True,
                "message": "Bu savolga o‘xshaydi — MX Agent javob beradi.", "confidence": 0.0,
                "alternatives": []}

    # 4) mavzu
    theme = _theme_result(keys)
    if theme:
        return theme

    # 4) scroll
    scroll_forced = joined in {"scroll top", "scroll up", "scroll down", "scroll bottom", "scroll to top", "scroll to bottom"}
    if scroll_forced:
        if "bottom" in joined or "down" in joined:
            return {"intent": "SCROLL", "direction": "bottom" if "bottom" in joined else "down",
                    "confidence": 0.97, "message": "Sahifa oxiriga" if "bottom" in joined else "Pastga"}
        return {"intent": "SCROLL", "direction": "top" if "top" in joined else "up", "confidence": 0.97,
                "message": "Sahifa boshiga" if "top" in joined else "Yuqoriga"}
    if any(k in _SCROLL_TOP or k in _SCROLL_BOTTOM for k in keys) and \
            (set(keys) & _SCROLL_TOP or set(keys) & _SCROLL_BOTTOM):
        # «yuqoriga» / «pastga» kabi sof scroll buyruqlari (boshqa bo'lim nomi bilan to'qnashmasin)
        nav_rank = _score_nav(_clean_nav_tokens(display_tokens), catalog)
        nav_best = nav_rank[0]["score"] if nav_rank else 0.0
        if nav_best < 0.86 or len(keys) <= 3:
            top = bool(set(keys) & _SCROLL_TOP)
            bottom = bool(set(keys) & _SCROLL_BOTTOM)
            if top != bottom:
                if "scroll top" in joined or "scroll to top" in joined or any(k in {"boshiga", "bosh", "верх", "наверх"} for k in keys) or "eng yuqori" in joined:
                    direction = "top"
                    msg = "Sahifa boshiga"
                elif "scroll bottom" in joined or "scroll to bottom" in joined or any(k in {"oxiri", "oxiriga", "вниз", "донизу"} for k in keys) or "eng past" in joined:
                    direction = "bottom"
                    msg = "Sahifa oxiriga"
                else:
                    direction = "up" if top else "down"
                    msg = "Yuqoriga" if top else "Pastga"
                return {"intent": "SCROLL", "direction": direction, "confidence": 0.97, "message": msg}

    # 5) orqaga / yangilash / yopish
    if joined in {"orqaga", "ortga", "qaytish", "qayt", "back", "go back", "назад", "вернуться"} or \
            (len(keys) <= 3 and any(k in {"orqaga", "ortga", "back", "назад"} for k in keys)):
        return {"intent": "BACK", "confidence": 1.0, "message": "Orqaga qaytish"}
    if any(k in {"yangila", "yangilash", "yangilang", "refresh", "reload", "обнови", "обновить", "обновление"} for k in keys) or \
            any(k.startswith(("yangila", "обнови")) for k in keys):
        return {"intent": "REFRESH", "confidence": 1.0, "message": "Sahifa yangilanadi"}
    if any(k in {"yop", "yopish", "yoping", "close", "закрой", "закрыть"} for k in keys) and len(keys) <= 4:
        return {"intent": "CLOSE", "confidence": 0.96, "message": "Yopiladi"}

    # 6) yangi ... (dialog ochish) — navigatsiyadan oldin, chunki «yangi tovar» ichida «tovar» bor
    dialog = _dialog_result(raw, display_tokens, catalog)
    if dialog:
        return dialog

    # 7) qidiruv
    search = _search_result(display_tokens, catalog, page)
    if search:
        return search

    # 8) navigatsiya va «bo'lim + qo'shimcha so'z» (qidiruv)
    nav = _nav_result(display_tokens, catalog, original=original)
    mention, used, mscore = _find_mention(display_tokens, catalog)
    if mention and mscore >= 0.82:
        base = mention["href"].split("?", 1)[0].rstrip("/")
        rest_raw = [t for i, t in enumerate(display_tokens) if i not in used
                    and _token_key(t) not in _QUERY_STOP and _token_key(t) not in _NAV_STOP
                    and _token_key(t) not in _SEARCH_WORDS]
        rest = [q for q in (_clean_query_token(t) for t in rest_raw) if q and _token_key(q) not in _QUERY_STOP]
        if rest and (base in _SEARCHABLE_HREFS or nav.get("intent") != "NAVIGATE"):
            query = _looks_like_code(display_tokens, rest).strip()
            if query:
                return {
                    "intent": "SEARCH",
                    "query": query,
                    "href": mention["href"],
                    "param": SEARCH_PARAMS.get(base, "q"),
                    "label": mention["label"],
                    "confidence": round(min(0.95, 0.78 + 0.15 * mscore), 3),
                    "message": f"«{mention['label']}» bo'limida «{query}» qidiriladi",
                }
    if nav.get("intent") == "NAVIGATE":
        return nav
    return nav


def public_catalog_entry(item: NavItem) -> dict[str, str]:
    return {"href": item.href, "label": item.label}
