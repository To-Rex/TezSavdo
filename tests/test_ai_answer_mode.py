"""MX Agent: javob uslubi (Oddiy / Normal / Ekspert) va bog'langan dasturlar qo'llanmalari.

Haqiqiy AI provayderga so'rov YUBORILMAYDI (soxta `Script`).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_ai_answer_mode.py' -v

Uslub — kim bilan gaplashayotgani uchun: vositalar va tekshiruv bir xil, faqat tushuntirish uslubi boshqa. U har
foydalanuvchi xabarida saqlanadi va modelga boradigan tarixda o'sha xabar oxiriga qo'shiladi — tizim matni o'zgarmaydi
(provayder keshi), tarix har yurishda bir xil; eski (uslubsiz) xabar — avvalgidek. Sahifada foydalanuvchi o'z matnini ko'radi.
"""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")


class ModesUnitTests(unittest.TestCase):
    def test_modes_and_notes(self):
        from apps.ai_chat import modes

        self.assertEqual(modes.MODES, ("SIMPLE", "NORMAL", "EXPERT"))
        self.assertEqual([modes.normalize(v) for v in ("simple", " Expert ", "normal", "", None, "boshqa")],
                         ["SIMPLE", "EXPERT", "NORMAL", None, None, None])
        self.assertEqual(modes.note(None), "")                                     # eski xabar — ko'rsatmasiz
        self.assertIn("ODDIY", modes.note("SIMPLE"))
        self.assertIn("TO'LIQ tekshir", modes.note("SIMPLE"))                      # soddalik — tekshiruvni qisqartirish emas
        self.assertIn("EKSPERT", modes.note("EXPERT"))
        self.assertIn("NORMAL", modes.note("NORMAL"))
        self.assertEqual([o["title"] for o in modes.options()], ["Oddiy", "Normal", "Ekspert"])
        self.assertEqual(modes.setting_key(-5), "mode:-5")

    def test_system_prompt_stays_stable_and_explains_the_styles(self):
        from apps.ai_chat import agent
        from apps.ai_chat.scope import Scope
        from apps.user.models import UserType

        scope = Scope.of(SimpleNamespace(id=1, username="u", user_type=UserType.MANAGER, admin_sections=None))
        text = agent.system_prompt(scope)
        self.assertEqual(text, agent.system_prompt(scope))
        self.assertIn("JAVOB USLUBI", text)
        self.assertIn("MXManager", text)
        self.assertNotIn("[Javob uslubi — ODDIY", text)                               # uslub ko'rsatmasi tizim matnida emas

    def test_guides_reach_every_role_and_stay_scoped(self):
        from apps.ai_chat import tools
        from apps.ai_chat.scope import Scope
        from apps.retail_admin import ai_assistant as base
        from apps.retail_admin import api_docs as apidocs
        from apps.user.models import UserType

        slugs = dict(apidocs.GUIDES)
        for slug, file in (("ecosystem", "ECOSYSTEM.md"), ("kassa", "KASSA.md"), ("mxmanager", "MXMANAGER.md"),
                           ("mx-food", "MX_FOOD_BACKEND.md"), ("multi-currency", "MULTI_CURRENCY.md"), ("kitchen-v2", "KITCHEN_V2.md")):
            self.assertEqual(slugs[slug], file)
            self.assertTrue((apidocs.DOCS_DIR / file).exists(), file)
        self.assertNotIn("DEPLOY.md", slugs.values())                                 # serverga joylash — hech kimga
        self.assertLessEqual(apidocs.PUBLIC_GUIDES, set(slugs))
        for internal in ("database", "multi-tenant", "1c", "quickstart"):
            self.assertNotIn(internal, apidocs.PUBLIC_GUIDES)

        names = lambda t: [x.name for x in tools.specs(Scope.of(SimpleNamespace(id=1, username="u", user_type=t, admin_sections=None)))]   # noqa: E731
        self.assertIn("read_guide", names(UserType.WAREHOUSE))                         # oddiy rol ham qo'llanmani o'qiydi
        self.assertEqual(names(UserType.SUPERADMIN).count("read_guide"), 1)
        listed = {g["slug"] for g in base.read_guide("", allowed=apidocs.PUBLIC_GUIDES)["guides"]}
        self.assertIn("kassa", listed)
        self.assertNotIn("database", listed)
        self.assertIn("error", base.read_guide("database", allowed=apidocs.PUBLIC_GUIDES))
        self.assertIn("sections", base.read_guide("database"))                         # «API hujjatlari» bo'limi borlarga — hammasi
        hit = base.read_guide("kassa", "sotish", allowed=apidocs.PUBLIC_GUIDES)
        self.assertTrue(hit["sections"])

        # Vosita orqali: oddiy rolga ichki qo'llanma berilmaydi
        from apps.ai_chat.tools import Ctx, execute
        ctx = Ctx(session=None, scope=Scope.of(SimpleNamespace(id=1, username="u", user_type=UserType.WAREHOUSE, admin_sections=None)),
                  app=None, cookies={}, host="market.test", tenant_id=1)
        import asyncio
        out = asyncio.run(execute(ctx, "read_guide", {"slug": "database"}))
        self.assertTrue(out.error)
        out = asyncio.run(execute(ctx, "read_guide", {"slug": "ecosystem", "query": "kassa"}))
        self.assertFalse(out.error)


if TEST_POSTGRES_URL:
    from tests import test_ai_chat as TA   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin

    Script, jreq = TA.Script, TA.jreq

    class AnswerModeTests(TA.AiChatTests):
        for _name in [n for n in dir(TA.AiChatTests) if n.startswith("test_")]:
            vars()[_name] = None
        del _name

        async def asyncSetUp(self):
            await super().asyncSetUp()
            await self.world()

        async def turn(self, text, script, mode, chat_id=None):
            from sqlalchemy import select

            from apps.ai_chat import agent, providers
            from apps.ai_chat.models import AiChat
            with patch.object(providers, "complete", script), patch.object(providers, "stream", script.stream):
                async with self.tenancy.tenant_session(self.tid) as store, self.tenancy.tenant_session(self.tid) as work:
                    chat = (await store.execute(select(AiChat).where(AiChat.id == chat_id))).scalar_one() if chat_id else await self.new_chat(store, self.adm)
                    events = [e async for e in agent.run(self.ctx(self.adm, work), store, chat, self.cfg, text, mode=mode)]
                    return events, chat.id

        async def test_style_rides_with_each_message_and_history_stays_the_same(self):
            from sqlalchemy import select

            from apps.ai_chat import agent, modes
            from apps.ai_chat.models import AiMessage

            s1 = Script("Kassada «Sotish» bosilsa to'lov oynasi ochiladi.")
            _ev, chat_id = await self.turn("Kassada qanday sotiladi?", s1, "SIMPLE")
            sent = s1.calls[0]
            self.assertTrue(sent["messages"][-1]["text"].startswith("Kassada qanday sotiladi?\n\n[Javob uslubi — ODDIY"))
            system = sent["system"]

            s2 = Script("To'liq tavsif …")
            await self.turn("Endi batafsil", s2, "EXPERT", chat_id)
            msgs = s2.calls[0]["messages"]
            users = [m for m in msgs if m["role"] == "user"]
            self.assertEqual(users[0]["text"], sent["messages"][-1]["text"])        # avvalgi xabar — aynan o'shanday (kesh)
            self.assertTrue(users[1]["text"].endswith(modes.note("EXPERT")))
            self.assertEqual(s2.calls[0]["system"], system)                          # tizim matni uslubga bog'liq emas

            s3 = Script("Oddiy javob")
            await self.turn("Uslubsiz savol", s3, None, chat_id)                    # masalan rejali hisobot — avvalgidek
            self.assertEqual([m for m in s3.calls[0]["messages"] if m["role"] == "user"][-1]["text"], "Uslubsiz savol")

            async with self.tenancy.tenant_session(self.tid) as s:
                rows = (await s.execute(select(AiMessage.content, AiMessage.answer_mode).where(
                    AiMessage.chat_id == chat_id, AiMessage.role == "user").order_by(AiMessage.id))).all()
                shown = await agent.render_chat(s, chat_id)
            self.assertEqual(rows, [("Kassada qanday sotiladi?", "SIMPLE"), ("Endi batafsil", "EXPERT"), ("Uslubsiz savol", None)])
            self.assertEqual([i["text"] for i in shown if i.get("type") == "user"],
                             ["Kassada qanday sotiladi?", "Endi batafsil", "Uslubsiz savol"])  # sahifada — o'z matni, belgisiz

        async def test_choice_is_remembered_per_user(self):
            from apps.ai_chat import modes
            from apps.retail_admin import di
            from apps.retail_admin.ai_chat_pages import _state, ai_mode

            di._current_section.set("ai")
            async with self.tenancy.tenant_session(self.tid) as s:
                st = await _state(s, self.adm)
            self.assertEqual((st["answer_mode"], [o["key"] for o in st["answer_modes"]]), ("NORMAL", ["SIMPLE", "NORMAL", "EXPERT"]))
            async with self.tenancy.tenant_session(self.tid) as s:
                r = await ai_mode(jreq("/retail-admin/ai/mode", {"mode": "expert"}), session=s, user=self.adm)
            self.assertEqual(r.status_code, 200)
            async with self.tenancy.tenant_session(self.tid) as s:
                bad = await ai_mode(jreq("/retail-admin/ai/mode", {"mode": "nima"}), session=s, user=self.adm)
                self.assertEqual(bad.status_code, 400)
                self.assertEqual(await modes.preference(s, self.adm.id), "EXPERT")
                self.assertEqual(await modes.preference(s, self.manager.id), "NORMAL")    # boshqa xodimga tegmaydi
                self.assertEqual((await _state(s, self.adm))["answer_mode"], "EXPERT")


if __name__ == "__main__":
    unittest.main()
