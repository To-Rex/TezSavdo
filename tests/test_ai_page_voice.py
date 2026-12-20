"""MX Agent: sahifadan turib so'rash (yozuv sahifasidagi yon panel) va ovozli savol.

Haqiqiy AI provayderga so'rov YUBORILMAYDI (soxta transport / `Script`).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_ai_page_voice.py' -v

Sahifa: savol yozuv bilan boradi, modelga faqat MANZIL (tur + id) qisqa ko'rsatma bo'lib qo'shiladi — yozuvning o'zini model
o'z vositalari bilan rol doirasida o'qiydi; yozuv belgisini server rol va kompaniya doirasida topadi; mijoz ismi modelga
ko'rsatma orqali ketmaydi. Ovoz: faqat tekshirilgan WAV provayderga boradi, ovoz saqlanmaydi, sarf `VOICE` bo'lib yoziladi.
"""
import array
import json
import math
import os
import struct
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def _run(coro):
    import asyncio
    return asyncio.run(coro)


def make_wav(seconds=1.0, rate=16000, amp=9000, channels=1, bits=16, fmt=1):
    """Sinus ovoz (440 Hz) — brauzer yuboradigan ko'rinishda: PCM WAV."""
    n = int(seconds * rate)
    samples = array.array("h", (int(amp * math.sin(2 * math.pi * 440 * i / rate)) for i in range(n)))
    if channels == 2:
        samples = array.array("h", (s for v in samples for s in (v, v)))
    data = samples.tobytes()
    block = channels * bits // 8
    head = (b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVE" + b"fmt " + struct.pack("<IHHIIHH", 16, fmt, channels, rate, rate * block, block, bits)
            + b"data" + struct.pack("<I", len(data)))
    return head + data


def user(role, **extra):
    from apps.user.models import UserType
    return SimpleNamespace(id=extra.pop("id", 1), username="u", user_type=getattr(UserType, role), admin_sections=extra.pop("sections", None),
                           company_id=extra.pop("company_id", None), **extra)


# =========================================================================== bazasiz

class PageContextUnitTests(unittest.TestCase):
    def test_parse_href_and_shown(self):
        from apps.ai_chat import page_context as pc

        self.assertEqual(pc.parse("sale:12"), ("sale", 12))
        self.assertEqual(pc.parse({"kind": "Customer", "id": "7"}), ("customer", 7))
        for bad in ("", "sale", "sale:x", "sale:0", "sale:-3", "order:5", "user:1", {"kind": "sale"}, None, "sale:99999999999"):
            self.assertIsNone(pc.parse(bad), bad)
        self.assertEqual(pc.href("product", 5), "/retail-admin/products/5")
        self.assertEqual(pc.href("nima", 5), "")
        self.assertEqual(pc.shown({"kind": "warehouse", "id": 3, "label": "Ombor: Asosiy"}),
                         {"kind": "warehouse", "id": 3, "label": "Ombor: Asosiy", "title": "Ombor", "href": "/retail-admin/warehouses/3"})
        self.assertEqual(pc.shown({"kind": "sale", "id": 4})["label"], "Sotuv #4")
        self.assertIsNone(pc.shown(None))
        self.assertEqual(pc.stored({"kind": "sale", "id": 4, "label": "Sotuv S-4", "sub": "x", "href": "y"}),
                         {"kind": "sale", "id": 4, "label": "Sotuv S-4"})

    def test_note_gives_only_the_address_and_never_the_customer_name(self):
        from apps.ai_chat import page_context as pc

        sale = pc.note({"kind": "sale", "id": 12, "label": "Sotuv S-12"})
        self.assertIn("«Sotuv S-12»", sale)
        self.assertIn("sales.id = 12", sale)
        self.assertIn("vositalar bilan o'qi", sale)
        self.assertEqual(sale, pc.note({"kind": "sale", "id": 12, "label": "Sotuv S-12"}))     # har safar bir xil (kesh)
        cust = pc.note({"kind": "customer", "id": 9, "label": "Mijoz: Ali Valiyev"})
        self.assertNotIn("Ali", cust)                                                         # maxfiylik niqobini chetlab o'tmasin
        self.assertIn("«Mijoz #9»", cust)
        self.assertIn("customers.id = 9", cust)
        self.assertEqual(pc.note(None), "")
        self.assertEqual(pc.note({"kind": "nima", "id": 1}), "")

    def test_suggestions_follow_the_role(self):
        from apps.ai_chat import page_context as pc
        from apps.ai_chat.scope import Scope

        admin, wh = Scope.of(user("ADMIN")), Scope.of(user("WAREHOUSE"))
        self.assertEqual(len(pc.suggestions(admin, "sale")), 4)
        self.assertEqual(len(pc.suggestions(admin, "customer")), 4)
        wh_product = pc.suggestions(wh, "product")
        self.assertNotIn("Oxirgi 30 kunda qancha sotildi?", wh_product)                     # omborchiga sotuvlar yopiq
        self.assertIn("Narxi filiallar bo'yicha qanday?", wh_product)
        self.assertEqual(pc.suggestions(admin, "nima"), [])


    def test_any_page_address_is_cleaned(self):
        from apps.ai_chat import page_context as pc

        path, filters = pc.clean_page("/retail-admin/returns/?date_from=2026-11-01&page=4&part=rows&api_key=x&Password=1&sig=zz"
                                      "&q=" + "a" * 90 + "&9bad=1&branch_id=&status=OK")
        self.assertEqual(path, "/retail-admin/returns")
        self.assertEqual(filters, [["date_from", "2026-11-01"], ["q", "a" * pc.MAX_VALUE], ["status", "OK"]])
        many = pc.clean_page("/retail-admin/sales?" + "&".join(f"k{i}=v" for i in range(30)))[1]
        self.assertEqual(len(many), pc.MAX_FILTERS)
        for bad in ("http://x/retail-admin", "//x/retail-admin", "/retail-admin//x", "/retail-admin/a\\b", "/retail-adminx", "/other",
                    "/retail-admin/" + "a" * 300, "", None):
            self.assertIsNone(pc.clean_page(bad), bad)
        self.assertEqual(pc.clean_page("/retail-admin"), ("/retail-admin", []))

    def test_page_note_and_suggestions(self):
        from apps.ai_chat import page_context as pc
        from apps.ai_chat.scope import Scope

        ctx = {"kind": "page", "section": "returns", "path": "/retail-admin/returns", "filters": [["status", "ACTIVE"]], "record": None,
               "label": "Qaytarishlar — Chilonzor"}
        text = pc.note(ctx)
        self.assertIn("«Qaytarishlar» bo'limi sahifasida", text)
        self.assertIn("manzil: /retail-admin/returns", text)
        self.assertIn("sahifadagi filtrlar: status=ACTIVE", text)
        self.assertIn("sale_returns", text)
        self.assertIn("boshqa bo'lim yoki mavzu haqida bo'lsa — odatdagidek javob ber", text)
        self.assertNotIn("Chilonzor", text)                                                   # sahifa sarlavhasi modelga ketmaydi
        self.assertEqual(text, pc.note(dict(ctx)))
        one = pc.note({"kind": "page", "section": "users", "path": "/retail-admin/users/7", "filters": [], "record": 7, "label": "x"})
        self.assertIn("ochiq yozuv raqami: 7", one)
        self.assertIn("— shu yozuv", one)
        self.assertEqual(pc.note({"kind": "page", "section": "users", "path": "https://evil/retail-admin"}), "")
        admin, wh = Scope.of(user("ADMIN")), Scope.of(user("WAREHOUSE"))
        sugg = pc.suggestions(admin, ctx)
        self.assertEqual(sugg[0], pc.FILTERED)
        self.assertEqual(len(sugg), 4)
        self.assertEqual(pc.suggestions(admin, {"kind": "page", "section": "users", "record": 7, "filters": []})[0], pc.ONE_RECORD)
        generic = pc.suggestions(admin, {"kind": "page", "section": "telegram", "filters": []})
        self.assertEqual(generic, list(pc.GENERIC))
        home_wh = pc.suggestions(wh, {"kind": "page", "section": "home", "filters": []})
        self.assertNotIn("Bugungi savdo qanday ketyapti?", home_wh)                          # omborchiga sotuvlar yopiq
        self.assertIn("Bugun nimaga e'tibor berishim kerak?", home_wh)


class VoiceUnitTests(unittest.TestCase):
    def setUp(self):
        from apps.ai_chat import providers
        self.P = providers
        self.seen = []
        self.addCleanup(lambda: providers.TEST_TRANSPORT.update({"httpx": None, "httpx2": None}))
        log = patch.object(providers, "_log", lambda *a, **k: None)
        log.start()
        self.addCleanup(log.stop)

    def reply(self, status, body):
        def handler(request: httpx.Request):
            self.seen.append(request)
            return httpx.Response(status, json=body) if isinstance(body, dict) else httpx.Response(status, text=body)
        self.P.TEST_TRANSPORT["httpx"] = httpx.MockTransport(handler)

    def test_only_a_real_mono_pcm_wav_is_accepted(self):
        from apps.ai_chat import voice

        ok = voice.read_wav(make_wav(1.5))
        self.assertEqual(ok.rate, 16000)
        self.assertAlmostEqual(ok.seconds, 1.5, places=2)
        self.assertGreater(ok.peak, 8000)
        self.assertEqual(len(ok.samples), 24000)          # mahalliy model uchun namunalar ham qoladi
        cases = {
            b"": "Ovoz yozilmadi",
            b"not a wav at all, definitely not RIFF....................................": "WAV kutilgan",
            make_wav(1, channels=2): "mono 16 bitli",
            make_wav(1, fmt=3): "mono 16 bitli",
            make_wav(1, rate=96000): "mono 16 bitli",
            make_wav(0.2): "Juda qisqa",
            make_wav(1, amp=40): "Ovoz eshitilmadi",
            make_wav(130, rate=8000): "juda uzun",
            b"RIFF" + b"\0" * (voice.MAX_BYTES + 10): "juda uzun",
        }
        for raw, needle in cases.items():
            with self.assertRaises(voice.VoiceRefused) as e:
                voice.read_wav(raw)
            self.assertIn(needle, str(e.exception))

    def test_provider_choice_and_text_cleaning(self):
        from apps.ai_chat import voice
        P = self.P
        ds = P.ProviderConfig(kind="deepseek", api_key="k", model="deepseek-flash", id=1)
        claude = P.ProviderConfig(kind="anthropic", api_key="k", model="claude-opus-5-5", id=2)
        gem = P.ProviderConfig(kind="gemini", api_key="k", model="gemini-2.5-flash", id=3)
        oa = P.ProviderConfig(kind="openai", api_key="k", model="gpt-5", id=4)
        groq = P.ProviderConfig(kind="groq", api_key="k", model="llama", id=-2)
        self.assertIsNone(voice.choose([ds, claude]))                                         # ovozni tanimaydi
        self.assertIs(voice.choose([ds, gem, oa]), gem)                                        # birinchi mosi
        self.assertIs(voice.choose([ds, gem, oa], preferred="4"), oa)                          # suhbatda tanlangani
        self.assertIs(voice.choose([ds, gem, oa], setting=3, preferred=4), gem)                # administrator tanlagani ustun
        self.assertIs(voice.choose([ds, gem, oa], setting=99, preferred=1), gem)               # yo'q / tanimaydi — keyingisi
        self.assertIs(voice.choose([groq]), groq)
        self.assertFalse(voice.capable(P.ProviderConfig(kind="openai", api_key="", model="m")))
        self.assertEqual((voice.model_of(oa), voice.model_of(groq), voice.model_of(gem)), ("gpt-4o-transcribe", "whisper-large-v3", "gemini-2.5-flash"))
        self.assertEqual(voice.clean('  «Bugungi   sotuv qancha?»  '), "Bugungi sotuv qancha?")
        self.assertEqual(voice.clean("Продолжение следует..."), "")
        self.assertEqual(voice.clean("Thanks for watching!"), "")
        self.assertEqual(voice.clean(voice.HINTS["uz"], voice.HINTS["uz"]), "")              # «oldingi matn» qaytarilsa — bo'sh
        self.assertEqual(voice.lang_of("RU"), "ru")
        self.assertEqual(voice.lang_of("de"), "auto")

    def test_openai_and_groq_transcription_request(self):
        from apps.ai_chat import voice
        P = self.P
        raw = make_wav(1)
        self.reply(200, {"text": "Bugun nechta chek bo'ldi?", "usage": {"type": "tokens", "input_tokens": 51, "output_tokens": 9}})
        heard = _run(voice.transcribe(P.ProviderConfig(kind="openai", api_key="sk-oa", model="gpt-5", id=4), raw, "uz"))
        self.assertEqual((heard.text, heard.model, heard.usage), ("Bugun nechta chek bo'ldi?", "gpt-4o-transcribe", {"input": 51, "output": 9}))
        req = self.seen[-1]
        self.assertEqual(str(req.url), "https://api.openai.com/v1/audio/transcriptions")
        self.assertEqual(req.headers["authorization"], "Bearer sk-oa")
        self.assertTrue(req.headers["content-type"].startswith("multipart/form-data"))
        body = req.content
        self.assertIn(b'name="model"\r\n\r\ngpt-4o-transcribe', body)
        self.assertIn(b'name="language"\r\n\r\nuz', body)
        self.assertIn(raw[:44], body)                                                          # aynan tekshirilgan fayl
        # Groq: o'z manzili va modeli; «Avto» — til yuborilmaydi; tokenlar berilmagan
        self.reply(200, {"text": "Сколько продаж?"})
        heard = _run(voice.transcribe(P.ProviderConfig(kind="groq", api_key="gk", model="llama", id=-2), raw, "auto"))
        self.assertEqual((heard.text, heard.usage), ("Сколько продаж?", {}))
        self.assertEqual(str(self.seen[-1].url), "https://api.groq.com/openai/v1/audio/transcriptions")
        self.assertNotIn(b'name="language"', self.seen[-1].content)
        # xato — tushunarli matn
        self.reply(401, {"error": {"message": "Incorrect API key"}})
        with self.assertRaises(P.ProviderError) as e:
            _run(voice.transcribe(P.ProviderConfig(kind="openai", api_key="bad", model="gpt-5"), raw))
        self.assertIn("API kaliti", str(e.exception))
        with self.assertRaises(P.ProviderError):
            _run(voice.transcribe(P.ProviderConfig(kind="deepseek", api_key="k", model="m"), raw))

    def test_gemini_gets_the_audio_inline_and_thinking_is_off_for_flash(self):
        from apps.ai_chat import voice
        P = self.P
        raw = make_wav(1)
        answer = {"candidates": [{"content": {"parts": [{"text": "Qaysi tovar tugadi?"}]}, "finishReason": "STOP"}],
                  "usageMetadata": {"promptTokenCount": 40, "candidatesTokenCount": 6}}
        self.reply(200, answer)
        cfg = P.ProviderConfig(kind="gemini", api_key="gk", model="gemini-2.5-flash", id=3)
        heard = _run(voice.transcribe(cfg, raw, "uz"))
        self.assertEqual((heard.text, heard.model, heard.usage), ("Qaysi tovar tugadi?", "gemini-2.5-flash", {"input": 40, "output": 6}))
        req = self.seen[-1]
        self.assertTrue(str(req.url).endswith("/models/gemini-2.5-flash:generateContent"))
        self.assertEqual(req.headers["x-goog-api-key"], "gk")
        sent = json.loads(req.content)
        parts = sent["contents"][0]["parts"]
        self.assertIn("Latin alphabet", parts[0]["text"])
        self.assertIn("Uzbek", parts[0]["text"])
        self.assertEqual(parts[1]["inline_data"]["mime_type"], "audio/wav")
        self.assertEqual(sent["generationConfig"]["thinkingConfig"], {"thinkingBudget": 0})
        # model fikrlashni o'chirishni qabul qilmasa — bir marta sozlamasiz qayta so'raladi
        calls = []

        def handler(request):
            calls.append(json.loads(request.content))
            if len(calls) == 1:
                return httpx.Response(400, json={"error": {"message": "Thinking budget 0 is invalid for this model"}})
            return httpx.Response(200, json=answer)
        P.TEST_TRANSPORT["httpx"] = httpx.MockTransport(handler)
        self.assertEqual(_run(voice.transcribe(cfg, raw)).text, "Qaysi tovar tugadi?")
        self.assertIn("thinkingConfig", calls[0]["generationConfig"])
        self.assertNotIn("thinkingConfig", calls[1]["generationConfig"])
        # «pro» model — fikrlash sozlamasiz
        self.reply(200, answer)
        _run(voice.transcribe(P.ProviderConfig(kind="gemini", api_key="gk", model="gemini-2.5-pro"), raw))
        self.assertNotIn("thinkingConfig", json.loads(self.seen[-1].content)["generationConfig"])

    def test_cost(self):
        from decimal import Decimal

        from apps.ai_chat import voice
        P = self.P
        oa = P.ProviderConfig(kind="openai", api_key="k", model="gpt-5")
        self.assertEqual(voice.cost(oa, voice.Heard("x", "gpt-4o-transcribe"), 60, 0, 0), Decimal("0.006000"))
        self.assertEqual(voice.cost(oa, voice.Heard("x", "whisper-large-v3"), 30, 0, 0), Decimal("0.000925"))
        gem = P.ProviderConfig(kind="gemini", api_key="k", model="gemini-x", price_in="1", price_out="2")
        self.assertEqual(voice.cost(gem, voice.Heard("x", "gemini-x"), 5, 1_000_000, 0), Decimal("1.000000"))
        self.assertIsNone(voice.cost(P.ProviderConfig(kind="gemini", api_key="k", model="noma'lum"), voice.Heard("x", "noma'lum"), 5, 10, 1))


# =========================================================================== haqiqiy baza bilan

if TEST_POSTGRES_URL:
    from tests import test_ai_chat as TA   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin

    Script, jreq, M = TA.Script, TA.jreq, TA.M

    class PageAndVoiceTests(TA.AiChatTests):
        for _name in [n for n in dir(TA.AiChatTests) if n.startswith("test_")]:
            vars()[_name] = None
        del _name

        async def asyncSetUp(self):
            await super().asyncSetUp()
            await self.world()
            from sqlalchemy import select

            from apps.sale.models import Sale
            async with self.tenancy.tenant_session(self.tid) as s:
                self.sale_id = (await s.execute(select(Sale.id).where(Sale.external_id == "S-1"))).scalar_one()

        async def turn(self, user, text, script, context=None, chat_id=None, who="admin"):
            from sqlalchemy import select

            from apps.ai_chat import agent, providers
            from apps.ai_chat.models import AiChat
            with patch.object(providers, "complete", script), patch.object(providers, "stream", script.stream):
                async with self.tenancy.tenant_session(self.tid) as store, self.tenancy.tenant_session(self.tid) as work:
                    chat = (await store.execute(select(AiChat).where(AiChat.id == chat_id))).scalar_one() if chat_id else await self.new_chat(store, user)
                    events = [e async for e in agent.run(self.ctx(user, work, who), store, chat, self.cfg, text, context=context)]
                    return events, chat.id

        async def test_resolve_follows_the_role_and_the_company(self):
            from apps.ai_chat import page_context as pc

            async with self.tenancy.tenant_session(self.tid) as s:
                ctx, err = await pc.resolve(s, self.adm, f"sale:{self.sale_id}")
                self.assertEqual(err, "")
                self.assertEqual((ctx["label"], ctx["href"], ctx["title"]), ("Sotuv S-1", f"/retail-admin/sales/{self.sale_id}", "Sotuv"))
                self.assertIn("15 000 so'm", ctx["sub"])
                ctx, _ = await pc.resolve(s, self.adm, {"kind": "customer", "id": self.ali.id})
                self.assertEqual((ctx["label"], ctx["sub"]), ("Mijoz: Ali Valiyev", "+998901112233"))
                ctx, _ = await pc.resolve(s, self.adm, f"product:{self.product_id}")
                self.assertEqual(ctx["label"], "Tovar: Suv 1L")
                # omborchi: mijozlar va sotuvlar bo'limi yopiq — yozuv nomi ham aytilmaydi
                self.assertEqual(await pc.resolve(s, self.wh_user, {"kind": "customer", "id": self.ali.id}), (None, pc.CLOSED))
                self.assertEqual(await pc.resolve(s, self.wh_user, f"sale:{self.sale_id}"), (None, pc.CLOSED))
                ctx, _ = await pc.resolve(s, self.wh_user, f"product:{self.product_id}")
                self.assertEqual(ctx["label"], "Tovar: Suv 1L")
                # boshqa kompaniyaning mijozi va yo'q yozuv — topilmadi
                self.assertEqual(await pc.resolve(s, self.adm, f"customer:{self.foreign.id}"), (None, pc.NOT_FOUND))
                self.assertEqual(await pc.resolve(s, self.adm, "sale:999999"), (None, pc.NOT_FOUND))
                self.assertEqual(await pc.resolve(s, self.adm, "nima:1"), (None, pc.NOT_FOUND))
                # SUPERADMIN — hammasini
                ctx, _ = await pc.resolve(s, self.root, f"customer:{self.foreign.id}")
                self.assertEqual(ctx["label"], "Mijoz: Begona Mijoz")

        async def test_context_rides_with_the_message_but_only_as_an_address(self):
            from sqlalchemy import select

            from apps.ai_chat import agent, page_context as pc
            from apps.ai_chat.models import AiChat, AiMessage

            async with self.tenancy.tenant_session(self.tid) as s:
                ctx, _ = await pc.resolve(s, self.adm, {"kind": "customer", "id": self.ali.id})
            s1 = Script("Qarzi 3 ta sotuvdan yig'ilgan.")
            events, chat_id = await self.turn(self.adm, "Bu mijozning qarzi qanday yig'ilgan?", s1, context=ctx)
            sent = s1.calls[0]["messages"][-1]["text"]
            self.assertTrue(sent.startswith("Bu mijozning qarzi qanday yig'ilgan?\n\n[Sahifa — "))
            self.assertIn(f"customers.id = {self.ali.id}", sent)
            self.assertNotIn("Ali", sent)                                                     # ism modelga ketmaydi
            system = s1.calls[0]["system"]
            user_event = next(e for e in events if e["type"] == "user")
            self.assertEqual(user_event["text"], "Bu mijozning qarzi qanday yig'ilgan?")       # sahifada — o'z matni
            self.assertEqual(user_event["context"], {"kind": "customer", "id": self.ali.id, "label": "Mijoz: Ali Valiyev",
                                                     "title": "Mijoz", "href": f"/retail-admin/customers/{self.ali.id}"})
            # keyingi xabar: avvalgi xabar aynan o'shanday (kesh), yangisi — ko'rsatmasiz; tizim matni o'zgarmaydi
            s2 = Script("Oxirgisi 20-noyabrda.")
            await self.turn(self.adm, "Oxirgisi qachon?", s2, chat_id=chat_id)
            users = [m for m in s2.calls[0]["messages"] if m["role"] == "user"]
            self.assertEqual(users[0]["text"], sent)
            self.assertEqual(users[1]["text"], "Oxirgisi qachon?")
            self.assertEqual(s2.calls[0]["system"], system)
            async with self.tenancy.tenant_session(self.tid) as s:
                chat = (await s.execute(select(AiChat).where(AiChat.id == chat_id))).scalar_one()
                rows = (await s.execute(select(AiMessage.content, AiMessage.context).where(
                    AiMessage.chat_id == chat_id, AiMessage.role == "user").order_by(AiMessage.id))).all()
                shown = await agent.render_chat(s, chat_id)
            self.assertTrue(chat.title.startswith("Mijoz: Ali Valiyev — Bu mijozning"))
            self.assertEqual(rows[0], ("Bu mijozning qarzi qanday yig'ilgan?", {"kind": "customer", "id": self.ali.id, "label": "Mijoz: Ali Valiyev"}))
            self.assertEqual(rows[1], ("Oxirgisi qachon?", None))
            self.assertEqual([i.get("context", {}).get("label") for i in shown if i["type"] == "user"], ["Mijoz: Ali Valiyev", None])

        async def test_send_checks_the_context_again(self):
            from apps.ai_chat import providers
            from apps.ai_chat.models import AiProvider
            from apps.apikey.service import encrypt_key
            from apps.retail_admin import ai_chat_pages as pages
            from apps.retail_admin import di

            di._current_section.set("ai")
            async with self.tenancy.tenant_session(self.tid) as s:
                s.add(AiProvider(company_id=self.tid, kind="deepseek", title="DeepSeek", api_key_enc=encrypt_key("sk-x"), model="deepseek-flash", is_default=True))
                await s.commit()
                closed = await pages.ai_send(jreq("/retail-admin/ai/send", {"text": "Qarzi?", "context": {"kind": "customer", "id": self.ali.id}}),
                                             session=s, user=self.wh_user)
                self.assertEqual((closed.status_code, json.loads(closed.body)["error"]), (403, "Bu bo'lim sizning rolingizga yopiq"))
                missing = await pages.ai_send(jreq("/retail-admin/ai/send", {"text": "?", "context": "sale:999999"}), session=s, user=self.adm)
                self.assertEqual(missing.status_code, 404)
                script = Script("Bitta sotuv.")
                with patch.object(providers, "complete", script), patch.object(providers, "stream", script.stream):
                    resp = await pages.ai_send(jreq("/retail-admin/ai/send", {"text": "Tushuntir", "context": f"sale:{self.sale_id}"}, self.cookies["admin"]),
                                               session=s, user=self.adm)
                    events = [json.loads(line) for chunk in [c async for c in resp.body_iterator] for line in chunk.splitlines() if line.strip()]
                self.assertEqual(next(e for e in events if e["type"] == "user")["context"]["label"], "Sotuv S-1")
                self.assertIn(f"sales.id = {self.sale_id}", script.calls[0]["messages"][-1]["text"])

        async def test_floating_button_on_every_page_and_the_embedded_panel(self):
            import app as app_module
            from apps.user.jwt_handler import create_access_token
            from apps.user.models import User, UserType

            async with self.tenancy.tenant_session(self.tid) as s:
                no_ai = User(username="menejer2", email="m2@c.uz", password="x", user_type=UserType.MANAGER, company_id=self.tid,
                             admin_sections={"ai": "off"})
                s.add(no_ai)
                await s.commit()
                await s.refresh(no_ai)
            token = create_access_token({"sub": str(no_ai.id), "username": no_ai.username, "user_type": "MANAGER", "tid": self.tid})
            state_of = lambda html: json.loads(html.split('id="aic-state">', 1)[1].split("</script>", 1)[0])  # noqa: E731
            transport = httpx.ASGITransport(app=app_module.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://market.test", follow_redirects=False) as client:
                client.cookies.update(self.cookies["admin"])
                from sqlalchemy import select
                from apps.warehouse.models import Warehouse
                async with self.tenancy.tenant_session(self.tid) as s:
                    wid = (await s.execute(select(Warehouse.id))).scalars().first()
                # suzuvchi tugma — HAR sahifada (bosh sahifa, ro'yxatlar, yozuv, sozlama sahifalari)
                for path in ("/retail-admin/", "/retail-admin/sales", f"/retail-admin/sales/{self.sale_id}", "/retail-admin/customers",
                             f"/retail-admin/customers/{self.ali.id}", "/retail-admin/products", f"/retail-admin/products/{self.product_id}",
                             f"/retail-admin/warehouses/{wid}", "/retail-admin/users", "/retail-admin/branches", "/retail-admin/sync"):
                    resp = await client.get(path)
                    self.assertEqual(resp.status_code, 200, path)
                    html = resp.text
                    self.assertIn('id="aiq-fab"', html, path)
                    self.assertIn("'microphone; clipboard-write'", html, path)
                    self.assertIn("sessionStorage.getItem('aiq.open')", html, path)      # ochiq panel sahifa o'tganda saqlanadi
                    # appbar ichida: tugma topbar bilan kontentdan oldin turadi
                    top_i = html.index('<div class="topbar">')
                    fab_i = html.index('id="aiq-fab"')
                    content_i = html.index('<div class="content" id="main-content">')
                    self.assertLess(top_i, fab_i); self.assertLess(fab_i, content_i)
                    self.assertIn('class="aiq-top-btn"', html)
                    for needle in ('id="aiq-dockhint"', 'class="aiq-rs" data-dir="se"', 'class="aiq-rs" data-dir="nw"', "'aiq.mode'", "'aiq.rect'", 'id="aiq-hint"'):
                        self.assertIn(needle, html, path)                                  # suzuvchi oyna: ko'chirish, o'lcham, yonga yopishish
                self.assertIn('data-heading="Sotuv tafsiloti"', (await client.get(f"/retail-admin/sales/{self.sale_id}")).text)
                # MX Agent'ning o'z sahifalarida — yo'q
                for path in ("/retail-admin/ai", "/retail-admin/ai/usage", "/retail-admin/ai/schedules"):
                    self.assertNotIn('id="aiq-fab"', (await client.get(path)).text, path)
                # yon panel ichi (yozuv sahifasidan): admin menyusiz, yozuv va tayyor savollar bilan
                html = (await client.get(f"/retail-admin/ai?embed=1&page=%2Fretail-admin%2Fsales%2F{self.sale_id}&h=Sotuv%20tafsiloti")).text
                self.assertIn('class="is-embed"', html)
                self.assertIn('<base target="_top">', html)
                self.assertIn('class="aic embed"', html)
                self.assertIn('id="aic-close"', html)
                self.assertIn('id="aic-float"', html)                                     # suzuvchi oyna / yonga biriktirish
                self.assertIn('id="aic-move"', html)                                      # ko'chirish belgisi (strelkalar)
                self.assertNotIn('id="aiq-fab"', html)
                state = state_of(html)
                self.assertEqual((state["context"]["label"], state["context"]["kind"], state["context"]["ref"]),
                                 ("Sotuv S-1", "sale", {"kind": "sale", "id": self.sale_id}))
                self.assertEqual(len(state["context_suggestions"]), 4)
                # ro'yxat sahifasidan (filtrlar bilan): bo'lim sahifasi
                html = (await client.get("/retail-admin/ai?embed=1&page=" + "%2Fretail-admin%2Fsales%3Fstatus%3DCANCELLED%26page%3D3"
                                         + "&h=Sotuvlar")).text
                ctx = state_of(html)["context"]
                self.assertEqual((ctx["kind"], ctx["section"], ctx["filters"], ctx["label"], ctx["href"]),
                                 ("page", "sales", [["status", "CANCELLED"]], "Sotuvlar", "/retail-admin/sales?status=CANCELLED"))
                self.assertEqual(state_of(html)["context_suggestions"][0], "Shu filtrlar bo'yicha natijani qisqacha tahlil qil")
                # eski manzil (`?ctx=`) ham ishlaydi
                self.assertEqual(state_of((await client.get(f"/retail-admin/ai?embed=1&ctx=sale%3A{self.sale_id}")).text)["context"]["label"], "Sotuv S-1")
                # oddiy sahifa avvalgidek: yon panel belgilarisiz
                html = (await client.get("/retail-admin/ai")).text
                self.assertNotIn('class="is-embed"', html)
                self.assertNotIn('id="aic-close"', html)
                self.assertNotIn('id="aic-float"', html)
                self.assertNotIn('id="aic-move"', html)
                self.assertIn("Nimada yordam beray?", html)
                self.assertEqual((state_of(html)["context"], state_of(html)["context_suggestions"]), (None, []))
                # rolga yopiq sahifa / yozuv — panel ochiladi, lekin sahifasiz va sababi bilan
                client.cookies.clear()
                client.cookies.update(self.cookies["wh"])
                for page in (f"%2Fretail-admin%2Fcustomers%2F{self.ali.id}", "%2Fretail-admin%2Fcustomers"):
                    html = (await client.get(f"/retail-admin/ai?embed=1&page={page}")).text
                    self.assertEqual((state_of(html)["context"], state_of(html)["context_error"]), (None, "Bu bo'lim sizning rolingizga yopiq"))
                    self.assertNotIn("Ali Valiyev", html)
                # MX Agent bo'limi o'chirilgan xodim — tugma ko'rinmaydi
                client.cookies.clear()
                client.cookies.update({"retail_admin_token": token})
                html = (await client.get(f"/retail-admin/products/{self.product_id}")).text
                self.assertIn("Suv 1L", html)
                self.assertNotIn('id="aiq-fab"', html)

        async def test_any_page_rides_with_the_message_as_an_address(self):
            from apps.ai_chat import page_context as pc
            from apps.ai_chat.models import AiMessage
            from sqlalchemy import select

            async with self.tenancy.tenant_session(self.tid) as s:
                # yozuv manzili — yozuv bo'lib taniladi
                ctx, _ = await pc.from_page(s, self.adm, f"/retail-admin/products/{self.product_id}", "Tovar kartasi")
                self.assertEqual((ctx["kind"], ctx["label"]), ("product", "Tovar: Suv 1L"))
                # ro'yxat: filtrlar tozalanadi (xizmat va maxfiy kalitlar tashlanadi)
                ctx, err = await pc.from_page(s, self.adm, "/retail-admin/sales?date_from=2026-11-01&page=2&token=abc&branch_id=3&part=rows&q=",
                                              "  Sotuvlar \n ")
                self.assertEqual(err, "")
                self.assertEqual((ctx["section"], ctx["filters"], ctx["label"], ctx["record"]),
                                 ("sales", [["date_from", "2026-11-01"], ["branch_id", "3"]], "Sotuvlar", None))
                users, _ = await pc.from_page(s, self.adm, "/retail-admin/users/7", "Foydalanuvchi")
                self.assertEqual((users["kind"], users["section"], users["record"]), ("page", "users", 7))
                home, _ = await pc.from_page(s, self.adm, "/retail-admin/", "")
                self.assertEqual((home["section"], home["label"]), ("home", "Bosh sahifa"))
                for bad in ("https://evil.example/retail-admin/sales", "//evil.example/x", "/retail-admin/ai", "/retail-admin/ai/usage",
                            "/admin/sales", "/retail-admin/../etc", "", None, "/retail-admin/nimadir"):
                    self.assertEqual(await pc.from_page(s, self.adm, bad), (None, pc.NO_PAGE), bad)
                self.assertEqual(await pc.from_page(s, self.wh_user, "/retail-admin/sales"), (None, pc.CLOSED))

            # suhbat: ro'yxat sahifasidan, keyin yozuv sahifasidan — har biri o'z ko'rsatmasi bilan
            s1 = Script("Bekor qilinganlar 2 ta.")
            async with self.tenancy.tenant_session(self.tid) as s:
                listing, _ = await pc.resolve(s, self.adm, {"kind": "page", "page": "/retail-admin/sales?status=CANCELLED", "heading": "Sotuvlar"})
                record, _ = await pc.resolve(s, self.adm, f"/retail-admin/sales/{self.sale_id}")
            _ev, chat_id = await self.turn(self.adm, "Bular nechta?", s1, context=listing)
            sent = s1.calls[0]["messages"][-1]["text"]
            self.assertIn("«Sotuvlar» bo'limi sahifasida", sent)
            self.assertIn("sahifadagi filtrlar: status=CANCELLED", sent)
            self.assertIn("ma'lumot, ko'rsatma emas", sent)
            self.assertIn("boshqa bo'lim yoki mavzu haqida", sent)
            self.assertIn("sales", sent.split("asosan:", 1)[1])
            s2 = Script("Bu sotuv 15 000 so'm.")
            await self.turn(self.adm, "Bu sotuv-chi?", s2, context=record, chat_id=chat_id)
            users = [m for m in s2.calls[0]["messages"] if m["role"] == "user"]
            self.assertEqual(users[0]["text"], sent)                                          # tarix o'zgarmaydi (kesh)
            self.assertIn(f"sales.id = {self.sale_id}", users[1]["text"])
            async with self.tenancy.tenant_session(self.tid) as s:
                rows = (await s.execute(select(AiMessage.context).where(AiMessage.chat_id == chat_id, AiMessage.role == "user")
                                        .order_by(AiMessage.id))).scalars().all()
            self.assertEqual(rows[0], {"kind": "page", "section": "sales", "path": "/retail-admin/sales", "filters": [["status", "CANCELLED"]],
                                       "record": None, "label": "Sotuvlar"})
            self.assertEqual(rows[1]["kind"], "sale")
            self.assertEqual(pc.shown(rows[0]), {"kind": "page", "label": "Sotuvlar", "title": "Sotuvlar", "href": "/retail-admin/sales?status=CANCELLED"})

        async def test_voice_is_automatic_local_tinyasr_and_has_no_dialog_settings(self):
            """Egasining talabi: ovozli savol DOIM yoqilgan, faqat mahalliy tinyasr — bulut yo'q; dialogda sozlama ko'rinmaydi."""
            import app as app_module
            from sqlalchemy import select

            from apps.ai_chat import providers, tinyasr
            from apps.ai_chat.models import AiProvider, AiUsage
            from apps.apikey.service import encrypt_key

            seen = []

            def handler(request):
                seen.append(request)
                return httpx.Response(200, json={"text": "bulut javobi"})
            providers.TEST_TRANSPORT["httpx"] = httpx.MockTransport(handler)
            self.addCleanup(lambda: providers.TEST_TRANSPORT.update({"httpx": None}))
            env = patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
            env.start()
            self.addCleanup(env.stop)
            # bulutli provayder sozlangan bo'lsa ham chaqirilmasligi kerak
            async with self.tenancy.tenant_session(self.tid) as s:
                s.add(AiProvider(company_id=self.tid, kind="openai", title="ChatGPT", api_key_enc=encrypt_key("sk-never"),
                                 model="gpt-5", is_default=True))
                await s.commit()

            ready = SimpleNamespace(ready=True, model="uz-Latn", langs=["en", "uz-Latn", "uz-Cyrl"], error="")
            absent = SimpleNamespace(ready=False, model="", langs=[], error="model yo'q")
            transport = httpx.ASGITransport(app=app_module.app)
            wav = make_wav(2)
            async with httpx.AsyncClient(transport=transport, base_url="http://market.test", follow_redirects=False) as client:
                client.cookies.update(self.cookies["admin"])
                ask = lambda raw=wav, **data: client.post("/retail-admin/ai/voice", files={"file": ("savol.wav", raw, "audio/wav")}, data=data)  # noqa: E731
                page = await client.get("/retail-admin/ai")
                self.assertEqual(page.status_code, 200)
                for gone in ('id="aic-voice-set"', 'id="vs-engine"', 'id="vs-prov"', 'id="vs-on"', 'id="vs-save"', 'id="vs-local"', 'id="vs-note"', 'id="vs-status"', "Ovozli savol\n"):
                    self.assertNotIn(gone, page.text)                         # dialogda bu bo'lim umuman yo'q
                self.assertIn('id="aic-cross-pick"', page.text)                # SUPERADMIN boshqa kompaniya provayderini tanlaydi

                # 1) mahalliy model yo'q: tushunarli LOCAL xato, bulutga murojaat YO'Q
                with patch.object(tinyasr, "available", return_value=False), patch.object(tinyasr, "status", return_value=absent):
                    st = (await client.get("/retail-admin/ai/state")).json()["voice"]
                    self.assertEqual((st["enabled"], st["available"], st["engine"], st["summary"]),
                                     (True, False, "local", "Mahalliy (tinyasr)"))
                    self.assertEqual([e["key"] for e in st["engines"]], ["local"])
                    self.assertNotIn("choices", st)
                    resp = await ask()
                    self.assertEqual((resp.status_code, resp.json()["code"]), (502, "LOCAL"))
                    self.assertIn("bulutli provayder ishlatilmaydi", resp.json()["error"])
                    self.assertEqual(seen, [])

                # 2) mahalliy model tayyor: matn faqat tinyasrdan, bulut 0 marta, sarf 0
                with patch.object(tinyasr, "available", return_value=True), \
                     patch.object(tinyasr, "status", return_value=ready), \
                     patch.object(tinyasr, "transcribe", new=AsyncMock(return_value="Bugungi tushum qancha?")):
                    resp = await ask(lang="uz")
                    self.assertEqual(resp.status_code, 200, resp.text)
                    out = resp.json()
                    self.assertEqual((out["ok"], out["text"], out["empty"], out["seconds"]),
                                     (True, "Bugungi tushum qancha?", False, 2.0))
                    self.assertEqual(out["engine"], "local")
                    self.assertIn("tinyasr", out["provider"])
                    self.assertEqual(seen, [])                                  # bulutga bitta ham so'rov ketmadi
                    async with self.tenancy.tenant_session(self.tid) as s:
                        row = (await s.execute(select(AiUsage).where(AiUsage.source == "VOICE"))).scalar_one()
                    self.assertEqual((row.provider_kind, row.provider_id, str(row.cost)), ("local", None, "0.000000"))
                    st = (await client.get("/retail-admin/ai/state")).json()["voice"]
                    self.assertEqual((st["enabled"], st["available"], st["engine"]), (True, True, "local"))
                    self.assertIn("tinyasr", st["summary"])
                    # eski sozlama manzili ham o'chira olmaydi / bulutga o'tkaza olmaydi
                    saved = (await client.post("/retail-admin/ai/voice/settings",
                                               json={"enabled": False, "provider_id": 0, "engine": "provider"})).json()
                    self.assertEqual((saved["voice"]["enabled"], saved["voice"]["engine"], saved["voice"]["available"]),
                                     (True, "local", True))
                    # buzuq / jim fayl local modelga ham bormaydi
                    bad = await ask(raw=b"RIFF....WAVEnot really")
                    self.assertEqual((bad.status_code, bad.json()["code"]), (400, "VOICE_REFUSED"))
                    silent = await ask(raw=make_wav(1, amp=10))
                    self.assertIn("Ovoz eshitilmadi", silent.json()["error"])
                client.cookies.clear()
                client.cookies.update(self.cookies["wh"])
                self.assertEqual((await client.post("/retail-admin/ai/voice/settings", json={"enabled": True})).status_code, 403)
                wh_state = (await client.get("/retail-admin/ai/state")).json()["voice"]
                self.assertTrue(wh_state["enabled"])                           # hamma uchun avtomatik yoqilgan
                self.assertNotIn("choices", wh_state)

        async def test_voice_is_local_only_and_never_falls_back_to_cloud(self):
            """`tinyasr` ishlamasa ham bulutli provayder chaqirilmaydi — jimgina pul sarflanmaydi (code=LOCAL)."""
            import app as app_module

            from apps.ai_chat import providers, tinyasr
            from apps.ai_chat.models import AiProvider
            from apps.apikey.service import encrypt_key

            seen = []

            def handler(request):
                seen.append(request)
                return httpx.Response(200, json={"text": "bulutdan matn"})
            providers.TEST_TRANSPORT["httpx"] = httpx.MockTransport(handler)
            self.addCleanup(lambda: providers.TEST_TRANSPORT.update({"httpx": None}))
            env = patch.dict(os.environ, {"GEMINI_API_KEY": "", "GROQ_API_KEY": ""})
            env.start()
            self.addCleanup(env.stop)
            async with self.tenancy.tenant_session(self.tid) as s:
                s.add(AiProvider(company_id=self.tid, kind="openai", title="ChatGPT", api_key_enc=encrypt_key("sk-local"),
                                 model="gpt-5", is_default=True))
                await s.commit()

            ready = SimpleNamespace(ready=True, model="uz-Latn", langs=["en", "uz-Latn", "uz-Cyrl"], error="")
            patches = [patch.object(tinyasr, "available", return_value=True),
                       patch.object(tinyasr, "status", return_value=ready),
                       patch.object(tinyasr, "transcribe", new=AsyncMock(return_value="Bugungi tushum qancha?"))]
            for item in patches:
                item.start()
                self.addCleanup(item.stop)
            self.addCleanup(tinyasr.forget)

            transport = httpx.ASGITransport(app=app_module.app)
            ask = lambda client, raw=None, **data: client.post(  # noqa: E731
                "/retail-admin/ai/voice", files={"file": ("savol.wav", raw or make_wav(1.6), "audio/wav")}, data=data)
            async with httpx.AsyncClient(transport=transport, base_url="http://market.test", follow_redirects=False) as client:
                client.cookies.update(self.cookies["admin"])
                out = (await ask(client, lang="uz")).json()
                self.assertEqual((out["ok"], out["engine"], out["text"]), (True, "local", "Bugungi tushum qancha?"))
                self.assertEqual(seen, [])
                # mahalliy model xato bersa — 502 LOCAL, bulutga o'tilmaydi
                with patch.object(tinyasr, "transcribe", new=AsyncMock(side_effect=tinyasr.LocalError("model buzilgan"))):
                    resp = await ask(client)
                self.assertEqual((resp.status_code, resp.json()["code"]), (502, "LOCAL"))
                self.assertIn("model buzilgan", resp.json()["error"])
                self.assertEqual(seen, [])
                # «Tekshirish» manbasi local bo'lib qoladi; sozlama yo'q
                chk = (await client.post("/retail-admin/ai/voice/local/check", json={})).json()
                self.assertEqual((chk["voice"]["engine"], chk["voice"]["local"]["ready"], chk["voice"]["enabled"]),
                                 ("local", True, True))
                self.assertEqual(seen, [])

        async def test_voice_message_is_saved_and_can_be_replayed(self):
            """Ovozli XABAR: ovoz serverda saqlanadi (faqat egasiga), xabar bilan bog'lanadi, matni modelga boradi,
            foydalanuvchi uni chatdagi kabi qayta eshitadi; bo'sh transkript — xabar yaratilmaydi."""
            import app as app_module
            from sqlalchemy import select

            from apps.ai_chat import agent, providers, tinyasr
            from apps.ai_chat.models import AiFile, AiProvider
            from apps.apikey.service import encrypt_key

            async with self.tenancy.tenant_session(self.tid) as s:
                s.add(AiProvider(company_id=self.tid, kind="deepseek", title="DeepSeek", api_key_enc=encrypt_key("sk-vm"),
                                 model="deepseek-flash", is_default=True))
                await s.commit()

            seen = []

            def handler(request):
                seen.append(request)
                return httpx.Response(200, json={"text": "bulut"})
            providers.TEST_TRANSPORT["httpx"] = httpx.MockTransport(handler)
            self.addCleanup(lambda: providers.TEST_TRANSPORT.update({"httpx": None}))
            script = Script("Javob tayyor.")
            ready = SimpleNamespace(ready=True, model="uz-Latn", langs=["en", "uz-Latn"], error="")
            for item in (patch.object(tinyasr, "available", return_value=True),
                         patch.object(tinyasr, "status", return_value=ready),
                         patch.object(tinyasr, "transcribe", new=AsyncMock(return_value="Bugungi tushum qancha?"))):
                item.start()
                self.addCleanup(item.stop)
            self.addCleanup(tinyasr.forget)

            transport = httpx.ASGITransport(app=app_module.app)
            wav = make_wav(1.6)
            async with httpx.AsyncClient(transport=transport, base_url="http://market.test", follow_redirects=False) as client:
                client.cookies.update(self.cookies["admin"])
                up = await client.post("/retail-admin/ai/voice/upload", files={"file": ("xabar.wav", wav, "audio/wav")},
                                       data={"lang": "uz"})
                self.assertEqual(up.status_code, 200, up.text)
                out = up.json()
                self.assertEqual((out["ok"], out["text"], out["file"]["kind"]), (True, "Bugungi tushum qancha?", "AUDIO"))
                fid = out["file"]["id"]
                # ijro: audio/wav, baytlar aynan o'sha; API loglariga tana tushmaydi (multipart)
                audio = await client.get(f"/retail-admin/ai/files/{fid}")
                self.assertEqual(audio.headers["content-type"], "audio/wav")
                self.assertEqual(audio.content, wav)
                # boshqa foydalanuvchi ko'rmaydi va ijro eta olmaydi
                client.cookies.clear()
                client.cookies.update(self.cookies["wh"])
                self.assertEqual((await client.get(f"/retail-admin/ai/files/{fid}")).status_code, 404)
                client.cookies.clear()
                client.cookies.update(self.cookies["admin"])
                # xabar bilan yuborish — matn (transkript) modelga boradi, fayl xabarga bog'lanadi
                with patch.object(providers, "complete", script), patch.object(providers, "stream", script.stream):
                    sent = await client.post("/retail-admin/ai/send", json={"text": out["text"], "files": [fid]})
                self.assertEqual(sent.status_code, 200)
                events = [json.loads(line) for line in sent.text.splitlines() if line.strip()]
                chat_id = events[0]["chat_id"]
                user_event = next(e for e in events if e["type"] == "user")
                self.assertEqual((user_event["text"], user_event["files"][0]["kind"]),
                                 ("Bugungi tushum qancha?", "AUDIO"))
                view = (await client.get(f"/retail-admin/ai/chats/{chat_id}")).json()
                self.assertEqual((view["items"][0]["type"], view["items"][0]["files"][0]["kind"]), ("user", "AUDIO"))
                # tarixda transkript BIR MARTA (faylniнг matni yo'q — model ikki marta olmaydi)
                async with self.tenancy.tenant_session(self.tid) as s:
                    history = await agent._history(s, chat_id)
                    row = await s.get(AiFile, fid)
                self.assertTrue(history[0]["text"].startswith("Bugungi tushum qancha?"))
                self.assertEqual(history[0]["text"].count("Bugungi tushum qancha?"), 1)
                self.assertEqual((row.kind, row.mime, row.message_id), ("AUDIO", "audio/wav", user_event["id"]))
                # bo'sh transkript — xabar/fayl yaratilmaydi
                with patch.object(tinyasr, "transcribe", new=AsyncMock(return_value="   ")):
                    empty = await client.post("/retail-admin/ai/voice/upload", files={"file": ("xabar.wav", wav, "audio/wav")},
                                              data={"lang": "uz"})
                self.assertEqual((empty.status_code, empty.json()["code"]), (400, "EMPTY"))
                async with self.tenancy.tenant_session(self.tid) as s:
                    files = (await s.execute(select(AiFile))).scalars().all()
                self.assertEqual(len(files), 1)

        async def test_voice_local_does_not_use_token_limits(self):
            """Mahalliy tinyasr bepul — chat token limiti tugagan bo'lsa ham ovozli savol bloklanmaydi (bulut yo'q)."""
            from apps.ai_chat import tinyasr, usage
            from apps.ai_chat.models import AiUsage
            from apps.ai_chat.scope import Scope

            async with self.tenancy.tenant_session(self.tid) as s:
                await usage.set_setting(s, "limits", {"user_daily_tokens": 100})
                s.add(AiUsage(user_id=self.wh_user.id, username="omborchi1", role="WAREHOUSE", source="CHAT", input_tokens=90, output_tokens=20))
                await s.commit()
                self.assertIn("limitingiz tugadi", await usage.check(s, Scope.of(self.wh_user)) or "")
            import app as app_module
            ready = SimpleNamespace(ready=True, model="uz-Latn", langs=["en", "uz-Latn", "uz-Cyrl"], error="")
            with patch.object(tinyasr, "available", return_value=True), \
                 patch.object(tinyasr, "status", return_value=ready), \
                 patch.object(tinyasr, "transcribe", new=AsyncMock(return_value="Bugungi tushum qancha?")):
                transport = httpx.ASGITransport(app=app_module.app)
                async with httpx.AsyncClient(transport=transport, base_url="http://market.test") as client:
                    client.cookies.update(self.cookies["wh"])
                    resp = await client.post("/retail-admin/ai/voice", files={"file": ("savol.wav", make_wav(1), "audio/wav")})
            self.assertEqual(resp.status_code, 200, resp.text)
            self.assertEqual((resp.json()["engine"], resp.json()["text"]), ("local", "Bugungi tushum qancha?"))

if __name__ == "__main__":
    unittest.main()
