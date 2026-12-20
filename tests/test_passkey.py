"""Passkey (WebAuthn) bilan admin panelga kirish — haqiqiy PostgreSQL bilan, HTTP orqali (`docs/PASSKEY.md`).

    PYTHON_DOTENV_DISABLED=1 JWT_SECRET_KEY=test-only REDIS_URL=redis://127.0.0.1:6399/0 \
    DATABASE_URL=postgresql+asyncpg://postgres@127.0.0.1:54329/postgres \
    CONTROL_DATABASE_URL=postgresql+asyncpg://postgres@127.0.0.1:54329/postgres \
    MXS_TEST_POSTGRES_URL=postgresql://postgres@127.0.0.1:54329/postgres \
        uv run python -m unittest tests.test_passkey -v

Brauzer o'rniga — testdagi DASTURIY AUTENTIFIKATOR (`SoftAuthenticator`): EC P-256 kalit, `fmt: none` attestatsiya
(CBOR), clientDataJSON server bergan challenge va origin bilan, imzolangan assertion. Tekshiriladi: ro'yxatdan
o'tkazish → kirish (markaziy superadmin va kompaniya xodimi), boshqa origin / RP rad, challenge'ni qayta ishlatish
rad, hisoblagich kamaysa rad, bloklangan / o'chirilgan hisob va nofaol kompaniya rad, boshqa odamning passkey'ini
o'chirib / nomlab bo'lmaydi, profil sahifasi KASSIR uchun ham ochiq, eski sessiyada parol so'raladi.
"""
import hashlib
import json
import os
import unittest
import uuid
from base64 import urlsafe_b64encode
from datetime import datetime
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine
from starlette.requests import Request

TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
ORIGIN = "https://market.test"
RP_ID = "market.test"


def b64u(data: bytes) -> str:
    return urlsafe_b64encode(data).rstrip(b"=").decode()


class SoftAuthenticator:
    """Platforma autentifikatorining dasturiy o'xshashi (faqat test uchun)."""

    def __init__(self, aaguid: bytes = b"\x00" * 16, backed_up: bool = False):
        from cryptography.hazmat.primitives.asymmetric import ec

        self.key = ec.generate_private_key(ec.SECP256R1())
        self.cred_id = os.urandom(32)
        self.aaguid = aaguid
        self.backed_up = backed_up
        self.counter = 0
        self.user_handle = None

    def _cose(self) -> bytes:
        import cbor2

        nums = self.key.public_key().public_numbers()
        return cbor2.dumps({1: 2, 3: -7, -1: 1, -2: nums.x.to_bytes(32, "big"), -3: nums.y.to_bytes(32, "big")})

    def _auth_data(self, rp_id: str, flags: int, counter: int, attested: bool = False) -> bytes:
        if self.backed_up:
            flags |= 0x08 | 0x10      # BE + BS — bulutda saqlangan (sinxron) passkey
        data = hashlib.sha256(rp_id.encode()).digest() + bytes([flags]) + counter.to_bytes(4, "big")
        if attested:
            data += self.aaguid + len(self.cred_id).to_bytes(2, "big") + self.cred_id + self._cose()
        return data

    def create(self, options: dict, origin: str = ORIGIN, *, uv: bool = True, rp_id: str | None = None) -> dict:
        import cbor2

        self.user_handle = options["user"]["id"]
        client = json.dumps({"type": "webauthn.create", "challenge": options["challenge"], "origin": origin,
                             "crossOrigin": False}).encode()
        flags = 0x01 | 0x40 | (0x04 if uv else 0)     # UP + AT (+ UV)
        auth = self._auth_data(rp_id or options["rp"]["id"], flags, self.counter, attested=True)
        att = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth})
        return {"id": b64u(self.cred_id), "rawId": b64u(self.cred_id), "type": "public-key",
                "authenticatorAttachment": "platform", "clientExtensionResults": {},
                "response": {"clientDataJSON": b64u(client), "attestationObject": b64u(att), "transports": ["internal"]}}

    def get(self, options: dict, origin: str = ORIGIN, *, uv: bool = True, counter: int | None = None,
            rp_id: str | None = None, user_handle: str | None = None) -> dict:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec

        if counter is None:
            self.counter += 1
            counter = self.counter
        client = json.dumps({"type": "webauthn.get", "challenge": options["challenge"], "origin": origin,
                             "crossOrigin": False}).encode()
        auth = self._auth_data(rp_id or options["rpId"], 0x01 | (0x04 if uv else 0), counter)
        sig = self.key.sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": b64u(self.cred_id), "rawId": b64u(self.cred_id), "type": "public-key",
                "authenticatorAttachment": "platform", "clientExtensionResults": {},
                "response": {"clientDataJSON": b64u(client), "authenticatorData": b64u(auth), "signature": b64u(sig),
                             "userHandle": user_handle if user_handle is not None else self.user_handle}}


def fake_request(host: str, proto: str = "", forwarded_host: str = "", scheme: str = "https") -> Request:
    headers = [(b"host", host.encode())]
    if proto:
        headers.append((b"x-forwarded-proto", proto.encode()))
    if forwarded_host:
        headers.append((b"x-forwarded-host", forwarded_host.encode()))
    return Request({"type": "http", "http_version": "1.1", "method": "GET", "scheme": scheme,
                    "server": (host.split(":")[0], 443), "client": ("127.0.0.1", 0), "root_path": "",
                    "path": "/", "raw_path": b"/", "query_string": b"", "headers": headers, "app": None})


class PasskeyRulesTests(unittest.TestCase):
    """Bazasiz qoidalar: domen (RP ID / origin), nom, qurilma nomi, bo'lim xaritasi."""

    def test_relying_party_from_request(self):
        from apps.passkey import service

        rp = service.relying_party(fake_request("market.mxsoft.uz"))
        self.assertEqual((rp.rp_id, rp.origin), ("market.mxsoft.uz", "https://market.mxsoft.uz"))
        # Traefik ortida: ilova http bilan ko'radi, proksi asl domen va sxemani beradi
        rp = service.relying_party(fake_request("app:8002", proto="https", forwarded_host="tezsavdo.uz", scheme="http"))
        self.assertEqual((rp.rp_id, rp.origin), ("tezsavdo.uz", "https://tezsavdo.uz"))
        rp = service.relying_party(fake_request("localhost:8193", scheme="http"))
        self.assertEqual((rp.rp_id, rp.origin), ("localhost", "http://localhost:8193"))
        self.assertEqual(service.relying_party(fake_request("market.test:443")).origin, "https://market.test")
        for bad in (fake_request("market.mxsoft.uz", scheme="http"),            # https emas
                    fake_request("evil.test", proto="http", scheme="http"),
                    fake_request("bad_host!.uz"), fake_request("[::1]:8000")):
            with self.assertRaises(service.PasskeyError) as ctx:
                service.relying_party(bad)
            self.assertEqual(ctx.exception.code, "INSECURE_ORIGIN")

    def test_names_and_device_labels(self):
        from apps.passkey import service

        self.assertEqual(service.clean_name("  Ish   telefonim \n"), "Ish telefonim")
        self.assertEqual(len(service.clean_name("x" * 500)), service.NAME_MAX)
        self.assertEqual(service.device_label("fbfc3007-154e-4ecc-8c0b-6e020557d7bd"), "iCloud Keychain")
        self.assertEqual(service.device_label("00000000-0000-0000-0000-000000000000",
                                              "Mozilla/5.0 (Windows NT 10.0) Chrome/130.0"), "Windows · Chrome")
        self.assertEqual(service.device_label(None, ""), "Passkey")

    def test_profile_is_open_to_every_role(self):
        from apps.retail_admin import di

        self.assertEqual(di.section_of("/retail-admin/profile"), "home")
        self.assertEqual(di.section_of("/retail-admin/passkey/register/options"), "home")
        for role in list(di.ROLE_ACCESS) + ["UNKNOWN_NEW_ROLE"]:
            self.assertIn("home", di.ROLE_ACCESS.get(role, di.DEFAULT_ACCESS), role)

    def test_ai_assistant_cannot_touch_passkeys(self):
        from apps.ai_chat import actions

        for path in ("/passkey/12/delete", "/passkey/12/rename", "/passkey/register/options", "/profile"):
            self.assertTrue(any(p.search(path) for p in actions.EXCLUDED), path)


@unittest.skipUnless(TEST_POSTGRES_URL, "Set MXS_TEST_POSTGRES_URL to run PostgreSQL tests")
class PasskeyFlowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.url = make_url(TEST_POSTGRES_URL).set(drivername="postgresql+asyncpg")
        self.env = patch.dict(os.environ, {"CONTROL_DATABASE_URL": self.url.render_as_string(hide_password=False),
                                           "PYTHON_DOTENV_DISABLED": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)
        from config import tenancy
        import apps  # noqa: F401
        import app  # noqa: F401

        self.tenancy = tenancy
        default = patch.object(tenancy, "DEFAULT_TENANT_ID", None)
        default.start()
        self.addCleanup(default.stop)
        self.admin = create_async_engine(self.url, isolation_level="AUTOCOMMIT")
        self.databases = []
        tenancy.rebind_control(await self.new_db("ctl"))
        await tenancy.ensure_control_schema()
        self.tid = (await tenancy.create_tenant("Lola Market", db_url=await self.new_db("shop"))).id

        from apps.user.models import User, UserType
        from config.security import get_password_hash

        self.password = "Parol-123"
        hashed = get_password_hash(self.password)
        async with tenancy.control_session() as cs:
            boss = tenancy.ControlUser(username="boss", email="boss@mx.uz", password=hashed, first_name="Bosh",
                                       last_name="Admin", user_status="ACTIVE")
            cs.add(boss)
            await cs.commit()
            self.boss_id = boss.id
        async with tenancy.tenant_session(self.tid) as s:
            self.users = {}
            for login, role, first in (("shopadmin", UserType.ADMIN, "Ali"), ("kassir", UserType.CASHIER, "Vali"),
                                       ("menejer", UserType.MANAGER, "Soli")):
                u = User(username=login, email=f"{login}@lola.uz", password=hashed, user_type=role, first_name=first,
                         company_id=self.tid)
                s.add(u)
                await s.flush()
                self.users[login] = u.id
            await s.commit()
        for login, uid in self.users.items():
            await tenancy.index_user(login, f"{login}@lola.uz", self.tid, uid)
        await tenancy.refresh_tenants(force=True)

    async def asyncTearDown(self):
        await self.tenancy.dispose_all()
        self.tenancy._tenant_cache.clear()
        self.tenancy._runtime_ensured.clear()
        async with self.admin.connect() as conn:
            for name in self.databases:
                await conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        await self.admin.dispose()

    async def new_db(self, tag):
        name = f"test_passkey_{tag}_{uuid.uuid4().hex[:10]}"
        async with self.admin.connect() as conn:
            await conn.execute(text(f'CREATE DATABASE "{name}"'))
        self.databases.append(name)
        return self.url.set(database=name).render_as_string(hide_password=False)

    # ------------------------------------------------------------------ yordamchilar

    def http(self, cookies=None, origin=ORIGIN):
        import httpx
        import app as app_module

        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url=ORIGIN,
                                 headers={"Origin": origin} if origin else {}, cookies=cookies)

    async def password_login(self, client, login):
        r = await client.post("/retail-admin/login", data={"email": login, "password": self.password})
        self.assertEqual(r.status_code, 303, r.text)
        self.assertIn("retail_admin_token", client.cookies)
        return r.headers["location"]

    async def register(self, client, auth, name="Ish telefonim", **create_kw):
        r = await client.post("/retail-admin/passkey/register/options", json={})
        self.assertEqual(r.status_code, 200, r.text)
        options = r.json()["publicKey"]
        cred = auth.create(options, **create_kw)
        return await client.post("/retail-admin/passkey/register/verify", json={"credential": cred, "name": name}), options

    async def passkey_login(self, auth, **get_kw):
        async with self.http() as client:
            r = await client.post("/retail-admin/passkey/login/options", json={})
            self.assertEqual(r.status_code, 200, r.text)
            options = r.json()["publicKey"]
            cred = auth.get(options, **get_kw)
            r = await client.post("/retail-admin/passkey/login/verify", json={"credential": cred})
            return r, client.cookies.get("retail_admin_token"), cred

    async def rows(self):
        from apps.passkey.control_models import PasskeyCredential

        async with self.tenancy.control_session() as cs:
            return list((await cs.execute(select(PasskeyCredential).order_by(PasskeyCredential.id))).scalars().all())

    def code(self, r):
        return (r.json().get("error") or {}).get("code")

    # ------------------------------------------------------------------ oqimlar

    async def test_tenant_user_registers_and_logs_in(self):
        auth = SoftAuthenticator(aaguid=bytes.fromhex("fbfc3007154e4ecc8c0b6e020557d7bd"), backed_up=True)
        async with self.http() as client:
            await self.password_login(client, "shopadmin")
            page = await client.get("/retail-admin/profile")
            self.assertEqual(page.status_code, 200, page.text[:400])
            self.assertIn("Hali passkey qo", page.text)
            r, options = await self.register(client, auth)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["name"], "Ish telefonim")
            # parametrlar: rezident kalit majburiy, UV afzal, ES256 + RS256, RP — shu domen
            self.assertEqual(options["rp"]["id"], RP_ID)
            self.assertEqual(options["authenticatorSelection"]["residentKey"], "required")
            self.assertEqual(options["authenticatorSelection"]["userVerification"], "preferred")
            self.assertEqual(sorted(p["alg"] for p in options["pubKeyCredParams"]), [-257, -7])
            self.assertEqual(options["user"]["name"], "shopadmin")
            # ikkinchi marta: shu passkey `excludeCredentials` da
            again = (await client.post("/retail-admin/passkey/register/options", json={})).json()["publicKey"]
            self.assertEqual([c["id"] for c in again["excludeCredentials"]], [b64u(auth.cred_id)])
            page = await client.get("/retail-admin/profile")
            self.assertIn("Ish telefonim", page.text)
            self.assertIn("iCloud Keychain", page.text)
            self.assertIn("Sinxron", page.text)
        [row] = await self.rows()
        self.assertEqual((row.owner_kind, row.tenant_id, row.user_id, row.rp_id), ("TENANT", self.tid, self.users["shopadmin"], RP_ID))
        self.assertTrue(row.backed_up)
        self.assertIsNone(row.last_used_at)

        r, token, _cred = await self.passkey_login(auth)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["redirect"], "/retail-admin/")
        self.assertTrue(token)
        from apps.user.jwt_handler import decode_token
        claims = decode_token(token)
        self.assertEqual((claims["sub"], claims["tid"], claims.get("sa")), (str(self.users["shopadmin"]), self.tid, None))
        async with self.http(cookies={"retail_admin_token": token}) as client:
            page = await client.get("/retail-admin/profile")
            self.assertEqual(page.status_code, 200)
            self.assertIn("Lola Market", page.text)
            self.assertIn("Oxirgi kirish", page.text)
        [row] = await self.rows()
        self.assertEqual(row.sign_count, 1)
        self.assertIsNotNone(row.last_used_at)

    async def test_superadmin_registers_and_logs_in(self):
        auth = SoftAuthenticator()
        async with self.http() as client:
            self.assertEqual(await self.password_login(client, "boss"), "/retail-admin/companies")
            page = await client.get("/retail-admin/profile")
            self.assertEqual(page.status_code, 200)
            self.assertIn("Markaziy superadmin", page.text)
            r, options = await self.register(client, auth, name="MacBook")
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(options["user"]["displayName"], "Bosh Admin")
        [row] = await self.rows()
        self.assertEqual((row.owner_kind, row.tenant_id, row.user_id), ("CONTROL", None, self.boss_id))
        r, token, _ = await self.passkey_login(auth)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["redirect"], "/retail-admin/companies")
        from apps.user.jwt_handler import decode_token
        claims = decode_token(token)
        self.assertTrue(claims["sa"])
        self.assertNotIn("tid", claims)
        async with self.http(cookies={"retail_admin_token": token}) as client:
            self.assertEqual((await client.get("/retail-admin/superadmins")).status_code, 200)

    async def test_profile_reachable_by_cashier(self):
        auth = SoftAuthenticator()
        async with self.http() as client:
            self.assertEqual(await self.password_login(client, "kassir"), "/retail-admin/kassa")
            page = await client.get("/retail-admin/profile")
            self.assertEqual(page.status_code, 200, page.headers.get("location"))
            self.assertIn("Mening passkey", page.text)
            self.assertIn("Kassir", page.text)
            self.assertIn("/retail-admin/profile", page.text)       # yuqori menyudagi havola
            r, _ = await self.register(client, auth)
            self.assertEqual(r.status_code, 200, r.text)
        r, _token, _ = await self.passkey_login(auth)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["redirect"], "/retail-admin/kassa")    # kassir — avvalgidek veb-kassaga

    async def test_wrong_origin_and_rp_are_rejected(self):
        auth = SoftAuthenticator()
        async with self.http() as client:
            await self.password_login(client, "shopadmin")
            r, _ = await self.register(client, auth, origin="https://evil.test")
            self.assertEqual((r.status_code, self.code(r)), (400, "INVALID"))
            r, _ = await self.register(client, auth, rp_id="evil.test")
            self.assertEqual((r.status_code, self.code(r)), (400, "INVALID"))
            self.assertEqual(await self.rows(), [])
            r, _ = await self.register(client, auth)
            self.assertEqual(r.status_code, 200, r.text)
        # boshqa sahifadan (CSRF) — Origin sarlavhasi mos emas
        async with self.http(origin="https://evil.test") as client:
            r = await client.post("/retail-admin/passkey/login/options", json={})
            self.assertEqual((r.status_code, self.code(r)), (403, "BAD_ORIGIN"))
        async with self.http(origin=None) as client:
            r = await client.post("/retail-admin/passkey/login/options", json={})
            self.assertEqual((r.status_code, self.code(r)), (403, "BAD_ORIGIN"))
        r, token, _ = await self.passkey_login(auth, origin="https://evil.test")
        self.assertEqual((r.status_code, self.code(r)), (403, "INVALID"))
        self.assertFalse(token)
        r, token, _ = await self.passkey_login(auth, rp_id="evil.test")
        self.assertEqual((r.status_code, self.code(r)), (403, "INVALID"))
        self.assertFalse(token)
        # https bo'lmagan manzilda passkey yo'q
        import httpx
        import app as app_module
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app_module.app), base_url="http://market.test",
                                     headers={"Origin": "http://market.test"}) as client:
            r = await client.post("/retail-admin/passkey/login/options", json={})
            self.assertEqual((r.status_code, self.code(r)), (400, "INSECURE_ORIGIN"))

    async def test_replayed_challenge_is_rejected(self):
        auth = SoftAuthenticator()
        async with self.http() as client:
            await self.password_login(client, "shopadmin")
            r = await client.post("/retail-admin/passkey/register/options", json={})
            cred = auth.create(r.json()["publicKey"])
            first = await client.post("/retail-admin/passkey/register/verify", json={"credential": cred, "name": "A"})
            self.assertEqual(first.status_code, 200, first.text)
            again = await client.post("/retail-admin/passkey/register/verify", json={"credential": cred, "name": "B"})
            self.assertEqual((again.status_code, self.code(again)), (400, "CHALLENGE_EXPIRED"))
        async with self.http() as client:
            options = (await client.post("/retail-admin/passkey/login/options", json={})).json()["publicKey"]
            cred = auth.get(options)
            ok = await client.post("/retail-admin/passkey/login/verify", json={"credential": cred})
            self.assertEqual(ok.status_code, 200, ok.text)
        async with self.http() as client:
            replay = await client.post("/retail-admin/passkey/login/verify", json={"credential": cred})
            self.assertEqual((replay.status_code, self.code(replay)), (400, "CHALLENGE_EXPIRED"))
            self.assertIsNone(client.cookies.get("retail_admin_token"))
        # challenge muddati o'tgan (5 daqiqa) — yaroqsiz
        async with self.http() as client:
            options = (await client.post("/retail-admin/passkey/login/options", json={})).json()["publicKey"]
            async with self.tenancy.control_session() as cs:
                await cs.execute(text("UPDATE passkey_challenges SET expires_at = :t"), {"t": datetime(2000, 1, 1)})
                await cs.commit()
            r = await client.post("/retail-admin/passkey/login/verify", json={"credential": auth.get(options)})
            self.assertEqual((r.status_code, self.code(r)), (400, "CHALLENGE_EXPIRED"))
        async with self.tenancy.control_session() as cs:
            left = (await cs.execute(text("SELECT count(*) FROM passkey_challenges"))).scalar()
        self.assertEqual(left, 0)    # ishlatilgani ham, eskirgani ham qolmaydi

    async def test_counter_regression_is_rejected(self):
        auth = SoftAuthenticator()
        async with self.http() as client:
            await self.password_login(client, "shopadmin")
            r, _ = await self.register(client, auth)
            self.assertEqual(r.status_code, 200, r.text)
        r, _t, _ = await self.passkey_login(auth, counter=5)
        self.assertEqual(r.status_code, 200, r.text)
        r, token, _ = await self.passkey_login(auth, counter=3)
        self.assertEqual((r.status_code, self.code(r)), (403, "COUNTER_MISMATCH"))
        self.assertFalse(token)
        r, token, _ = await self.passkey_login(auth, counter=5)        # teng ham — takror
        self.assertEqual((r.status_code, self.code(r)), (403, "COUNTER_MISMATCH"))
        [row] = await self.rows()
        self.assertEqual(row.sign_count, 5)
        r, _t, _ = await self.passkey_login(auth, counter=6)
        self.assertEqual(r.status_code, 200, r.text)

    async def test_user_verification_required(self):
        auth = SoftAuthenticator()
        async with self.http() as client:
            await self.password_login(client, "shopadmin")
            r, _ = await self.register(client, auth, uv=False)
            self.assertEqual((r.status_code, self.code(r)), (400, "UV_REQUIRED"))
            r, _ = await self.register(client, auth)
            self.assertEqual(r.status_code, 200, r.text)
        r, token, _ = await self.passkey_login(auth, uv=False)
        self.assertEqual((r.status_code, self.code(r)), (403, "UV_REQUIRED"))
        self.assertFalse(token)

    async def test_blocked_deleted_and_inactive_accounts_are_rejected(self):
        boss_key, admin_key, manager_key = SoftAuthenticator(), SoftAuthenticator(), SoftAuthenticator()
        for login, key in (("boss", boss_key), ("shopadmin", admin_key), ("menejer", manager_key)):
            async with self.http() as client:
                await self.password_login(client, login)
                r, _ = await self.register(client, key)
                self.assertEqual(r.status_code, 200, r.text)
        from apps.company.models import Company
        from apps.user.models import User, UserStatus

        # xodim bloklandi
        async with self.tenancy.tenant_session(self.tid) as s:
            (await s.get(User, self.users["shopadmin"])).user_status = UserStatus.BLOCKED
            await s.commit()
        r, token, _ = await self.passkey_login(admin_key)
        self.assertEqual((r.status_code, self.code(r)), (403, "ACCOUNT_BLOCKED"))
        self.assertFalse(token)
        # xodim o'chirildi (soft delete)
        async with self.tenancy.tenant_session(self.tid) as s:
            (await s.get(User, self.users["shopadmin"])).deleted_at = datetime.now()
            await s.commit()
        r, token, _ = await self.passkey_login(admin_key)
        self.assertEqual((r.status_code, self.code(r)), (403, "ACCOUNT_GONE"))
        # kompaniya bloklandi — parol bilan kirishdagi kabi xabar
        async with self.tenancy.tenant_session(self.tid) as s:
            (await s.get(Company, self.tid)).is_blocked = True
            await s.commit()
        r, token, _ = await self.passkey_login(manager_key)
        self.assertEqual((r.status_code, self.code(r)), (403, "ACCOUNT_BLOCKED"))
        self.assertIn("Kompaniya bloklangan", r.json()["message"])
        # kompaniya nofaol (markaziy reestrda)
        async with self.tenancy.control_session() as cs:
            await cs.execute(text("UPDATE tenants SET status = 'suspended' WHERE id = :t"), {"t": self.tid})
            await cs.commit()
        await self.tenancy.refresh_tenants(force=True)
        r, token, _ = await self.passkey_login(manager_key)
        self.assertEqual((r.status_code, self.code(r)), (403, "COMPANY_INACTIVE"))
        self.assertFalse(token)
        # markaziy superadmin bloklandi
        async with self.tenancy.control_session() as cs:
            await cs.execute(text("UPDATE control_users SET user_status = 'BLOCKED' WHERE id = :i"), {"i": self.boss_id})
            await cs.commit()
        r, token, _ = await self.passkey_login(boss_key)
        self.assertEqual((r.status_code, self.code(r)), (403, "ACCOUNT_BLOCKED"))
        self.assertFalse(token)
        # hisob raqami boshqa odamga o'tgan (yaratilgan vaqti boshqa) — eski passkey ishlamaydi
        async with self.tenancy.control_session() as cs:
            await cs.execute(text("UPDATE control_users SET user_status = 'ACTIVE', created_at = :t WHERE id = :i"),
                             {"t": datetime(2020, 1, 1), "i": self.boss_id})
            await cs.commit()
        r, token, _ = await self.passkey_login(boss_key)
        self.assertEqual((r.status_code, self.code(r)), (403, "ACCOUNT_GONE"))
        # o'chirilgan hisobning passkey'lari tozalanadi
        from apps.passkey import service
        self.assertEqual(await service.forget_account("TENANT", self.tid, self.users["shopadmin"]), 1)
        self.assertEqual(len(await self.rows()), 2)

    async def test_only_own_passkeys_can_be_renamed_or_deleted(self):
        auth = SoftAuthenticator()
        async with self.http() as client:
            await self.password_login(client, "shopadmin")
            r, _ = await self.register(client, auth, name="Alining telefoni")
            pk = r.json()["id"]
        async with self.http() as other:
            await self.password_login(other, "kassir")
            r = await other.post(f"/retail-admin/passkey/{pk}/delete", json={})
            self.assertEqual((r.status_code, self.code(r)), (404, "NOT_FOUND"))
            r = await other.post(f"/retail-admin/passkey/{pk}/rename", json={"name": "meniki"})
            self.assertEqual((r.status_code, self.code(r)), (404, "NOT_FOUND"))
            self.assertNotIn("Alining telefoni", (await other.get("/retail-admin/profile")).text)
        [row] = await self.rows()
        self.assertEqual(row.name, "Alining telefoni")
        async with self.http() as client:
            await self.password_login(client, "shopadmin")
            r = await client.post(f"/retail-admin/passkey/{pk}/rename", json={"name": "  Yangi   nom "})
            self.assertEqual(r.json()["name"], "Yangi nom")
            r = await client.post(f"/retail-admin/passkey/{pk}/rename", json={"name": "   "})
            self.assertEqual((r.status_code, self.code(r)), (400, "NAME_REQUIRED"))
            r = await client.post(f"/retail-admin/passkey/{pk}/delete", json={})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual((r.json()["rp_id"], r.json()["credential_id"]), (RP_ID, b64u(auth.cred_id)))
        self.assertEqual(await self.rows(), [])
        r, token, _ = await self.passkey_login(auth)                  # o'chirilgan passkey — kirib bo'lmaydi
        self.assertEqual((r.status_code, self.code(r)), (404, "NOT_REGISTERED"))
        self.assertFalse(token)

    async def test_old_session_must_confirm_password(self):
        from apps.user.jwt_handler import create_access_token

        # `iat` siz (eski) token — yaqinda kirilmagan sessiya
        token = create_access_token({"sub": str(self.users["shopadmin"]), "username": "shopadmin",
                                     "user_type": "ADMIN", "tid": self.tid})
        auth = SoftAuthenticator()
        async with self.http(cookies={"retail_admin_token": token}) as client:
            page = await client.get("/retail-admin/profile")
            self.assertEqual(page.status_code, 200)
            self.assertIn('id="pk-reauth"', page.text)
            self.assertNotIn('id="pk-reauth" hidden', page.text)        # parol maydoni ko'rinadi
            r = await client.post("/retail-admin/passkey/register/options", json={})
            self.assertEqual((r.status_code, self.code(r)), (403, "REAUTH_REQUIRED"))
            r = await client.post("/retail-admin/passkey/register/options", json={"password": "noto'g'ri"})
            self.assertEqual((r.status_code, self.code(r)), (403, "REAUTH_FAILED"))
            r = await client.post("/retail-admin/passkey/register/options", json={"password": self.password})
            self.assertEqual(r.status_code, 200, r.text)
            cred = auth.create(r.json()["publicKey"])
            r = await client.post("/retail-admin/passkey/register/verify", json={"credential": cred, "name": "X"})
            self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(await self.rows()), 1)
        # yangi kirgan sessiyada parol so'ralmaydi (`iat` yangi)
        async with self.http() as client:
            await self.password_login(client, "menejer")
            self.assertIn('id="pk-reauth" hidden', (await client.get("/retail-admin/profile")).text)
            r = await client.post("/retail-admin/passkey/register/options", json={})
            self.assertEqual(r.status_code, 200, r.text)

    async def test_registration_challenge_is_bound_to_its_owner(self):
        auth = SoftAuthenticator()
        async with self.http() as admin_client:
            await self.password_login(admin_client, "shopadmin")
            options = (await admin_client.post("/retail-admin/passkey/register/options", json={})).json()["publicKey"]
        cred = auth.create(options)
        async with self.http() as other:
            await self.password_login(other, "kassir")
            r = await other.post("/retail-admin/passkey/register/verify", json={"credential": cred, "name": "o'g'ri"})
            self.assertEqual((r.status_code, self.code(r)), (400, "CHALLENGE_EXPIRED"))
        self.assertEqual(await self.rows(), [])


if __name__ == "__main__":
    unittest.main()
