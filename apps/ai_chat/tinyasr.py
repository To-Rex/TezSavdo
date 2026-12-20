"""Mahalliy ovoz tanish — `tinyasr` (https://github.com/dkaraush/tinyasr), serverning o'zida.

Nega: MX Agent'ning ovozli savoli hozir bulutdagi provayderga (OpenAI / Groq / Gemini) boradi — pul, tashqi
tarmoq va maxfiylik masalasi. `tinyasr` kichik o'zbek modeli bilan shu ishni serverda, tarmoqsiz bajaradi:
2 soniyalik yozuv ~0.1 soniyada (bir yadro), model ~37 MB.

Qanday ulanadi: `scripts/tinyasr/build.sh` statik Rust kutubxonasidan `libtinyasr_ffi.so` (C qatlam —
`scripts/tinyasr/shim.c`) va model fayllarini yig'adi; bu modul uni `ctypes` bilan yuklaydi. Fayllar bo'lmasa
`configured()` False — ilova avvalgidek bulutli provayderga murojaat qiladi (hech narsa buzilmaydi).

Sozlamalar (env):
  * `TINYASR_LIB`         — kutubxona fayli (standart: `<dir>/libtinyasr_ffi.so|.dylib`)
  * `TINYASR_MODEL_DIR`   — model papkasi (standart `/opt/tinyasr`)
  * `TINYASR_ASR`         — recognizer fayli (`.tzf`; standart: papkadagi birinchi `*.tzf`)
  * `TINYASR_VAD`         — `silero_vad.onnx`
  * `TINYASR_LANGS`       — model tili kodi (standart: ilova so'ragan til; `uz` → `uz-Latn`)
  * `TINYASR_BEAM`        — beam kengligi (standart 4; 1 — eng tez)
  * `TINYASR_THREADS`     — model iplari (standart: 0 — chaqiruvchi ipning o'zi)

Ovoz bu modulda SAQLANMAYDI: faqat xotirada, bir chaqiruv davomida. Xato `LocalError` — o'zbekcha sabab bilan;
chaqiruvchi (qoida: `apps/ai_chat/voice.py`) uni foydalanuvchiga ko'rsatadi yoki bulutga qaytadi.
"""
from __future__ import annotations

import asyncio
import ctypes
import glob
import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
log = logging.getLogger(__name__)

LIB_ENV = "TINYASR_LIB"
DIR_ENV = "TINYASR_MODEL_DIR"
ASR_ENV = "TINYASR_ASR"
VAD_ENV = "TINYASR_VAD"
LANGS_ENV = "TINYASR_LANGS"
BEAM_ENV = "TINYASR_BEAM"
THREADS_ENV = "TINYASR_THREADS"

DEFAULT_DIR = "/opt/tinyasr"
LIB_NAMES = ("libtinyasr_ffi.so", "libtinyasr_ffi.dylib", "libtinyasr_ffi.dll")
VAD_NAME = "silero_vad.onnx"
MAX_SECONDS = 130              # `voice.MAX_SECONDS` bilan bir xil tartibda (zaxira bilan)
SAMPLE_RATE = 16000            # model 16 kHz mono float kutadi
DEFAULT_BEAM = 4
MAX_TEXT = 4000

# Ilova tili → modeldagi kod. Modelda yo'q til — `lang_problem` (bulutga qaytish uchun sabab).
LANG_CODES = {
    "uz": ("uz-Latn", "uz-Latin-Russian", "uz-Cyrl"),
    "ru": ("ru",),
    "en": ("en",),
}

_status_lock = threading.Lock()
_status_cache: dict | None = None
_lib = None
_lib_origin = ""                # qaysi fayldan yuklangan (lib yo'li almashsa — qayta yuklanadi)
_lib_lock = threading.Lock()


def workers() -> int:
    """Bir vaqtda nechta tanish oqimi (shim har bir ipga o'z model nusxasini yaratadi)."""
    raw = (os.getenv("TINYASR_WORKERS") or "").strip()
    if raw:
        try:
            return max(1, min(16, int(raw)))
        except ValueError:
            pass
    return max(2, min(3, os.cpu_count() or 2))


_pool = ThreadPoolExecutor(max_workers=workers(), thread_name_prefix="tinyasr")
_warned = False


class LocalError(Exception):
    """Mahalliy tanishning xatosi (foydalanuvchiga ko'rsatiladigan o'zbekcha matn)."""


@dataclass
class Status:
    ready: bool = False
    model: str = ""                 # tanilgan model kodi (masalan `uz-Latn`)
    langs: list[str] = field(default_factory=list)
    version: int = 0
    path: str = ""
    error: str = ""                 # nima uchun tayyor emas (foydalanuvchiga qisqa)

    def as_dict(self) -> dict:
        return {"ready": self.ready, "model": self.model, "langs": list(self.langs),
                "version": self.version, "path": self.path, "error": self.error}


# --------------------------------------------------------------------------- fayllar

def model_dir() -> str:
    return (os.getenv(DIR_ENV) or DEFAULT_DIR).strip()


def lib_path() -> str:
    """Kutubxona fayli: env bo'lmasa papkadagi tanish nomlar."""
    given = (os.getenv(LIB_ENV) or "").strip()
    if given:
        return given if os.path.isfile(given) else ""
    for name in LIB_NAMES:
        path = os.path.join(model_dir(), name)
        if os.path.isfile(path):
            return path
    return ""


def model_files() -> tuple[str, str]:
    """(recognizer, vad) — yo'q bo'lsa bo'sh satrlar."""
    directory = model_dir()
    asr = (os.getenv(ASR_ENV) or "").strip()
    if not asr:
        found = sorted(glob.glob(os.path.join(directory, "*.tzf")))
        asr = found[0] if found else ""
    vad = (os.getenv(VAD_ENV) or "").strip() or os.path.join(directory, VAD_NAME)
    return (asr if os.path.isfile(asr) else ""), (vad if os.path.isfile(vad) else "")


def configured() -> bool:
    """Kutubxona va model joyidami (yuklashga urinmasdan)."""
    asr, vad = model_files()
    return bool(lib_path() and asr and vad)


# --------------------------------------------------------------------------- ctypes

def _load():
    """Kutubxona yuklanadi (fayl yo'li almashsa — yangisi; xato — `LocalError`)."""
    global _lib, _lib_origin
    path = lib_path()
    if not path:
        raise LocalError("Mahalliy ovoz modeli serverga o'rnatilmagan")
    with _lib_lock:
        if _lib is not None and _lib_origin == path:
            return _lib
        try:
            lib = ctypes.CDLL(path)
        except OSError as exc:
            raise LocalError(f"Mahalliy ovoz kutubxonasi yuklanmadi: {exc}") from exc
        lib.mx_asr_version.restype = ctypes.c_uint32
        lib.mx_asr_info.restype = ctypes.c_char_p
        lib.mx_asr_configure.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32]
        lib.mx_asr_configure.restype = ctypes.c_int
        lib.mx_asr_transcribe.argtypes = [ctypes.POINTER(ctypes.c_float), ctypes.c_size_t, ctypes.c_char_p,
                                          ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t]
        lib.mx_asr_transcribe.restype = ctypes.c_void_p
        lib.mx_asr_free.argtypes = [ctypes.c_void_p]
        lib.mx_asr_free.restype = None
        _lib = lib
        _lib_origin = path
        return lib


def _configure(lib) -> None:
    asr, vad = model_files()
    threads = _int_env(THREADS_ENV, 0)
    lib.mx_asr_configure(asr.encode(), vad.encode(), max(0, threads))


def _int_env(name: str, default: int) -> int:
    try:
        return int((os.getenv(name) or "").strip() or default)
    except ValueError:
        return default


def _read_info(lib) -> dict:
    try:
        raw = lib.mx_asr_info()
        return json.loads(ctypes.string_at(raw).decode("utf-8", "replace")) if raw else {}
    except Exception as exc:  # noqa: BLE001 — bufer buzuq bo'lsa ham sahifa ishlaydi
        log.warning("tinyasr info o'qilmadi: %s", exc)
        return {}


# --------------------------------------------------------------------------- status

def status(refresh: bool = False) -> Status:
    """Holat: `ready` (model yuklandi), tillar, versiya. Natija keshlanadi — sahifa har ochilishida model
    qayta o'qilmaydi; `refresh=True` (sozlama o'zgarganda) keshni tashlaydi."""
    global _status_cache, _warned
    with _status_lock:
        if _status_cache is not None and not refresh:
            return Status(**_status_cache)
        if not configured():
            asr, vad = model_files()
            missing = []
            if not lib_path():
                missing.append("kutubxona")
            if not asr:
                missing.append("recognizer (.tzf)")
            if not vad:
                missing.append("VAD (silero_vad.onnx)")
            st = Status(ready=False, path=model_dir(),
                        error="Mahalliy model yo'q: " + ", ".join(missing) if missing else "")
        else:
            st = Status(ready=False, path=model_dir())
            try:
                lib = _load()
                _configure(lib)
                info = _read_info(lib)
                langs = [str(x) for x in info.get("langs") or []]
                # «model» — sahifada ko'rinadigan asosiy til: o'zbekcha (lotin) bo'lsa shu, aks holda birinchisi
                main = next((x for x in langs if x.lower() == "uz-latn"), langs[0] if langs else "")
                st = Status(ready=bool(info.get("ready")), langs=langs, version=int(info.get("version") or 0),
                            path=model_dir(), model=main,
                            error="" if info.get("ready") else str(info.get("error") or "model yuklanmadi"))
            except LocalError as exc:
                st.error = str(exc)
            except Exception as exc:  # noqa: BLE001
                st.error = f"Mahalliy model tekshirilmadi: {exc}"
        if st.error and not _warned:
            log.warning("tinyasr: %s", st.error)
            _warned = True
        _status_cache = st.as_dict()
        return st


def forget() -> None:
    """Keshni tashlash va modelni bo'shatish (sozlama o'zgarganda / «Tekshirish»): model almashtirilgan bo'lsa
    keyingi chaqiruvda qayta o'qiladi. Xatosi jimgina o'tadi (bu faqat holat tekshiruvi)."""
    global _status_cache
    with _status_lock:
        _status_cache = None
    lib = _lib
    if lib is not None:
        try:
            reset = getattr(lib, "mx_asr_reset", None)
            if reset is not None:
                reset()
        except Exception:  # noqa: BLE001 — eski kutubxonada bu funksiya bo'lmasligi mumkin
            pass


def languages(model_lang: str = "") -> list[str]:
    st = status()
    return st.langs or ([model_lang] if model_lang else [])


def lang_problem(lang: str) -> str:
    """Ilova tili modelda bormi. Bo'lmasa — sabab (bulutga qaytish uchun)."""
    if not lang or lang == "auto":
        return ""
    wanted = LANG_CODES.get(lang, (lang,))
    available = {x.lower(): x for x in status().langs}
    for code in wanted:
        if code.lower() in available:
            return ""
    return f"Mahalliy modelda «{lang}» tili yo'q"


def model_lang(lang: str) -> str:
    """Ilova tili → model kodi. Til tanlanmagan (`auto`) bo'lsa — o'zbekcha (lotin); u yo'q bo'lsa birinchi til.
    `TINYASR_LANGS` berilgan bo'lsa — o'sha (bir nechta kod vergul bilan: `uz-Latn,uz-Latin-Russian`)."""
    forced = (os.getenv(LANGS_ENV) or "").strip()
    if forced:
        return forced
    available = {x.lower(): x for x in status().langs}
    wanted = LANG_CODES.get(lang) or (LANG_CODES["uz"] if lang in ("", "auto") else (lang,))
    for code in wanted:
        if code.lower() in available:
            return available[code.lower()]
    return status().model


def describe(lang: str = "uz") -> str:
    """Sahifa uchun: «Mahalliy · tinyasr (uz-Latn)»."""
    st = status()
    code = model_lang(lang) if st.ready else ""
    return f"Mahalliy · tinyasr ({code})" if code else ""


# --------------------------------------------------------------------------- audio → matn

def pcm16k(samples, rate: int) -> list[float]:
    """16 bitli namunalar (istalgan 8–48 kHz) → 16 kHz mono float [-1, 1]. Chiziqli interpolyatsiya — brauzer
    odatda 16 kHz yuboradi, boshqasida ham to'g'ri ishlaydi (model 16 kHz kutadi)."""
    rate = int(rate or 0)
    data = list(samples or [])
    if not data:
        return []
    scale = 1.0 / 32768.0
    if rate == SAMPLE_RATE:
        return [s * scale for s in data]
    if rate <= 0:
        return []
    out_len = int(round(len(data) * SAMPLE_RATE / rate))
    if out_len <= 0:
        return []
    step = rate / SAMPLE_RATE
    out = []
    last = len(data) - 1
    for i in range(out_len):
        pos = i * step
        left = int(pos)
        if left >= last:
            out.append(data[last] * scale)
            continue
        frac = pos - left
        out.append(((data[left] * (1.0 - frac)) + (data[left + 1] * frac)) * scale)
    return out


def join_words(words: list[str]) -> str:
    """So'z bo'laklari → matn: tinish belgisi oldiga bo'sh joy qo'yilmaydi («savol?»), qolgani — bitta bo'shliq."""
    out = ""
    for word in words:
        word = str(word or "")
        if not word:
            continue
        if not out:
            out = word
        elif word[0] in ".,!?;:%)]}»…”’'" or out[-1] in "([{«„“‘":
            out += word
        else:
            out += " " + word
    return " ".join(out.split())[:MAX_TEXT]


def parse_chunks(raw: str) -> list[str]:
    """Shim qaytargan qatorlar (har biri JSON massiv) → so'zlar. Buzuq qism jimgina tashlanadi."""
    words: list[str] = []
    decoder = json.JSONDecoder()
    text = str(raw or "")
    pos = 0
    while pos < len(text):
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if pos >= len(text):
            break
        try:
            data, end = decoder.raw_decode(text, pos)
        except ValueError:
            break
        pos = end
        if isinstance(data, list):
            for item in data:
                if isinstance(item, dict) and item.get("text"):
                    words.append(str(item["text"]))
        elif isinstance(data, dict) and data.get("text"):
            words.append(str(data["text"]))
    return words


def _transcribe_sync(samples, rate: int, lang: str, beam: int) -> str:
    lib = _load()
    _configure(lib)
    pcm = pcm16k(samples, rate)
    if not pcm:
        raise LocalError("Ovoz bo'sh")
    array = (ctypes.c_float * len(pcm))(*pcm)
    err = ctypes.create_string_buffer(512)
    code = model_lang(lang)
    started = time.perf_counter()
    ptr = lib.mx_asr_transcribe(array, len(pcm), (code or "").encode(), max(1, beam), err, 512)
    if not ptr:
        raise LocalError("Ovoz tanilmadi: " + (err.value.decode("utf-8", "replace") or "noma'lum xato"))
    try:
        raw = ctypes.string_at(ptr).decode("utf-8", "replace")
    finally:
        lib.mx_asr_free(ctypes.c_void_p(ptr))
    words = parse_chunks(raw)
    log.info("tinyasr: %.1f s ovoz → %.2f s, %d so'z (%s)", len(pcm) / SAMPLE_RATE,
             time.perf_counter() - started, len(words), code)
    return join_words(words)


async def transcribe(samples, rate: int, lang: str = "uz", *, beam: int | None = None, timeout: float = 120.0) -> str:
    """Ovoz → matn (bo'sh bo'lishi mumkin — gap yo'q). Xato — `LocalError`.

    Bir nechta tanish parallel bajariladi (`TINYASR_WORKERS`, standart 2–4): C qatlam
    (`scripts/tinyasr/shim.c`) har bir ipga o'z model nusxasini yaratadi — model obyekti ip-xavfsiz
    bo'lgani uchun bitta obyektni bo'lishmaydi, lekin alohida nusxalar bir-birini kutmaydi.
    FastAPI hodisalar tsikli bloklanmaydi; ish uzun bo'lsa `timeout`."""
    if not configured():
        raise LocalError("Mahalliy ovoz modeli serverga o'rnatilmagan")
    problem = lang_problem(lang)
    if problem:
        raise LocalError(problem)
    if not samples:
        raise LocalError("Ovoz bo'sh")
    limit = min(MAX_SECONDS, max(5.0, len(samples) / max(1, int(rate or SAMPLE_RATE)) * 20 + 10))
    beam = beam if beam is not None else _int_env(BEAM_ENV, DEFAULT_BEAM)
    loop = asyncio.get_running_loop()
    future = loop.run_in_executor(_pool, _transcribe_sync, samples, rate, lang, beam)
    try:
        return await asyncio.wait_for(future, timeout=min(timeout, limit))
    except asyncio.TimeoutError as exc:
        raise LocalError("Mahalliy ovoz tanish juda sekin — qayta urinib ko'ring") from exc


async def status_async(refresh: bool = False) -> Status:
    """`status()` — alohida ipda (birinchi chaqiruvda model yuklanadi, hodisalar tsikli kutmaydi)."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_pool, status, refresh)


def available() -> bool:
    """Tez tekshiruv (fayl bor-yo'qligi) — yuklamaydi."""
    return configured()
