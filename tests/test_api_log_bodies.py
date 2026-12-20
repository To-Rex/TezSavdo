"""API logi: chegaradan katta so'rov / javob tanasi tashlab yuborilmaydi — boshidagi sig'gan qismi saqlanadi
(xato javoblarida ham), mijoz va ilova esa tanani o'zgarmagan holda oladi. Bazasiz.

    uv run python -m unittest tests.test_api_log_bodies -v
"""
import json
import os
import time
import unittest
from unittest.mock import patch

LIMIT = 300


class ClipBodyUnitTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"API_LOG_BODY_LIMIT": str(LIMIT)})
        env.start()
        self.addCleanup(env.stop)

    def test_small_body_is_kept_whole_and_secrets_hidden(self):
        from apps.api_log import service

        out = service.clip_body(b'{"username": "ali", "password": "sir", "items": [{"token": "t1"}]}')
        self.assertEqual(json.loads(out), {"username": "ali", "password": "***", "items": [{"token": "***"}]})
        self.assertFalse(service.is_truncated(out))
        self.assertIsNone(service.clip_body(None))
        self.assertEqual(service.clip_body(b""), "")

    def test_big_body_keeps_its_head_with_the_full_size(self):
        from apps.api_log import service

        body = json.dumps({"items": ["x" * 40 for _ in range(100)]}).encode()
        out = service.clip_body(body)                                   # to'liq berilgan, chegaradan katta
        self.assertTrue(out.startswith('{"items": ["xxxx'))
        self.assertTrue(out.endswith(f"... [jami {len(body)} bayt, qisqartirildi — boshidagi qismi ko'rsatilgan]"))
        self.assertTrue(service.is_truncated(out))
        self.assertLess(len(out), LIMIT + 90)
        head = service.clip_body(body[:LIMIT], total=len(body))         # faqat boshi berilgan (middleware shunday beradi)
        self.assertTrue(head.startswith('{"items": ["xxxx'))
        self.assertIn(f"jami {len(body)} bayt", head)

    def test_secrets_are_hidden_in_a_cut_body_and_in_forms(self):
        from apps.api_log import service

        cut = b'{"username": "ali", "password": "juda-maxfiy", "token":"abc", "access_token": 12345, "note": "' + b"n" * 500
        out = service.clip_body(cut[:LIMIT], total=len(cut))
        self.assertNotIn("juda-maxfiy", out)
        self.assertNotIn("abc", out)
        self.assertNotIn("12345", out)
        self.assertIn('"password": "***"', out)
        self.assertIn('"username": "ali"', out)
        # qiymat kesilgan joyda tugasa ham (yopilmagan qo'shtirnoq) ko'rinmaydi
        out = service.clip_body(b'{"a": 1, "password": "yarim-maxf', total=5000)
        self.assertNotIn("yarim", out)
        # forma (kirish sahifasi): parol matnda qolmaydi
        out = service.clip_body(b"username=admin&password=Qwerty123&next=%2F")
        self.assertEqual(out, "username=admin&password=***&next=%2F")
        self.assertEqual(service.redact_text("token=abc"), "token=***")
        self.assertEqual(service.redact_text("mytoken=abc"), "mytoken=abc")          # boshqa maydon nomining bo'lagi emas

    def test_cut_in_the_middle_of_a_letter(self):
        from apps.api_log import service

        raw = "Ўзбекча матн ".encode() * 40
        out = service.clip_body(raw[:LIMIT + 1], total=len(raw))        # ikki baytli harfning yarmida kesilgan
        self.assertNotIn("�", out)
        self.assertTrue(out.startswith("Ўзбекча матн"))

    def test_summary_from_a_cut_response(self):
        from apps.api_log import service

        whole = json.dumps({"errors": ["narx (product 7): filial topilmadi", "ikkinchi"], "x": "y" * 2000}, ensure_ascii=False)
        self.assertEqual(service.summarize(200, whole), "2 ta xato: narx (product 7): filial topilmadi …")
        cut = service.clip_body(whole.encode()[:LIMIT], total=len(whole.encode()))
        self.assertEqual(service.summarize(200, cut), "xatolar bor: narx (product 7): filial topilmadi …")
        bad = json.dumps({"error": {"code": "X"}, "message": "Hujjat \"12\" topilmadi", "details": ["z" * 3000]}, ensure_ascii=False)
        cut = service.clip_body(bad.encode()[:LIMIT], total=len(bad.encode()))
        self.assertEqual(service.summarize(404, cut), 'Hujjat "12" topilmadi')
        self.assertIsNone(service.summarize(200, service.clip_body(b'{"items": [' + b"1," * 400, total=5000)))


class BodyNoteUnitTests(unittest.TestCase):
    """Tana logda yo'q bo'lsa sahifa «-» emas, SABABINI ko'rsatadi (egasining talabi 2026-12-05)."""

    def test_reasons(self):
        from apps.api_log.service import body_note, human_size

        self.assertIsNone(body_note({"request_body": '{"a":1}'}, "request"))
        self.assertIn("GET so'rovida tana bo'lmaydi", body_note({"method": "GET", "request_type": None}, "request"))
        self.assertIn("Fayl yuklash (multipart) · 2 MB",
                      body_note({"method": "POST", "request_type": "multipart/form-data; boundary=x",
                                 "request_size": 2 * 1024 * 1024}, "request"))
        self.assertIn("Excel fayl · 12 KB", body_note(
            {"status_code": 200, "response_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
             "response_size": "12288", "request_type": None}, "response"))
        self.assertIn("HTML sahifa", body_note({"status_code": 200, "response_type": "text/html; charset=utf-8",
                                                "response_size": "90000", "request_type": None}, "response"))
        self.assertIn("Bo'sh javob (204)", body_note({"status_code": 204, "response_type": None, "request_type": None},
                                                     "response"))
        self.assertIn("server xatosi", body_note({"error": "boom", "status_code": 500, "request_type": None}, "response"))
        self.assertIn("eski yozuv", body_note({"status_code": 200}, "response"))      # tur yozilmagan eski yozuv
        self.assertEqual((human_size(512), human_size(1536), human_size(None)), ("512 bayt", "1.5 KB", ""))

    def test_middleware_records_type_and_size_without_body(self):
        """Fayl (Excel) javobi yozilmaydi, lekin turi va hajmi qoladi — sahifa sababini ayta oladi."""
        from starlette.applications import Starlette
        from starlette.responses import Response
        from starlette.routing import Route
        from starlette.testclient import TestClient

        from apps.api_log import middleware, service

        async def xlsx(request):
            return Response(b"PK\x03\x04" + b"x" * 5000, media_type="application/vnd.ms-excel")

        app = Starlette(routes=[Route("/api/v1/x.xlsx", xlsx)])
        app.add_middleware(middleware.ApiLogMiddleware)
        pushed = []

        async def fake_push(entry):
            pushed.append(entry)

        with patch.object(service, "push", fake_push), patch.object(middleware, "spawn", lambda coro: __import__("asyncio").get_event_loop().create_task(coro)):
            TestClient(app).get("/api/v1/x.xlsx")
        self.assertEqual(len(pushed), 1)
        e = pushed[0]
        self.assertIsNone(e["response_body"])
        self.assertEqual(e["response_type"], "application/vnd.ms-excel")
        self.assertIn("Excel fayl", service.body_note(e, "response"))
        self.assertIn("GET so'rovida", service.body_note(e, "request"))


class ApiLogMiddlewareTests(unittest.TestCase):
    def setUp(self):
        from fastapi import FastAPI, Request
        from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
        from starlette.testclient import TestClient

        from apps.api_log import middleware, service

        env = patch.dict(os.environ, {"API_LOG_BODY_LIMIT": str(LIMIT), "API_LOG_ENABLED": "true"})
        env.start()
        self.addCleanup(env.stop)
        self.seen = []

        async def fake_push(entry):
            entry["summary"] = service.summarize(entry.get("status_code"), entry.get("response_body"), entry.get("error"))
            self.seen.append(entry)
        push = patch.object(service, "push", fake_push)
        push.start()
        self.addCleanup(push.stop)

        app = FastAPI()
        app.add_middleware(middleware.ApiLogMiddleware)

        @app.post("/echo")
        async def echo(body: dict):
            items = body.get("items", [])
            return {"processed": len(items), "last": items[-1] if items else None}

        @app.post("/big")
        async def big(body: dict):
            return {"errors": [f"xato {i}: {'e' * 30}" for i in range(int(body.get("n", 0)))], "tail": "OXIRI"}

        @app.post("/fail")
        async def fail(body: dict):
            return JSONResponse({"error": {"code": "BAD"}, "message": "Paket rad etildi", "details": ["d" * 50] * 40}, status_code=400)

        @app.get("/stream")
        async def stream():
            async def gen():
                for i in range(50):
                    yield json.dumps({"n": i, "pad": "p" * 20}) + "\n"
            return StreamingResponse(gen(), media_type="application/json")

        @app.get("/sse")
        async def sse():
            async def gen():
                for i in range(3):
                    yield f"data: {i}\n\n"
            return StreamingResponse(gen(), media_type="text/event-stream")

        @app.get("/page")
        async def page(big: int = 0):
            from fastapi.responses import HTMLResponse
            return HTMLResponse("<html><body>" + ("<p>qator</p>" * (200 if big else 2)) + "</body></html>")

        @app.post("/raw")
        async def raw(request: Request):
            data = await request.body()
            return PlainTextResponse(str(len(data)))

        @app.post("/boom")
        async def boom(body: dict):
            raise RuntimeError("ichki xato")

        self.client = TestClient(app, raise_server_exceptions=False)

    def last(self):
        for _ in range(100):
            if self.seen:
                return self.seen[-1]
            time.sleep(0.01)
        self.fail("log yozuvi kelmadi")

    def test_small_bodies_are_logged_whole_as_before(self):
        r = self.client.post("/echo", json={"items": [1, 2, 3], "password": "sir"})
        self.assertEqual(r.json(), {"processed": 3, "last": 3})
        e = self.last()
        self.assertEqual(json.loads(e["request_body"]), {"items": [1, 2, 3], "password": "***"})
        self.assertEqual(json.loads(e["response_body"]), {"processed": 3, "last": 3})
        self.assertEqual((e["status_code"], e["method"], e["path"]), (200, "POST", "/echo"))

    def test_big_request_keeps_its_head_and_reaches_the_app_untouched(self):
        payload = {"password": "sir", "entity_type": "PRODUCT", "items": [{"external_id": str(i), "name": "Tovar " + "n" * 30} for i in range(400)]}
        raw = json.dumps(payload).encode()
        self.assertGreater(len(raw), LIMIT * 10)
        r = self.client.post("/echo", content=raw, headers={"content-type": "application/json; charset=utf-8"})
        self.assertEqual(r.json()["processed"], 400)                     # ilova tanani to'liq oldi
        self.assertEqual(r.json()["last"]["external_id"], "399")
        e = self.last()
        body = e["request_body"]
        self.assertTrue(body.startswith('{"password": "***", "entity_type": "PRODUCT", "items": [{"external_id": "0"'))
        self.assertNotIn('"sir"', body)
        self.assertTrue(body.endswith(f"... [jami {len(raw)} bayt, qisqartirildi — boshidagi qismi ko'rsatilgan]"))
        self.assertLess(len(body), LIMIT + 90)
        self.assertEqual(json.loads(e["response_body"])["processed"], 400)   # kichik javob — to'liq

    def test_big_request_without_content_length(self):
        chunks = [b'{"items": [', b",".join(b'"%d"' % i for i in range(300)), b"]}"]
        r = self.client.post("/echo", content=iter(chunks), headers={"content-type": "application/json"})
        self.assertEqual(r.json(), {"processed": 300, "last": "299"})
        e = self.last()
        self.assertTrue(e["request_body"].startswith('{"items": ["0","1"'))
        self.assertIn(f"jami {sum(map(len, chunks))} bayt, qisqartirildi", e["request_body"])

    def test_big_response_keeps_its_head_and_reaches_the_client_untouched(self):
        r = self.client.post("/big", json={"n": 60})
        data = r.json()
        self.assertEqual((len(data["errors"]), data["tail"]), (60, "OXIRI"))      # mijoz javobni to'liq oldi
        self.assertEqual(int(r.headers["content-length"]), len(r.content))
        e = self.last()
        body = e["response_body"]
        self.assertTrue(body.startswith('{"errors":["xato 0: eeee'))
        self.assertTrue(body.endswith(f"... [jami {len(r.content)} bayt, qisqartirildi — boshidagi qismi ko'rsatilgan]"))
        self.assertNotIn("OXIRI", body)
        self.assertEqual(e["response_size"], str(len(r.content)))
        self.assertEqual(e["summary"], "xatolar bor: xato 0: " + "e" * 30 + " …")  # kesilgan javobdan ham xulosa
        self.assertEqual(e["status_code"], 200)

    def test_big_error_response_shows_the_message(self):
        r = self.client.post("/fail", json={})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(len(r.json()["details"]), 40)
        e = self.last()
        self.assertEqual(e["status_code"], 400)
        self.assertIn('"message":"Paket rad etildi"', e["response_body"])
        self.assertIn("qisqartirildi", e["response_body"])
        self.assertEqual(e["summary"], "Paket rad etildi")

    def test_stream_without_length_is_tapped_and_sse_is_left_alone(self):
        r = self.client.get("/stream")
        self.assertEqual(len(r.text.splitlines()), 50)
        e = self.last()
        self.assertTrue(e["response_body"].startswith('{"n": 0, "pad": "pppp'))
        self.assertIn(f"jami {len(r.content)} bayt", e["response_body"])
        self.assertEqual(e["response_size"], str(len(r.content)))
        self.seen.clear()
        r = self.client.get("/sse")
        self.assertEqual(r.text, "data: 0\n\ndata: 1\n\ndata: 2\n\n")
        e = self.last()
        self.assertIsNone(e["response_body"])                             # tugamaydigan oqim kuzatilmaydi

    def test_big_html_pages_are_not_tapped(self):
        r = self.client.get("/page?big=1")
        self.assertEqual(r.text.count("<p>qator</p>"), 200)
        self.assertIsNone(self.last()["response_body"])                   # admin sahifalari logni to'ldirmaydi
        self.seen.clear()
        self.client.get("/page")
        self.assertIn("<p>qator</p>", self.last()["response_body"])       # kichigi avvalgidek to'liq

    def test_files_and_binary_are_never_captured(self):
        blob = bytes(range(256)) * 20
        r = self.client.post("/raw", content=blob, headers={"content-type": "application/octet-stream"})
        self.assertEqual(r.text, str(len(blob)))
        self.assertIsNone(self.last()["request_body"])
        self.seen.clear()
        r = self.client.post("/raw", files={"file": ("a.bin", blob, "application/zip")})
        self.assertGreater(int(r.text), len(blob))
        self.assertIsNone(self.last()["request_body"])

    def test_exception_is_logged_with_the_request_head(self):
        raw = json.dumps({"items": ["q" * 20] * 100}).encode()
        r = self.client.post("/boom", content=raw, headers={"content-type": "application/json"})
        self.assertEqual(r.status_code, 500)
        e = self.last()
        self.assertEqual((e["status_code"], e["error"]), (500, "ichki xato"))
        self.assertTrue(e["request_body"].startswith('{"items": ["qqqq'))
        self.assertIn(f"jami {len(raw)} bayt", e["request_body"])
        self.assertEqual(e["summary"], "istisno: ichki xato")


class _FakeRedis:
    """Faqat API logi ishlatadigan buyruqlar (ro'yxat, kalit, pipeline) — tarmoqsiz."""

    def __init__(self):
        self.lists, self.keys = {}, {}

    def pipeline(self):
        outer, ops = self, []

        class Pipe:
            def __getattr__(self, name):
                return lambda *a, **k: ops.append((name, a, k))

            async def execute(self):
                for name, a, k in ops:
                    await getattr(outer, name)(*a, **k)
        return Pipe()

    async def lpush(self, key, value):
        self.lists.setdefault(key, []).insert(0, value)

    async def ltrim(self, key, start, end):
        self.lists[key] = self.lists.get(key, [])[start:end + 1]

    async def expire(self, key, ttl):
        pass

    async def set(self, key, value, ex=None):
        self.keys[key] = value

    async def get(self, key):
        return self.keys.get(key)

    async def lrange(self, key, start, end):
        return self.lists.get(key, [])[start:end + 1]

    async def delete(self, *keys):
        for k in keys:
            self.lists.pop(k, None)
            self.keys.pop(k, None)

    async def scan_iter(self, match="*", count=None):
        prefix = match.rstrip("*")
        for k in list(self.keys):
            if k.startswith(prefix):
                yield k


class EntryAfterRotationTests(unittest.IsolatedAsyncioTestCase):
    """«Ko'rish» ba'zan tanani ko'rsatmasdi (2026-12-05): band serverda halqa bufer aylanib, sahifadagi qatorning
    yozuvi chiqib ketardi. Endi tafsilot o'z kalitida — bufer aylansa ham ochiladi, «Tozalash» dan keyin yo'q."""

    async def asyncSetUp(self):
        from apps.api_log import service

        self.service = service
        env = patch.dict(os.environ, {"API_LOG_MAX": "50", "API_LOG_ENABLED": "true"})
        env.start()
        self.addCleanup(env.stop)
        saved = (service._redis_ok, service._redis_retry_at, list(service._MEMORY), service._DETAILS)
        service._MEMORY.clear()
        service._DETAILS = None

        def restore():
            service._MEMORY.clear()
            service._MEMORY.extend(saved[2])
            service._redis_ok, service._redis_retry_at, service._DETAILS = saved[0], saved[1], saved[3]
        self.addCleanup(restore)

    async def rotate(self):
        await self.service.push({"method": "POST", "path": "/api/v1/sync/pos", "status_code": 200,
                                 "request_body": '{"birinchi": true}', "response_body": '{"ok": true}'})
        first = (await self.service.fetch(1))[0]["id"]
        for i in range(120):                                    # bufer (50) ikki martadan ko'p aylanadi
            await self.service.push({"method": "GET", "path": f"/api/v1/x/{i}", "status_code": 200})
        self.assertNotIn(first, [r["id"] for r in await self.service.fetch(500)])
        return first

    async def test_without_redis(self):
        self.service._redis_ok, self.service._redis_retry_at = False, time.time() + 3600
        first = await self.rotate()
        entry = await self.service.get_entry(first)
        self.assertEqual(entry["request_body"], '{"birinchi": true}')
        await self.service.clear()
        self.assertIsNone(await self.service.get_entry(first))

    async def test_with_redis(self):
        fake = _FakeRedis()

        async def get_redis():
            return fake
        with patch.object(self.service, "get_redis", get_redis):
            self.service._redis_ok = True
            first = await self.rotate()
            self.assertEqual(len(fake.lists[self.service.LOG_KEY]), 50)
            entry = await self.service.get_entry(first)
            self.assertEqual(entry["response_body"], '{"ok": true}')
            self.assertIn(self.service.DETAIL_PREFIX + first, fake.keys)
            await self.service.clear()
            self.assertIsNone(await self.service.get_entry(first))
            self.assertEqual([k for k in fake.keys if k.startswith(self.service.DETAIL_PREFIX)], [])

    def test_detail_ttl_is_short_and_bounded(self):
        self.assertEqual(self.service.detail_ttl(), 1800)
        with patch.dict(os.environ, {"API_LOG_DETAIL_TTL": "5"}):
            self.assertEqual(self.service.detail_ttl(), 300)
        with patch.dict(os.environ, {"API_LOG_DETAIL_TTL": "999999999", "API_LOG_TTL": "7200"}):
            self.assertEqual(self.service.detail_ttl(), 7200)


TEST_POSTGRES_URL = os.environ.get("MXS_TEST_POSTGRES_URL")
if TEST_POSTGRES_URL:
    from tests import test_customer_payments_page as M   # klass nomi modulga olinmaydi — ota testlar bu yerda qayta yurmasin

    class ApiLogsPageTests(M.CustomerPaymentsPageTests):
        """«API loglari» sahifasi: ro'yxat tanalarni olib yurmaydi, «Ko'rish» ularni alohida yuklaydi."""

        async def test_list_is_light_and_details_come_on_demand(self):
            from apps.api_log import service
            from apps.retail_admin import di
            from apps.retail_admin.routes import api_log_entry, api_logs_page
            from apps.user.models import User, UserType

            root = User(id=900, username="root", email="r@c.uz", password="x", user_type=UserType.SUPERADMIN)
            di._current_section.set("api-logs")
            big = json.dumps({"items": ["MAXSUS-TANA-%d" % i for i in range(5000)]}).encode()
            saved = (service._redis_ok, service._redis_retry_at, list(service._MEMORY))
            service._MEMORY.clear()
            service._redis_ok, service._redis_retry_at = False, time.time() + 3600     # Redis'siz — xotiradagi bufer
            try:
                with patch.dict(os.environ, {"API_LOG_BODY_LIMIT": "65536"}):
                    await service.push({"direction": "in", "method": "POST", "path": "/api/v1/sync/from-1c", "status_code": 200,
                                        "duration_ms": 34.7, "source": "1c", "headers": {"content-length": str(len(big))},
                                        "request_body": service.clip_body(big[:65536], total=len(big)),
                                        "response_body": service.clip_body(b'{"processed": 5000, "errors": []}')})
                    entry_id = service._MEMORY[0]["id"]
                    html = (await api_logs_page(M.req("/retail-admin/api-logs"), user=root)).body.decode()
                    self.assertIn("/api/v1/sync/from-1c", html)
                    self.assertIn(f'data-id="{entry_id}"', html)
                    self.assertNotIn("MAXSUS-TANA", html)                             # 64 KB tana ro'yxatda yo'q
                    self.assertNotIn("data-reqbody", html)
                    self.assertLess(len(html), 260_000)        # panel + dizayn uslublari; 64 KB tana qo'shilsa oshib ketadi
                    self.assertIn("/retail-admin/api-logs/entry/", html)
                    # usul Postman'dagidek rangli belgi, filtr — usul tugmalari (sonlari bilan)
                    self.assertIn('class="al-m m-post"', html)
                    self.assertIn('class="al-mbar"', html)
                    self.assertIn("method=POST", html)
                    self.assertNotIn('<select name="method"', html)
                    # «Jonli» rejim: faqat qatorlar (JSON), tanalarsiz; statistika bilan
                    live = json.loads((await api_logs_page(M.req("/retail-admin/api-logs", "part=rows"), user=root)).body)
                    self.assertIn("/api/v1/sync/from-1c", live["html"])
                    self.assertNotIn("MAXSUS-TANA", live["html"])
                    self.assertEqual(live["stats"]["count"], 1)

                    data = json.loads((await api_log_entry(entry_id, user=root)).body)
                    self.assertTrue(data["request_body"].startswith('{"items": ["MAXSUS-TANA-0"'))
                    self.assertIn(f"jami {len(big)} bayt, qisqartirildi", data["request_body"])
                    self.assertEqual((data["request_truncated"], data["response_truncated"]), (True, False))
                    self.assertEqual(json.loads(data["response_body"]), {"processed": 5000, "errors": []})
                    self.assertEqual((await api_log_entry("yoq-bunday", user=root)).status_code, 404)
                    self.assertEqual((await api_log_entry(entry_id, user=self.adm)).status_code, 403)   # faqat SUPERADMIN
            finally:
                service._MEMORY.clear()
                service._MEMORY.extend(saved[2])
                service._redis_ok, service._redis_retry_at = saved[0], saved[1]

    for _name in [n for n in dir(M.CustomerPaymentsPageTests) if n.startswith("test_")]:
        setattr(ApiLogsPageTests, _name, None)


if __name__ == "__main__":
    unittest.main()
