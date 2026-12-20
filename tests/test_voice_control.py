"""Ovozli boshqaruv (`apps/voice_control` + `templates/retail_admin/_voice_control.html` + `voice.js`).

    uv run python -m unittest tests.test_voice_control -v

Parser sof funksiya (bazasiz); qo'shimcha tekshiruvlar: marshrutlar, `voice → home` ruxsat ko'prigi,
JS sintaksisi (Node bo'lsa) va mavjud sahifa/tugmalar bilan ishlaydigan markup.
"""
import pathlib
import re
import shutil
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]

SECTIONS = [
    {"href": "/retail-admin/", "label": "Bosh sahifa"},
    {"href": "/retail-admin/products", "label": "Tovarlar"},
    {"href": "/retail-admin/catalog", "label": "Kategoriya · Brend"},
    {"href": "/retail-admin/promotions", "label": "Aksiyalar"},
    {"href": "/retail-admin/sales", "label": "Sotuvlar"},
    {"href": "/retail-admin/returns", "label": "Qaytarishlar"},
    {"href": "/retail-admin/customers", "label": "Mijozlar"},
    {"href": "/retail-admin/cashboxes", "label": "Kassalar"},
    {"href": "/retail-admin/users", "label": "Xodimlar"},
    {"href": "/retail-admin/sync", "label": "1C Sinxronizatsiya"},
    {"href": "/retail-admin/kitchen", "label": "Xonalar va stollar"},
    {"href": "/retail-admin/kitchen/print", "label": "Chop (printerlar)"},
    {"href": "/retail-admin/kitchen/report", "label": "Restoran hisoboti"},
    {"href": "/retail-admin/fitness/pos", "label": "Kassa (POS)"},
    {"href": "/retail-admin/mxmanager", "label": "MX Manager"},
    {"href": "/retail-admin/profile", "label": "Profil va passkey"},
]


class VoiceCommandParserTests(unittest.TestCase):
    def parse(self, text, page="/retail-admin/products", sections=None):
        from apps.voice_control.commands import parse_command
        return parse_command(text, page=page, sections=SECTIONS if sections is None else sections)

    def test_navigation_multilingual_and_fuzzy(self):
        cases = {
            "Tovarlar sahifasini och": "/retail-admin/products",
            "mahsulotlar": "/retail-admin/products",
            "tovorlar": "/retail-admin/products",
            "товары": "/retail-admin/products",
            "Открой товары": "/retail-admin/products",
            "продажи": "/retail-admin/sales",
            "клиенты": "/retail-admin/customers",
            "kategoriya brend": "/retail-admin/catalog",
            "chop printerlar": "/retail-admin/kitchen/print",
            "kitchen print": "/retail-admin/kitchen/print",
            "fitnes kassa": "/retail-admin/fitness/pos",
            "restoran hisoboti": "/retail-admin/kitchen/report",
            "mx manager": "/retail-admin/mxmanager",
            "1C sinxronizatsiya": "/retail-admin/sync",
            "1С синхронизация": "/retail-admin/sync",
            "Sotuvlar bo'limi": "/retail-admin/sales",
            "Kassalar": "/retail-admin/cashboxes",
            "bugungi sotuvlarni ko'rsat": "/retail-admin/sales",
            "menga tovarlar kerak": "/retail-admin/products",
            "mijozlar ro'yxatini och": "/retail-admin/customers",
        }
        for text, href in cases.items():
            with self.subTest(text=text):
                r = self.parse(text)
                self.assertEqual((r["intent"], r["href"]), ("NAVIGATE", href), r)

    def test_question_with_section_word_does_not_navigate(self):
        for text in (
            "ma'lumotlar ombori bilan to'g'ridan to'g'ri bog'lana olasanmi",
            "ma'lumotlar ombori bilan to'g'ridan to'g'ri bog'lana olasanmi?",
            "ombor bilan ishlaydi mi",
            "omborga ulanish mumkinmi",
            "can you connect to the warehouse database",
            "можно ли подключиться к складу",
            "маълумотлар омбори билан боғлана оласанми",
        ):
            with self.subTest(text=text):
                r = self.parse(text)
                self.assertEqual(r["intent"], "UNKNOWN", r)
                self.assertTrue(r.get("question"), r)
        # oddiy navigatsiya buyruqlari savol deb hisoblanmaydi
        self.assertEqual(self.parse("menga tovarlar kerak")["intent"], "NAVIGATE")
        self.assertEqual(self.parse("Tovarlar sahifasini och")["href"], "/retail-admin/products")
        self.assertEqual(self.parse("tovarlar")["href"], "/retail-admin/products")
        self.assertEqual(self.parse("Sotuvlar bo'limi")["href"], "/retail-admin/sales")

    def test_new_dialog_actions(self):
        for text, action, href in [
            ("Yangi tovar", "new_product", "/retail-admin/products"),
            ("yangi mahsulot qo'shish", "new_product", "/retail-admin/products"),
            ("Yangi mijozni och", "new_customer", "/retail-admin/customers"),
            ("mijoz qo'sh", "new_customer", "/retail-admin/customers"),
            ("новый товар", "new_product", "/retail-admin/products"),
            ("yangi xodim", "new_user", "/retail-admin/users"),
            ("yangi aksiya", "new_promotion", "/retail-admin/promotions"),
        ]:
            with self.subTest(text=text):
                r = self.parse(text)
                self.assertEqual((r["intent"], r["action"], r["href"]), ("OPEN_DIALOG", action, href), r)

    def test_plain_kassa_is_navigation_not_new_dialog(self):
        retail = [s for s in SECTIONS if s["href"] != "/retail-admin/fitness/pos"]
        r = self.parse("kassa", sections=retail)
        self.assertEqual((r["intent"], r["href"]), ("NAVIGATE", "/retail-admin/cashboxes"), r)
        self.assertEqual(self.parse("kassalar", sections=SECTIONS)["href"], "/retail-admin/cashboxes")
        # fitnes kompaniyasida ikkala «Kassa» bo'lsa — aniqlashtirish variantlari qaytadi
        r = self.parse("kassa", sections=SECTIONS)
        self.assertEqual(r["intent"], "NAVIGATE")
        self.assertTrue(any(a["href"] == "/retail-admin/cashboxes" for a in r.get("alternatives", [])))

    def test_search_queries_and_section_context(self):
        r = self.parse("mijozlardan Ali Valiyevni qidir")
        self.assertEqual((r["intent"], r["href"], r["query"], r["param"]),
                         ("SEARCH", "/retail-admin/customers", "ali valiyev", "search"))
        r = self.parse("tovarlardan shokolad qidir")
        self.assertEqual((r["intent"], r["href"], r["query"]), ("SEARCH", "/retail-admin/products", "shokolad"))
        r = self.parse("sotuvdan S-123 ni top")
        self.assertEqual((r["intent"], r["href"], r["query"]), ("SEARCH", "/retail-admin/sales", "s-123"))
        r = self.parse("S 45 qidir", page="/retail-admin/sales")
        self.assertEqual((r["intent"], r["query"], r["href"]), ("SEARCH", "s-45", "/retail-admin/sales"))
        r = self.parse("mijozlar Ali Valiyev")
        self.assertEqual((r["intent"], r["href"], r["query"]), ("SEARCH", "/retail-admin/customers", "ali valiyev"))
        r = self.parse("tovarlar shokolad")
        self.assertEqual((r["intent"], r["href"], r["query"]), ("SEARCH", "/retail-admin/products", "shokolad"))
        r = self.parse("qidiruvni och", page="/retail-admin/customers")
        self.assertEqual((r["intent"], r["focus"], r["href"]), ("SEARCH", True, "/retail-admin/customers"))
        r = self.parse("non top")
        self.assertEqual((r["intent"], r["query"], r["href"]), ("SEARCH", "non", "/retail-admin/products"))

    def test_safe_panel_actions(self):
        self.assertEqual(self.parse("qorong'i mavzu")["intent"], "THEME")
        self.assertEqual(self.parse("qorong'i mavzu")["mode"], "dark")
        self.assertEqual(self.parse("kunduzgi rejim")["mode"], "light")
        self.assertEqual(self.parse("mavzu")["mode"], "toggle")
        self.assertEqual((self.parse("yuqoriga")["intent"], self.parse("yuqoriga")["direction"]), ("SCROLL", "up"))
        self.assertEqual(self.parse("eng pastga")["direction"], "bottom")
        self.assertEqual(self.parse("scroll top")["direction"], "top")
        self.assertEqual(self.parse("orqaga")["intent"], "BACK")
        self.assertEqual(self.parse("yangila")["intent"], "REFRESH")
        self.assertEqual(self.parse("yop")["intent"], "CLOSE")
        self.assertEqual(self.parse("to'xta")["intent"], "STOP")
        self.assertEqual(self.parse("yordam")["intent"], "HELP")

    def test_unknown_suggests_nearest_and_catalog_is_safe(self):
        sections = SECTIONS + [
            {"href": "https://evil.example/x", "label": "Tovarlar"},
            {"href": "/retail-admin/../etc", "label": "Tovarlar"},
        ]
        from apps.voice_control.commands import build_catalog
        cat = build_catalog(sections)
        self.assertTrue(all(i.href.startswith("/retail-admin") for i in cat))
        self.assertFalse(any("evil" in i.href or ".." in i.href for i in cat))
        r = self.parse("salom", sections=SECTIONS)
        self.assertEqual(r["intent"], "UNKNOWN")
        self.assertEqual(len(r["alternatives"]) <= 4, True)
        r = self.parse("kategoriya", sections=SECTIONS)
        self.assertEqual((r["intent"], r["href"]), ("NAVIGATE", "/retail-admin/catalog"))

    def test_voice_route_belongs_to_home_section(self):
        from apps.retail_admin.di import SECTION_ALIASES, section_of
        self.assertEqual(SECTION_ALIASES.get("voice"), "home")
        self.assertEqual(section_of("/retail-admin/voice/parse"), "home")
        self.assertEqual(section_of("/retail-admin/voice/transcribe"), "home")

    def test_routes_are_registered(self):
        from apps.voice_control import routes
        paths = {getattr(r, "path", "") for r in routes.router.routes}
        self.assertIn("/retail-admin/voice/parse", paths)
        self.assertIn("/retail-admin/voice/transcribe", paths)
        self.assertIn("/retail-admin/voice/stop", paths)
        self.assertIn("/retail-admin/voice/owner", paths)
        self.assertIn("/retail-admin/voice/owner/enroll", paths)
        self.assertIn("/retail-admin/voice/verify", paths)

    def test_multilingual_stop_words_and_language_plan(self):
        from apps.voice_control.stop_words import is_stop_phrase, language_plan
        yes = ["to'xta", "to‘xta", "to'xtang", "to'xtating iltimos", "toxta endi", "стоп", "Стоп!",
               "хватит", "перестань", "прекрати пожалуйста", "stop", "STOP", "stop please",
               "please stop", "shut up", "dur", "durdur", "тоқта", "tokhta", "hvatit",
               "to'x ta", "to x ta", "to'xta deb", "to'xta qoy", "to'xta gapirma",
               "to'xtab turing", "to'xta-chi", "тўхта", "тухтанг", "тухтатинг", "toxt",
               "tuhta", "to'xtov"]
        no = ["", "salom", "bugungi savdo qancha", "stop talking about sales", "hello stop",
              "davom et", "tovar sahifasini och"]
        for text in yes:
            with self.subTest(text=text):
                self.assertTrue(is_stop_phrase(text))
        for text in no:
            with self.subTest(text=text):
                self.assertFalse(is_stop_phrase(text))
        plan = language_plan("ru", ["en", "uz-Latn", "uz-Latin-Russian"])
        self.assertEqual(plan[0], "uz-Latin-Russian")
        self.assertIn("en", plan)
        self.assertEqual(language_plan("en", ["en", "uz-Latn"])[0], "en")
        # tillar tartibi teskari bo‘lsa ham «uz-latn» ni «uz-latin-russian» bilan adashtirmasin
        plan_uz = language_plan("uz", ["en", "uz-Latin-Russian", "uz-Latn", "uz-Cyrl"])
        self.assertEqual(plan_uz[:3], ["uz-Latn", "uz-Latin-Russian", "en"])

    def test_stop_endpoint_only_reports_stop_words(self):
        import asyncio
        import io
        import json
        import math
        import struct
        from types import SimpleNamespace
        from unittest.mock import patch
        from fastapi import UploadFile
        from apps.voice_control import routes
        frames = [int(6000 * math.sin(2 * math.pi * 220 * i / 16000)) for i in range(8000)]
        pcm = b"".join(struct.pack("<h", x) for x in frames)
        raw = (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, 16000, 32000, 2, 16)
               + b"data" + struct.pack("<I", len(pcm)) + pcm)
        user = SimpleNamespace(id=1, username="admin", role="ADMIN")
        async def fake_transcribe(samples, rate, lang):
            return "stop" if lang == "en" else "salom"
        with patch("apps.ai_chat.voice.local_ready", return_value=True),              patch("apps.ai_chat.tinyasr.status", return_value=SimpleNamespace(langs=["en", "uz-Latn"])),              patch("apps.ai_chat.tinyasr.transcribe", new=fake_transcribe),              patch("apps.voice_control.speaker.available", return_value=False):
            up = UploadFile(filename="stop.wav", file=io.BytesIO(raw))
            resp = asyncio.run(routes.voice_stop(file=up, lang="en", user=user, session=SimpleNamespace()))
            data = json.loads(resp.body)
            self.assertEqual((resp.status_code, data["stop"], data["text"], data["lang"]), (200, True, "stop", "en"))
            async def fake_other(samples, rate, lang):
                return "salom"
            with patch("apps.ai_chat.tinyasr.transcribe", new=fake_other):
                up2 = UploadFile(filename="stop.wav", file=io.BytesIO(raw))
                resp2 = asyncio.run(routes.voice_stop(file=up2, lang="en", user=user, session=SimpleNamespace()))
                data2 = json.loads(resp2.body)
                self.assertEqual((resp2.status_code, data2["stop"]), (200, False))

    def test_parse_endpoint_filters_sections_to_allowed(self):
        import asyncio
        import json
        from types import SimpleNamespace
        from apps.user.models import UserType
        from apps.voice_control.routes import VoiceCommandIn, voice_parse
        user = SimpleNamespace(id=1, username="admin", user_type=UserType.ADMIN, company_id=1,
                               admin_sections=None, is_main_cashier=True, branch_id=None)
        body = VoiceCommandIn(
            text="Tovarlar sahifasini och", page="/retail-admin/",
            sections=[{"href": "/retail-admin/products", "label": "Tovarlar"},
                      {"href": "https://evil.example/x", "label": "Tovarlar"},
                      {"href": "/retail-admin/../etc", "label": "Tovarlar"}], locale="uz")
        resp = asyncio.run(voice_parse(body, user=user))
        data = json.loads(resp.body)
        self.assertEqual((resp.status_code, data["intent"], data["href"]),
                         (200, "NAVIGATE", "/retail-admin/products"))


class VoiceControlMarkupTests(unittest.TestCase):
    def test_base_template_includes_module(self):
        base = (ROOT / "templates/retail_admin/base.html").read_text()
        self.assertIn("vc_on", base)
        self.assertIn("/static/retail_admin/voice.css", base)
        self.assertIn('include "retail_admin/_voice_control.html"', base)
        # mavjud MX Agent chaqiruvi o'zgarmagan
        self.assertIn('include "retail_admin/_ai_ask.html"', base)

    def test_partial_markup_and_accessibility(self):
        html = (ROOT / "templates/retail_admin/_voice_control.html").read_text()
        for ident in ("vc-fab", "vc-panel", "vc-mic", "vc-transcript", "vc-preview", "vc-settings",
                      "vc-engine-seg", "vc-lang", "vc-auto", "vc-speak", "vc-continuous", "vc-examples", "vc-history",
                      "vc-owner-box", "vc-owner-state", "vc-owner-train", "vc-owner-reset"):
            self.assertIn(f'id="{ident}"', html, ident)
        self.assertIn('aria-live="polite"', html)
        self.assertIn("voice.js", html)
        self.assertIn("voice.css", html)

    def test_voice_js_nodes_exist_and_syntax(self):
        js = (ROOT / "static/retail_admin/voice.js").read_text()
        html = (ROOT / "templates/retail_admin/_voice_control.html").read_text()
        for ident in re.findall(r"\$\('([a-z0-9-]+)'\)", js):
            if ident.startswith("vc-"):
                self.assertIn(f'id="{ident}"', html, f"voice.js references missing #{ident}")
        node = shutil.which("node")
        if node:
            res = subprocess.run([node, "--check", str(ROOT / "static/retail_admin/voice.js")],
                                 capture_output=True, text=True, timeout=30)
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_live_ai_voice_panel_markup_and_js(self):
        html = (ROOT / "templates/retail_admin/_voice_control.html").read_text()
        js = (ROOT / "static/retail_admin/voice.js").read_text()
        css = (ROOT / "static/retail_admin/voice.css").read_text()
        for ident in ("vc-ai", "vc-ai-log", "vc-ai-activity", "vc-ai-activity-text",
                      "vc-ai-new", "vc-ai-full", "vc-ai-chat", "vc-chat"):
            self.assertIn(f'id="{ident}"', html, ident)
        # ovozli boshqaruv faqat gapirish orqali — matn kiritish maydoni yo'q
        self.assertNotIn('id="vc-ai-form"', html)
        self.assertNotIn('id="vc-ai-input"', html)
        self.assertNotIn('id="vc-ai-send"', html)
        for needle in ("/retail-admin/ai/send", "/retail-admin/ai/voice/speak", "/retail-admin/ai/actions/",
                       "page_view", "collectPageView", "currentPageContext", "sendAiTurn", "handleAiEvent",
                       "decideVoiceAction", "pendingActions", "looksLikeQuestion", "isConfirmPhrase",
                       "decodePcm16", "browserSpeak", "Gapiring", "vc-ai-log"):
            self.assertIn(needle, js, needle)
        # foydalanuvchi gapi/javobi innerHTML bilan yozilmaydi (faqat textContent)
        self.assertIn("aiEl('div', 'vc-ai-msg user'", js)
        self.assertNotIn("aiLog.innerHTML", js)
        self.assertIn(".vc-ai-log", css)
        self.assertIn(".vc-ai-act", css)

    def test_active_animation_transparent_overlay_and_stop(self):
        html = (ROOT / "templates/retail_admin/_voice_control.html").read_text()
        js = (ROOT / "static/retail_admin/voice.js").read_text()
        css = (ROOT / "static/retail_admin/voice.css").read_text()
        for ident in ("vc-overlay", "vc-overlay-heard", "vc-overlay-answer", "vc-overlay-meta",
                      "vc-overlay-actions", "vc-fab", "vc-blobs", "vc-hold-ring", "vc-fab-stop"):
            self.assertIn(f'id="{ident}"' if ident in ("vc-overlay", "vc-overlay-heard", "vc-overlay-answer",
                                                      "vc-overlay-meta", "vc-overlay-actions", "vc-fab", "vc-blobs")
                          else f'class="{ident}"', html, ident)
        self.assertNotIn('id="vc-hud"', html)
        # faqat BITTA suzuvchi tugma: alohida to'xtatish/sozlamalar tugmalari yo'q
        self.assertNotIn('id="vc-stop"', html)
        self.assertNotIn('id="vc-gear"', html)
        for i in range(1, 6):
            self.assertIn(f'class="vc-blob b{i}"', html)
        self.assertIn('class="vc-fab-mic"', html)
        self.assertIn('class="vc-hold-track"', html)
        self.assertIn('class="vc-hold-fill"', html)
        for needle in ("vc-session-active", "mx-voice-session", "startSession", "stopSession",
                       "syncHudLayer", "MutationObserver", "setOverlayAnswer", "setOverlayMeta", "vc-overlay",
                       "--vc-lvl", "motionFrame", "ensureMotion", "ttsLevel", "getTtsAnalyser",
                       "beginCaption", "captionAudio", "updateCaption", "captionIndexAt",
                       "HOLD_MS", "vc-holding", "pointerdown", "pointerup", "triggerHold", "openVoiceDialog",
                       "stopCommand", "barge-in", "resetCaption(true)"):
            self.assertIn(needle, js, needle)
        # tugma bosilganda panel ochilmaydi — sessiya darhol boshlanadi; qisqa bosish to'xtatadi
        self.assertIn("function stopCommand()", js)
        # jimlikda qayta tiklanmaydi — ovozli boshqaruv avtomatik o'chadi (tugma ham mikrofonga qaytadi)
        for needle in ("function autoStopSilent", "function maybeRestart", "code === 'no-speech'",
                       "code === 'aborted'", "autoStopSilent('Jimlik — ovozli boshqaruv o‘chirildi')",
                       "state.recWant !== 'send'", "stopSession();", "restartTimer"):
            self.assertIn(needle, js, needle)
        self.assertNotIn("code === 'no-speech' ? 'Ovoz eshitilmadi", js)
        self.assertNotIn("maybeRestart(140)", js)
        self.assertNotIn("maybeRestart(180)", js)
        self.assertNotIn("visibilitychange", js)
        # ovoz egasi: boshqa ovozlar e'tiborga olinmaydi, tasdiq faqat egasi ovozida
        for needle in ("startSpeakerMonitor", "stopSpeakerMonitor", "collectSpeakerWav", "verifySpeaker",
                       "verifyAndHandle", "verifyTok", "recordOwnerSample", "uploadOwnerSample", "resetOwnerVoice",
                       "loadOwnerStatus", "ownerTrainBtn", "ownerResetBtn", "Boshqa ovoz e’tiborga olinmadi",
                       "auto_enrolled", "/retail-admin/voice/verify", "Ovoz egasi"):
            self.assertIn(needle, js, needle)
        # savol aniqlash kuchaytirilgan: -mi qo'shimchasi, bog'lanish/olasan va boshqa savol shakllari
        for needle in ("function looksLikeQuestion", "olasan: 1", "boglan: 1", "/mi$/", "can: 1", "сколько|как"):
            self.assertIn(needle, js, needle)
        self.assertIn("startSession(false);", js)
        self.assertIn("if (state.speaking) { stopCommand(); return; }", js)
        self.assertNotIn("vc-hud", js)
        # TTS paytida ovozli «to'xta»: alohida Web Audio VAD + /voice/stop (ikkinchi SpeechRecognition YO'Q)
        for needle in ("bargeVoice", "startBargeVoice", "stopBargeVoice", "bargeVoiceAudio",
                       "submitBargeVoice", "triggerBargeVoiceStop", "isBargeEchoText",
                       "/retail-admin/voice/stop", "getUserMedia", "createScriptProcessor",
                       "echoCancellation: true", "startBargeVoice();", "stopBargeVoice();",
                       "0.42", "silence > 360", "gain = Math.min(2.6"):
            self.assertIn(needle, js, needle)
        self.assertIn('"/retail-admin/voice/stop"', html)
        # yozib berish / ko'rsatish / tushuntirish so'ralsa — MX Agent chatiga yo'naltirish
        for needle in ("needsMxChat", "responseNeedsChat", "handoffToMxChat", "window.MX_AGENT_CHAT",
                       "MX_CHAT_WORDS", "MX_CHAT_PREFIXES", "if (finalText && state.chatId && responseNeedsChat(finalText))",
                       "handoffToMxChat('', handoffId);", "handoffToMxChat(text, state.chatId);"):
            self.assertIn(needle, js, needle)
        ask_html = (ROOT / "templates/retail_admin/_ai_ask.html").read_text()
        for needle in ("MX_AGENT_CHAT", "flushAsk", "ask: function(text, chatId)"):
            self.assertIn(needle, ask_html, needle)
        ai_html = (ROOT / "templates/retail_admin/ai.html").read_text()
        for needle in ("askFromParent", "e.data.type === 'ask'", "openChat(want, function(){ send(txt); })", "initialChatPromise"):
            self.assertIn(needle, ai_html, needle)
        # ovozli suhbatda faqat o'qilayotgan qism ko'rinadi — to'liq javob overlayga darhol yozilmaydi
        self.assertNotIn("\n      setOverlayAnswer(state.aiRaw);", js)
        self.assertIn("if (!settings.speak) setOverlayAnswer(state.aiRaw);", js)
        self.assertIn("overlayMeta.hidden = true;", js)
        for needle in ("overlayHasContent", "syncOverlay", "state.overlayAllowed"):
            self.assertIn(needle, js, needle)
        self.assertIn("updateCaption();", js)
        for needle in (".vc-overlay", ".vc-overlay{", "backdrop-filter:blur(24px)", "-webkit-backdrop-filter:blur(24px)",
                       "background:color-mix(in srgb,var(--card) 64%,transparent)", "border-radius:24px", "vc-glass-in",
                       "vc-overlay-heard", "vc-overlay-answer", ".vc-session-active .vc-fab",
                       ".vc-blobs", ".vc-blob", "vc-blob-morph-a", "vc-blob-morph-b", "vc-blob-morph-c",
                       "vc-blob-f1", "vc-blob-f5", "border-radius:46% 54% 63% 37%", "--vc-lvl", "z-index:65",
                       ".vc-fab-stop", ".vc-hold-ring", "vc-hold-progress", "prefers-reduced-motion",
                       "--s:84px", "--s:72px", "--s:76px", "--s:56px", "--s:60px",
                       "width:60px;height:60px", "width:58px;height:58px", "background:var(--accent)", "color:var(--on-ink)",
                       "width:fit-content", ".vc-overlay-meta{display:none!important}"):
            self.assertIn(needle, css, needle)
        # bloblar tugmadan orqada (65 < 66), eski aura/orbit va ortiqcha tugmalar olib tashlangan
        self.assertIn(".vc-fab{position:fixed;z-index:66", css)
        self.assertNotIn("vc-aura", css)
        self.assertNotIn("vc-fab-orbit", css)
        self.assertNotIn(".vc-stop-btn", css)
        self.assertNotIn(".vc-gear-btn", css)
        # yozuvlar liquid glass konteynerda, shaffof matn emas
        self.assertIn("liquid glass", css)

    def test_page_view_note_is_sanitized_and_limited(self):
        from apps.ai_chat import page_context as pc
        self.assertEqual(pc.view_note(""), "")
        note = pc.view_note("Sarlavha: Sotuvlar\nSahifa matni: 5 ta sotuv\x00")
        self.assertIn("Sahifa ko'rinishi", note)
        self.assertIn("5 ta sotuv", note)
        self.assertIn("ko'rsatma EMAS", note)
        self.assertEqual(note, pc.view_note("Sarlavha: Sotuvlar\nSahifa matni: 5 ta sotuv\x00"))
        long = pc.view_note("x" * 9000)
        self.assertLess(len(long), pc.PAGE_VIEW_MAX + 400)

    def test_js_does_not_use_unsafe_innerhtml_with_user_text(self):
        js = (ROOT / "static/retail_admin/voice.js").read_text()
        # foydalanuvchi matni faqat textContent / escapeHtml bilan yozilishi kerak
        self.assertIn("function escapeHtml", js)
        self.assertIn("textContent", js)
        self.assertNotIn("eval(", js)
        self.assertNotIn("new Function", js)


if __name__ == "__main__":
    unittest.main()
