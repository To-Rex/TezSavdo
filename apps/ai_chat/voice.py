"""MX Agent: ovozli savol — gapirilgan savol matnga aylantiriladi, foydalanuvchi uni ko'rib (kerak bo'lsa tuzatib) yuboradi.

Yo'l: brauzer mikrofondan yozib oladi va 16 kHz mono WAV qilib yuboradi (`ai.html`) → server faylni tekshiradi
(`read_wav`: haqiqiy PCM WAV, mono, 16 bit, ko'pi bilan `MAX_SECONDS`, jim emas) → **2026-12-17 dan MX Agent
yo'llari FAQAT mahalliy `tinyasr` ishlatadi** (egasining talabi: ovoz doim avtomatik yoqilgan, bulutli provayder
ishlatilmaydi). Quyidagi bulutli transkripsiya yordamchilari (`transcribe`, `capable`, `choose`) eski moslik /
kelajak uchun qolgan, lekin `_voice_heard` ularni chaqirmaydi. Ovoz SERVERDA SAQLANMAYDI va API loglariga
tushmaydi (faqat chiquvchi so'rov qatori, tanasiz); suhbatga faqat foydalanuvchi yuborgan matn yoziladi.

Manba (`settings()["engine"]`) eski sozlama — hozir e'tiborga olinmaydi; amalda har doim `local` (`tinyasr`):
  * `local` — `tinyasr` (serverning o'zida, `apps/ai_chat/tinyasr.py`): o'zbek modeli, tarmoqsiz, bepul.

Ovozni taniydigan provayderlar (`VOICE_KINDS`, hozir ishlatilmaydi):
  * ChatGPT (OpenAI) — `/audio/transcriptions`, model `gpt-4o-transcribe`;
  * Groq — o'sha format, model `whisper-large-v3` (serverdagi `GROQ_API_KEY` ham);
  * Gemini — `generateContent` ga ovoz qismi bilan, provayderda tanlangan model.
  Claude, DeepSeek va boshqalar ovoz qabul qilmaydi — ular bilan ishlaydigan kompaniyada tugma «provayder kerak» deydi.

Qaysi provayder: administrator tanlagani (`ai_settings.voice.provider_id`), bo'lmasa suhbatda tanlangani (ovozni tanisa),
bo'lmasa ro'yxatdagi birinchi mosi (standart provayder oldinda). Administrator ovozli savolni butunlay o'chira oladi
(`enabled`) — standart holatda yoqilgan: ovoz faqat foydalanuvchi tugmani bosganda va suhbatning o'zi ketadigan provayderga
boradi.

Sarf `ai_usage` ga (`source = VOICE`): tokenlar provayder bergan bo'lsa — o'shalar, bo'lmasa ovoz uzunligidan taxmin
(1 soniya ≈ 32 token, `estimated`); narx — daqiqasiga (`PER_MINUTE`) yoki Gemini'da token narxidan. Cheklov qo'yilgan
bo'lsa ovozli savol ham shu cheklovga bo'ysunadi.
"""
from __future__ import annotations

import array
import base64
import math
import re
import struct
import sys
import time
from dataclasses import dataclass, field
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from apps.ai_chat import providers, tinyasr, usage
from apps.ai_chat.models import AiUsage

VOICE_KINDS = ("openai", "groq", "gemini")
# Manba: mahalliy (tinyasr) / bulutli provayder / avtomatik. Standart `auto` — model bo'lsa mahalliy, bo'lmasa avvalgidek.
ENGINES = {"auto": "Avtomatik (mahalliy bo'lsa shu)", "local": "Mahalliy (tinyasr)", "provider": "Provayder (bulut)"}
ENGINE_KEYS = tuple(ENGINES)
MODELS = {"openai": "gpt-4o-transcribe", "groq": "whisper-large-v3"}      # gemini — provayderda tanlangan model
# Daqiqasiga narx (AQSh dollari) — provayderlarning e'lon qilingan narxi; taxminiy
PER_MINUTE = {"gpt-4o-transcribe": Decimal("0.006"), "gpt-4o-mini-transcribe": Decimal("0.003"), "whisper-1": Decimal("0.006"),
              "whisper-large-v3": Decimal("0.00185"), "whisper-large-v3-turbo": Decimal("0.000667")}
TOKENS_PER_SECOND = 32         # tokenlar berilmaganda taxmin (Gemini hisobi bo'yicha: 1 soniya ovoz — 32 token)

MAX_SECONDS = 120              # brauzer 2 daqiqada o'zi to'xtatadi; server biroz zaxira bilan qabul qiladi
MAX_BYTES = 6 * 1024 * 1024
MIN_SECONDS = 0.4
SILENT_PEAK = 250              # 16 bitli namunaning eng katta qiymati shundan past — ovoz yo'q (jim)
MAX_TEXT = 4000
TIMEOUT = 60.0

LANGS = {"auto": "Avto", "uz": "O'zbekcha", "ru": "Русский", "en": "English"}
# Whisper uslubidagi modellar uchun «oldingi matn» — tilni va yozuvni (o'zbekcha — lotin) shu tomonga og'diradi
HINTS = {
    "uz": "Bugungi sotuvlar qancha? Mijozning qarzi, tovar qoldig'i, ombor, kassa, chegirma, keshbek, 1C.",
    "ru": "Сколько продаж сегодня? Долг клиента, остаток товара, склад, касса, скидка, кэшбэк, 1С.",
    "en": "How many sales today? Customer debt, stock balance, warehouse, cash desk, discount, cashback.",
}
HINTS["auto"] = HINTS["uz"]
GEMINI_PROMPT = (
    "Transcribe the speech in this audio exactly as spoken. Output ONLY the transcript — no quotes, labels, comments or "
    "translation. The speaker is asking a store management assistant about sales, customers, debts, products, stock, "
    "warehouses, cash desks, prices, discounts, cashback or 1C. Write Uzbek in the Latin alphabet (o', g', sh, ch, ng), "
    "keep Russian in Cyrillic and English as spoken. Write numbers with digits. If there is no speech, output nothing.")
GEMINI_LANG = {"uz": " The speech is in Uzbek.", "ru": " The speech is in Russian.", "en": " The speech is in English."}
# Jim yoki shovqinli yozuvda tanish modellar «o'ylab topadigan» tayyor iboralar — matn sifatida qaytarilmaydi
_HALLUCINATIONS = ("продолжение следует", "субтитры", "amara.org", "dimatorzok", "thank you for watching",
                   "thanks for watching", "subtitles by", "редактор субтитров", "спасибо за просмотр")


class VoiceRefused(Exception):
    """Fayl qabul qilinmadi (foydalanuvchiga ko'rsatiladigan sabab)."""


@dataclass
class Wav:
    rate: int
    seconds: float
    peak: int
    samples: array.array = field(default_factory=lambda: array.array("h"))   # 16 bitli mono namunalar (mahalliy model uchun)


@dataclass
class Heard:
    text: str
    model: str
    usage: dict = field(default_factory=dict)     # input / output (provayder bergan bo'lsa)
    engine: str = "provider"                      # `local` | `provider` — sarf va sahifa shuni ko'rsatadi


# --------------------------------------------------------------------------- fayl

def read_wav(raw: bytes, *, min_seconds: float = MIN_SECONDS) -> Wav:
    """Brauzer yuborgan ovoz: PCM WAV, mono, 16 bit, 8–48 kHz. Boshqasi — rad (provayderga faqat tekshirilgan fayl boradi)."""
    if not raw:
        raise VoiceRefused("Ovoz yozilmadi")
    if len(raw) > MAX_BYTES:
        raise VoiceRefused(f"Yozuv juda uzun — ko'pi bilan {MAX_SECONDS // 60} daqiqa")
    if len(raw) < 44 or raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise VoiceRefused("Ovoz fayli noto'g'ri (WAV kutilgan)")
    pos, fmt, data = 12, None, None
    while pos + 8 <= len(raw):
        chunk, size = raw[pos:pos + 4], struct.unpack("<I", raw[pos + 4:pos + 8])[0]
        body = pos + 8
        if chunk == b"fmt " and size >= 16 and body + 16 <= len(raw):
            fmt = struct.unpack("<HHIIHH", raw[body:body + 16])
        elif chunk == b"data":
            data = raw[body:body + min(size, len(raw) - body)]
            break
        pos = body + size + (size & 1)
    if fmt is None or data is None:
        raise VoiceRefused("Ovoz fayli noto'g'ri (WAV kutilgan)")
    audio_format, channels, rate, _rate_bytes, _block, bits = fmt
    if audio_format != 1 or channels != 1 or bits != 16 or not 8000 <= rate <= 48000:
        raise VoiceRefused("Ovoz fayli noto'g'ri: mono 16 bitli PCM WAV kutilgan")
    samples = array.array("h")
    samples.frombytes(data[:len(data) - len(data) % 2])
    if sys.byteorder != "little":
        samples.byteswap()
    seconds = len(samples) / rate
    if seconds < min_seconds:
        raise VoiceRefused("Juda qisqa — tugmani bosib, savolingizni ayting")
    if seconds > MAX_SECONDS + 5:
        raise VoiceRefused(f"Yozuv juda uzun — ko'pi bilan {MAX_SECONDS // 60} daqiqa")
    peak = max(abs(min(samples)), abs(max(samples))) if samples else 0
    if peak < SILENT_PEAK:
        raise VoiceRefused("Ovoz eshitilmadi — mikrofon ulanganini va ovozi o'chirilmaganini tekshiring")
    return Wav(rate=rate, seconds=seconds, peak=peak, samples=samples)


def lang_of(value) -> str:
    v = str(value or "").strip().lower()
    return v if v in LANGS else "auto"


# --------------------------------------------------------------------------- provayder

def capable(cfg: providers.ProviderConfig) -> bool:
    return cfg.kind in VOICE_KINDS and bool(cfg.api_key)


def model_of(cfg: providers.ProviderConfig) -> str:
    return MODELS.get(cfg.kind) or cfg.model


def choose(configs: list[providers.ProviderConfig], *, setting: int = 0, preferred=None) -> providers.ProviderConfig | None:
    """Administrator tanlagani → suhbatda tanlangani → birinchi mosi. Ovozni taniydigan provayder bo'lmasa None."""
    able = [c for c in configs if capable(c)]
    for wanted in (setting, preferred):
        try:
            wanted = int(wanted or 0)
        except (TypeError, ValueError):
            wanted = 0
        if wanted:
            hit = next((c for c in able if c.id == wanted), None)
            if hit is not None:
                return hit
    return able[0] if able else None


async def settings(session: AsyncSession) -> dict:
    """{enabled, provider_id}: standart — yoqilgan, provayder avtomatik (0). O'qib bo'lmasa — standart."""
    try:
        raw = await usage.get_setting(session, "voice")
    except Exception:  # noqa: BLE001
        await session.rollback()
        raw = {}
    try:
        pid = int(raw.get("provider_id") or 0)
    except (TypeError, ValueError):
        pid = 0
    engine = str(raw.get("engine") or "auto").strip().lower()
    if engine not in ENGINE_KEYS:
        engine = "auto"
    return {"enabled": raw.get("enabled", True) is not False, "provider_id": pid, "engine": engine}


def clean(text: str, hint: str = "") -> str:
    """Provayder qaytargan matn: bo'sh joylar, qo'shtirnoqlar; jim yozuvdagi «o'ylab topilgan» iboralar — bo'sh."""
    out = " ".join(str(text or "").split()).strip()
    out = out.strip("\"'“”«»„").strip()
    low = out.lower().strip(" .!?…")
    if not low or any(h in low for h in _HALLUCINATIONS) or (hint and low == hint.lower().strip(" .!?…")):
        return ""
    return out[:MAX_TEXT]


def _client():
    import httpx
    return httpx.AsyncClient(timeout=TIMEOUT, transport=providers.TEST_TRANSPORT["httpx"])


async def _openai(cfg: providers.ProviderConfig, raw: bytes, lang: str) -> Heard:
    """OpenAI va Groq: `POST {base}/audio/transcriptions` (multipart)."""
    model = model_of(cfg)
    url = f"{cfg.url}/audio/transcriptions"
    form = {"model": model, "response_format": "json", "temperature": "0", "prompt": HINTS[lang]}
    if lang != "auto":
        form["language"] = lang
    started = time.perf_counter()
    try:
        async with _client() as client:
            resp = await client.post(url, data=form, files={"file": ("savol.wav", raw, "audio/wav")},
                                     headers={"Authorization": f"Bearer {cfg.api_key}"})
    except Exception as e:  # noqa: BLE001
        providers._log("POST", url, None, started, model=model, error=str(e)[:300])
        raise providers.ProviderError(f"{cfg.spec.title} bilan aloqa yo'q: {str(e)[:200] or type(e).__name__}") from e
    providers._log("POST", url, resp.status_code, started, model=model, response_text=resp.text if resp.status_code != 200 else "")
    if resp.status_code != 200:
        raise providers._status_error(cfg.spec.title, resp.status_code, providers._openai_detail(resp.text), model)
    try:
        data = resp.json()
    except ValueError as e:
        raise providers.ProviderError(f"{cfg.spec.title}: javob tushunarsiz") from e
    used = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    tokens = {"input": used.get("input_tokens"), "output": used.get("output_tokens")} if used.get("type") == "tokens" else {}
    return Heard(text=clean(data.get("text") or "", HINTS[lang]), model=model, usage=tokens)


def _gemini_body(raw: bytes, lang: str, model: str, thinking: bool) -> dict:
    body: dict = {"contents": [{"role": "user", "parts": [
        {"text": GEMINI_PROMPT + GEMINI_LANG.get(lang, "")},
        {"inline_data": {"mime_type": "audio/wav", "data": base64.b64encode(raw).decode()}}]}],
        "generationConfig": {"temperature": 0}}
    if not thinking:
        body["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 0}
    return body


async def _gemini(cfg: providers.ProviderConfig, raw: bytes, lang: str) -> Heard:
    """Gemini: ovoz qismi bilan `generateContent`. «flash» modellarda fikrlash o'chiriladi (tezroq, arzonroq); model buni
    qabul qilmasa — fikrlash sozlamasiz bir marta qayta so'raladi."""
    model = cfg.model
    url = f"{cfg.url}/models/{model}:generateContent"
    attempts = [False, True] if "flash" in model.lower() else [True]
    for n, thinking in enumerate(attempts):
        started = time.perf_counter()
        try:
            async with _client() as client:
                resp = await client.post(url, json=_gemini_body(raw, lang, model, thinking), headers={"x-goog-api-key": cfg.api_key})
        except Exception as e:  # noqa: BLE001
            providers._log("POST", url, None, started, model=model, error=str(e)[:300])
            raise providers.ProviderError(f"Gemini bilan aloqa yo'q: {str(e)[:200] or type(e).__name__}") from e
        providers._log("POST", url, resp.status_code, started, model=model, response_text=resp.text if resp.status_code != 200 else "")
        if resp.status_code == 400 and not thinking and n + 1 < len(attempts) and "thinking" in resp.text.lower():
            continue
        if resp.status_code != 200:
            raise providers._gemini_error(cfg, resp.status_code, resp.text)
        done = providers._gemini_done(cfg, resp.json())
        return Heard(text=clean(done.text), model=model, usage={"input": done.usage.get("input"), "output": done.usage.get("output")})
    raise providers.ProviderError("Gemini: javob kelmadi")


def local_ready() -> bool:
    """Mahalliy model tayyormi (kutubxona + model fayllari). Model YUKLANMAYDI — tez tekshiruv."""
    return tinyasr.available()


async def local_status(refresh: bool = False) -> tinyasr.Status:
    return await tinyasr.status_async(refresh)


def local_problem(lang: str) -> str:
    """Mahalliy tanish bu tilda ishlay oladimi — bo'lmasa sabab (bulutga qaytish uchun)."""
    return tinyasr.lang_problem(lang_of(lang))


async def transcribe_local(wav: "Wav", lang: str = "auto") -> Heard:
    """Ovoz → matn MAHALLIY modelda (tarmoqsiz, bepul). Xato — `tinyasr.LocalError` (chaqiruvchi hal qiladi:
    `local` manbada foydalanuvchiga xabar, `auto` da bulutli provayderga qaytish)."""
    lang = lang_of(lang)
    text = await tinyasr.transcribe(wav.samples, wav.rate, lang)
    code = tinyasr.model_lang(lang)
    return Heard(text=clean(text), model=f"tinyasr:{code}" if code else "tinyasr", engine="local")


async def transcribe(cfg: providers.ProviderConfig, raw: bytes, lang: str = "auto") -> Heard:
    """Ovoz → matn (bo'sh bo'lishi mumkin — gap aniqlanmadi). Xato — `providers.ProviderError`."""
    lang = lang_of(lang)
    if not capable(cfg):
        raise providers.ProviderError(f"{cfg.spec.title} ovozni matnga aylantirmaydi")
    if cfg.family == "gemini":
        return await _gemini(cfg, raw, lang)
    return await _openai(cfg, raw, lang)


# --------------------------------------------------------------------------- sarf

def cost(cfg: providers.ProviderConfig, heard: Heard, seconds: float, tokens_in: int, tokens_out: int) -> Decimal | None:
    per_minute = PER_MINUTE.get(heard.model)
    if per_minute is not None:
        return (per_minute * Decimal(str(round(seconds, 2))) / Decimal(60)).quantize(Decimal("0.000001"))
    if cfg.family == "gemini":
        return usage.cost_of(cfg, tokens_in, tokens_out)
    return None


async def record(store: AsyncSession, scope, cfg: providers.ProviderConfig | None, heard: Heard,
                 seconds: float) -> AiUsage | None:
    """Bitta ovozli savolning sarfi (`ai_usage`, source = VOICE). Mahalliy tanish (`cfg is None`) — narx 0,
    provayder yo'q; yozuv baribir qoladi (hisobotda «Mahalliy» ko'rinadi). Xatosi javobni buzmaydi."""
    tokens_in, tokens_out = heard.usage.get("input"), heard.usage.get("output")
    estimated = tokens_in is None and tokens_out is None
    if tokens_in is None:
        tokens_in = int(math.ceil(seconds * TOKENS_PER_SECOND))
    if tokens_out is None:
        tokens_out = usage.estimate_tokens(len(heard.text))
    try:
        local = cfg is None
        row = AiUsage(user_id=scope.user_id, username=scope.username or None, role=scope.role, chat_id=None, source="VOICE",
                      provider_id=None if local else cfg.id,
                      provider_kind="local" if local else cfg.kind,
                      provider_title="Mahalliy (tinyasr)" if local else (cfg.title or cfg.spec.title)[:120],
                      model=heard.model[:160], input_tokens=int(tokens_in or 0), output_tokens=int(tokens_out or 0),
                      cost=Decimal("0") if local else cost(cfg, heard, seconds, int(tokens_in or 0), int(tokens_out or 0)),
                      estimated=estimated)
        store.add(row)
        await store.commit()
        return row
    except Exception:  # noqa: BLE001
        await store.rollback()
        return None


_SPACE = re.compile(r"\s+")


def describe(cfg: providers.ProviderConfig | None) -> str:
    """Sahifa uchun: «ChatGPT (OpenAI) · gpt-4o-transcribe»."""
    if cfg is None:
        return ""
    return _SPACE.sub(" ", f"{cfg.title or cfg.spec.title} · {model_of(cfg)}").strip()


def describe_local(lang: str = "auto") -> str:
    """Sahifa uchun mahalliy manba: «Mahalliy · tinyasr (uz-Latn)» (tayyor bo'lmasa — bo'sh)."""
    return tinyasr.describe(lang_of(lang))
