"""MX Agent foydalanuvchini o'rganadi: shaxsiy xotira, foydalanuvchi grafi, profil ko'rsatmasi, javob bahosi, qayta so'rash.

Haqiqiy AI provayderga so'rov YUBORILMAYDI (soxta `Script`).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_ai_learning -v

Qo'riqlanadigan qoidalar: o'rganish o'chiq bo'lsa (yoki rejali hisobot) — tizim matni, vositalar va tarix avvalgidek;
profil foydalanuvchi XABARIDA boradi (tizim matni barqaror, tarix har yurishda bir xil); xotira faqat egasiniki; yordamchi
sezgan odat — tasdiqdan keyingina ishlatiladi, rad etilgani qayta taklif qilinmaydi; parol / token eslab qolinmaydi; modelga
mijoz nomi bormaydi; xotira ruxsat bermaydi.
"""
import asyncio
import os
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


def _scope(user_type, sections=None):
    from apps.ai_chat.scope import Scope
    return Scope.of(SimpleNamespace(id=1, username="u", user_type=user_type, admin_sections=sections))


class LearningUnitTests(unittest.TestCase):
    def test_text_cleaning_masks_contacts_and_refuses_secrets(self):
        from apps.ai_chat import learning as L

        self.assertEqual(L.clean_text("  «katta do'kon»\n —  Chilonzor  "), "«katta do'kon» — Chilonzor")
        self.assertEqual(L.clean_text("Ali +998 90 123 45 67, ali@mail.uz"), "Ali [raqam], [e-pochta]")
        self.assertEqual(L.clean_text("summa 1 250 000 so'mdan katta bo'lsa"), "summa 1 250 000 so'mdan katta bo'lsa")
        for bad in ("", "   ", "parolim qwerty", "API kalit: abc", "token=xyz", "kalit sk-ant-12345", "a1B2c3D4e5F6g7H8i9J0k1L2m3"):
            with self.assertRaises(L.LearnError, msg=bad):
                L.clean_text(bad)
        self.assertEqual(len(L.clean_text("x" * 900)), L.MAX_TEXT)
        self.assertEqual(L.clean_reason("parolni ham yoz"), "")                  # sabab rad etilmaydi — maxfiyi tashlanadi
        self.assertEqual(L.clean_reason("faqat bugungini so‘ragandim"), "faqat bugungini so‘ragandim")
        self.assertEqual(L.norm_key("«Katta  DO‘KON»!"), L.norm_key("katta do'kon"))
        self.assertGreaterEqual(L.similarity("Bugungi savdo summasi qancha?", "Bugungi savdo summasi qancha bo'ldi?"), L.REPHRASE_SIMILARITY)
        self.assertLess(L.similarity("Bugungi savdo qancha?", "Qaysi tovar tugadi?"), L.REPHRASE_SIMILARITY)
        self.assertEqual(L.similarity("batafsil", "batafsil"), 0.0)                # bitta so'z — qayta so'rash emas

    def test_system_prompt_and_tools_unchanged_when_learning_is_off(self):
        from apps.ai_chat import agent, learning, tools
        from apps.user.models import UserType

        scope = _scope(UserType.WAREHOUSE)
        off = agent.system_prompt(scope)
        self.assertEqual(off, agent.system_prompt(scope, learning_on=False))
        self.assertNotIn("MOSLASHISH", off)
        on = agent.system_prompt(scope, learning_on=True)
        self.assertEqual(on, agent.system_prompt(scope, learning_on=True))      # barqaror — foydalanuvchiga xos narsa yo'q
        self.assertIn("FOYDALANUVCHIGA MOSLASHISH", on)
        self.assertEqual(on.replace("\n" + learning.LEARN_RULES, ""), off)      # faqat bitta blok qo'shiladi
        self.assertNotIn("omborchi1", on)
        plain = [t.name for t in tools.specs(scope)]
        self.assertNotIn("remember", plain)
        withmem = [t.name for t in tools.specs(scope, memory=True)]
        self.assertEqual(withmem, plain + ["remember", "forget", "recall"])      # oxirida — tartib barqaror

    def test_graph_signals_follow_the_role_and_hide_customer_names(self):
        from apps.ai_chat import learning as L
        from apps.user.models import UserType

        when = datetime(2026, 11, 25, 9, 30)
        nodes = L.message_nodes({"kind": "page", "section": "sales", "path": "/retail-admin/sales", "filters": [["branch_id", "3"], ["q", "suv"]]},
                                "SIMPLE", when)
        got = {(n.kind, n.key) for n in nodes}
        self.assertLessEqual({("hour", "09"), ("day", "2"), ("style", "SIMPLE"), ("section", "sales"), ("branch", "3")}, got)
        rec = L.message_nodes({"kind": "customer", "id": 12, "label": "Mijoz: Ali Valiyev"}, None, when)
        self.assertIn(L.Node("customer", "12", None, 1.5), rec)                   # mijoz nomi grafga ham yozilmaydi
        prod = L.message_nodes({"kind": "product", "id": 5, "label": "Tovar: Suv 1L"}, None, when)
        self.assertIn(L.Node("product", "5", "Tovar: Suv 1L", 1.5), prod)

        mgr, wh = _scope(UserType.MANAGER), _scope(UserType.WAREHOUSE)
        sql = "SELECT count(*) FROM sales s JOIN sale_items i ON i.sale_id = s.id WHERE s.branch_id = 3 AND i.product_id IN (5)"
        got = {(n.kind, n.key) for n in L.tool_nodes("run_sql", {"sql": sql}, mgr)}
        self.assertLessEqual({("section", "sales"), ("branch", "3")}, got)
        self.assertNotIn(("section", "sales"), {(n.kind, n.key) for n in L.tool_nodes("run_sql", {"sql": sql}, wh)})
        self.assertEqual([(n.kind, n.key) for n in L.tool_nodes("export_excel", {"title": "x"}, mgr)], [("format", "excel")])
        self.assertEqual([(n.kind, n.key) for n in L.tool_nodes("show_chart", {}, mgr)], [("format", "chart")])

        # profil matni: mijoz — faqat raqami
        mem = SimpleNamespace(id=7, kind=L.TERM, text="«katta do'kon» — Chilonzor filiali")
        text = L.note_text({"memories": [mem], "habits": [("Ko'p qaraydigan mijozlari", ["#12"])], "dislikes": ["faqat bugungi"]})
        self.assertTrue(text.startswith("[Foydalanuvchi haqida") and text.endswith("]"))
        self.assertIn("#7 · atama: «katta do'kon» — Chilonzor filiali", text)
        self.assertIn("«faqat bugungi»", text)
        self.assertEqual(L.note_text({"memories": [], "habits": [], "dislikes": []}), "")
        self.assertAlmostEqual(L.decayed(4.0, when - timedelta(days=30), when), 2.0, places=3)

    def test_graph_layout_fits_the_picture(self):
        from apps.ai_chat import learning as L

        nodes = [{"kind": k, "key": str(i), "weight": 1.0 + i, "label": None} for i, k in enumerate(
            ["section"] * 3 + ["branch", "product", "customer", "format", "hour", "day"])]
        out = L.layout(nodes, {("section", "0"): "Sotuvlar"})
        self.assertEqual(len(out), 7)                                              # soat / kun — alohida diagrammada
        self.assertTrue(all(0 <= n["x"] <= 560 and 0 <= n["y"] <= 560 for n in out))
        self.assertEqual(out[0]["label"], "Sotuvlar")
        self.assertEqual(len(L.hours(nodes)), 24)


if TEST_POSTGRES_URL:
    from tests import test_ai_chat as TA   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin

    Script, jreq = TA.Script, TA.jreq

    class LearningTests(TA.AiChatTests):
        for _name in [n for n in dir(TA.AiChatTests) if n.startswith("test_")]:
            vars()[_name] = None
        del _name

        async def asyncSetUp(self):
            await super().asyncSetUp()
            await self.world()

        async def turn(self, text, script, chat_id=None, user=None, context=None, mode=None, source="CHAT"):
            from sqlalchemy import select

            from apps.ai_chat import agent, providers
            from apps.ai_chat.models import AiChat
            user = user or self.adm
            with patch.object(providers, "complete", script), patch.object(providers, "stream", script.stream):
                async with self.tenancy.tenant_session(self.tid) as store, self.tenancy.tenant_session(self.tid) as work:
                    chat = (await store.execute(select(AiChat).where(AiChat.id == chat_id))).scalar_one() if chat_id else await self.new_chat(store, user)
                    events = [e async for e in agent.run(self.ctx(user, work), store, chat, self.cfg, text, mode=mode, context=context,
                                                         source=source)]
                    return events, chat.id

        async def rows(self, model, *where):
            from sqlalchemy import select
            async with self.tenancy.tenant_session(self.tid) as s:
                return (await s.execute(select(model).where(*where).order_by(model.id))).scalars().all()

        def last_user(self, script, n=0):
            return [m for m in script.calls[n]["messages"] if m["role"] == "user"]

        async def call(self, fn, *args, user=None, body=None, path="/retail-admin/ai/memory"):
            async with self.tenancy.tenant_session(self.tid) as s:
                return await fn(*args, request=jreq(path, body or {}), session=s, user=user or self.adm)

        # ------------------------------------------------------------ eslab qolish → keyingi savolda profil
        async def test_remembered_term_rides_with_the_next_question_and_history_stays_the_same(self):
            from apps.ai_chat.models import AiMemory

            s1 = Script([("remember", {"text": "«katta do'kon» — Chilonzor filiali", "kind": "term", "source": "user_asked"})],
                        "Eslab qoldim: «katta do'kon» — Chilonzor filiali.")
            ev, chat_id = await self.turn("Eslab qol: katta do'kon — bu Chilonzor filiali", s1)
            self.assertEqual(s1.calls[0]["tools"][-3:], ["remember", "forget", "recall"])
            self.assertIn("FOYDALANUVCHIGA MOSLASHISH", s1.calls[0]["system"])
            cards = [e for e in ev if e.get("type") == "memory"]
            self.assertEqual((cards[0]["op"], cards[0]["memory"]["status"], cards[0]["memory"]["kind"]), ("remember", "ACTIVE", "TERM"))
            mems = await self.rows(AiMemory, AiMemory.user_id == self.adm.id)
            self.assertEqual([(m.kind, m.status, m.source, m.chat_id) for m in mems], [("TERM", "ACTIVE", "USER", chat_id)])
            first = self.last_user(s1)[0]["text"]
            self.assertNotIn("[Foydalanuvchi haqida", first)                     # birinchi savolda xotira hali bo'sh edi

            s2 = Script("Chilonzor filiali, bugun — 15 000 so'm.")
            await self.turn("Katta do'konda bugun savdo qancha?", s2, chat_id)
            users = self.last_user(s2)
            self.assertEqual(users[0]["text"], first)                            # tarix o'zgarmaydi (kesh)
            self.assertIn("[Foydalanuvchi haqida", users[-1]["text"])
            self.assertIn("«katta do'kon» — Chilonzor filiali", users[-1]["text"])
            self.assertEqual(s2.calls[0]["system"], s1.calls[0]["system"])          # tizim matni barqaror

            s3 = Script("Yana bir javob")
            await self.turn("Kechagi-chi?", s3, chat_id)
            self.assertEqual(self.last_user(s3)[-1]["text"], "Kechagi-chi?")    # profil o'zgarmagan — qayta qo'shilmaydi
            self.assertEqual(self.last_user(s3)[1]["text"], users[-1]["text"])

            # boshqa foydalanuvchiga hech narsa bormaydi
            s4 = Script("Javob")
            await self.turn("Katta do'konda bugun savdo qancha?", s4, user=self.manager)
            self.assertNotIn("katta do'kon» — Chilonzor", self.last_user(s4)[-1]["text"])

        async def test_term_is_updated_on_correction_and_secrets_are_refused(self):
            from apps.ai_chat.models import AiMemory

            s1 = Script([("remember", {"text": "katta do'kon — Chilonzor filiali", "kind": "term", "source": "user_asked"})], "ok",
                        [("remember", {"text": "katta do'kon — Yunusobod filiali", "kind": "term", "source": "correction"})], "Tuzatdim",
                        [("remember", {"text": "parolim: qwerty123", "kind": "note", "source": "user_asked"})], "Parol eslab qolinmaydi")
            _ev, chat_id = await self.turn("eslab qol", s1)
            await self.turn("yo'q, katta do'kon — Yunusobod", s1, chat_id)
            ev, _ = await self.turn("parolimni eslab qol", s1, chat_id)
            mems = await self.rows(AiMemory, AiMemory.user_id == self.adm.id, AiMemory.deleted_at.is_(None))
            self.assertEqual([(m.text, m.source) for m in mems], [("katta do'kon — Yunusobod filiali", "CORRECTION")])   # bitta atama — yangilandi
            step = [e for e in ev if e.get("type") == "step"][0]
            self.assertTrue(step["error"])
            self.assertIn("eslab qolinmaydi", step["summary"])

        # ------------------------------------------------------------ yordamchi sezgan odat — tasdiq bilan
        async def test_noticed_habit_waits_for_confirmation_and_rejected_one_is_not_offered_again(self):
            from apps.ai_chat.models import AiMemory
            from apps.retail_admin.ai_memory_pages import ai_memory_confirm, ai_memory_reject

            s1 = Script([("remember", {"text": "Summalarni mln so'mda ko'rishni yoqtiradi", "kind": "preference", "source": "noticed"})],
                        "Bundan keyin mln so'mda yozaymi?")
            ev, chat_id = await self.turn("Shu oydagi tushum?", s1)
            card = [e for e in ev if e.get("type") == "memory"][0]
            self.assertEqual(card["memory"]["status"], "PROPOSED")
            s2 = Script("javob")
            await self.turn("Shu oydagi tushum qancha bo'ldi?", s2, chat_id)
            self.assertNotIn("mln so'mda", self.last_user(s2)[-1]["text"])        # tasdiqlanmagan — ishlatilmaydi

            mid = card["memory"]["id"]
            r = await self.call(ai_memory_confirm, mid, user=self.manager, path=f"/retail-admin/ai/memory/{mid}/confirm")
            self.assertEqual(r.status_code, 400)                                  # boshqa xodim tasdiqlay olmaydi
            r = await self.call(ai_memory_confirm, mid, path=f"/retail-admin/ai/memory/{mid}/confirm")
            self.assertEqual(r.status_code, 200)
            s3 = Script("javob")
            await self.turn("Kechagi tushum?", s3)                                # yangi suhbat
            self.assertIn("mln so'mda", self.last_user(s3)[-1]["text"])

            s4 = Script([("remember", {"text": "Diagrammani yoqtiradi", "kind": "preference", "source": "noticed"})], "ok",
                        [("remember", {"text": "Diagrammani yoqtiradi", "kind": "preference", "source": "noticed"})], "ok")
            ev, chat2 = await self.turn("x", s4)
            pid = [e for e in ev if e.get("type") == "memory"][0]["memory"]["id"]
            await self.call(ai_memory_reject, pid, path=f"/retail-admin/ai/memory/{pid}/reject")
            ev, _ = await self.turn("y", s4, chat2)
            self.assertIn("rad etgan", [e for e in ev if e.get("type") == "step"][0]["summary"])
            rows = await self.rows(AiMemory, AiMemory.user_id == self.adm.id, AiMemory.text == "Diagrammani yoqtiradi")
            self.assertEqual([m.status for m in rows], ["REJECTED"])

        async def test_forget_tool_and_card_state(self):
            from apps.ai_chat import agent
            from apps.ai_chat.models import AiMemory

            s = Script([("remember", {"text": "Asosan Chilonzor bo'yicha so'rayman", "kind": "focus", "source": "user_asked"})], "ok",
                       [("forget", {"text": "chilonzor"})], "Unutdim")
            _ev, chat_id = await self.turn("eslab qol", s)
            ev, _ = await self.turn("buni unut", s, chat_id)
            self.assertEqual([e["op"] for e in ev if e.get("type") == "memory"], ["forget"])
            self.assertEqual((await self.rows(AiMemory, AiMemory.user_id == self.adm.id, AiMemory.deleted_at.is_(None))), [])
            async with self.tenancy.tenant_session(self.tid) as st:
                shown = await agent.render_chat(st, chat_id)
            cards = [i for i in shown if i.get("type") == "memory"]
            self.assertEqual([(c["op"], c["memory"]["status"]) for c in cards], [("remember", "FORGOTTEN"), ("forget", "FORGOTTEN")])
            s2 = Script("javob")
            await self.turn("Bugungi savdo?", s2, chat_id)
            last = self.last_user(s2)[-1]["text"]
            self.assertIn("endi amalda emas", last)                            # oldingi profil bekor — modelga aytiladi
            self.assertNotIn("Chilonzor bo'yicha", last)
            self.assertNotIn("Faol vaqti", last)                                  # bir necha xabar — hali odat emas

        # ------------------------------------------------------------ qayta so'rash, baho
        async def test_rephrased_question_marks_the_answer_and_warns_the_model(self):
            from apps.ai_chat.models import AiMessage

            s = Script("15 000 so'm", "Bugun 15 000 so'm, 1 ta chek")
            _ev, chat_id = await self.turn("Bugungi savdo summasi qancha?", s)
            await self.turn("Bugungi savdo summasi qancha bo'ldi?", s, chat_id)
            self.assertIn("[Diqqat:", [m for m in s.calls[1]["messages"] if m["role"] == "user"][-1]["text"])
            answers = await self.rows(AiMessage, AiMessage.chat_id == chat_id, AiMessage.role == "assistant")
            self.assertEqual([bool((a.feedback or {}).get("rephrased")) for a in answers], [True, False])

        async def test_feedback_is_private_and_reason_reaches_the_model(self):
            from apps.ai_chat.models import AiMessage
            from apps.retail_admin.ai_memory_pages import ai_message_feedback

            s = Script("Hafta bo'yicha: …")
            _ev, chat_id = await self.turn("Savdo qanday?", s)
            ans = (await self.rows(AiMessage, AiMessage.chat_id == chat_id, AiMessage.role == "assistant"))[0]
            path = f"/retail-admin/ai/messages/{ans.id}/feedback"
            r = await self.call(ai_message_feedback, ans.id, user=self.manager, body={"vote": "UP"}, path=path)
            self.assertEqual(r.status_code, 404)                                  # birovning javobi
            r = await self.call(ai_message_feedback, ans.id, body={"vote": "DOWN", "reason": "Faqat bugungini so'ragandim"}, path=path)
            self.assertEqual(r.status_code, 200)
            async with self.tenancy.tenant_session(self.tid) as st:
                from apps.ai_chat import agent
                item = [i for i in await agent.render_chat(st, chat_id) if i.get("type") == "assistant"][0]
            self.assertEqual((item["vote"], item["reason"]), ("DOWN", "Faqat bugungini so'ragandim"))
            s2 = Script("javob")
            await self.turn("Savdo?", s2)
            self.assertIn("«Faqat bugungini so'ragandim»", self.last_user(s2)[-1]["text"])
            r = await self.call(ai_message_feedback, ans.id, body={"vote": ""}, path=path)
            self.assertEqual((await self.rows(AiMessage, AiMessage.id == ans.id))[0].feedback, None)

        # ------------------------------------------------------------ graf → odat → profil
        async def test_habits_build_up_from_pages_and_reads(self):
            from apps.ai_chat import learning
            from apps.ai_chat.models import AiUserNode

            page = {"kind": "page", "section": "sales", "path": "/retail-admin/sales", "filters": [["branch_id", str(self.branch_id)]],
                    "record": None, "label": "Sotuvlar"}
            sql = f"SELECT count(*) FROM sales WHERE branch_id = {self.branch_id}"
            for _ in range(2):
                s = Script([("run_sql", {"sql": sql})], "1 ta")
                await self.turn("Bugun nechta sotuv?", s, context=page)
            nodes = {(n.kind, n.key): n for n in await self.rows(AiUserNode, AiUserNode.user_id == self.adm.id)}
            self.assertGreaterEqual(float(nodes[("section", "sales")].weight), learning.HABIT_WEIGHT)
            self.assertGreaterEqual(float(nodes[("branch", str(self.branch_id))].weight), learning.HABIT_WEIGHT)
            s = Script("javob")
            await self.turn("Savdo qanday?", s)
            note = self.last_user(s)[-1]["text"]
            self.assertIn("Ko'p ishlaydigan bo'limlari: Sotuvlar", note)
            self.assertIn(f"Odatdagi filiali: Chilonzor (#{self.branch_id})", note)

        async def test_learning_off_and_scheduled_runs_change_nothing(self):
            from apps.ai_chat import learning
            from apps.ai_chat.models import AiMemory, AiMessage, AiUserNode
            from apps.retail_admin.ai_memory_pages import ai_memory_company, ai_memory_toggle

            r = await self.call(ai_memory_toggle, body={"enabled": "0"}, path="/retail-admin/ai/memory/toggle")
            self.assertEqual(r.status_code, 200)
            s = Script("javob")
            _ev, chat_id = await self.turn("Bugungi savdo?", s)
            self.assertNotIn("remember", s.calls[0]["tools"])
            self.assertNotIn("MOSLASHISH", s.calls[0]["system"])
            self.assertEqual(self.last_user(s)[-1]["text"], "Bugungi savdo?")
            self.assertEqual(await self.rows(AiUserNode, AiUserNode.user_id == self.adm.id), [])
            await self.call(ai_memory_toggle, body={"enabled": "1"}, path="/retail-admin/ai/memory/toggle")

            # rejali hisobot: o'rganmaydi, xotira vositasi yo'q
            s = Script("hisobot")
            await self.turn("Kunlik hisobot", s, source="REPORT")
            self.assertNotIn("remember", s.calls[0]["tools"])
            self.assertEqual(await self.rows(AiUserNode, AiUserNode.user_id == self.adm.id), [])

            # kompaniya bo'yicha — faqat boshqaruvchi
            from apps.retail_admin.di import AdminForbidden
            with self.assertRaises(AdminForbidden):
                await self.call(ai_memory_company, user=self.manager, body={"enabled": "0"}, path="/retail-admin/ai/memory/company")
            await self.call(ai_memory_company, body={"enabled": "0"}, path="/retail-admin/ai/memory/company")
            async with self.tenancy.tenant_session(self.tid) as st:
                self.assertFalse(await learning.enabled(st, self.manager.id))
            s = Script([("remember", {"text": "x y", "kind": "note", "source": "user_asked"})], "ok")
            ev, _ = await self.turn("eslab qol", s, user=self.manager)
            self.assertNotIn("remember", s.calls[0]["tools"])
            self.assertTrue([e for e in ev if e.get("type") == "step" and e.get("error")])   # ro'yxatda yo'q vosita — rad
            self.assertEqual(await self.rows(AiMemory, AiMemory.user_id == self.manager.id), [])
            self.assertEqual([m.profile_note for m in await self.rows(AiMessage, AiMessage.role == "user")], [None] * 3)

        async def test_memory_page_and_state(self):
            from apps.retail_admin import di
            from apps.retail_admin.ai_chat_pages import _state
            from apps.retail_admin.ai_memory_pages import ai_memory_add, ai_memory_page
            from starlette.requests import Request

            r = await self.call(ai_memory_add, body={"text": "Men omborchi emasman, rahbarman", "kind": "ABOUT"}, path="/retail-admin/ai/memory/add")
            self.assertEqual(r.status_code, 200)
            r = await self.call(ai_memory_add, body={"text": "token abc", "kind": "NOTE"}, path="/retail-admin/ai/memory/add")
            self.assertEqual(r.status_code, 400)
            for q in ("Bugungi savdo summasi qancha?", "Bugungi savdo summasi qancha?"):
                await self.turn(q, Script("javob"))
            di._current_section.set("ai")
            async with self.tenancy.tenant_session(self.tid) as st:
                state = await _state(st, self.adm)
            self.assertEqual((state["learning"]["enabled"], state["learning"]["memories"]), (True, 1))
            self.assertEqual(state["suggestions"][0], "Bugungi savdo summasi qancha?")      # ko'p beradigan savoli — birinchi
            req = Request({"type": "http", "method": "GET", "path": "/retail-admin/ai/memory", "query_string": b"", "headers": [(b"host", b"market.test")],
                           "server": ("market.test", 443), "scheme": "https", "root_path": "", "client": ("127.0.0.1", 0)})
            async with self.tenancy.tenant_session(self.tid) as st:
                page = await ai_memory_page(req, session=st, user=self.adm)
            html = page.body.decode()
            self.assertIn("Men omborchi emasman, rahbarman", html)
            self.assertIn("Yordamchi sizni qanday ko‘radi", html)
            self.assertIn("am-graph", html)


if __name__ == "__main__":
    unittest.main()
