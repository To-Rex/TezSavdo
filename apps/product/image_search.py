"""Tovar rasmini NOM bo'yicha qidirish — shtrix-kod bo'yicha (`image_lookup`) topilmaganda ikkinchi bosqich.

Nega kerak: mahalliy tovarlarning shtrix-kodi ochiq bazalarda ko'pincha yo'q, shtrix-kodsiz tovarlar esa umuman
qidirilmas edi. Bu modul tovar NOMIDAN so'rov yasaydi, manbalardan nomzod rasmlarni oladi va har birini nomga
mosligi bo'yicha baholaydi (0..1). Nom bo'yicha topilgan rasm HECH QACHON avtomatik qo'yilmaydi — admin ko'rib
tasdiqlaydi (sarlavha mos kelsa ham rasm boshqa tovarniki bo'lishi mumkin).

Manbalar (faqat rasmiy, ochiq API'lar — sayt sahifalarini «qirqish» yo'q):
- `off`   — Open Food Facts. Mahalliy rasm bazasi yuklangan bo'lsa (`off_index`) — o'shandan: tarmoqsiz, limitsiz,
            lotin+kirill, to'rtta ochiq baza birga. Yuklanmagan bo'lsa — nom qidiruvi API'si
            (`search.openfoodfacts.org`, kalitsiz), limit ~10 so'rov/daqiqa — `OFF_INTERVAL` bilan sekinlashtirilgan.
            Rasm o'sha ruxsat etilgan hostlardan, CC BY-SA. Xalqaro brendlarda yaxshi.
- `web`   — butun internet (`web_images`: Serper — Google rasmlari, yoki Brave Search API), FAQAT SUPERADMIN admin
            panelda kalit kiritgan (yoki `.env` da `BRAVE_SEARCH_API_KEY`) bo'lsa. Mahalliy tovarlarni ham topadi;
            pullik (so'rov hisobida, kunlik limit bilan). So'rovlar: nom (kirillcha), nom (katalogdagidek), shtrix-kod.
            Fotobank/retsept/ijtimoiy tarmoq rasmlari va bannerlar tashlanadi, do'kon rasmlari oldinda. Rasm begona
            saytlardan — mualliflik huquqi egasida, shu sabab ham tasdiq shart.

Xavfsizlik: begona saytdan rasm `download_public` orqali olinadi — faqat http/https, standart port, host faqat ommaviy
IP ga yechiladi va ulanish O'SHA IP ga mahkamlanadi (DNS rebinding yo'q), yo'naltirishlar qayta tekshiriladi, hajm va
`image/*` chegarasi. Admin ixtiyoriy URL bera olmaydi: begona host manzili faqat server o'zi qaytargan imzo (`sign`)
bilan qabul qilinadi. Tarmoq `image_lookup.use_fetcher()` orqali almashtiriladi (testlar).
"""
from __future__ import annotations

import asyncio
import difflib
import hashlib
import hmac
import ipaddress
import json
import os
import re
import time
from dataclasses import dataclass
from typing import Optional
from urllib.parse import quote, urljoin, urlparse

import httpx

from apps.product import image_lookup, image_pool, images, off_index, web_images
from config.security import JWT_SECRET_KEY

OFF_SEARCH_URL = "https://search.openfoodfacts.org/search"
OFF_FIELDS = "code,product_name,product_name_uz,product_name_ru,product_name_en,brands,quantity,image_front_url,image_url,image_front_small_url,image_small_url"
OFF_INTERVAL = 7.5          # soniya — Open Food Facts qidiruv limiti 10 so'rov/daqiqa (IP bo'yicha), zaxira bilan
BRAVE_URL = web_images.BRAVE_URL
SERPER_URL = web_images.SERPER_URL
BRAVE_KEY_ENV = web_images.BRAVE_KEY_ENV
WEB_INTERVAL = 0.3
MIN_WEB_SIDE = 250           # veb natijasi: bundan kichik rasm tovar kartasiga yaramaydi
MAX_WEB_ASPECT = 2.2         # juda cho'zinchoq rasm — banner

MIN_SCORE = 0.4             # bundan past moslik ko'rsatilmaydi
GOOD_SCORE = 0.6            # shu va undan yuqori — «mos» (so'rovlar shu topilganda to'xtaydi)
HIGH_SCORE = 0.8
MAX_CANDIDATES = 6
MAX_REDIRECTS = 3
NAME_LICENSE = "Manba sayti — rasm huquqi egasida; tovarga mosligini tekshiring"


# ======================= NOMNI TAYYORLASH =======================
# Katalog nomlari odatda ruscha so'zlarning lotincha yozuvi ("SHOKOLAD ... FISTASHKA 40G"). Umumiy so'zlar (tur,
# ta'm, sifat) — `GENERIC`: ular brend emas, yolg'iz o'zi moslikni isbotlamaydi. (ruscha, inglizcha).
GENERIC: dict[str, tuple[str, str]] = {
    "shokolad": ("шоколад", "chocolate"), "shokoladniy": ("шоколадный", "chocolate"), "konfeti": ("конфеты", "candy"),
    "konfet": ("конфеты", "candy"), "konfetti": ("конфеты", "candy"), "kanfeti": ("конфеты", "candy"),
    "kanfet": ("конфеты", "candy"), "biskvit": ("бисквит", "biscuit"), "pechenye": ("печенье", "cookies"),
    "pecheniye": ("печенье", "cookies"), "pechene": ("печенье", "cookies"), "vafli": ("вафли", "wafers"),
    "vaflya": ("вафли", "wafers"), "marmelad": ("мармелад", "jelly"), "jevatelnaya": ("жевательная", "chewing"),
    "rezinka": ("резинка", "gum"), "karamel": ("карамель", "caramel"), "zefir": ("зефир", "marshmallow"),
    "xalva": ("халва", "halva"), "tort": ("торт", "cake"), "rulet": ("рулет", "roll"), "keks": ("кекс", "cake"),
    "chay": ("чай", "tea"), "choy": ("чай", "tea"), "kofe": ("кофе", "coffee"), "kakao": ("какао", "cocoa"),
    "moloko": ("молоко", "milk"), "sut": ("молоко", "milk"), "molochniy": ("молочный", "milk"),
    "kefir": ("кефир", "kefir"), "yogurt": ("йогурт", "yogurt"), "smetana": ("сметана", "sour cream"),
    "tvorog": ("творог", "curd"), "sir": ("сыр", "cheese"), "maslo": ("масло", "oil"), "yog": ("масло", "oil"),
    "sok": ("сок", "juice"), "sharbat": ("сок", "juice"), "nektar": ("нектар", "nectar"), "voda": ("вода", "water"),
    "suv": ("вода", "water"), "napitok": ("напиток", "drink"), "ichimlik": ("напиток", "drink"),
    "limonad": ("лимонад", "lemonade"), "pivo": ("пиво", "beer"), "kolbasa": ("колбаса", "sausage"),
    "sosiski": ("сосиски", "sausages"), "makaron": ("макароны", "pasta"), "makaroni": ("макароны", "pasta"),
    "lapsha": ("лапша", "noodles"), "ris": ("рис", "rice"), "guruch": ("рис", "rice"), "muka": ("мука", "flour"),
    "un": ("мука", "flour"), "saxar": ("сахар", "sugar"), "saxr": ("сахар", "sugar"), "shakar": ("сахар", "sugar"),
    "sol": ("соль", "salt"), "tuz": ("соль", "salt"), "ketchup": ("кетчуп", "ketchup"),
    "mayonez": ("майонез", "mayonnaise"), "sous": ("соус", "sauce"), "chipsi": ("чипсы", "chips"),
    "chips": ("чипсы", "chips"), "suxariki": ("сухарики", "croutons"), "semechki": ("семечки", "seeds"),
    "orex": ("орех", "nut"), "fistashka": ("фисташка", "pistachio"), "mindal": ("миндаль", "almond"),
    "kokos": ("кокос", "coconut"), "klubnika": ("клубника", "strawberry"), "malina": ("малина", "raspberry"),
    "vishnya": ("вишня", "cherry"), "yabloko": ("яблоко", "apple"), "olma": ("яблоко", "apple"),
    "apelsin": ("апельсин", "orange"), "limon": ("лимон", "lemon"), "banan": ("банан", "banana"),
    "myata": ("мята", "mint"), "gorkiy": ("горький", "dark"), "temniy": ("темный", "dark"),
    "beliy": ("белый", "white"), "sladkiy": ("сладкий", "sweet"), "sladkaya": ("сладкая", "sweet"),
    "sochnoe": ("сочное", "juicy"), "mini": ("мини", "mini"), "miks": ("микс", "mix"), "assorti": ("ассорти", "assorted"),
    "shampun": ("шампунь", "shampoo"), "mylo": ("мыло", "soap"), "milo": ("мыло", "soap"), "sovun": ("мыло", "soap"),
    "krem": ("крем", "cream"), "gel": ("гель", "gel"), "pasta": ("паста", "paste"), "zubnaya": ("зубная", "tooth"),
    "poroshok": ("порошок", "powder"), "dezodorant": ("дезодорант", "deodorant"), "salfetki": ("салфетки", "wipes"),
    "kraska": ("краска", "color"), "volos": ("волос", "hair"), "bumaga": ("бумага", "paper"),
    "bez": ("без", "no"), "dlya": ("для", "for"), "so": ("со", "with"), "vkusom": ("вкусом", "flavour"),
    # uy-ro'zg'or, gigiyena, kosmetika
    "ruk": ("рук", "hand"), "ruki": ("руки", "hand"), "dush": ("душ", "shower"), "dusha": ("душа", "shower"),
    "tela": ("тела", "body"), "lica": ("лица", "face"), "litsa": ("лица", "face"), "nog": ("ног", "foot"),
    "britva": ("бритва", "razor"), "britya": ("бритья", "shaving"), "kassety": ("кассеты", "cartridges"),
    "stanok": ("станок", "razor"), "prokladki": ("прокладки", "pads"), "podguzniki": ("подгузники", "diapers"),
    "vatnie": ("ватные", "cotton"), "palochki": ("палочки", "buds"), "diski": ("диски", "pads"),
    "penka": ("пенка", "foam"), "pena": ("пена", "foam"), "maska": ("маска", "mask"), "balzam": ("бальзам", "balm"),
    "kondicioner": ("кондиционер", "conditioner"), "konditsioner": ("кондиционер", "conditioner"),
    "loson": ("лосьон", "lotion"), "tonik": ("тоник", "tonic"), "lak": ("лак", "lacquer"), "skrab": ("скраб", "scrub"),
    "sprey": ("спрей", "spray"), "spray": ("спрей", "spray"), "stik": ("стик", "stick"), "stix": ("стик", "stick"),
    "stick": ("стик", "stick"), "rolik": ("ролик", "roll-on"), "antiperspirant": ("антиперспирант", "antiperspirant"),
    "deo": ("део", "deo"), "deodorant": ("дезодорант", "deodorant"), "men": ("мужской", "men"),
    "women": ("женский", "women"), "jenskie": ("женские", "women"), "jenskiy": ("женский", "women"),
    "mujskoy": ("мужской", "men"), "detskiy": ("детский", "kids"), "detskoe": ("детское", "kids"),
    "detskaya": ("детская", "kids"), "baby": ("детский", "baby"), "kids": ("детский", "kids"),
    "sredstvo": ("средство", "cleaner"), "moyushee": ("моющее", "detergent"), "chistyashee": ("чистящее", "cleaner"),
    "stiralniy": ("стиральный", "laundry"), "kapsuly": ("капсулы", "capsules"), "tabletki": ("таблетки", "tablets"),
    "osvejitel": ("освежитель", "freshener"), "gubka": ("губка", "sponge"), "gubki": ("губки", "sponges"),
    "paket": ("пакет", "bag"), "pakety": ("пакеты", "bags"), "polotence": ("полотенце", "towel"),
    "tualetnaya": ("туалетная", "toilet"), "tualetnoe": ("туалетное", "toilet"), "jidkoe": ("жидкое", "liquid"),
    "shampoo": ("шампунь", "shampoo"), "shower": ("душ", "shower"), "cream": ("крем", "cream"),
    "soap": ("мыло", "soap"), "lotion": ("лосьон", "lotion"), "mask": ("маска", "mask"), "oil": ("масло", "oil"),
    "toothpaste": ("зубная паста", "toothpaste"), "hair": ("волос", "hair"), "body": ("тела", "body"),
    # oziq-ovqat: tur va tavsif so'zlari
    "nachinka": ("начинка", "filling"), "nachinkoy": ("начинкой", "filling"), "glazur": ("глазурь", "glaze"),
    "glazuri": ("глазури", "glaze"), "vkus": ("вкус", "flavour"), "batonchik": ("батончик", "bar"),
    "pitanie": ("питание", "food"), "pyure": ("пюре", "puree"), "kasha": ("каша", "porridge"),
    "xlopya": ("хлопья", "flakes"), "hlopya": ("хлопья", "flakes"), "myusli": ("мюсли", "muesli"),
    "korm": ("корм", "food"), "napolnitel": ("наполнитель", "litter"), "morojenoe": ("мороженое", "ice cream"),
    "sirok": ("сырок", "curd bar"), "yaytso": ("яйцо", "egg"), "xleb": ("хлеб", "bread"), "non": ("хлеб", "bread"),
    "tushonka": ("тушенка", "stew"), "konserva": ("консерва", "canned"), "ikra": ("икра", "caviar"),
    "ryba": ("рыба", "fish"), "baliq": ("рыба", "fish"), "gosht": ("мясо", "meat"), "myaso": ("мясо", "meat"),
    "kuritsa": ("курица", "chicken"), "tovuq": ("курица", "chicken"),
    "priprava": ("приправа", "seasoning"), "uksus": ("уксус", "vinegar"), "gorchitsa": ("горчица", "mustard"),
    "varenye": ("варенье", "jam"), "djem": ("джем", "jam"), "jem": ("джем", "jam"), "med": ("мед", "honey"),
    "asal": ("мед", "honey"), "gazirovanniy": ("газированный", "sparkling"), "gazlangan": ("газированный", "sparkling"),
    "energetik": ("энергетик", "energy drink"), "kvas": ("квас", "kvass"), "kompot": ("компот", "compote"),
    "klassicheskiy": ("классический", "classic"), "classic": ("классик", "classic"), "original": ("оригинал", "original"),
    "originalniy": ("оригинальный", "original"), "noviy": ("новый", "new"), "new": ("новый", "new"),
    "extra": ("экстра", "extra"), "ultra": ("ультра", "ultra"), "maxi": ("макси", "maxi"), "max": ("макс", "max"),
    "premium": ("премиум", "premium"), "lyuks": ("люкс", "lux"), "bolshoy": ("большой", "big"),
    "malenkiy": ("маленький", "small"), "semeyniy": ("семейный", "family"), "chocolate": ("шоколад", "chocolate"),
    "milk": ("молоко", "milk"), "tea": ("чай", "tea"), "coffee": ("кофе", "coffee"), "water": ("вода", "water"),
    "juice": ("сок", "juice"), "vanil": ("ваниль", "vanilla"), "vanilniy": ("ванильный", "vanilla"),
    "kapuchino": ("капучино", "cappuccino"), "zelyoniy": ("зеленый", "green"), "zeleniy": ("зеленый", "green"),
    "cherniy": ("черный", "black"), "chorniy": ("черный", "black"), "krasniy": ("красный", "red"),
    "pak": ("упаковка", "pack"), "nabor": ("набор", "set"), "podarochniy": ("подарочный", "gift"),
}
_GENERIC_RU = {ru for ru, _en in GENERIC.values()}
_GENERIC_EN = {w for _ru, en in GENERIC.values() for w in en.split()}
STOP = {"sht", "dona", "blok", "korobka", "pachka", "upak", "yangi", "optom", "шт", "kg", "gr", "g", "l", "ml",
        "кг", "гр", "г", "л", "мл", "va", "i", "s", "v", "na", "и", "с", "в", "на"}
_SKIP_IN_SCORE = {"для", "без", "со", "вкусом"}

# O'zbekcha uslubdagi lotin yozuv → kirill (taxminiy; so'z o'zagi solishtiriladi, oxiri muhim emas)
_L2C_MULTI = (("shch", "щ"), ("sh", "ш"), ("ch", "ч"), ("zh", "ж"), ("yu", "ю"), ("ya", "я"), ("yo", "ё"),
              ("ye", "е"), ("kh", "х"), ("ts", "ц"), ("iy", "ий"))
_L2C = {"a": "а", "b": "б", "c": "к", "d": "д", "e": "е", "f": "ф", "g": "г", "h": "х", "i": "и", "j": "ж",
        "k": "к", "l": "л", "m": "м", "n": "н", "o": "о", "p": "п", "q": "к", "r": "р", "s": "с", "t": "т",
        "u": "у", "v": "в", "w": "в", "x": "х", "y": "й", "z": "з"}


@dataclass(frozen=True)
class Token:
    orig: str       # katalogdagi yozuv (kichik harf)
    ru: str         # kirillcha shakl
    en: str         # inglizcha/lotincha shakl
    generic: bool   # umumiy so'z (tur, ta'm) — brend emas
    unit: bool      # o'lcham: 40г, 1.5л, 72%
    brand: bool = False   # brend/nom: qo'shtirnoq ichidagi o'ziga xos so'z(lar), bo'lmasa birinchi o'ziga xos so'z


def lat2cyr(word: str) -> str:
    w, out, i = word.lower(), "", 0
    while i < len(w):
        for lat, cyr in _L2C_MULTI:
            if w.startswith(lat, i):
                out += cyr
                i += len(lat)
                break
        else:
            ch = w[i]
            out += "э" if (ch == "e" and i == 0) else _L2C.get(ch, ch)
            i += 1
    return out


def _units(text: str) -> str:
    text = re.sub(r"(\d)\s*(gr|g|гр|г)\b", r"\1г", text)
    text = re.sub(r"(\d)\s*(ml|мл)\b", r"\1мл", text)
    text = re.sub(r"(\d)\s*(kg|кг)\b", r"\1кг", text)
    text = re.sub(r"(\d)\s*(l|л)\b", r"\1л", text)
    return text


def parse_name(raw: str) -> list[Token]:
    """Tovar nomi → so'zlar. Tinish belgilari va o'lchov so'zlari tashlanadi, miqdor birlashtiriladi (40 g → 40г)."""
    text = (raw or "").lower().replace("ʻ", "").replace("’", "").replace("'", "").replace("`", "")
    text = re.sub(r"(\d),(\d)", r"\1.\2", text)
    # Katalogda brend odatda qo'shtirnoqda: SHOKOLAD "STROBAR" …, "GARNIER FRUCTIS" (yopilmagan qo'shtirnoq ham uchraydi).
    # Har qo'shtirnoq bo'lagidan brend — uning birinchi o'ziga xos so'zi.
    segments = [[w.strip(".-") for w in part.split()[:3]] for part in re.findall(r"[\"«]\s*([^\"«»]+?)\s*(?:[\"»]|$)", text)]
    text = _units(re.sub(r"[\"«»()\[\]{},;:!?*/\\|+_=&]", " ", text))
    out: list[Token] = []
    for t in text.split():
        t = t.strip(".-")
        if not t or t in STOP or any(x.orig == t for x in out):
            continue
        unit = bool(re.search(r"\d", t))
        if unit:
            en = t.replace("кг", "kg").replace("мл", "ml").replace("г", "g").replace("л", "l")
            out.append(Token(t, t, en, True, True))
        elif t in GENERIC:
            out.append(Token(t, GENERIC[t][0], GENERIC[t][1], True, False))
        elif re.fullmatch(r"[a-z][a-z\-]*", t):
            out.append(Token(t, lat2cyr(t.replace("-", "")), t, False, False))
        else:
            out.append(Token(t, t, t, t in _GENERIC_RU or t in _GENERIC_EN, False))
    out = out[:14]
    at = {x.orig: i for i, x in enumerate(out)}
    brands = []
    for seg in segments:
        first = next((at[w] for w in seg if w in at and not out[at[w]].generic), None)
        if first is not None and first not in brands:
            brands.append(first)
    if not brands:
        brands = [i for i, x in enumerate(out) if not x.generic][:1]
    for i in brands:
        x = out[i]
        out[i] = Token(x.orig, x.ru, x.en, x.generic, x.unit, True)
    return out


def _join(parts) -> str:
    return re.sub(r"\s+", " ", " ".join(p for p in parts if p)).strip()


def brand_query(tokens: list[Token]) -> str:
    """O'ziga xos so'zlar (brend, nom) + lotincha o'zi xalqaro bo'lgan aniqlovchilar (mini, chips …) — Open Food Facts
    «yoki» mantiqida qidiradi: ruscha umumiy so'z ("шоколад") shovqin beradi, "mini" esa kerakli turni yuqoriga chiqaradi.
    Nomda o'ziga xos so'z bo'lmasa — bo'sh (bu manbadan so'ralmaydi)."""
    if all(t.generic for t in tokens):
        return ""
    return _join(t.orig for t in tokens if not t.generic or (not t.unit and t.orig == t.en))[:80]


def web_queries(tokens: list[Token]) -> list[str]:
    """Butun internet qidiruvi uchun: kirillcha to'liq nom, keyin katalogdagi yozuv (takrorsiz, ko'pi bilan 2 ta)."""
    out: list[str] = []
    for q in (_join(t.ru if t.generic else t.orig for t in tokens), _join(t.orig for t in tokens)):
        if q and q not in out:
            out.append(q[:120])
    return out[:2]


def _form_hit(form: str, title: str, strict: bool = False) -> bool:
    """So'z sarlavhada bormi: o'zagi biror so'zning BOSHIDA uchrashi kerak (`clear` ≠ `cleanse`, `men` ≠ `cement`);
    qisqa so'z (≤3 harf) — butun so'z bo'lib. `strict` (brend) — o'zak deyarli to'liq: `olivia` ≠ `оливковое`."""
    if not form:
        return False
    if re.search(r"\d", form):
        return form in title
    n = len(form)
    stem = form if n <= 4 else (form[:n - 1] if (n < 6 or strict) else form[:n - 2])
    tail = r"(?![0-9a-zа-я])" if n <= 3 else ""
    return re.search(r"(?<![0-9a-zа-я])" + re.escape(stem) + tail, title) is not None


def match_score(tokens: list[Token], title: str, plain: bool = False) -> float:
    """Sarlavha tovar nomiga qanchalik mos (0..1): topilgan so'zlar ulushi. BREND (qo'shtirnoqdagi yoki birinchi
    o'ziga xos so'z) topilmasa — jarima: tur va ta'm mos kelgani bilan boshqa brend tovari kerak emas. Nomda o'ziga
    xos so'z umuman bo'lmasa — moslik «o'rta»dan oshmaydi."""
    t = _units((title or "").lower().replace("ё", "е"))
    t_plain = t.replace("-", "").replace(" ", "")
    items = [x for x in tokens if x.ru not in _SKIP_IN_SCORE]
    if not items or not t.strip():
        return 0.0
    words = [w for w in re.findall(r"[0-9a-zа-я]+", t) if len(w) >= 4]
    hits = spec_total = brand_hits = 0
    for x in items:
        forms = [x.ru] if x.unit else [x.ru.replace("ё", "е"), x.en, x.orig]
        hit = any(_form_hit(f, t, x.brand) or (not x.unit and "-" in f and len(f) > 5 and f.replace("-", "") in t_plain) for f in forms)
        if not hit and not x.unit:
            # Yozuv farqi (transliteratsiya: fudje/фадж emas, lekin alenka/аленка, roshen/рошен, sladonej/сладонеж kabi)
            hit = any(_similar(f, w, 0.9 if x.brand else 0.84) for f in forms if len(f) >= 5 for w in words)
        hits += hit
        if not x.generic:
            spec_total += 1
        if x.brand:
            brand_hits += hit
    score = hits / len(items)
    if plain:                       # ikki tovar nomini solishtirish: faqat mos so'zlar ulushi (brend jarimasi/chegarasiz)
        return round(score, 2)
    if spec_total and not brand_hits:
        score *= 0.4
    elif not spec_total:
        score = min(score, 0.55)
    return round(score, 2)


def name_similarity(tokens: list[Token], other_name: str) -> float:
    """Ikki tovar nomi qanchalik bir xil tovarni bildiradi (0..1) — bir xil shtrix-kodli, lekin boshqa kompaniyada boshqacha
    yozilgan nom uchun. O'lcham so'zlari hisobga olinmaydi (biri "1kg", boshqasi "kg" yozgan bo'lishi mumkin)."""
    words = [t for t in tokens if not t.unit] or tokens
    return match_score(words, other_name, plain=True)


def _similar(form: str, word: str, ratio: float = 0.84) -> bool:
    """So'z sarlavhadagi so'zga yozuvi bilan yaqinmi — bir-ikki harf farqi (uzunligi yaqin so'zlar uchun)."""
    if abs(len(form) - len(word)) > 2 or form[0] != word[0]:
        return False
    return difflib.SequenceMatcher(None, form, word).ratio() >= ratio


def confidence(score: float) -> str:
    return "HIGH" if score >= HIGH_SCORE else ("MEDIUM" if score >= GOOD_SCORE else "LOW")


# ======================= IMZO (begona host manzili faqat server qaytargani) =======================
def sign(url: str) -> str:
    return hmac.new(JWT_SECRET_KEY.encode(), b"product-image:" + url.encode(), hashlib.sha256).hexdigest()[:40]


def verify(url: str, sig) -> bool:
    return isinstance(sig, str) and bool(sig) and hmac.compare_digest(sign(url), sig)


# ======================= MANBALAR =======================
class _Gate:
    """Manba tezligi (so'rovlar orasidagi oraliq) va ketma-ket xatoda vaqtincha to'xtatish."""

    def __init__(self, name: str, interval: float):
        self.name, self.interval = name, interval
        self._next = 0.0
        self.fails = 0
        self.level = 0
        self.paused_until = 0.0

    def paused(self) -> bool:
        return time.monotonic() < self.paused_until

    async def wait(self) -> None:
        if image_lookup._fetcher is not None:      # testlar — kutilmaydi
            return
        now = time.monotonic()
        at = max(now, self._next)
        self._next = at + self.interval
        if at > now:
            await asyncio.sleep(at - now)

    def ok(self) -> None:
        self.fails = self.level = 0

    def fail(self, *, hard: bool = False) -> None:
        self.fails += 1
        if hard or self.fails >= 3:
            self.fails = 0
            self.level = min(self.level + 1, 3)
            self.paused_until = time.monotonic() + (120, 600, 3600)[self.level - 1]

    def reset(self) -> None:
        self._next = self.paused_until = 0.0
        self.fails = self.level = 0


_gates = {"off": _Gate("Open Food Facts (nom)", OFF_INTERVAL), "web": _Gate("Internet qidiruvi", WEB_INTERVAL)}


def web_enabled() -> bool:
    """Butun internet bo'yicha qidiruv yoqilganmi (admin sozlamasi yoki `.env` kaliti) — `web_images.snapshot()`."""
    return bool(web_images.snapshot()["enabled"])


def providers(*, bulk: bool = False) -> list[str]:
    """Qaysi manbalar ishlatiladi. Ommaviy vazifada internet qidiruvi yoqilgan bo'lsa faqat o'sha (Open Food Facts nom
    qidiruvi API'si daqiqasiga ~8 ta — minglab tovarga juda sekin); yoqilmagan bo'lsa — o'sha sekin, lekin bepul yo'l."""
    if bulk:
        return ["web"] if web_enabled() else ["off"]
    return ["off", "web"] if web_enabled() else ["off"]


async def _fetch(url: str, *, headers: Optional[dict] = None, max_bytes: int = 2 * 1024 * 1024) -> tuple[int, dict, bytes]:
    if image_lookup._fetcher is not None:
        return await image_lookup._fetcher(url)
    async with httpx.AsyncClient(timeout=httpx.Timeout(12.0), follow_redirects=True,
                                 headers={"User-Agent": image_lookup.USER_AGENT, **(headers or {})}) as client:
        async with client.stream("GET", url) as resp:
            chunks, size = [], 0
            async for part in resp.aiter_bytes():
                size += len(part)
                if size > max_bytes:
                    raise ValueError("too large")
                chunks.append(part)
            return resp.status_code, {k.lower(): v for k, v in resp.headers.items()}, b"".join(chunks)


def _query_string(params: dict) -> str:
    return "&".join(f"{k}={quote(str(v), safe='')}" for k, v in params.items())


async def _off_search(tokens: list[Token]) -> list[dict]:
    q = brand_query(tokens)
    if not q:
        return []                       # nomda o'ziga xos so'z yo'q — bu manba faqat shovqin qaytaradi
    url = OFF_SEARCH_URL + "?" + _query_string({"q": q, "langs": "ru,en,uz", "page_size": 12, "fields": OFF_FIELDS})
    status, _h, body = await _fetch(url)
    if status in (429, 503):
        raise RuntimeError(f"limit (HTTP {status})")
    if status != 200:
        return []
    data = json.loads(body.decode("utf-8", "replace"))
    out = []
    for hit in data.get("hits") or []:
        if not isinstance(hit, dict):
            continue
        brands = hit.get("brands")
        hit = {**hit, "brands": ", ".join(str(b).strip() for b in brands) if isinstance(brands, list) else (brands or "")}
        c = image_lookup._candidate("openfoodfacts-name", "Open Food Facts (nom bo‘yicha)", str(hit.get("code") or ""), hit)
        if c:
            c["title"] = _join([c["name"], c["brand"], c["quantity"]])
            c["page_url"] = f"https://world.openfoodfacts.org/product/{c['barcode']}" if c["barcode"] else ""
            out.append(c)
    return out


def web_barcode(barcodes) -> str:
    """Veb qidiruviga yaroqli birinchi shtrix-kod: haqiqiy EAN/UPC (do'konning ichki `2…` kodlari emas)."""
    for b in barcodes or ():
        c = image_lookup.normalize_barcode(b)
        if len(c) in (8, 12, 13, 14) and not (c.startswith("2") and len(c) in (8, 13)):
            return c
    return ""


async def _web_search(query: str) -> list[dict]:
    """Bitta veb so'rov → nomzodlar. Yaroqsiz manbalar (fotobank, retsept, ijtimoiy tarmoq), ichki manzillar, juda
    kichik va banner shaklidagi rasmlar tashlanadi."""
    cfg = web_images.snapshot()
    out = []
    for r in await web_images.run(query):
        image, title = r["image"].strip(), r["title"].strip()
        if not image or not public_url_ok(image):
            continue
        kind = web_images.site_kind(image, r["page"], r["site"])
        if kind == "BLOCKED":
            continue
        w, h = r["width"], r["height"]
        if w and h and (min(w, h) < MIN_WEB_SIDE or max(w, h) / min(w, h) > MAX_WEB_ASPECT):
            continue
        thumb = r["thumb"].strip()
        out.append({"source": cfg["provider"], "source_name": r["site"] or urlparse(image).hostname or "internet",
                    "barcode": "", "name": title, "brand": "", "quantity": "", "title": title,
                    "image_url": image, "thumb_url": thumb if thumb.startswith("https://") else image,
                    "page_url": r["page"], "license": NAME_LICENSE, "shop": kind == "SHOP",
                    **({"width": w, "height": h} if w and h else {})})
    return out


def _rank(tokens: list[Token], found: list[dict]) -> list[dict]:
    out = []
    for c in found:
        score = match_score(tokens, c.pop("title", "") or c.get("name", ""))
        if score < MIN_SCORE:
            continue
        c.update(match="NAME", score=score, confidence=confidence(score))
        if not image_lookup.allowed_image_url(c["image_url"]):
            c["sig"] = sign(c["image_url"])
        out.append(c)
    return out


def _order(c: dict) -> float:
    """Saralash kaliti: moslik, teng bo'lsa — do'kon/marketpleys rasmi (toza tovar kartasi) va kattaroq rasm oldinda."""
    return -(c["score"] + (0.05 if c.get("shop") else 0) + (0.02 if min(c.get("width", 0), c.get("height", 0)) >= 500 else 0))


async def search(name: str, *, use: Optional[list[str]] = None, limit: int = MAX_CANDIDATES, barcodes=()) -> dict:
    """Nom bo'yicha nomzodlar: {"candidates": [...], "errors": [...], "queries": [...], "providers": [...]}.
    Nomzod `image_lookup` nomzodi bilan bir xil shaklda + `match="NAME"`, `score`, `confidence`, `page_url`,
    begona host bo'lsa `sig`. Moslik bo'yicha kamayish tartibida; manba xatosi qidiruvni to'xtatmaydi.
    `barcodes` — internet qidiruvida oxirgi urinish sifatida shtrix-kodning o'zi ham so'raladi (do'kon sahifalarida
    shtrix-kod yozilgan bo'ladi); natija baribir nom bilan solishtiriladi."""
    tokens = parse_name(name)
    await web_images.config()
    use = providers() if use is None else use
    out: dict = {"candidates": [], "errors": [], "queries": [], "providers": use}
    if not tokens:
        return out

    async def run(pid: str) -> list[dict]:
        gate = _gates[pid]
        if pid == "off" and await off_index.ready():
            # Mahalliy rasm bazasi: tarmoqsiz va limitsiz — bir nechta urinish o'sha yerda (so'z o'zagi, ikki yozuv)
            out["queries"].append("local: " + " ".join(t.orig for t in tokens if not t.generic))
            try:
                return _rank(tokens, await off_index.by_name(tokens))
            except Exception as e:  # noqa: BLE001 — baza band: bu manba o'tkazib yuboriladi
                out["errors"].append(f"Mahalliy rasm bazasi: {str(e)[:80] or type(e).__name__}")
                return []
        if pid == "web" and not web_enabled():
            return []
        if gate.paused():
            out["errors"].append(f"{gate.name}: vaqtincha to‘xtatilgan (limit yoki xato)")
            return []
        queries = [brand_query(tokens)] if pid == "off" else web_queries(tokens) + [web_barcode(barcodes)]
        ranked: list[dict] = []
        for q in dict.fromkeys(q for q in queries if q):
            await gate.wait()
            out["queries"].append(f"{pid}: {q}")
            try:
                found = await (_off_search(tokens) if pid == "off" else _web_search(q))
                gate.ok()
            except web_images.AuthError as e:
                gate.fail(hard=True)
                out["errors"].append(f"{gate.name}: {e}")
                break
            except web_images.LimitError as e:
                gate.fail(hard=True)
                out["errors"].append(f"{gate.name}: {e}")
                break
            except Exception as e:  # noqa: BLE001 — tarmoq/limit: manba o'tkazib yuboriladi
                gate.fail(hard="limit" in str(e))
                out["errors"].append(f"{gate.name}: {str(e)[:80] or type(e).__name__}")
                break
            ranked += _rank(tokens, found)
            if any(c["score"] >= GOOD_SCORE for c in ranked):
                break
        return ranked

    seen: set[str] = set()
    for group in await asyncio.gather(*(run(pid) for pid in use if pid in _gates)):
        for c in group:
            if c["image_url"] not in seen:
                seen.add(c["image_url"])
                out["candidates"].append(c)
    out["candidates"].sort(key=_order)
    out["candidates"] = out["candidates"][:limit]
    return out


async def find(name: str, barcodes: list[str], tenant_id: Optional[int] = None) -> dict:
    """Bitta tovar uchun to'liq qidiruv (admin dialogi): {"candidates", "checked", "errors", "match", "hint", "via"}.
    1) mahalliy rasm bazasi (bo'lsa) — shtrix-kod bo'yicha, darhol; 2) Open Food Facts API — shtrix-kod bo'yicha
    (yangi qo'shilgan tovarlar uchun); shu bilan BIR VAQTDA nom bo'yicha qidiruv ham boshlanadi — shtrix-kod topilsa
    u bekor qilinadi, topilmasa natijasi tayyor turadi; 3) nom bo'yicha aniq mos kelgani yo'q bo'lsa va internet
    qidiruvi yoqilgan bo'lsa — butun internet (nom, keyin shtrix-kod). Nom bo'yicha topilgani `match="NAME"`."""
    out: dict = {"candidates": [], "checked": [], "errors": [], "match": "BARCODE", "hint": "", "via": "api"}
    barcodes = [b for b in barcodes if b]
    await web_images.config()
    local = await off_index.ready()
    # 0) Platforma rasmlari: boshqa kompaniya shu shtrix-kodga yuklagan rasm — eng aniq manba (aynan shu tovar)
    try:
        pooled = await image_pool.lookup(tenant_id, barcodes, name or "") if tenant_id is not None else []
    except Exception:  # noqa: BLE001 — indeks band: keyingi manbalar
        pooled = []
    if pooled:
        extra = []
        if local:
            try:
                extra = await off_index.by_barcodes(barcodes)
            except Exception:  # noqa: BLE001
                extra = []
        out.update(candidates=pooled + extra, via="platform",
                   checked=[c for c in dict.fromkeys(image_lookup.normalize_barcode(b) for b in barcodes) if len(c) >= 8][:image_lookup.MAX_BARCODES])
        return out
    if local and barcodes:
        try:
            found = await off_index.by_barcodes(barcodes)
        except Exception:  # noqa: BLE001 — baza band: API yo'li
            found = []
        if found:
            out.update(candidates=found, via="local",
                       checked=[c for c in dict.fromkeys(image_lookup.normalize_barcode(b) for b in barcodes) if len(c) >= 8][:image_lookup.MAX_BARCODES])
            return out
    name_task = asyncio.create_task(search(name or "", use=["off"]))
    try:
        api = await image_lookup.lookup(barcodes) if barcodes else {"candidates": [], "checked": [], "errors": []}
    except BaseException:
        name_task.cancel()
        raise
    out.update(checked=api["checked"], errors=list(api["errors"]))
    if api["candidates"]:
        name_task.cancel()
        out["candidates"] = api["candidates"]
        return out
    by_name = await name_task
    cands, errors = by_name["candidates"], by_name["errors"]
    if web_enabled() and not any(c["score"] >= HIGH_SCORE for c in cands):
        web = await search(name or "", use=["web"], barcodes=barcodes)
        errors += web["errors"]
        have = {c["image_url"] for c in cands}
        cands = sorted(cands + [c for c in web["candidates"] if c["image_url"] not in have], key=_order)[:MAX_CANDIDATES]
    out["errors"] += errors
    if cands:
        out.update(candidates=cands, match="NAME",
                   hint=("Shtrix-kod bo'yicha topilmadi" if barcodes else "Tovarda shtrix-kod yo'q")
                        + " — nomi bo'yicha o'xshash rasmlar topildi. Tovarga mosligini tekshirib tanlang.")
    elif not barcodes:
        out["hint"] = "Tovarda shtrix-kod yo'q, nomi bo'yicha ham rasm topilmadi — rasmni qo'lda yuklang."
    else:
        out["hint"] = "Shtrix-kod va nom bo'yicha ochiq manbalarda rasm topilmadi — rasmni qo'lda yuklang."
    return out


# ======================= BEGONA SAYTDAN XAVFSIZ YUKLAB OLISH =======================
def _public_ip(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    mapped = getattr(ip, "ipv4_mapped", None)
    return (mapped or ip).is_global and not ip.is_multicast


def _check_url(url: str) -> tuple[str, int]:
    """(host, port) yoki ValueError. Faqat http/https, standart port, login/parolsiz, ichki nomlar yo'q."""
    try:
        u = urlparse(url)
        port = u.port
    except ValueError:
        raise ValueError("Rasm manzili noto'g'ri")
    host = (u.hostname or "").lower().rstrip(".")
    if u.scheme not in ("http", "https") or not host or u.username or u.password:
        raise ValueError("Rasm manzili noto'g'ri")
    default = 443 if u.scheme == "https" else 80
    if port not in (None, default):
        raise ValueError("Rasm manzili nostandart portda — rad etildi")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".lan", ".home", ".corp")) or "." not in host and ":" not in host:
        raise ValueError("Rasm manzili ichki tarmoqqa qaragan — rad etildi")
    literal = host.strip("[]")
    if re.fullmatch(r"[0-9.]+", literal) or ":" in literal:
        if not _public_ip(literal):
            raise ValueError("Rasm manzili ichki tarmoqqa qaragan — rad etildi")
    return host, default


def public_url_ok(url: str) -> bool:
    try:
        _check_url(url)
        return True
    except ValueError:
        return False


async def _resolve_public(host: str, port: int) -> str:
    """Host → bitta ommaviy IP. Yechilgan manzillarning BIRORTASI ichki bo'lsa ham rad (aralash javob — hujum belgisi)."""
    literal = host.strip("[]")
    if _public_ip(literal):
        return literal
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=2)     # SOCK_STREAM
    except OSError:
        raise ValueError("Rasm manzili topilmadi (DNS)")
    ips = [info[4][0] for info in infos]
    if not ips or not all(_public_ip(ip) for ip in ips):
        raise ValueError("Rasm manzili ichki tarmoqqa qaragan — rad etildi")
    return next((ip for ip in ips if ":" not in ip), ips[0])


async def _get_pinned(url: str, host: str, ip: str) -> tuple[int, dict, bytes]:
    """So'rov tekshirilgan IP ning o'ziga ketadi; TLS sertifikati va SNI — asl host nomi bo'yicha."""
    u = urlparse(url)
    target = f"{u.scheme}://{'[' + ip + ']' if ':' in ip else ip}{u.path or '/'}{'?' + u.query if u.query else ''}"
    async with httpx.AsyncClient(timeout=httpx.Timeout(12.0), follow_redirects=False) as client:
        async with client.stream("GET", target, headers={"Host": host, "User-Agent": image_lookup.USER_AGENT, "Accept": "image/*,*/*;q=0.5"},
                                 extensions={"sni_hostname": host} if u.scheme == "https" else {}) as resp:
            chunks, size = [], 0
            async for part in resp.aiter_bytes():
                size += len(part)
                if size > images.MAX_UPLOAD_BYTES:
                    raise ValueError("too large")
                chunks.append(part)
            return resp.status_code, {k.lower(): v for k, v in resp.headers.items()}, b"".join(chunks)


async def download_public(url: str) -> bytes:
    """Ixtiyoriy ommaviy saytdan rasm baytlari (SSRF himoyasi bilan). Xato — ValueError (o'zbekcha matn)."""
    current = url
    for _hop in range(MAX_REDIRECTS + 1):
        host, port = _check_url(current)
        try:
            if image_lookup._fetcher is not None:
                status, headers, body = await image_lookup._fetcher(current)
            else:
                status, headers, body = await _get_pinned(current, host, await _resolve_public(host, port))
        except ValueError as e:
            raise ValueError("Rasm juda katta" if str(e) == "too large" else str(e))
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"Rasm yuklab olinmadi: {str(e)[:80] or type(e).__name__}")
        if status in (301, 302, 303, 307, 308) and headers.get("location"):
            current = urljoin(current, headers["location"])
            continue
        break
    else:
        raise ValueError("Rasm manzili juda ko'p yo'naltiradi")
    if status != 200:
        raise ValueError(f"Rasm yuklab olinmadi: HTTP {status}")
    ctype = (headers.get("content-type") or "").split(";")[0].strip().lower()
    if ctype and not ctype.startswith("image/"):
        raise ValueError(f"Manzil rasm emas ({ctype})")
    if not body:
        raise ValueError("Rasm bo'sh")
    return body


async def download(url: str) -> bytes:
    """Nomzod rasmi: ruxsat etilgan manba hosti — avvalgi yo'l (`image_lookup.download`), boshqasi — `download_public`."""
    if image_lookup.allowed_image_url(url):
        return await image_lookup.download(url)
    return await download_public(url)
