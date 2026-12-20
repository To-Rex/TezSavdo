"""Mahalliy o'zbekcha matn → ovoz — Gapiring v2 (`pip install gapiring`, CPU, tarmoqsiz).

MX Agent'ning real vaqtli ovozli suhbati (`/retail-admin/ai/voice`) o'zbekcha javoblarni brauzer
`SpeechSynthesis` o'rniga shu modul orqali o'qiydi. Standart model — **Gapiring Large v2** (int8, 346 MB):
server sinfidagi eng yaxshi sifat; Edge v2 (117 MB) faqat `GAPIRING_MODEL=edge` bilan tanlanadi.
Ovoz — `f1` (standart, ayol) yoki `m1`, rol — `assistant`, ohang — `warm` (barchasi env orqali).

Model birinchi ishlatishda yuklanadi (Docker image'da oldindan yuklab qo'yiladi: `HF_HOME=/opt/gapiring`);
keyin xotirada turadi. Sintez alohida bir ipli `ThreadPoolExecutor` da (CPU og'ir ish — event loop
bloklanmaydi); `stream()` bo'laklarni 24 kHz mono float32 sifatida beradi — HTTP qatlami ularni 16-bit
PCM (base64 NDJSON) qilib brauzerga darhol uzatadi.

Model yoki paket bo'lmasa `configured()/status()` buni aytadi — sahifa avtomatik brauzer ovoziga qaytadi,
deploy buzilmaydi. Model fayllari CC BY 4.0, kod MIT (Gapiring by Gapi — Kyutai Pocket TTS asosida).
"""
from __future__ import annotations

import asyncio
import importlib.util
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor

log = logging.getLogger(__name__)

SAMPLE_RATE = 24000
DEFAULT_MODEL = "large"
DEFAULT_PRECISION = "int8"
DEFAULT_VOICE = "f1"
DEFAULT_ROLE = "assistant"
DEFAULT_MANNER = "warm"
MAX_TEXT = 4000

MODELS = ("large", "edge", "nano")
PRECISIONS = ("int8", "full")
VOICES = ("f1", "m1")
ROLES = ("operator", "assistant", "assistant_formal", "narrator", "emotional")
MANNERS = (
    "neutral", "warm", "cheerful", "empathetic", "calm", "dictation", "persuasive", "brisk", "serious",
    "soothing", "book", "article", "news", "tale", "angry", "upset", "irritated", "worried", "tired",
    "sceptical", "confused", "hurried", "joking", "grateful", "curious", "friendly", "elderly",
)

def workers() -> int:
    """Bir vaqtda nechta TTS oqimi generatsiya qiladi (bitta model, bir nechta ipli)."""
    raw = (os.getenv("GAPIRING_WORKERS") or "").strip()
    if raw:
        try:
            return max(1, min(16, int(raw)))
        except ValueError:
            pass
    return max(2, min(4, os.cpu_count() or 2))


_pool = ThreadPoolExecutor(max_workers=workers(), thread_name_prefix="gapiring")
_lock = threading.Lock()
_state: dict[str, object] = {"engine": None, "model": DEFAULT_MODEL, "precision": DEFAULT_PRECISION,
                             "voices": [], "voice": DEFAULT_VOICE, "error": ""}
_END = object()


def configured() -> bool:
    """`gapiring` paketi o'rnatilganmi (model hali yuklanmagan bo'lishi mumkin)."""
    try:
        return importlib.util.find_spec("gapiring") is not None
    except Exception:  # noqa: BLE001
        return False


def _env(name: str, default: str) -> str:
    return (os.getenv(name) or "").strip() or default


def settings() -> dict:
    model = _env("GAPIRING_MODEL", DEFAULT_MODEL).lower()
    if model not in MODELS:
        model = DEFAULT_MODEL
    precision = _env("GAPIRING_PRECISION", DEFAULT_PRECISION).lower()
    if precision not in PRECISIONS or (model == "edge" and precision == "full"):
        precision = DEFAULT_PRECISION
    voice = _env("GAPIRING_VOICE", DEFAULT_VOICE).lower()
    if voice not in VOICES:
        voice = DEFAULT_VOICE
    role = _env("GAPIRING_ROLE", DEFAULT_ROLE).lower()
    if role not in ROLES:
        role = DEFAULT_ROLE
    manner = _env("GAPIRING_MANNER", DEFAULT_MANNER).lower()
    if manner not in MANNERS:
        manner = DEFAULT_MANNER
    try:
        threads = max(1, min(16, int(_env("GAPIRING_THREADS", "2"))))
    except ValueError:
        threads = 2
    normalize = _env("GAPIRING_NORMALIZE", "literary").lower()
    if normalize not in ("literary", "conversational", "none", "off"):
        normalize = "literary"
    long_role = _env("GAPIRING_LONG_ROLE", "narrator").lower()
    if long_role not in ROLES:
        long_role = "narrator"
    long_manner = _env("GAPIRING_LONG_MANNER", "article").lower()
    if long_manner not in MANNERS:
        long_manner = "article"
    try:
        long_chars = max(120, min(2000, int(_env("GAPIRING_LONG_CHARS", "220"))))
    except ValueError:
        long_chars = 220
    return {
        "model": model, "precision": precision, "voice": voice, "role": role, "manner": manner,
        "long_role": long_role, "long_manner": long_manner, "long_chars": long_chars,
        "threads": threads, "normalize": None if normalize in ("none", "off") else normalize,
        "path": (os.getenv("GAPIRING_PATH") or "").strip(),
        "workers": workers(),
    }


def status(refresh: bool = False) -> dict:
    """Sahifa uchun holat: model yuklanganmi, qaysi model/ovoz, oxirgi xato. Model YUKLANMAYDI."""
    cfg = settings()
    # Model yuklanayotganda `_lock` band bo'ladi — sahifa so'rovi event loop'ini bloklamaslik uchun
    # holatni bloklamay o'qiymiz (GIL ostida lug'at snapshot'i yetarli).
    if refresh:
        _state["error"] = ""
    loaded = _state["engine"] is not None
    model = str(_state.get("model") or cfg["model"]) if loaded else cfg["model"]
    voices = list(_state.get("voices") or ()) if loaded else []
    out = {
        "engine": "gapiring", "available": configured(), "loaded": loaded,
        "model": model, "precision": cfg["precision"], "voice": cfg["voice"],
        "role": cfg["role"], "manner": cfg["manner"], "sample_rate": SAMPLE_RATE,
        "voices": voices or list(VOICES), "workers": cfg["workers"], "error": str(_state.get("error") or ""),
    }
    if cfg["model"] == "large":
        out["label"] = f"Gapiring Large v2 · {out['voice']}"
    elif cfg["model"] == "edge":
        out["label"] = f"Gapiring Edge v2 · {out['voice']}"
    else:
        out["label"] = f"Gapiring {cfg['model']} · {out['voice']}"
    return out


def forget() -> None:
    """Keshni tashlash (testlar / model almashtirilganda)."""
    with _lock:
        _state.update(engine=None, model=DEFAULT_MODEL, precision=DEFAULT_PRECISION, voices=[], error="")


def _load_sync():
    with _lock:
        if _state["engine"] is not None:
            return _state["engine"]
        cfg = settings()
        try:
            if not configured():
                raise RuntimeError("gapiring paketi o'rnatilmagan")
            from gapiring import Gapiring

            opts = {"threads": cfg["threads"], "normalize": cfg["normalize"]}
            if cfg["path"]:
                engine = Gapiring(path=cfg["path"], **opts)
            elif cfg["model"] == "large":
                engine = Gapiring("large", precision=cfg["precision"], **opts)
            else:
                engine = Gapiring(cfg["model"], **opts)
            # Ovoz holatlarini oldindan hisoblaymiz: bir nechta ipli bir vaqtda stream qilganda
            # kesh urinishlari (voice_state) bo'lmasin — har bir so'rov faqat o'qiydi.
            tts = getattr(engine, "_tts", None)
            if tts is not None and hasattr(tts, "voice_state"):
                for name in list(getattr(engine, "voices", ()) or ()):
                    try:
                        tts.voice_state(name)
                    except Exception as exc:  # noqa: BLE001 — qolgan ovozlar baribir ishlaydi
                        log.warning("Gapiring ovoz holati tayyorlanmadi (%s): %s", name, str(exc)[:160])
            _state.update(
                engine=engine,
                model=str(getattr(engine, "model", cfg["model"]) or cfg["model"]),
                precision=cfg["precision"],
                voices=list(getattr(engine, "voices", ()) or ()),
                error="",
            )
            log.info("Gapiring yuklandi: model=%s, ovozlar=%s, workerlar=%s",
                     _state["model"], _state["voices"], cfg["workers"])
            return engine
        except Exception as e:  # noqa: BLE001 — sabab status()/HTTP javobida ko'rinadi
            _state["error"] = f"{type(e).__name__}: {str(e)[:300]}"
            raise


async def ensure_loaded():
    """Modelni yuklaydi (yoki keshdan qaytaradi). Bloklamaydi — sintez ipli navbatida."""
    if _state["engine"] is not None:
        return _state["engine"]
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_pool, _load_sync)


async def warmup() -> bool:
    """Ilova ishga tushganda modelni fonda tayyorlash (birinchi savol kutmasin)."""
    if not configured() or (os.getenv("GAPIRING_WARMUP") or "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    try:
        await ensure_loaded()
        return True
    except Exception as e:  # noqa: BLE001 — ilova ishlashda davom etadi (brauzer ovozi zaxira)
        log.warning("Gapiring warmup: %s", str(e)[:300])
        return False


def _next_chunk(gen):
    try:
        return next(gen)
    except StopIteration:
        return _END


def _close_gen(gen) -> None:
    close = getattr(gen, "close", None)
    if close is not None:
        try:
            close()
        except Exception:  # noqa: BLE001
            pass


async def stream_chunks(text: str, voice: str | None = None):
    """Matndan Gapiring audio bo'laklari (float32, 24 kHz mono) — async generator."""
    engine = await ensure_loaded()
    cfg = settings()
    voices = tuple(getattr(engine, "voices", ()) or ())
    wanted = (voice or cfg["voice"]).strip().lower()
    if wanted and voices and wanted not in voices:
        raise ValueError(f"Ovoz {wanted!r} mavjud emas: {', '.join(voices)}")
    if not wanted:
        wanted = voices[0] if voices else cfg["voice"]
    # Uzun matn (bir necha gap/paragraf) — narrator roli paragraf bo'lib, uzluksizroq va tabiiyroq o'qiydi;
    # qisqa dialog javoblari — assistant + warm. Bu Gapiring'ning ichki bo'laklashini kamaytiradi.
    role, manner = cfg["role"], cfg["manner"]
    if len(" ".join(str(text or "").split())) >= int(cfg.get("long_chars") or 220):
        long_role, long_manner = cfg.get("long_role") or "narrator", cfg.get("long_manner") or "article"
        if long_role in ROLES and long_manner in MANNERS:
            role, manner = long_role, long_manner
    loop = asyncio.get_running_loop()
    gen = await loop.run_in_executor(
        _pool,
        lambda: engine.stream(text, voice=wanted, role=role, manner=manner),
    )
    try:
        while True:
            chunk = await loop.run_in_executor(_pool, _next_chunk, gen)
            if chunk is _END:
                break
            yield chunk
    finally:
        try:
            await loop.run_in_executor(_pool, _close_gen, gen)
        except Exception:  # noqa: BLE001
            pass


async def spoken_text(text: str, voice: str | None = None) -> str:
    """Gapiring normalizatoridan o'tgan matn (raqamlar so'z bilan) — brauzer aks-sadosini aniqlash uchun."""
    try:
        engine = await ensure_loaded()
        said = getattr(engine, "said", None)
        if said is None:
            return text
        loop = asyncio.get_running_loop()
        out = await loop.run_in_executor(_pool, lambda: said(text))
        return str(out or text)
    except Exception:  # noqa: BLE001 — yordamchi maydon; xatosi TTS ni to'xtatmaydi
        return text


def to_pcm16(audio) -> bytes:
    """float32 [-1..1] → 16-bit little-endian PCM baytlar."""
    import numpy as np

    arr = np.asarray(audio, dtype=np.float32).reshape(-1)
    if arr.size == 0:
        return b""
    return (np.clip(arr, -1.0, 1.0) * 32767.0).astype("<i2", copy=False).tobytes()
