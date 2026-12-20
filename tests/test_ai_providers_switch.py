"""SUPERADMIN kompaniyani almashtirganda AI provayder sozlamalari O'SHA kompaniyaga tegishli bo'lsin.

Egasining shikoyati (2026-12-11): bitta kompaniyada standart qilib qo'yilgan provayder boshqa kompaniyada
ishlamaydi — yangi provayder `user.company_id` (eski kompaniya) bilan yozilib qolardi va o'sha kompaniya
adminiga ko'rinmasdi. Endi yozuv JORIY tanlangan tenant bazasiga va o'sha kompaniya id si bilan tushadi.

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_ai_providers_switch -v
"""
import json
import os
import unittest
from pathlib import Path

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")

class MarkupTests(unittest.TestCase):
    """Sahifa tuzilishi: sozlamalar oynasi (kompaniya, kartalar, yig'ilgan forma) va ovozli xabar."""

    @classmethod
    def setUpClass(cls):
        cls.html = (Path(__file__).resolve().parents[1] / "templates/retail_admin/ai.html").read_text()

    def test_settings_dialog_shows_the_company_and_hides_the_form(self):
        for needle in ('id="aic-tenant"', 'id="pf-new"', 'id="pf-adv"', 'id="pf-close"', 'id="aic-pcount"'):
            self.assertIn(needle, self.html, needle)
        self.assertIn('<form class="aic-form" id="aic-form" onsubmit="return false" hidden>', self.html)

    def test_provider_actions_are_icons_and_the_list_has_tags(self):
        self.assertIn("ICON.edit", self.html)
        self.assertIn("ICON.trash", self.html)
        self.assertIn("aic-prov' + (p.is_active ? '' : ' off')", self.html)

    def test_voice_message_ui_and_upload_route(self):
        for needle in ('id="aic-recmode"', "aic-vmsg", "aic-vplay", "aic-vbars", "voiceBubble",
                       "'/voice/upload'", "files: [file.id]", "rec.asVoice"):
            self.assertIn(needle, self.html, needle)

    def test_microphone_sits_in_the_send_slot_like_telegram(self):
        """Maydon bo'sh — mikrofon (yuborish joyida); matn yozilsa — yuborish; o'chirilsa — yana mikrofon."""
        self.assertIn('id="aic-mic"', self.html)
        self.assertNotIn("aic-tool aic-mic", self.html)                 # asboblar qatorida emas — o'ng burchakda
        self.assertIn("function syncSlot()", self.html)
        self.assertIn("micSlot.hidden = !(micOk && !showSend)", self.html)
        self.assertIn("sendBtn.hidden = !showSend", self.html)

    def test_recording_animates_around_the_microphone_without_an_input_row(self):
        """Yozish paytida input ichida qator chiqmaydi: halqalar (ovoz balandligi) + taymer + spinner."""
        for needle in ('class="aura"', 'class="blobs"', 'class="sparks"', '@keyframes aic-blob',
                       "border-radius:50%", 'id="aic-mic-time"', 'id="aic-mic-icon"', "micBtn.style.setProperty('--lvl'",
                       "micBtn.style.setProperty('--p'", "id=\"aic-vopts\"", "id=\"aic-vtoast\"",
                       'id="aic-rec-lang"', 'id="aic-recmode"', 'id="aic-rec-auto"'):
            self.assertIn(needle, self.html, needle)
        # doira tugma: yuborish ham, mikrofon ham (4 burchakli emas)
        self.assertIn(".aic-mic{position:relative;display:grid;place-items:center;width:40px;height:40px;padding:0;border:0;border-radius:50%", self.html)
        self.assertIn(".aic-send{display:grid;place-items:center;width:40px;height:40px;border:0;border-radius:50%", self.html)
        # eski «input ichidagi qator» butunlay olib tashlangan
        self.assertNotIn('id="aic-rec"', self.html)
        self.assertNotIn("aic-rec-wave", self.html)
        self.assertNotIn("drawWave", self.html)
        # mikrofon yuborish tugmasidan OLDIN turadi — bitta joy, ikki ma'no
        mic = self.html.index('id="aic-mic"')
        send = self.html.index('id="aic-send"')
        self.assertLess(mic, send)

    def test_provider_choice_is_remembered_per_company(self):
        self.assertIn("function tkey(key)", self.html)
        self.assertIn("store(tkey('provider')", self.html)
        self.assertNotIn("store('provider'", self.html)


if TEST_POSTGRES_URL:
    from tests import test_ai_chat as TA

    jreq = TA.jreq

    class ProviderSwitchTests(TA.AiChatTests):
        for _name in [n for n in dir(TA.AiChatTests) if n.startswith("test_")]:
            vars()[_name] = None
        del _name

        async def asyncSetUp(self):
            await super().asyncSetUp()
            await self.world()

        async def test_new_provider_belongs_to_the_selected_company(self):
            from sqlalchemy import select

            from apps.ai_chat.models import AiProvider
            from apps.retail_admin import ai_chat_pages as pages
            from apps.user.models import User, UserType
            from config import tenancy

            second = await self.tenancy.create_tenant("Ikkinchi do‘kon", db_url=await self.new_db("tenant2"))
            try:
                tenancy.set_current_tenant(second.id)
                async with self.tenancy.tenant_session(second.id) as s:
                    resp = await pages.ai_provider_save(
                        jreq("/retail-admin/ai/providers/save",
                             {"kind": "deepseek", "api_key": "sk-second-company-1", "model": "deepseek-flash",
                              "is_default": True}),
                        session=s, user=self.root)
                    self.assertEqual(resp.status_code, 200, resp.body)
                    row = (await s.execute(select(AiProvider))).scalar_one()
                # Provayder AYNAN shu kompaniyaniki (global emas) — o'sha kompaniya adminiga ham ko'rinadi
                self.assertEqual((row.company_id, row.is_default), (second.id, True))
                async with self.tenancy.tenant_session(second.id) as s:
                    viewer = User(username="adm2", email="adm2@c.uz", password="x", user_type=UserType.ADMIN,
                                  company_id=second.id)
                    state = json.loads((await pages.ai_state(session=s, user=viewer)).body)
                    self.assertEqual([p["title"] for p in state["providers"]], ["DeepSeek"])
                    self.assertEqual(state["tenant"], {"id": second.id, "name": "Ikkinchi do‘kon"})
                    # va suhbatda o'sha standart provayder tanlanadi
                    cfg = await pages.pick(s, viewer, 0, None)
                    self.assertEqual((cfg.title, cfg.api_key), ("DeepSeek", "sk-second-company-1"))
            finally:
                tenancy.set_current_tenant(self.tid)

        async def test_state_names_the_current_company(self):
            """Dialogda «Sozlamalar kompaniya uchun: …» — SUPERADMIN qaysi kompaniyani sozlayotganini biladi."""
            from apps.retail_admin import ai_chat_pages as pages
            from config import tenancy

            tenancy.set_current_tenant(self.tid)
            async with self.tenancy.tenant_session(self.tid) as s:
                state = json.loads((await pages.ai_state(session=s, user=self.root)).body)
            self.assertEqual(state["tenant"]["id"], self.tid)
            self.assertTrue(state["tenant"]["name"])
