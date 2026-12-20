"""Ovoz egasi (speaker verification) — boshqa odamlarning ovozini e'tiborga olmaslik.

Mahalliy ECAPA-TDNN (SpeechBrain VoxCeleb, ONNX) modeli 16 kHz mono WAV dan 192 o'lchamli
ovoz izini (embedding) oladi. Bir xil odamning ikki yozuvi kosinus bo'yicha yuqori, boshqa
odamlar past bo'ladi. Model serverning o'zida ishlaydi: tarmoq, token yoki tashqi API yo'q.

Model fayli (`VOICE_SPEAKER_MODEL`, standart `/opt/speaker/ecapa-any-length.onnx`) Dockerfile
da yuklanadi; bo'lmasa `available()` False — chaqiruvchi eski xatti-harakatni saqlaydi.
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
import threading
from concurrent.futures import ThreadPoolExecutor

from apps.ai_chat import voice

log = logging.getLogger(__name__)

MODEL_ENV = "VOICE_SPEAKER_MODEL"
DEFAULT_MODEL = "/opt/speaker/ecapa-any-length.onnx"
MODEL_ID = "ecapa-voxceleb-v1"
SAMPLE_RATE = 16000
EMBED_DIM = 192
MIN_EMBED_SECONDS = 0.16
MAX_EMBED_SECONDS = 12.0

_threshold_long = ("VOICE_SPEAKER_THRESHOLD", 0.38)
_threshold_mid = ("VOICE_SPEAKER_MID_THRESHOLD", 0.32)
_threshold_short = ("VOICE_SPEAKER_SHORT_THRESHOLD", 0.20)

def workers() -> int:
    raw = (os.getenv("VOICE_SPEAKER_WORKERS") or "").strip()
    if raw:
        try:
            return max(1, min(16, int(raw)))
        except ValueError:
            pass
    return max(2, min(4, os.cpu_count() or 2))


_lock = threading.Lock()
_session = None
_session_path = ""
_pool = ThreadPoolExecutor(max_workers=workers(), thread_name_prefix="voice-speaker")


class SpeakerRefused(Exception):
    """Ovoz fayli tekshiruvdan o'tmadi (foydalanuvchiga qisqa sabab)."""


class SpeakerUnavailable(Exception):
    """Mahalliy speaker modeli o'rnatilmagan yoki ishga tushmadi."""


def model_path() -> str:
    return (os.getenv(MODEL_ENV) or DEFAULT_MODEL).strip()


def available() -> bool:
    path = model_path()
    if not path or not os.path.isfile(path):
        return False
    try:
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    return True


def status() -> dict:
    return {"available": available(), "model": MODEL_ID if available() else ""}


def _env_float(name: str, default: float) -> float:
    try:
        raw = (os.getenv(name) or "").strip()
        return float(raw) if raw else default
    except ValueError:
        return default


def threshold_for(seconds: float) -> float:
    """Qisqa ovozda (masalan «ha/yo'q») embedding kamroq barqaror — chegarani moslaymiz."""
    long_thr = _env_float(*_threshold_long)
    if seconds < 0.75:
        return min(long_thr, _env_float(*_threshold_short))
    if seconds < 1.4:
        return min(long_thr, _env_float(*_threshold_mid))
    return long_thr


def _ort_session():
    global _session, _session_path
    path = model_path()
    if not path or not os.path.isfile(path):
        raise SpeakerUnavailable("Ovoz egasi modeli serverga o'rnatilmagan")
    with _lock:
        if _session is not None and _session_path == path:
            return _session
        try:
            import onnxruntime as ort
        except Exception as exc:  # noqa: BLE001
            raise SpeakerUnavailable(f"onnxruntime mavjud emas: {exc}") from exc
        try:
            opts = ort.SessionOptions()
            try:
                opts.intra_op_num_threads = max(1, int(os.getenv("VOICE_SPEAKER_THREADS") or 1))
                opts.inter_op_num_threads = 1
                opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            except Exception:  # noqa: BLE001
                pass
            sess = ort.InferenceSession(path, sess_options=opts, providers=["CPUExecutionProvider"])
            sess.get_inputs()
            _session = sess
            _session_path = path
            return sess
        except Exception as exc:  # noqa: BLE001
            raise SpeakerUnavailable(f"Ovoz egasi modeli yuklanmadi: {str(exc)[:200]}") from exc


def _resample16k(samples, rate: int):
    import numpy as np
    x = np.asarray(samples, dtype=np.float32)
    if not len(x):
        return x
    if rate == SAMPLE_RATE:
        return x
    n = max(1, int(round(len(x) * SAMPLE_RATE / max(1, rate))))
    if len(x) == 1:
        return np.full(n, x[0], dtype=np.float32)
    xs = np.linspace(0.0, len(x) - 1, n)
    return np.interp(xs, np.arange(len(x), dtype=np.float32), x).astype(np.float32)


def _trim(x):
    import numpy as np
    if not len(x):
        raise SpeakerRefused("Ovoz bo'sh")
    peak = float(np.max(np.abs(x)))
    if peak < 0.006:
        raise SpeakerRefused("Ovoz eshitilmadi")
    thresh = max(0.004, peak * 0.06)
    idx = np.where(np.abs(x) >= thresh)[0]
    if not len(idx):
        raise SpeakerRefused("Ovoz eshitilmadi")
    a = max(0, int(idx[0]) - int(SAMPLE_RATE * 0.06))
    b = min(len(x), int(idx[-1]) + int(SAMPLE_RATE * 0.04))
    out = x[a:b].astype(np.float32)
    if len(out) > int(SAMPLE_RATE * MAX_EMBED_SECONDS):
        out = out[:int(SAMPLE_RATE * MAX_EMBED_SECONDS)]
    if len(out) < int(SAMPLE_RATE * MIN_EMBED_SECONDS):
        raise SpeakerRefused("Ovoz juda qisqa — biroz uzoqroq gapiring")
    return out


def embedding_from_wav(raw: bytes, *, min_seconds: float = MIN_EMBED_SECONDS) -> tuple[list[float], float]:
    """WAV baytlari → (normalizatsiyalangan 192 o'lchamli embedding, gap davomiyligi soniyada)."""
    import numpy as np
    try:
        wav = voice.read_wav(raw, min_seconds=min_seconds)
    except voice.VoiceRefused as exc:
        raise SpeakerRefused(str(exc)) from exc
    x = np.frombuffer(wav.samples.tobytes(), dtype=np.int16).astype(np.float32) / 32768.0
    if wav.rate != SAMPLE_RATE:
        x = _resample16k(x, wav.rate)
    x = _trim(x)
    seconds = len(x) / SAMPLE_RATE
    sess = _ort_session()
    try:
        out = sess.run(None, {"wav": x.reshape(1, -1).astype(np.float32),
                              "lens": np.array([1.0], dtype=np.float32)})[0]
        emb = np.asarray(out, dtype=np.float32).reshape(-1)[:EMBED_DIM]
    except Exception as exc:  # noqa: BLE001
        raise SpeakerUnavailable(f"Ovoz tahlil qilinmadi: {str(exc)[:200]}") from exc
    norm = float(np.linalg.norm(emb))
    if not norm or not math.isfinite(norm):
        raise SpeakerRefused("Ovozdan iz olinmadi")
    emb = emb / norm
    if emb.shape[0] != EMBED_DIM or not np.all(np.isfinite(emb)):
        raise SpeakerRefused("Ovozdan iz olinmadi")
    return [round(float(v), 6) for v in emb.tolist()], seconds


async def embedding_from_wav_async(raw: bytes, *, min_seconds: float = MIN_EMBED_SECONDS) -> tuple[list[float], float]:
    if not available():
        raise SpeakerUnavailable("Ovoz egasi modeli serverga o'rnatilmagan")
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_pool, lambda: embedding_from_wav(raw, min_seconds=min_seconds))


def cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    try:
        dot = sum(float(x) * float(y) for x, y in zip(a, b))
        na = math.sqrt(sum(float(x) * float(x) for x in a))
        nb = math.sqrt(sum(float(y) * float(y) for y in b))
    except (TypeError, ValueError):
        return 0.0
    if not na or not nb:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


def compare(stored: list[float], current: list[float], seconds: float) -> tuple[float, bool]:
    score = cosine(stored, current)
    return round(score, 4), score >= threshold_for(seconds)
