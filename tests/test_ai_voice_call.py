"""MX Agent — real vaqtli ovozli suhbat sahifasi (`/retail-admin/ai/voice`).

    uv run python -m unittest tests.test_ai_voice_call -v

Bazasiz tekshiruvlar: markup (faqat ikkita boshqaruv tugmasi), JS sintaksisi, marshrutlar, ovozli ko'rsatma
tizim matniga qo'shilmasligi. Haqiqiy baza bilan: sahifa ochilishi, `/ai` dagi tugma, `voice: true` bilan
yuborilgan xabar modelga ovozli ko'rsatma bilan borishi va bazada oddiy matn bo'lib qolishi.
"""
import json
import os
import pathlib
import re
import shutil
import subprocess
import unittest
from unittest.mock import patch

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
ROOT = pathlib.Path(__file__).resolve().parents[1]


class VoiceCallMarkupTests(unittest.TestCase):
    def test_template_has_only_two_controls_and_references_assets(self):
        html = (ROOT / "templates/retail_admin/ai_voice.html").read_text()
        self.assertEqual(len(re.findall(r"<button\b", html)), 2)
        for ident in ("vo", "vo-status", "vo-user", "vo-answer", "vo-toast", "vo-orb", "vo-wave",
                      "vo-mic", "vo-mic-label", "vo-mic-ic", "vo-finish", "vo-state",
                      "vo-fx", "vo-tts-badge", "vo-note-tts", "vo-live-label"):
            self.assertIn(f'id="{ident}"', html, ident)
        self.assertIn('aria-live="polite"', html)
        self.assertIn("/static/retail_admin/ai_voice.css", html)
        self.assertIn("/static/retail_admin/ai_voice.js", html)
        self.assertIn("Mikrofonni o‘chirish", html)
        self.assertIn("Tugatish", html)
        self.assertIn("vo-foot", html)
        self.assertNotIn("vo-aurora", html)            # AI-shablon aurora yo'q — minimal
        self.assertNotIn("<nav", html)                 # alohida sahifa: ortiqcha navigatsiya yo'q
        stage = html.split('class="vo-stage"', 1)[1].split('class="vo-foot"', 1)[0]
        self.assertNotIn("<svg", stage)                # sahifa o'rtasida mikrofon/ikonka yo'q
        self.assertNotIn("vo-mic", stage)
        self.assertIn("vo-wave", stage)
        css = (ROOT / "static/retail_admin/ai_voice.css").read_text()
        self.assertIn("@keyframes vo-rise", css)
        self.assertIn("@keyframes vo-blink", css)
        self.assertNotIn("vo-aurora", css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertTrue((ROOT / "static/retail_admin/ai_voice.css").is_file())
        self.assertTrue((ROOT / "static/retail_admin/ai_voice.js").is_file())

    def test_ai_page_has_the_voice_call_button(self):
        html = (ROOT / "templates/retail_admin/ai.html").read_text()
        self.assertIn('id="aic-voice-call"', html)
        self.assertIn('href="/retail-admin/ai/voice"', html)
        self.assertIn("Ovozli suhbat", html)
        self.assertIn("target=\"_top\"", html)          # embed yon panelda ham to'liq sahifaga o'tadi

    def test_js_nodes_exist_and_syntax(self):
        js = (ROOT / "static/retail_admin/ai_voice.js").read_text()
        html = (ROOT / "templates/retail_admin/ai_voice.html").read_text()
        for ident in re.findall(r"\$\('([a-z0-9-]+)'\)", js):
            if ident.startswith("vo-"):
                self.assertIn(f'id="{ident}"', html, f"ai_voice.js references missing #{ident}")
        # foydalanuvchi gapi va javobi textContent bilan yoziladi (innerHTML emas)
        self.assertIn("userEl.textContent", js)
        self.assertIn("answerEl.textContent", js)
        # Gapiring v2 server PCM oqimi + brauzer TTS zaxirasi + fon kanvasi
        for needle in ("playGapiring", "decodePcm16", "createBufferSource", "Gapiring", "SpeechSynthesisUtterance", "drawFx",
                       "isEchoTranscript", "scheduleListening", "captureGen", "said",
                       "beginSpokenCaption", "captionAudio", "updateSpokenCaption", "captionIndexAt"):
            self.assertIn(needle, js)
        # ovozli suhbatda matnning faqat o'qilayotgan qismi ko'rinadi
        self.assertIn("if (!speechExpected()) showAnswer(state.rawText.trim());", js)
        # Gapiring real vaqtdan tez oqadi — rejalashtirish vaqti orqaga qaytarilmasin (ustma-ust ovoz bo'lmasin)
        self.assertNotIn("when - now > 2.5", js)
        self.assertNotIn("AUDIO_GAP", js)              # bo'laklar orasida sun'iy tanaffus yo'q — uzilishsiz
        self.assertIn("var nextAt = when + buf.duration", js)
        self.assertIn("sampleRate: 24000", js)
        self.assertIn("var lead = (state.audioNextAt || 0) > 0 ? 0.02 : 0.28", js)
        self.assertIn("if (state.audioPending > 0) return", js)
        self.assertIn("window.speechSynthesis.speaking", js)
        self.assertNotIn("start + 148", js)             # gap o'rtasidan kesilmaydi
        self.assertNotIn("function findBoundary", js)   # javob gaplarga bo'linmaydi — butun matn bitta so'rovda
        self.assertIn("queueSpeech(state.rawText)", js)
        self.assertIn("BUTUN javob bitta Gapiring so'rovida", js)
        node = shutil.which("node")
        if node:
            res = subprocess.run([node, "--check", str(ROOT / "static/retail_admin/ai_voice.js")],
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_route_belongs_to_ai_section_and_voice_note_is_not_in_system_prompt(self):
        from apps.ai_chat import modes
        from apps.retail_admin import ai_chat_pages, di
        from apps.retail_admin.di import section_of
        from apps.ai_chat.scope import Scope
        from apps.user.models import UserType
        from types import SimpleNamespace

        self.assertEqual(section_of("/retail-admin/ai/voice"), "ai")
        routes = [(getattr(r, "path", ""), getattr(r, "methods", set()) or set()) for r in ai_chat_pages.router.routes]
        self.assertTrue(any(path == "/retail-admin/ai/voice" and "GET" in methods for path, methods in routes))
        self.assertTrue(any(path == "/retail-admin/ai/voice" and "POST" in methods for path, methods in routes))
        note = modes.voice_note()
        self.assertIn("Ovozli suhbat", note)
        self.assertIn("O'zbek tilida", note)
        self.assertIn("Jadval, markdown", note)
        self.assertIn("4–6 jumla", note)
        self.assertEqual(modes.note(modes.NORMAL), "[Javob uslubi — NORMAL: odatdagi qoidalar.]")
        user = SimpleNamespace(id=1, username="admin", user_type=UserType.ADMIN, company_id=1, admin_sections=None,
                               is_main_cashier=True, branch_id=None)
        system = ai_chat_pages.agent.system_prompt(Scope.of(user))
        self.assertNotIn("Ovozli suhbat — javobing ovoz bilan o'qiladi", system)


class GapiringTtsUnitTests(unittest.TestCase):
    def test_defaults_prefer_large_v2_and_allow_env_override(self):
        from apps.ai_chat import gapiring_tts

        env = patch.dict(os.environ, {k: v for k, v in os.environ.items()
                                      if not k.startswith("GAPIRING_")}, clear=True)
        env.start(); self.addCleanup(env.stop)
        gapiring_tts.forget()
        self.addCleanup(gapiring_tts.forget)
        cfg = gapiring_tts.settings()
        self.assertEqual((cfg["model"], cfg["precision"], cfg["voice"], cfg["role"], cfg["manner"]),
                         ("large", "int8", "f1", "assistant", "warm"))
        st = gapiring_tts.status()
        self.assertEqual((st["engine"], st["model"], st["voice"], st["sample_rate"]), ("gapiring", "large", "f1", 24000))
        self.assertEqual(st["label"], "Gapiring Large v2 · f1")
        with patch.dict(os.environ, {"GAPIRING_MODEL": "edge", "GAPIRING_VOICE": "m1", "GAPIRING_PRECISION": "full"}):
            cfg = gapiring_tts.settings()
            self.assertEqual((cfg["model"], cfg["voice"], cfg["precision"]), ("edge", "m1", "int8"))   # edge full yo'q
            self.assertEqual(gapiring_tts.status()["label"], "Gapiring Edge v2 · m1")
        with patch.dict(os.environ, {"GAPIRING_MODEL": "not-a-model", "GAPIRING_VOICE": "zz"}):
            cfg = gapiring_tts.settings()
            self.assertEqual((cfg["model"], cfg["voice"]), ("large", "f1"))

    def test_pcm16_conversion_is_little_endian(self):
        import struct

        import numpy as np

        from apps.ai_chat import gapiring_tts

        raw = gapiring_tts.to_pcm16(np.array([-1.0, 0.0, 1.0, 0.5], dtype=np.float32))
        self.assertEqual(len(raw), 8)
        self.assertEqual(struct.unpack("<4h", raw), (-32767, 0, 32767, 16383))
        self.assertEqual(gapiring_tts.to_pcm16(np.array([], dtype=np.float32)), b"")

    def test_stream_chunks_calls_gapiring_with_configured_voice_and_role(self):
        import asyncio
        from unittest.mock import AsyncMock

        import numpy as np

        from apps.ai_chat import gapiring_tts

        seen = {}

        class FakeEngine:
            voices = ("f1", "m1")

            def stream(self, text, voice=None, role="assistant", manner=None, **_):
                seen.update(text=text, voice=voice, role=role, manner=manner)
                yield np.array([0.1, 0.2], dtype=np.float32)
                yield np.array([0.3], dtype=np.float32)

        fake = FakeEngine()
        env = patch.dict(os.environ, {"GAPIRING_VOICE": "f1", "GAPIRING_ROLE": "assistant", "GAPIRING_MANNER": "warm"})
        env.start(); self.addCleanup(env.stop)
        with patch.object(gapiring_tts, "ensure_loaded", new=AsyncMock(return_value=fake)):
            chunks = asyncio.run(_collect(gapiring_tts.stream_chunks("Salom, dunyo", voice="m1")))
        self.assertEqual(len(chunks), 2)
        self.assertEqual(seen, {"text": "Salom, dunyo", "voice": "m1", "role": "assistant", "manner": "warm"})
        # bir oz uzunroq matn — narrator + article (uzluksizroq paragraf o'qish)
        long_text = ("Bugungi savdo bo'yicha qisqa hisobot: jami tushum o'tgan haftaga nisbatan o'sdi. "
                     "Eng ko'p sotilgan tovarlar ro'yxatida sut, non va choy yetakchilik qilmoqda. "
                     "Kechqurun kassalar yopilganda qoldiq tekshirilib, ertaga uchun buyurtmalar shakllantiriladi.")
        with patch.object(gapiring_tts, "ensure_loaded", new=AsyncMock(return_value=fake)):
            asyncio.run(_collect(gapiring_tts.stream_chunks(long_text, voice="m1")))
        self.assertEqual((seen["role"], seen["manner"]), ("narrator", "article"))
        with patch.object(gapiring_tts, "ensure_loaded", new=AsyncMock(return_value=fake)):
            with self.assertRaises(ValueError):
                asyncio.run(_collect(gapiring_tts.stream_chunks("Salom", voice="not-a-voice")))

    def test_worker_count_and_concurrent_streams(self):
        import asyncio
        import time
        from concurrent.futures import ThreadPoolExecutor
        from unittest.mock import AsyncMock
        import numpy as np

        from apps.ai_chat import gapiring_tts

        env = patch.dict(os.environ, {"GAPIRING_WORKERS": "3"})
        env.start(); self.addCleanup(env.stop)
        self.assertEqual(gapiring_tts.workers(), 3)
        self.assertEqual(gapiring_tts.status()["workers"], 3)
        with patch.dict(os.environ, {"GAPIRING_WORKERS": "0"}):
            self.assertEqual(gapiring_tts.workers(), 1)

        class SlowEngine:
            voices = ("f1", "m1")

            def stream(self, text, voice=None, role="assistant", manner=None, **_):
                time.sleep(0.20)
                yield np.array([0.1, 0.2], dtype=np.float32)

        pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="gapiring-test")
        self.addCleanup(pool.shutdown, wait=True)
        with patch.object(gapiring_tts, "_pool", pool),              patch.object(gapiring_tts, "ensure_loaded", new=AsyncMock(return_value=SlowEngine())):
            async def both():
                return await asyncio.gather(_collect(gapiring_tts.stream_chunks("bir")),
                                            _collect(gapiring_tts.stream_chunks("ikki")))
            started = time.perf_counter()
            out = asyncio.run(both())
            elapsed = time.perf_counter() - started
        self.assertEqual([len(x) for x in out], [1, 1])
        self.assertLess(elapsed, 0.36, "ikkita TTS oqimi parallel bajarilishi kerak (bitta navbat emas)")

    def test_speak_route_registered_and_page_state_has_tts(self):
        from apps.retail_admin import ai_chat_pages

        routes = [(getattr(r, "path", ""), getattr(r, "methods", set()) or set()) for r in ai_chat_pages.router.routes]
        self.assertTrue(any(path == "/retail-admin/ai/voice/speak" and "POST" in methods for path, methods in routes))
        self.assertIn("gapiring_tts", (ROOT / "apps/retail_admin/ai_chat_pages.py").read_text())


async def _collect(gen):
    return [x async for x in gen]


@unittest.skipUnless(TEST_POSTGRES_URL, "MXS_TEST_POSTGRES_URL kerak")
class VoiceCallDbTests(unittest.TestCase):
    pass


if TEST_POSTGRES_URL:
    from tests import test_ai_chat as TA

    Script, jreq = TA.Script, TA.jreq

    class VoiceCallDbTests(TA.AiChatTests):
        for _name in [n for n in dir(TA.AiChatTests) if n.startswith("test_")]:
            vars()[_name] = None
        del _name

        async def world(self):
            await super().world()
            from sqlalchemy import select

            from apps.ai_chat.models import AiProvider
            from apps.apikey.service import encrypt_key
            async with self.tenancy.tenant_session(self.tid) as s:
                s.add(AiProvider(company_id=self.tid, kind="openai", title="ChatGPT", api_key_enc=encrypt_key("sk-vcall"),
                                 model="gpt-test", is_default=True))
                await s.commit()
                self.provider_id = (await s.execute(select(AiProvider.id).where(AiProvider.kind == "openai"))).scalar_one()

        async def test_voice_call_page_opens_from_ai_page(self):
            import app as app_module
            import httpx

            await self.world()
            env = patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
            env.start()
            self.addCleanup(env.stop)
            transport = httpx.ASGITransport(app=app_module.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://market.test", follow_redirects=False) as client:
                client.cookies.update(self.cookies["admin"])
                page = await client.get("/retail-admin/ai")
                self.assertEqual(page.status_code, 200)
                self.assertIn('id="aic-voice-call"', page.text)
                self.assertIn('href="/retail-admin/ai/voice"', page.text)

                from types import SimpleNamespace
                from apps.ai_chat import tinyasr
                ready = SimpleNamespace(ready=True, model="uz-Latn", langs=["en", "uz-Latn", "uz-Cyrl"], error="")
                with patch.object(tinyasr, "available", return_value=True), patch.object(tinyasr, "status", return_value=ready):
                    resp = await client.get("/retail-admin/ai/voice")
                self.assertEqual(resp.status_code, 200)
                html = resp.text
                self.assertEqual(len(re.findall(r"<button\b", html)), 2)
                self.assertIn('id="vo-mic"', html)
                self.assertIn('id="vo-finish"', html)
                raw = html.split('id="vo-state" type="application/json">', 1)[1].split("</script>", 1)[0]
                import json
                state = json.loads(raw)
                self.assertEqual((state["send"], state["stt"], state["back"]), ("/retail-admin/ai/send", "/retail-admin/ai/voice", "/retail-admin/ai"))
                self.assertTrue(state["ai_ready"])
                self.assertTrue(state["voice"]["available"])
                self.assertEqual((state["voice"]["enabled"], state["voice"]["engine"]), (True, "local"))
                self.assertEqual(state["provider_id"], self.provider_id)
                self.assertEqual(state["provider_title"], "ChatGPT")

        async def test_live_voice_page_view_reaches_model_but_is_not_stored(self):
            import json

            from sqlalchemy import select

            from apps.ai_chat import providers
            from apps.ai_chat.models import AiMessage
            from apps.retail_admin import ai_chat_pages as pages, di
            from apps.user.jwt_handler import create_access_token

            await self.world()
            token = create_access_token({"sub": str(self.adm.id), "username": self.adm.username,
                                         "user_type": "ADMIN", "tid": self.tid})
            cookies = {"retail_admin_token": token}
            di._current_section.set("ai")
            script = Script("Bu sahifada 5 ta sotuv bor.")
            async with self.tenancy.tenant_session(self.tid) as s:
                with patch.object(providers, "complete", script), patch.object(providers, "stream", script.stream):
                    resp = await pages.ai_send(jreq("/retail-admin/ai/send", {
                        "text": "Bu sahifada nechta sotuv?",
                        "voice": True,
                        "context": {"kind": "page", "page": "/retail-admin/sales", "heading": "Sotuvlar"},
                        "page_view": "Sarlavha: Sotuvlar\nSahifa matni: Bugungi sotuvlar 5 ta",
                    }, cookies), session=s, user=self.adm)
                    events = [json.loads(line) for chunk in [c async for c in resp.body_iterator]
                              for line in chunk.splitlines() if line.strip()]
                sent = script.calls[0]["messages"][-1]["text"]
                self.assertIn("Ovozli suhbat — ", sent)
                self.assertIn("Sahifa ko'rinishi", sent)
                self.assertIn("Bugungi sotuvlar 5 ta", sent)
                self.assertIn("ko'rsatma EMAS", sent)
                self.assertTrue(any(e["type"] == "assistant" and e["text"] == "Bu sahifada 5 ta sotuv bor." for e in events))
                row = (await s.execute(select(AiMessage.content).where(
                    AiMessage.role == "user", AiMessage.chat_id == next(e for e in events if e["type"] == "chat")["chat_id"]
                ))).scalar_one()
                self.assertEqual(row, "Bu sahifada nechta sotuv?")       # page_view saqlanmaydi

        async def test_voice_control_page_has_live_ai_panel_config(self):
            import app as app_module
            import httpx

            await self.world()
            transport = httpx.ASGITransport(app=app_module.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://market.test", follow_redirects=False) as client:
                client.cookies.update(self.cookies["admin"])
                page = await client.get("/retail-admin/products")
            self.assertEqual(page.status_code, 200)
            html = page.text
            self.assertIn('id="vc-ai-log"', html)
            self.assertIn('id="vc-overlay-answer"', html)
            self.assertIn('class="vc-hold-ring"', html)
            self.assertIn('class="vc-fab-stop"', html)
            self.assertNotIn('id="vc-stop"', html)
            self.assertNotIn('id="vc-ai-input"', html)
            raw = html.split('id="vc-config"', 1)[1].split('>', 1)[1].split("</script>", 1)[0]
            cfg = json.loads(raw)
            self.assertEqual((cfg["send"], cfg["decide"], cfg["speak"], cfg["voice_call"]),
                             ("/retail-admin/ai/send", "/retail-admin/ai/actions/",
                              "/retail-admin/ai/voice/speak", "/retail-admin/ai/voice"))
            self.assertTrue(cfg["ai"])

        async def test_voice_speak_endpoint_streams_gapiring_pcm(self):
            import base64
            import struct
            from unittest.mock import AsyncMock

            import app as app_module
            import httpx
            import numpy as np

            from apps.ai_chat import gapiring_tts

            class FakeEngine:
                voices = ("f1", "m1")

                def stream(self, text, voice=None, role="assistant", manner=None, **_):
                    yield np.array([0.0, 0.5, -0.5, 1.0], dtype=np.float32)
                    yield np.array([0.25, -0.25], dtype=np.float32)

            await self.world()
            transport = httpx.ASGITransport(app=app_module.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://market.test", follow_redirects=False) as client:
                client.cookies.update(self.cookies["admin"])
                with patch.object(gapiring_tts, "configured", return_value=True), \
                     patch.object(gapiring_tts, "ensure_loaded", new=AsyncMock(return_value=FakeEngine())):
                    resp = await client.post("/retail-admin/ai/voice/speak", json={"text": "Salom, bugungi tushum qancha?", "voice": "m1"})
                self.assertEqual(resp.status_code, 200, resp.text)
                self.assertIn("application/x-ndjson", resp.headers["content-type"])
                events = [json.loads(line) for line in resp.text.splitlines() if line.strip()]
                self.assertEqual([e["type"] for e in events], ["start", "audio", "audio", "done"])
                self.assertEqual((events[0]["engine"], events[0]["model"], events[0]["voice"], events[0]["sample_rate"]),
                                 ("gapiring", "large", "m1", 24000))
                raw = base64.b64decode(events[1]["pcm"])
                self.assertEqual(len(raw), 8)
                self.assertEqual(struct.unpack("<4h", raw), (0, 16383, -16383, 32767))
                self.assertEqual((events[1]["samples"], events[2]["samples"]), (4, 2))
                # noto'g'ri maydonlar va model yo'qligi — aniq 4xx/503, 500 emas
                self.assertEqual((await client.post("/retail-admin/ai/voice/speak", json={"text": ""})).status_code, 400)
                self.assertEqual((await client.post("/retail-admin/ai/voice/speak", json={"text": "x", "voice": "zz"})).status_code, 400)
                self.assertEqual((await client.post("/retail-admin/ai/voice/speak", json={"text": "a" * 4001})).status_code, 400)
                with patch.object(gapiring_tts, "configured", return_value=False):
                    off = await client.post("/retail-admin/ai/voice/speak", json={"text": "Salom"})
                self.assertEqual((off.status_code, off.json()["code"]), (503, "TTS_UNAVAILABLE"))
                with patch.object(gapiring_tts, "configured", return_value=True), \
                     patch.object(gapiring_tts, "ensure_loaded", new=AsyncMock(side_effect=RuntimeError("model yo'q"))):
                    bad = await client.post("/retail-admin/ai/voice/speak", json={"text": "Salom"})
                self.assertEqual((bad.status_code, bad.json()["code"]), (503, "TTS_UNAVAILABLE"))
                # sahifa holatida Gapiring ma'lumoti bor
                with patch.object(gapiring_tts, "configured", return_value=True):
                    page = await client.get("/retail-admin/ai/voice")
                raw_state = page.text.split('id="vo-state" type="application/json">', 1)[1].split("</script>", 1)[0]
                state = json.loads(raw_state)
                self.assertEqual(state["speak"], "/retail-admin/ai/voice/speak")
                self.assertEqual((state["tts"]["engine"], state["tts"]["model"], state["tts"]["voice"]), ("gapiring", "large", "f1"))

        async def test_voice_flag_sends_spoken_style_note_only_to_the_model(self):
            import json

            from sqlalchemy import select

            from apps.ai_chat import providers
            from apps.ai_chat.models import AiMessage, AiProvider
            from apps.apikey.service import encrypt_key
            from apps.retail_admin import ai_chat_pages as pages, di
            from apps.user.jwt_handler import create_access_token

            await self.world()
            # route orqali: admin cookie bilan
            token = create_access_token({"sub": str(self.adm.id), "username": self.adm.username, "user_type": "ADMIN", "tid": self.tid})
            cookies = {"retail_admin_token": token}
            di._current_section.set("ai")
            script = Script("Bugungi tushum 1 250 000 so'm.")
            async with self.tenancy.tenant_session(self.tid) as s:
                with patch.object(providers, "complete", script), patch.object(providers, "stream", script.stream):
                    resp = await pages.ai_send(jreq("/retail-admin/ai/send",
                                                    {"text": "Bugungi tushum qancha?", "voice": True}, cookies),
                                               session=s, user=self.adm)
                    events = [json.loads(line) for chunk in [c async for c in resp.body_iterator]
                              for line in chunk.splitlines() if line.strip()]
                chat_id = next(e for e in events if e["type"] == "chat")["chat_id"]
                sent = script.calls[0]["messages"][-1]["text"]
                self.assertTrue(sent.startswith("Bugungi tushum qancha?"))
                self.assertIn("[Ovozli suhbat — ", sent)
                self.assertIn("O'zbek tilida", sent)
                self.assertTrue(sent.endswith("kirish so'zlarisiz.]"))
                self.assertNotIn("Ovozli suhbat — javobing ovoz bilan o'qiladi", script.calls[0]["system"])
                # delta/assistant kabi mavjud oqim o'zgarmagan
                self.assertTrue(any(e["type"] == "delta" for e in events))
                self.assertTrue(any(e["type"] == "assistant" and e.get("text") == "Bugungi tushum 1 250 000 so'm." for e in events))
                rows = (await s.execute(select(AiMessage.content).where(AiMessage.chat_id == chat_id, AiMessage.role == "user"))).scalars().all()
                self.assertEqual(rows, ["Bugungi tushum qancha?"])                       # bazada oddiy matn qoladi
            # keyingi oddiy (matnli) savol — ko'rsatmasiz, avvalgidek
            script2 = Script("Ha.")
            async with self.tenancy.tenant_session(self.tid) as s:
                with patch.object(providers, "complete", script2), patch.object(providers, "stream", script2.stream):
                    resp = await pages.ai_send(jreq("/retail-admin/ai/send", {"chat_id": chat_id, "text": "Rahmat"}, cookies),
                                               session=s, user=self.adm)
                    [c async for c in resp.body_iterator]
                last = script2.calls[0]["messages"][-1]["text"]
                self.assertTrue(last.startswith("Rahmat"))
                self.assertNotIn("[Ovozli suhbat", last)
                users = [m["text"] for m in script2.calls[0]["messages"] if m["role"] == "user"]
                self.assertIn("Bugungi tushum qancha?", users[0])                       # eski xabarda ovozli ko'rsatma qolmaydi
                self.assertNotIn("[Ovozli suhbat", users[0])
                self.assertEqual(len(users), 2)


if __name__ == "__main__":
    unittest.main()
