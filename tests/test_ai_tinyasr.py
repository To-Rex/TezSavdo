"""Mahalliy ovoz tanish (`tinyasr`) — serverda, tarmoqsiz.

Bazasiz: sof funksiyalar (16 kHz ga keltirish, so'z birlashtirish, JSON bo'laklar) va **haqiqiy `ctypes`
ulanishi** — test vaqtida kichik C kutubxonasi (`cc`) yig'ilib, u tinyasr o'rnida ishlaydi. Shu bilan ABI
(c funksiyalar, argumentlar, xato buferi, xotirani bo'shatish) haqiqiy tekshiriladi; model fayllari esa
soxta (bo'sh) — modelning o'zi bu testda yuklanmaydi.

    uv run python -m unittest tests.test_ai_tinyasr -v
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

from apps.ai_chat import tinyasr

FAKE_C = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static char info[1024];

uint32_t mx_asr_version(void) { return 42; }

int mx_asr_configure(const char *asr, const char *vad, uint32_t threads) {
    snprintf(info, sizeof info, "{\"version\":42,\"ready\":true,\"asr\":\"%s\",\"vad\":\"%s\","
             "\"langs\":[\"en\",\"uz-Latn\",\"uz-Cyrl\"]}", asr ? asr : "", vad ? vad : "");
    return 1;
}

const char *mx_asr_info(void) { return info; }

char *mx_asr_transcribe(const float *pcm, size_t n, const char *langs, uint32_t beam, char *err, size_t err_len) {
    if (beam == 999) {
        if (err && err_len) snprintf(err, err_len, "beam rad etildi");
        return NULL;
    }
    (void)pcm; (void)n; (void)langs;
    return strdup("[{\"text\":\"Salom,\"},{\"text\":\"qalaysan?\"}]\n"
                  "[{\"text\":\"Bugun\"},{\"text\":\"5\"}]");
}

void mx_asr_free(char *p) { free(p); }
"""


class PureTests(unittest.TestCase):
    def test_pcm_to_16k(self):
        data = list(range(-1000, 1000))
        same = tinyasr.pcm16k(data, 16000)
        self.assertEqual(len(same), len(data))
        self.assertAlmostEqual(same[0], data[0] / 32768.0)
        # 8 kHz → 16 kHz: ikki barobar uzunlik; 48 kHz → uchdan bir
        self.assertEqual(len(tinyasr.pcm16k(data, 8000)), 2 * len(data))
        self.assertEqual(len(tinyasr.pcm16k(data, 48000)), round(len(data) / 3))
        self.assertEqual(tinyasr.pcm16k([], 16000), [])
        self.assertEqual(tinyasr.pcm16k(data, 0), [])

    def test_words_join_like_written_text(self):
        self.assertEqual(tinyasr.join_words(["Bugungi", "tushum", "qancha?"]), "Bugungi tushum qancha?")
        self.assertEqual(tinyasr.join_words(["5", "000", "so'm"]), "5 000 so'm")
        self.assertEqual(tinyasr.join_words(["(1", "dona)"]), "(1 dona)")
        self.assertEqual(tinyasr.join_words([]), "")
        self.assertEqual(tinyasr.join_words(["  ", None, "ok"]), "ok")

    def test_chunk_parse_ignores_broken_tail(self):
        raw = '[{"text":"Salom"},{"text":"dunyo"}]\n[{"text":"yana"}]\n{buzuq'
        self.assertEqual(tinyasr.parse_chunks(raw), ["Salom", "dunyo", "yana"])
        self.assertEqual(tinyasr.parse_chunks(""), [])
        self.assertEqual(tinyasr.parse_chunks("null"), [])
        self.assertEqual(tinyasr.parse_chunks('{"text": "bitta"}'), ["bitta"])

    def test_shim_has_per_thread_model_contexts(self):
        shim = (pathlib.Path(__file__).resolve().parents[1] / "scripts/tinyasr/shim.c").read_text()
        self.assertIn("static __thread mx_ctx *t_ctx", shim)
        self.assertIn("static mx_ctx *ctx_get(void)", shim)
        self.assertIn("mx_asr_transcribe", shim)
        # global bitta model mutex'i yo'q — tanishlar parallel
        self.assertNotIn("static pthread_mutex_t g_mu", shim)

    def test_pool_workers_are_parallel_by_default_and_env(self):
        default = tinyasr.workers()
        self.assertGreaterEqual(default, 2)
        with _Env(TINYASR_WORKERS="3"):
            self.assertEqual(tinyasr.workers(), 3)
        with _Env(TINYASR_WORKERS="0"):
            self.assertEqual(tinyasr.workers(), 1)
        with _Env(TINYASR_WORKERS="999"):
            self.assertEqual(tinyasr.workers(), 16)

    def test_status_without_model_is_not_ready(self):
        with _Env(TINYASR_MODEL_DIR=tempfile.mkdtemp(prefix="tinyasr-empty-")):
            tinyasr.forget()
            st = tinyasr.status()
            self.assertFalse(st.ready)
            self.assertIn("Mahalliy model yo'q", st.error)
            self.assertFalse(tinyasr.available())
            self.assertEqual(tinyasr.describe("uz"), "")
            with self.assertRaises(tinyasr.LocalError):
                _run(tinyasr.transcribe([1, 2, 3], 16000, "uz"))
        tinyasr.forget()


class _Env:
    """`os.environ` ni vaqtincha almashtirish (testlar orasida kesh tozalanadi)."""

    def __init__(self, **values):
        self.values = values
        self.saved: dict = {}

    def __enter__(self):
        for key, value in self.values.items():
            self.saved[key] = os.environ.get(key)
            os.environ[key] = value
        return self

    def __exit__(self, *exc):
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        tinyasr.forget()


def _run(coro):
    import asyncio
    return asyncio.run(coro)


@unittest.skipUnless(shutil.which("cc"), "C kompilyatori (cc) yo'q")
class FakeLibraryTests(unittest.TestCase):
    """Haqiqiy ctypes ulanishi: soxta C kutubxonasi tinyasr o'rnida."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="tinyasr-fake-")
        source = os.path.join(cls.dir, "fake.c")
        with open(source, "w", encoding="utf-8") as handle:
            handle.write(FAKE_C)
        if sys.platform == "darwin":
            name, flags = "libfake.dylib", ["-dynamiclib"]
        else:
            name, flags = "libfake.so", ["-shared", "-fPIC"]
        cls.lib = os.path.join(cls.dir, name)
        subprocess.run(["cc", "-O1", *flags, source, "-o", cls.lib], check=True)
        # Model fayllari — faqat mavjudlik tekshiriladi (`configured`); C tomoni ularni o'qimaydi
        for model in ("uz.tzf", "silero_vad.onnx"):
            open(os.path.join(cls.dir, model), "wb").close()
        cls.env = _Env(TINYASR_MODEL_DIR=cls.dir, TINYASR_LIB=cls.lib)
        cls.env.__enter__()
        tinyasr._lib = None
        tinyasr._lib_origin = ""
        tinyasr.forget()

    @classmethod
    def tearDownClass(cls):
        cls.env.__exit__()
        tinyasr._lib = None
        tinyasr._lib_origin = ""
        tinyasr.forget()
        shutil.rmtree(cls.dir, ignore_errors=True)

    def test_status_comes_from_the_library(self):
        st = tinyasr.status(refresh=True)
        self.assertTrue(st.ready)
        self.assertEqual(st.version, 42)
        self.assertEqual(st.langs, ["en", "uz-Latn", "uz-Cyrl"])
        self.assertEqual(st.model, "uz-Latn")                    # sahifada o'zbekcha ko'rinadi, ingliz emas
        self.assertEqual(tinyasr.model_lang("uz"), "uz-Latn")
        self.assertEqual(tinyasr.model_lang("auto"), "uz-Latn")
        self.assertEqual(tinyasr.lang_problem("uz"), "")
        self.assertIn("ru", tinyasr.lang_problem("ru"))          # modelda rus tili yo'q — bulutga qaytish
        self.assertIn("uz-Latn", tinyasr.describe("uz"))

    def test_transcribe_joins_chunks(self):
        self.assertEqual(_run(tinyasr.transcribe([100, -100, 200], 16000, "uz")), "Salom, qalaysan? Bugun 5")

    def test_library_error_is_a_readable_message(self):
        with self.assertRaises(tinyasr.LocalError) as caught:
            _run(tinyasr.transcribe([100, -100], 16000, "uz", beam=999))
        self.assertIn("beam rad etildi", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
