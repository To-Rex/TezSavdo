"""Kitchen v2 — hisobot boti uchun faqat o'qish kaliti (CR9), haqiqiy HTTP yo'li bilan (real PostgreSQL).

    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest discover -s tests -p 'test_kitchen_v2_delegation.py' -v

Kalit: faqat egasi yaratadi; faqat GET va faqat hisobot / menyu yo'llari; ruxsatlar kesishadi; egasi o'zgarsa yoki
kompaniya bloklansa darhol bekor; bekor qilingan / muddati o'tgan kalit 401; xom kalit bazada va API logida yo'q.
"""
import json
import unittest
from datetime import date, datetime, timedelta

from sqlalchemy import select

from tests import test_kitchen_v2_orders as M


@unittest.skipUnless(M.TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class KitchenDelegationTests(M.KitchenV2OrdersTests):
    for _name in [n for n in dir(M.KitchenV2OrdersTests) if n.startswith("test_")]:
        vars()[_name] = None
    del _name

    def jwt(self, user):
        from apps.user.jwt_handler import create_access_token
        return create_access_token({"sub": str(user.id), "username": user.username, "user_type": user.user_type.value, "tid": self.tid})

    async def rows(self):
        from apps.kitchen.v2.delegation_models import KitchenBotDelegation
        async with self.tenancy.control_session() as cs:
            return (await cs.execute(select(KitchenBotDelegation).order_by(KitchenBotDelegation.id))).scalars().all()

    async def test_delegation_lifecycle(self):
        import httpx

        import app as app_module
        from apps.user.models import User, UserType

        await self.seed_kitchen()
        kv = "/api/v1/kitchen/v2"
        today = date.today().isoformat()
        report = f"{kv}/reports/summary?branch_id={self.b1}&date_from={today}&date_to={today}"
        owner = {"Authorization": f"Bearer {self.jwt(self.owner)}"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url="https://market.test") as c:
            # Faqat egasi (o'z JWT si bilan) yaratadi
            r = await c.post(f"{kv}/bot-delegation", headers={"Authorization": f"Bearer {self.jwt(self.manager)}"}, json={})
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r.json()["error"]["code"], "OWNER_REQUIRED")
            r = await c.post(f"{kv}/bot-delegation", headers=owner, json={"client_name": "MX Food Companion Bot", "validity_days": 30})
            self.assertEqual(r.status_code, 201, r.text)
            issued = r.json()
            raw, token_id = issued["bot_client_token"], issued["token_id"]
            self.assertTrue(raw.startswith("mxb_live_") and token_id.startswith("del_"))
            self.assertEqual((issued["company_id"], issued["permissions"]),
                             (self.tid, ["attendance.report", "branches.list", "catalog.read", "reports.read"]))
            self.assertLess(abs((datetime.fromisoformat(issued["expires_at"]) - datetime.now() - timedelta(days=30)).total_seconds()), 60)
            row = (await self.rows())[0]
            self.assertNotIn(raw, (row.token_hash, row.prefix))                          # bazada xom kalit yo'q
            self.assertTrue(raw.startswith(row.prefix))
            bot = {"Authorization": f"Bearer {raw}"}

            # O'qish: hisobot, kontekst (kesishgan ruxsatlar), filiallar, menyu, davomat
            r = await c.get(report, headers=bot)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["branch_id"], self.b1)
            ctx = (await c.get(f"{kv}/context?branch_id={self.b1}", headers=bot)).json()
            self.assertEqual((ctx["role"], ctx["permissions"]), ("OWNER", ["attendance.report", "branches.list", "catalog.read", "reports.read"]))
            self.assertEqual((await c.get(f"{kv}/branches", headers=bot)).status_code, 200)
            self.assertEqual((await c.get(f"{kv}/menu?branch_id={self.b1}", headers=bot)).status_code, 200)
            self.assertEqual((await c.get(f"{kv}/attendance/sessions?branch_id={self.b1}", headers=bot)).status_code, 200)

            # Boshqa hamma narsa — 403 (yozish, buyurtmalar, retail API, kalit boshqaruvi)
            for method, path, payload in (("GET", f"{kv}/orders?branch_id={self.b1}", None),
                                          ("GET", f"{kv}/settings?branch_id={self.b1}", None),
                                          ("POST", f"{kv}/orders", {"external_id": "X", "branch_id": self.b1}),
                                          ("POST", f"{kv}/bot-delegation", {}),
                                          ("GET", f"{kv}/bot-delegation", None),
                                          ("GET", "/api/v1/products/", None)):
                r = await c.request(method, path, headers=bot, json=payload)
                self.assertEqual(r.status_code, 403, (method, path, r.text))
                self.assertEqual(r.json()["error"]["code"], "DELEGATION_SCOPE", (method, path))

            # Ro'yxat — xom kalitsiz, foydalanish izi bilan
            listing = (await c.get(f"{kv}/bot-delegation", headers=owner)).json()["items"]
            self.assertEqual([(i["token_id"], i["status"]) for i in listing], [(token_id, "ACTIVE")])
            self.assertNotIn("bot_client_token", json.dumps(listing))
            self.assertGreaterEqual(listing[0]["use_count"], 5)
            self.assertIsNotNone(listing[0]["last_used_at"])

            # Bekor qilish — darhol; takror — o'sha javob
            r = await c.delete(f"{kv}/bot-delegation/{token_id}", headers=owner)
            self.assertEqual((r.status_code, r.json()["status"], r.json()["revoked_reason"]), (200, "REVOKED", "OWNER_REVOKED"))
            self.assertEqual((await c.delete(f"{kv}/bot-delegation/{token_id}", headers=owner)).json()["status"], "REVOKED")
            r = await c.get(report, headers=bot)
            self.assertEqual((r.status_code, r.json()["error"]["code"]), (401, "DELEGATION_INVALID"))
            self.assertEqual((await c.delete(f"{kv}/bot-delegation/del_nope", headers=owner)).status_code, 404)

            # Muddati o'tgan
            raw2 = (await c.post(f"{kv}/bot-delegation", headers=owner)).json()["bot_client_token"]
            from apps.kitchen.v2.delegation_models import KitchenBotDelegation
            async with self.tenancy.control_session() as cs:
                d = (await cs.execute(select(KitchenBotDelegation).order_by(KitchenBotDelegation.id.desc()))).scalars().first()
                d.expires_at = datetime.now() - timedelta(minutes=1)
                await cs.commit()
            self.assertEqual((await c.get(report, headers={"Authorization": f"Bearer {raw2}"})).status_code, 401)

            # Egasining roli tushirildi — kalit darhol bekor (sababi bilan)
            raw3 = (await c.post(f"{kv}/bot-delegation", headers=owner)).json()["bot_client_token"]
            self.assertEqual((await c.get(report, headers={"Authorization": f"Bearer {raw3}"})).status_code, 200)
            async with self.tenancy.tenant_session(self.tid) as s:
                (await s.get(User, self.owner.id)).user_type = UserType.MANAGER
                await s.commit()
            r = await c.get(report, headers={"Authorization": f"Bearer {raw3}"})
            self.assertEqual((r.status_code, r.json()["error"]["code"]), (401, "DELEGATION_REVOKED"))
            self.assertEqual((await self.rows())[-1].revoked_reason, "OWNER_DEMOTED")
            async with self.tenancy.tenant_session(self.tid) as s:                       # roli qaytsa ham kalit tirilmaydi
                (await s.get(User, self.owner.id)).user_type = UserType.CEO
                await s.commit()
            self.assertEqual((await c.get(report, headers={"Authorization": f"Bearer {raw3}"})).status_code, 401)

            # Kompaniya bloklandi — bekor
            raw4 = (await c.post(f"{kv}/bot-delegation", headers=owner)).json()["bot_client_token"]
            from apps.company.models import Company
            async with self.tenancy.tenant_session(self.tid) as s:
                (await s.get(Company, self.tid)).is_blocked = True
                await s.commit()
            r = await c.get(report, headers={"Authorization": f"Bearer {raw4}"})
            self.assertEqual(r.status_code, 401)
            self.assertEqual((await self.rows())[-1].revoked_reason, "COMPANY_BLOCKED")

            # Noto'g'ri kalit — 401; delegatsiya kaliti WebSocket / so'rovsiz yo'lda kirmaydi
            self.assertEqual((await c.get(report, headers={"Authorization": "Bearer mxb_live_nope"})).status_code, 401)
        from fastapi import HTTPException
        from apps.user.di import get_current_user
        async with self.tenancy.tenant_session(self.tid) as s:
            with self.assertRaises(HTTPException) as ctx:
                await get_current_user(raw4, s)
            self.assertEqual(ctx.exception.status_code, 401)

    def test_api_log_hides_issued_token(self):
        from apps.api_log import service

        clipped = service.clip_body(json.dumps({"bot_client_token": "mxb_live_secret", "token_id": "del_1"}).encode())
        self.assertNotIn("mxb_live_secret", clipped)
        self.assertIn("del_1", clipped)
