"""Soxta server — backend o'rnida (K36).

Haqiqiy serverga chiqmaydi. `httpx.MockTransport` bilan ishlaydi, shuning uchun tarmoq ochilmaydi.
"""
from __future__ import annotations

import json

import httpx


class FakeServer:
    """Backend yo'llarining kichik nusxasi — faqat ko'prik ishlatadigan qismi."""

    def __init__(self) -> None:
        self.enrolled: dict | None = None
        self.linked: dict | None = None
        self.jobs: list[dict] = []
        self.acked: list[dict] = []
        self.events: list[dict] = []
        self.reported: list[dict] = []
        self.statuses: list[dict] = []
        self.photos: dict[int, bytes] = {}
        self.captures: dict[str, bytes] = {}
        self.commands: list[dict] = []
        self.uid_taken = False
        self.heartbeats = 0
        self.revoked = False
        self.want_pictures = False                # server hodisa suratini so'raydimi (sozlama)
        self.event_photos: dict[tuple[str, str], bytes] = {}
        self.photo_status = 200
        self.capture_error: dict | None = None      # `{"code", "message"}` — server rasmni rad etadi

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if self.revoked and path != "/api/v1/fitness/bridge/enroll":
            return httpx.Response(401, json={"error": {"code": "BRIDGE_REVOKED"}})
        method = request.method
        body = {}
        if request.content:
            try:
                body = json.loads(request.content)
            except ValueError:
                body = {}
        if path.endswith("/bridge/enroll"):
            if self.uid_taken:
                self.uid_taken = False
                return httpx.Response(409, json={"error": {"code": "BRIDGE_UID_TAKEN", "message": "band"}})
            self.enrolled = body
            return httpx.Response(200, json={"ok": True, "status": "PENDING"})
        if path.endswith("/bridge/heartbeat"):
            self.heartbeats += 1
            return httpx.Response(200, json={"ok": True})
        if path.endswith("/bridge/enroll/status"):
            if self.linked is None:
                return httpx.Response(200, json={"linked": False})
            return httpx.Response(200, json={"linked": True, **self.linked})
        if path.endswith("/bridge/status"):
            self.statuses.append(body)
            return httpx.Response(200, json={"ok": True})
        if path.endswith("/bridge/jobs") and method == "GET":
            jobs, self.jobs = self.jobs, []
            commands, self.commands = self.commands, []
            return httpx.Response(200, json={"jobs": jobs, "commands": commands})
        if path.endswith("/bridge/jobs/ack"):
            self.acked.extend(body.get("results") or [])
            return httpx.Response(200, json={"ok": True})
        if path.endswith("/bridge/terminals/report"):
            self.reported.append(body)
            return httpx.Response(200, json={"ok": True})
        if path.endswith("/bridge/events/photo"):
            if self.photo_status != 200:
                return httpx.Response(self.photo_status, json={"error": {"code": "PHOTO_UNAVAILABLE"}})
            key = (request.url.params.get("terminal"), request.url.params.get("serial_no"))
            self.event_photos[key] = request.content
            return httpx.Response(200, json={"ok": True})
        if path.endswith("/bridge/events"):
            accepted, pictures = [], []
            for item in body.get("events") or []:
                self.events.append(item)
                accepted.append(item.get("serial_no"))
                if self.want_pictures:
                    pictures.append({"terminal": item.get("terminal"), "serial_no": item.get("serial_no")})
            out = {"accepted": accepted}
            if pictures:
                out["pictures"] = pictures
            return httpx.Response(200, json=out)
        if "/bridge/photos/" in path:
            customer_id = int(path.rsplit("/", 1)[-1])
            jpeg = self.photos.get(customer_id)
            if jpeg is None:
                return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})
            return httpx.Response(200, content=jpeg, headers={"content-type": "image/jpeg"})
        if "/bridge/captures/" in path:
            if self.capture_error:
                return httpx.Response(400, json={"error": self.capture_error})
            request_id = path.rsplit("/", 1)[-1]
            self.captures[request_id] = request.content
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)
