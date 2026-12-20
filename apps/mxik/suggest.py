"""Tovarga eng yaqin Tasnif (MXIK) takliflari — tanlagichda qidirishdan OLDIN ko'rsatiladi.

Manbalar, ishonchlilik tartibida:
1. shtrix-kod aniq mosligi (haqiqiy GS1 kod; Tasnif'dagi bosh nollar e'tiborga olinmaydi) —
   Tasnif qatorining nomi tovar nomi bilan umumiy so'zsiz bo'lsa 60 va ogohlantirish;
2. O'RGANILGAN tanlovlar (`mxik_choices`): aynan shu nom uchun avval tanlangan kod (98),
   o'xshash nom uchun tanlangan kod (trigram o'xshashlik, 60–95);
3. Tasnif bo'yicha nom o'xshashligi: to'liq matnli qidiruv (so'z + prefiks, lotin/kirill
   farqsiz) bilan nomzodlar, keyin baholash — kam uchraydigan so'z ko'proq og'irlikda (IDF),
   so'zlar noaniq mos kelishi mumkin (gosht/goshti, pechene/pechenye), kategoriya (pozitsiya)
   so'zlari yarim og'irlikda, satr o'xshashligi, brend va hajm bonuslari.

Natija 2 daqiqa keshlanadi (tanlov yozilganda tozalanadi). Faqat o'qiydi va faqat TAKLIF
qiladi: kodni odam tanlab tasdiqlaydi."""
from __future__ import annotations

import math
import re
import time
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from apps.mxik import service, translit
from apps.mxik.fill import is_real_gtin
from apps.mxik.models import MxikChoice, MxikCode

try:  # rapidfuzz — C tezligida; bo'lmasa difflib (bir xil ma'noli nisbat, sekinroq)
    from rapidfuzz.fuzz import ratio as _rf_ratio

    def _ratio(a: str, b: str) -> float:
        return _rf_ratio(a, b) / 100.0
except Exception:  # noqa: BLE001
    def _ratio(a: str, b: str) -> float:
        return SequenceMatcher(None, a, b).ratio()

# O'lchov/qadoq so'zlari — nom o'xshashligida hisobga olinmaydi
STOP = {"dona", "sht", "shtuk", "kg", "gr", "gram", "gramm", "ml", "litr", "lt", "upak", "upakovka", "pack",
        "pak", "pcs", "va", "bilan", "uchun", "the", "and", "yangi", "new"}
MAX_TOKENS = 6
CANDIDATES = 300
MIN_SCORE = 0.28
CACHE_TTL = 120.0
CACHE_MAX = 500
FTS = ("to_tsvector('simple', coalesce(name,'') || ' ' || coalesce(brand_name,'') || ' ' || "
       "coalesce(position_name,'') || ' ' || coalesce(subposition_name,''))")

_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)  # faqat harflardan iborat so'zlar (har alifboda)
_NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")


@dataclass
class Suggestion:
    code: str
    name: str
    barcode: str | None
    brand: str | None
    unit: str | None
    score: int      # 0–100
    why: str        # «shtrix-kod mos» / «avvalgi tanlov (3 marta)» / «nomi o'xshash: 2/3 so'z, brend mos»

    def as_dict(self) -> dict:
        return asdict(self)


# --------------------------------------------------------------------------- matn yordamchilari

def canon(text_: str) -> str:
    """Taqqoslash uchun yagona ko'rinish: kichik lotin, apostrofsiz, faqat harf/raqam va bo'shliq."""
    t = translit.to_latin(translit.normalize(text_ or ""), "")
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def tokens(text_: str) -> list[str]:
    """Ma'noli so'zlar: 3+ harf, o'lchov so'zlari va raqam bilan boshlanadigan hajmlar (1kg, 900g) tashlanadi."""
    return [w for w in canon(text_).split() if len(w) >= 3 and w not in STOP and not w[0].isdigit()]


def numbers(text_: str) -> set[str]:
    """Nomdagi hajm/miqdor raqamlari (1.5L → 1.5, 900G → 900) — Tasnif qadoq variantini ajratadi."""
    out = set()
    for n in _NUM_RE.findall(text_ or ""):
        n = n.replace(",", ".")
        if "." in n:
            n = n.rstrip("0").rstrip(".")
        out.add(n)
    return out


def _words(name: str) -> list[str]:
    """Bazada qidirish uchun tovar nomining ma'noli so'zlari (asl alifboda), uzunlari oldin."""
    out = []
    for w in _WORD_RE.findall(name or ""):
        c = canon(w)
        if len(w) >= 3 and c and c not in STOP:
            out.append(w)
    out.sort(key=len, reverse=True)
    return out[:MAX_TOKENS]


def _tok_score(a: str, b: str) -> float:
    """So'z mosligi darajasi: aynan — 1.0; biri ikkinchisining boshi (gosht/goshti, ≥4 harf) — 0.85;
    juda o'xshash (≥5 harf, 85%) — 0.75; aks holda 0 (aynan mos so'z prefiksdan ustun turadi:
    «шакар» rafinad qatori «Шакардан конфет»dan oldin)."""
    if a == b:
        return 1.0
    m = min(len(a), len(b))
    if m >= 4 and (a.startswith(b) or b.startswith(a)):
        return 0.85
    return 0.75 if m >= 5 and _ratio(a, b) >= 0.85 else 0.0


def _tok_match(a: str, b: str) -> bool:
    return _tok_score(a, b) > 0.0


def _prefix(term: str) -> str:
    """tsquery prefiksi: 5+ harfli so'zning oxirgi 1–2 harfi tashlanadi (гўшти → гўшт:* — гўшт, гўштли ham)."""
    return term if len(term) < 5 else term[: max(4, len(term) - 2)]


def _fts_query(words: list[str]) -> str:
    """Barcha so'zlarning barcha alifbo variantlari, prefiks bilan, OR orqali ('simple' lug'at)."""
    terms: list[str] = []
    for w in words:
        for v in translit.variants(w):
            t = re.sub(r"[^\w]+", "", v.replace("ʻ", ""), flags=re.UNICODE).lower()
            if len(t) >= 2 and t not in terms:
                terms.append(t)
    return " | ".join(f"{_prefix(t)}:*" for t in terms)


def _unit(r: MxikCode) -> str | None:
    return r.strict_unit or r.recommended_unit


# --------------------------------------------------------------------------- kesh

_CACHE: dict[tuple, tuple[float, list[Suggestion]]] = {}
_DF: dict[str, tuple[float, int]] = {}


def invalidate_cache() -> None:
    _CACHE.clear()


def _cache_get(key: tuple) -> list[Suggestion] | None:
    hit = _CACHE.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_TTL:
        return list(hit[1])
    return None


def _cache_put(key: tuple, value: list[Suggestion]) -> None:
    if len(_CACHE) >= CACHE_MAX:
        _CACHE.clear()
    _CACHE[key] = (time.monotonic(), list(value))


# --------------------------------------------------------------------------- manbalar

async def _by_barcode(session: AsyncSession, barcodes: list[str], name: str = "") -> list[Suggestion]:
    """Shtrix-kod bo'yicha. Tasnif'dagi shtrix-kod ba'zan boshqa tovarga yozilgan bo'ladi — nomi bilan
    umumiy so'zi bo'lmasa taklif ogohlantirish bilan va past baho (60) bilan qaytadi."""
    out: list[Suggestion] = []
    p_tokens = set(tokens(name))
    for b in barcodes:
        b = (b or "").strip()
        if not b.isdigit() or not is_real_gtin(b):
            continue
        conds = [MxikCode.barcode == b]
        bare = b.lstrip("0")
        if bare:
            conds.append(func.ltrim(MxikCode.barcode, "0") == bare)
        rows = list((await session.execute(select(MxikCode).where(or_(*conds)).order_by(MxikCode.code).limit(5))).scalars().all())
        for r in rows:
            score = 100 if len(rows) == 1 else 90
            why = "shtrix-kod mos" if len(rows) == 1 else "shtrix-kod mos (bir nechta kod)"
            if p_tokens and not any(_tok_match(t, m) for t in p_tokens for m in tokens(f"{r.name or ''} {r.brand_name or ''}")):
                score = 60
                why += ", lekin nomi boshqacha — tekshiring"
            out.append(Suggestion(r.code, r.name, r.barcode, r.brand_name, _unit(r), score, why))
    return out


async def _learned(session: AsyncSession, name: str, limit: int) -> list[Suggestion]:
    """O'rganilgan tanlovlar: aynan shu nom (98) va o'xshash nom (trigram, 60–95)."""
    c = canon(name)[:200]
    if not c:
        return []
    out: list[Suggestion] = []
    seen: set[str] = set()
    try:
        exact = (await session.execute(
            select(MxikChoice, MxikCode).outerjoin(MxikCode, MxikCode.code == MxikChoice.code)
            .where(MxikChoice.canon_name == c).order_by(MxikChoice.hits.desc(), MxikChoice.updated_at.desc()).limit(limit)
        )).all()
    except Exception:  # noqa: BLE001 — jadval hali yo'q (eski nusxa) bo'lsa ham takliflar ishlaydi
        await session.rollback()
        return []
    for ch, r in exact:
        seen.add(ch.code)
        out.append(Suggestion(ch.code, (r.name if r else ch.name), r.barcode if r else None, r.brand_name if r else None,
                              _unit(r) if r else None, 98, f"avvalgi tanlov ({ch.hits} marta)"))
    try:
        sim = func.similarity(MxikChoice.canon_name, c)
        fuzzy = (await session.execute(
            select(MxikChoice, MxikCode, sim).outerjoin(MxikCode, MxikCode.code == MxikChoice.code)
            .where(text("canon_name % :c").bindparams(c=c), MxikChoice.canon_name != c)
            .order_by(sim.desc(), MxikChoice.hits.desc()).limit(limit + 3)
        )).all()
    except Exception:  # noqa: BLE001 — pg_trgm yo'q bo'lsa faqat aniq nom bo'yicha
        fuzzy = []
    for ch, r, s in fuzzy:
        if ch.code in seen or s is None or float(s) < 0.45:
            continue
        seen.add(ch.code)
        out.append(Suggestion(ch.code, (r.name if r else ch.name), r.barcode if r else None, r.brand_name if r else None,
                              _unit(r) if r else None, min(95, round(60 + 35 * float(s))),
                              f"o'xshash tovar uchun tanlangan: «{ch.name[:60]}» ({ch.hits} marta)"))
    return out


async def _candidates(session: AsyncSession, name: str) -> list[MxikCode]:
    """Tasnif nomzodlari: to'liq matnli qidiruv (so'z/prefiks), mosligi ko'p va nomi qisqa qatorlar oldin;
    bo'lmasa — ILIKE bo'yicha (indeks bo'lmasa ham ishlaydi)."""
    words = _words(name)
    if not words:
        return []
    q = _fts_query(words)
    if q:
        try:
            stmt = (
                select(MxikCode)
                .where(text(f"{FTS} @@ to_tsquery('simple', :q)").bindparams(q=q))
                .order_by(text(f"ts_rank_cd({FTS}, to_tsquery('simple', :q)) DESC").bindparams(q=q), func.length(MxikCode.name), MxikCode.code)
                .limit(CANDIDATES)
            )
            rows = list((await session.execute(stmt)).scalars().all())
            if rows:
                return rows
        except Exception:  # noqa: BLE001 — tsquery/indeks muammosi bo'lsa pastdagi yo'l
            await session.rollback()
    conds = [col.ilike(f"%{v}%") for w in words for v in translit.variants(w) for col in (MxikCode.name, MxikCode.brand_name)]
    return list((await session.execute(
        select(MxikCode).where(or_(*conds)).order_by(func.length(MxikCode.name), MxikCode.code).limit(CANDIDATES)
    )).scalars().all())


async def _idf_weights(session: AsyncSession, toks: list[str]) -> dict[str, float]:
    """So'z og'irligi: kam uchraydigan so'z (brend, aniq tovar) — katta, «сув»/«ичимлик» kabi keng so'z — kichik."""
    try:
        total = max(1, await service.count_codes(session))
    except Exception:  # noqa: BLE001
        return {}
    out: dict[str, float] = {}
    for t in toks:
        hit = _DF.get(t)
        if hit and time.monotonic() - hit[0] < 600:
            df = hit[1]
        else:
            try:
                term = _prefix(t) + ":*"
                df = int((await session.execute(
                    select(func.count()).select_from(MxikCode).where(text(f"{FTS} @@ to_tsquery('simple', :q)").bindparams(q=term))
                )).scalar() or 0)
            except Exception:  # noqa: BLE001
                await session.rollback()
                df = total // 100
            if len(_DF) > 5000:
                _DF.clear()
            _DF[t] = (time.monotonic(), df)
        out[t] = 1.0 + math.log((total + 1) / (df + 1))
    return out


def rank_by_name(name: str, rows: list[MxikCode], weights: dict[str, float] | None = None) -> list[Suggestion]:
    """Nomzod qatorlarni tovar nomiga yaqinligi bo'yicha baholaydi (0–100)."""
    p_tokens = list(dict.fromkeys(tokens(name)))
    p_canon = canon(name)
    p_nums = numbers(name)
    if not p_tokens:
        return []
    w = {t: (weights or {}).get(t, 1.0) for t in p_tokens}
    wsum = sum(w.values()) or 1.0
    scored: list[tuple[float, MxikCode, str]] = []
    for r in rows:
        main = set(tokens(f"{r.name or ''} {r.brand_name or ''}"))
        ctx = set(tokens(f"{r.position_name or ''} {r.subposition_name or ''}")) - main
        hit_w = 0.0
        hits = 0
        for t in p_tokens:
            best_main = max((_tok_score(t, m) for m in main), default=0.0)
            if best_main > 0:
                hit_w += best_main * w[t]
                hits += 1
                continue
            best_ctx = max((_tok_score(t, c) for c in ctx), default=0.0)
            if best_ctx > 0:
                hit_w += 0.5 * best_ctx * w[t]
                hits += 1
        if not hits:
            continue
        overlap = hit_w / wsum
        ratio = _ratio(p_canon, canon(r.name or ""))
        # brend bonusi — faqat ko'p so'zli nomda (bir so'zli «NON» brend «Non stop» ga adashmasin)
        brand = len(p_tokens) >= 2 and bool(r.brand_name) and any(_tok_match(t, b) for t in p_tokens for b in tokens(r.brand_name))
        size = bool(p_nums) and bool(p_nums & numbers(r.name or ""))
        score = min(1.0, 0.55 * overlap + 0.30 * ratio + (0.1 if brand else 0.0) + (0.1 if size else 0.0))
        if score < MIN_SCORE:
            continue
        why = f"nomi o'xshash: {hits}/{len(p_tokens)} so'z" + (", brend mos" if brand else "") + (", hajm mos" if size else "")
        scored.append((score, r, why))
    scored.sort(key=lambda t: (-t[0], len(t[1].name or ""), t[1].code))
    return [Suggestion(r.code, r.name, r.barcode, r.brand_name, _unit(r), round(s * 100), why) for s, r, why in scored]


async def suggest(session: AsyncSession, name: str, barcodes: list[str], limit: int = 3) -> list[Suggestion]:
    """Eng yaqin `limit` ta taklif: shtrix-kod → o'rganilgan tanlovlar → Tasnif nom o'xshashligi; kod bo'yicha
    takrorsiz (eng yuqori baho qoladi), baho bo'yicha tartiblangan."""
    bcs = tuple(sorted({(b or "").strip() for b in barcodes if (b or "").strip()}))
    key = (canon(name), bcs, limit)
    cached = _cache_get(key)
    if cached is not None:
        return cached
    found: list[Suggestion] = []
    found += await _by_barcode(session, list(bcs), name)
    found += await _learned(session, name, limit)
    strong = [s for s in found if s.score >= 90]
    if _words(name) and len(strong) < limit:
        rows = await _candidates(session, name)
        weights = await _idf_weights(session, tokens(name)) if rows else {}
        found += rank_by_name(name, rows, weights)
    best: dict[str, Suggestion] = {}
    for s in found:
        if s.code not in best or s.score > best[s.code].score:
            best[s.code] = s
    out = sorted(best.values(), key=lambda s: -s.score)[:limit]
    _cache_put(key, out)
    return out
