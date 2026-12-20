"""IKPU (MXIK) haqiqiyligini KATALOG bo'yicha tekshirish — modul rad etishini kutmasdan.

Egasining talabi (2026-11-27): backend o'zi tekshirsin va to'g'ri kelmaganlarini alohida ko'rsatsin. `fiscal/codes.py`
modul rad etgan cheklardan topadi; bu yerda — kompaniyaning HAMMA faol tovari, ikki manba bilan solishtirib:

  1. Tasnif ma'lumotnomasi (markaziy `mxik_codes`, `apps/mxik`):
       * NOT_IN_TASNIF  — kod ma'lumotnomada yo'q (eskirgan yoki xato terilgan);
       * BARCODE_OTHER  — tovarning shtrix-kodi Tasnifda BOSHQA kodga biriktirilgan (modul ham shuni tekshiradi:
                          «ИКПУ … не совпадает со штрих-кодом товара …»);
       * UNIT_MISMATCH  — tovar tortma (kg), kodning Tasnifdagi birligi esa donali.
  2. Katalogning o'zi — begona kodni QO'SHNILARI fosh qiladi (til va alifboga bog'liq emas):
       * NAME_OUTLIER     — nomi bir xil so'z bilan boshlanadigan tovarlar (VAFLI …, QURUT …) boshqa guruhda, bu esa yolg'iz;
       * CATEGORY_OUTLIER — o'z kategoriyasidagi tovarlar boshqa guruhlarda, bu esa yolg'iz.
     Bu ikkitasi — SHUBHA, hukm emas: odam ko'rib tasdiqlaydi.

Nega nom Tasnif nomi bilan to'g'ridan-to'g'ri solishtirilmaydi: Tasnif nomlari o'zbekcha kirillda, do'kon tovarlari
ko'pincha ruscha lotinda («SOK», «PECHENYE») — bunday solishtirish yuzlab yolg'on signal berardi. Qo'shnilar bilan
solishtirish esa aynan shu do'konning o'z odatiga tayanadi.

Ehtiyot choralari: ma'lumotnoma to'liq yuklanmagan bo'lsa (kompaniya kodlarining yarmidan kami topilsa) «Tasnifda yo'q»
tekshiruvi O'TKAZILMAYDI — aks holda hamma tovar xato bo'lib chiqardi; shtrix-kod faqat haqiqiy GS1 kodi bo'lsa
solishtiriladi (ichki `2…` kodlar emas). Faqat o'qiydi, hech narsa yozmaydi.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.mxik.fill import is_real_gtin, is_valid_mxik
from apps.mxik.models import MxikCode
from apps.mxik.suggest import canon, tokens
from apps.product.models import Category, Product, ProductBarcode

MAX_PRODUCTS = 60000
TASNIF_MIN_COVERAGE = 0.5      # kodlarning shuncha qismi ma'lumotnomada topilmasa — ma'lumotnoma to'liq emas deb olinadi
NAME_GROUP_MIN = 12            # «o'xshash nomli» guruhda kamida shuncha tovar bo'lsa xulosa qilinadi
CATEGORY_GROUP_MIN = 30
COMMON_SHARE = 0.15            # guruhda shuncha ulushi bor bob — «odatiy»
COHERENT_SHARE = 0.85          # odatiy boblar guruhning shuncha qismini qoplasa — guruh izchil
PIECE_UNITS = {"dona", "sht", "shtuk", "shtuka", "ta", "juft", "komplekt", "toplam"}


@dataclass
class Item:
    """Katalog qatori — faqat tekshiruvga kerak ustunlar."""
    id: int
    name: str
    mxik: str
    weighed: bool
    category_id: int | None
    barcodes: list[str] = field(default_factory=list)

    @property
    def chapter(self) -> str:
        return self.mxik[:3]


@dataclass
class Flag:
    product_id: int
    issue: str
    detail: str
    tips: list[tuple[str, str]] = field(default_factory=list)     # (taklif qilinadigan kod, asosi)


@dataclass
class Report:
    flags: list[Flag]
    checked: int = 0               # IKPU'si to'g'ri shakldagi faol tovarlar
    codes: int = 0                 # ulardagi har xil kodlar
    in_tasnif: int = 0             # shulardan ma'lumotnomada topilgani
    tasnif_ready: bool = False     # ma'lumotnoma to'liqmi («Tasnifda yo'q» tekshiruvi o'tkazildimi)


def bare(barcode: str) -> str:
    return (barcode or "").strip().lstrip("0") or "0"


def head_word(name: str) -> str | None:
    """Nomning birinchi ma'noli so'zi (lotinga keltirilgan): «VAFLI "CHOCO BREAK" 18GR» → vafli."""
    words = tokens(name)
    return words[0] if words else None


def is_piece_unit(unit: str | None) -> bool:
    words = canon(unit or "").split()
    return bool(words) and words[0] in PIECE_UNITS


async def load_catalog(session: AsyncSession, company_id: int | None) -> list[Item]:
    """Kompaniyaning faol, IKPU'si 17 raqamli tovarlari shtrix-kodlari bilan."""
    q = (select(Product.id, Product.name, Product.mxik_code, Product.is_weighted, Product.category_id)
         .where(Product.deleted_at.is_(None), Product.is_active.is_(True), Product.mxik_code.isnot(None))
         .order_by(Product.id).limit(MAX_PRODUCTS))
    if company_id is not None:
        q = q.where(Product.company_id == company_id)
    items = {pid: Item(pid, name or "", (mxik or "").strip(), bool(weighed), category_id)
             for pid, name, mxik, weighed, category_id in (await session.execute(q)).all() if is_valid_mxik(mxik)}
    ids = list(items)
    for chunk in (ids[i:i + 5000] for i in range(0, len(ids), 5000)):
        rows = await session.execute(select(ProductBarcode.product_id, ProductBarcode.barcode)
                                     .where(ProductBarcode.product_id.in_(chunk)).order_by(ProductBarcode.id))
        for pid, barcode in rows.all():
            items[pid].barcodes.append((barcode or "").strip())
    return list(items.values())


async def tasnif_codes(control: AsyncSession, codes: set[str]) -> dict[str, tuple[str, str | None]]:
    """Kod → (rasmiy nom, biriktirilgan birlik) — ma'lumotnomada borlari."""
    found: dict[str, tuple[str, str | None]] = {}
    wanted = sorted(codes)
    for chunk in (wanted[i:i + 5000] for i in range(0, len(wanted), 5000)):
        rows = await control.execute(select(MxikCode.code, MxikCode.name, MxikCode.strict_unit).where(MxikCode.code.in_(chunk)))
        for code, name, unit in rows.all():
            found[code] = (name or "", unit)
    return found


async def tasnif_barcodes(control: AsyncSession, barcodes: set[str]) -> dict[str, list[tuple[str, str]]]:
    """Shtrix-kod (bosh nollarsiz) → Tasnifda unga biriktirilgan (kod, nom)lar."""
    variants: set[str] = set()
    for b in barcodes:
        core = bare(b)
        variants.update({b, core, core.zfill(13), core.zfill(14)})
    out: dict[str, list[tuple[str, str]]] = defaultdict(list)
    wanted = sorted(variants)
    for chunk in (wanted[i:i + 5000] for i in range(0, len(wanted), 5000)):
        rows = await control.execute(select(MxikCode.barcode, MxikCode.code, MxikCode.name)
                                     .where(MxikCode.barcode.in_(chunk)).order_by(MxikCode.code))
        for barcode, code, name in rows.all():
            entry = (code, name or "")
            if entry not in out[bare(barcode)]:
                out[bare(barcode)].append(entry)
    return out


def check_tasnif(items: list[Item], known: dict[str, tuple[str, str | None]]) -> tuple[list[Flag], bool]:
    """Ma'lumotnomada yo'q kodlar. Ma'lumotnoma to'liq bo'lmasa — hech narsa (ikkinchi qiymat False)."""
    codes = {i.mxik for i in items}
    if not codes or len(codes & set(known)) < TASNIF_MIN_COVERAGE * len(codes):
        return [], False
    return [Flag(i.id, "NOT_IN_TASNIF", "Bu kod Tasnif ma'lumotnomasida yo'q — eskirgan yoki xato terilgan bo'lishi mumkin")
            for i in items if i.mxik not in known], True


def check_barcodes(items: list[Item], by_barcode: dict[str, list[tuple[str, str]]]) -> list[Flag]:
    """Shtrix-kodi Tasnifda boshqa kodga biriktirilgan tovarlar (bir nechta shtrix-kodning hech biri joriy kodga to'g'ri kelmasa)."""
    flags = []
    for item in items:
        real = [b for b in item.barcodes if is_real_gtin(b)]
        bound = [(b, by_barcode[bare(b)]) for b in real if by_barcode.get(bare(b))]
        if not bound or any(item.mxik in {code for code, _ in codes} for _, codes in bound):
            continue
        barcode, codes = bound[0]
        names = "; ".join(f"{code} — {name}" if name else code for code, name in codes[:2])
        flags.append(Flag(item.id, "BARCODE_OTHER", f"Shtrix-kod {barcode} Tasnifda boshqa kodga biriktirilgan: {names}",
                          tips=[(code, "shtrix-kod Tasnifda shu kodga biriktirilgan") for code, _ in codes[:2]]))
    return flags


def check_units(items: list[Item], known: dict[str, tuple[str, str | None]]) -> list[Flag]:
    """Tortma tovar, kodning biriktirilgan birligi esa donali."""
    flags = []
    for item in items:
        name, unit = known.get(item.mxik, ("", None))
        if item.weighed and is_piece_unit(unit):
            flags.append(Flag(item.id, "UNIT_MISMATCH",
                              f"Tovar tortma (kg), kodning Tasnifdagi birligi — «{unit}»" + (f" ({name})" if name else "")))
    return flags


def _loners(group: list[Item], minimum: int) -> tuple[list[Item], list[tuple[str, int]]]:
    """Guruhdagi YOLG'IZ boblar: guruh izchil (bir-ikki odatiy bob deyarli hammasini qoplaydi), bu tovarning bobi esa
    guruhda bitta. Qaytaradi: yolg'izlar va odatiy boblar (bob, soni) — ko'pi oldin."""
    if len(group) < minimum:
        return [], []
    chapters = Counter(i.chapter for i in group)
    common = [(c, n) for c, n in chapters.most_common() if n / len(group) >= COMMON_SHARE]
    if not common or sum(n for _, n in common) / len(group) < COHERENT_SHARE:
        return [], []
    usual = {c for c, _ in common}
    return [i for i in group if i.chapter not in usual and chapters[i.chapter] == 1], common


def _usual_code(group: list[Item], chapter: str) -> tuple[str, int] | None:
    """Guruhning odatiy bobidagi eng ko'p uchraydigan kod va uni nechta tovar olgani."""
    codes = Counter(i.mxik for i in group if i.chapter == chapter)
    return codes.most_common(1)[0] if codes else None


def check_name_neighbours(items: list[Item]) -> list[Flag]:
    """Nomi bir xil so'z bilan boshlanadigan tovarlar ichida yolg'iz guruhda turganlar."""
    groups: dict[str, list[Item]] = defaultdict(list)
    for item in items:
        word = head_word(item.name)
        if word:
            groups[word].append(item)
    flags = []
    for word, group in groups.items():
        loners, common = _loners(group, NAME_GROUP_MIN)
        for item in loners:
            chapter, n = common[0]
            usual = _usual_code(group, chapter)
            flags.append(Flag(
                item.id, "NAME_OUTLIER",
                f"«{word.upper()}» bilan boshlanadigan {len(group)} ta tovardan {n} tasi {chapter}… guruhida, bu esa {item.chapter}… da — yolg'iz",
                tips=[(usual[0], f"o'xshash nomli {usual[1]} ta tovarda shu kod")] if usual else []))
    return flags


def check_categories(items: list[Item], names: dict[int, str]) -> list[Flag]:
    """O'z kategoriyasidagi tovarlar ichida yolg'iz guruhda turganlar."""
    groups: dict[int, list[Item]] = defaultdict(list)
    for item in items:
        if item.category_id:
            groups[item.category_id].append(item)
    flags = []
    for category_id, group in groups.items():
        loners, common = _loners(group, CATEGORY_GROUP_MIN)
        usual = ", ".join(f"{c}… ({n} ta)" for c, n in common[:3])
        for item in loners:
            flags.append(Flag(item.id, "CATEGORY_OUTLIER",
                              f"«{names.get(category_id) or 'Kategoriya'}» kategoriyasidagi {len(group)} ta tovar asosan {usual} guruhlarida, "
                              f"bu esa {item.chapter}… da — yolg'iz"))
    return flags


async def run(session: AsyncSession, control: AsyncSession | None, company_id: int | None) -> Report:
    """Butun katalogni tekshiradi. `control` — Tasnif ma'lumotnomasi sessiyasi; berilmasa yoki ma'lumotnoma hali
    yuklanmagan bo'lsa, faqat katalogning o'z ichidagi tekshiruvlar o'tkaziladi."""
    items = await load_catalog(session, company_id)
    report = Report(flags=[], checked=len(items), codes=len({i.mxik for i in items}))
    if not items:
        return report
    if control is not None:
        try:
            known = await tasnif_codes(control, {i.mxik for i in items})
            by_barcode = await tasnif_barcodes(control, {b for i in items for b in i.barcodes if is_real_gtin(b)})
        except Exception:  # noqa: BLE001 — markaziy jadval hali yo'q bo'lsa ham qolgan tekshiruvlar ishlaydi
            await control.rollback()
            known, by_barcode = {}, {}
        report.in_tasnif = len(known)
        missing, report.tasnif_ready = check_tasnif(items, known)
        report.flags += missing
        report.flags += check_barcodes(items, by_barcode)
        report.flags += check_units(items, known)
    report.flags += check_name_neighbours(items)
    category_ids = {i.category_id for i in items if i.category_id}
    names: dict[int, str] = {}
    if category_ids:
        ids = sorted(category_ids)
        for chunk in (ids[i:i + 5000] for i in range(0, len(ids), 5000)):
            names.update(dict((await session.execute(select(Category.id, Category.name).where(Category.id.in_(chunk)))).all()))
    report.flags += check_categories(items, names)
    return report
