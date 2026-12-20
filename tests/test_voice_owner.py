"""Ovoz egasi (speaker verification): boshqa ovozlar e'tiborga olinmaydi.

Model o'rnatilmagan muhitda ham ishlaydi: sof matematika + marshrutlar soxta embedding bilan tekshiriladi.
Haqiqiy ECAPA ONNX modeli `VOICE_SPEAKER_MODEL` berilganda qo'shimcha tekshiriladi (ixtiyoriy).
"""
import asyncio
import io
import json
import os
import pathlib
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import UploadFile

ROOT = pathlib.Path(__file__).resolve().parents[1]


class _Result:
    def __init__(self, row):
        self.row = row

    def scalar_one_or_none(self):
        return self.row


class FakeSession:
    def __init__(self, row=None):
        self.row = row
        self.added = []
        self.deleted = []
        self.commits = 0

    async def execute(self, stmt):
        return _Result(self.row)

    def add(self, row):
        self.row = row
        self.added.append(row)

    async def commit(self):
        self.commits += 1

    async def refresh(self, row):
        row.updated_at = row.updated_at or None

    async def delete(self, row):
        self.deleted.append(row)
        self.row = None


def _wav_bytes(seconds=1.0, rate=16000, freq=220.0):
    import math
    import struct
    n = int(seconds * rate)
    pcm = b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * freq * i / rate))) for i in range(n))
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
            + b"data" + struct.pack("<I", len(pcm)) + pcm)


class SpeakerMathTests(unittest.TestCase):
    def test_cosine_thresholds_and_unavailable(self):
        from apps.voice_control import speaker
        a = [1.0, 0.0, 0.0]
        self.assertAlmostEqual(speaker.cosine(a, a), 1.0, places=5)
        self.assertAlmostEqual(speaker.cosine(a, [0.0, 1.0, 0.0]), 0.0, places=5)
        self.assertLess(speaker.threshold_for(0.4), speaker.threshold_for(1.0))
        self.assertLessEqual(speaker.threshold_for(1.0), speaker.threshold_for(2.0))
        with patch.dict(os.environ, {"VOICE_SPEAKER_MODEL": "/nonexistent/speaker.onnx"}):
            self.assertFalse(speaker.available())
            self.assertEqual(speaker.status()["available"], False)

    def test_trim_refuses_silence(self):
        from apps.voice_control import speaker
        import numpy as np
        with self.assertRaises(speaker.SpeakerRefused):
            speaker._trim(np.zeros(16000, dtype=np.float32))
        with self.assertRaises(speaker.SpeakerRefused):
            speaker._trim(np.full(800, 0.5, dtype=np.float32))  # juda qisqa
        x = np.zeros(32000, dtype=np.float32)
        x[12000:22000] = 0.2
        trimmed = speaker._trim(x)
        self.assertGreaterEqual(len(trimmed), 16000 * speaker.MIN_EMBED_SECONDS)

    @unittest.skipUnless(os.environ.get("VOICE_SPEAKER_MODEL") and os.path.isfile(os.environ.get("VOICE_SPEAKER_MODEL", "")),
                         "VOICE_SPEAKER_MODEL berilmagan")
    def test_real_model_embeds_wav(self):
        from apps.voice_control import speaker
        e, seconds = speaker.embedding_from_wav(_wav_bytes(1.0))
        self.assertEqual(len(e), speaker.EMBED_DIM)
        self.assertAlmostEqual(sum(v * v for v in e), 1.0, places=3)
        self.assertGreater(seconds, 0.5)


class VoiceOwnerRouteTests(unittest.TestCase):
    def setUp(self):
        self.user = SimpleNamespace(id=7)

    def test_owner_status_enroll_verify_auto_enroll_delete(self):
        from apps.voice_control import routes, speaker

        raw = _wav_bytes()
        good = [1.0, 0.0, 0.0]
        other = [0.0, 1.0, 0.0]
        session = FakeSession()

        async def fake_embed(data, *, min_seconds=0.16):
            return (good, 2.0) if data == raw else (other, 2.0)

        with patch.object(speaker, "available", return_value=True), \
             patch.object(speaker, "embedding_from_wav_async", new=fake_embed):
            r = asyncio.run(routes.voice_owner_get(session=session, user=self.user))
            self.assertEqual(json.loads(r.body)["enrolled"], False)

            up = UploadFile(filename="owner.wav", file=io.BytesIO(raw))
            r = asyncio.run(routes.voice_owner_enroll(file=up, session=session, user=self.user))
            data = json.loads(r.body)
            self.assertEqual((r.status_code, data["enrolled"], data["samples"]), (200, True, 1))
            self.assertEqual(session.row.owner_key, "u:7")
            self.assertEqual(session.row.embedding, good)

            up = UploadFile(filename="same.wav", file=io.BytesIO(raw))
            r = asyncio.run(routes.voice_verify(file=up, session=session, user=self.user))
            data = json.loads(r.body)
            self.assertEqual((data["match"], data["enrolled"], data["auto_enrolled"]), (True, True, False))
            self.assertGreater(data["score"], 0.9)

            up = UploadFile(filename="other.wav", file=io.BytesIO(b"other"))
            r = asyncio.run(routes.voice_verify(file=up, session=session, user=self.user))
            data = json.loads(r.body)
            self.assertEqual((data["match"], data["enrolled"]), (False, True))
            self.assertLess(data["score"], 0.2)

            r = asyncio.run(routes.voice_owner_delete(session=session, user=self.user))
            self.assertEqual(json.loads(r.body)["enrolled"], False)
            self.assertEqual(len(session.deleted), 1)

    def test_verify_never_auto_enrolls_first_speaker(self):
        from apps.voice_control import routes, speaker

        emb = [1.0, 0.0, 0.0]

        async def fake_embed(data, *, min_seconds=0.16):
            return emb, (1.2 if data == b"long" else 0.4)

        with patch.object(speaker, "available", return_value=True), \
             patch.object(speaker, "embedding_from_wav_async", new=fake_embed):
            for raw in (b"short", b"long"):
                session = FakeSession()
                up = UploadFile(filename="x.wav", file=io.BytesIO(raw))
                data = json.loads(asyncio.run(routes.voice_verify(file=up, session=session, user=self.user)).body)
                self.assertEqual((data["match"], data["enrolled"], data["auto_enrolled"]), (True, False, False))
                self.assertEqual(session.added, [])
                self.assertEqual(session.commits, 0)

    def test_verify_and_stop_fail_open_without_model(self):
        from apps.voice_control import routes, speaker
        with patch.object(speaker, "available", return_value=False):
            up = UploadFile(filename="x.wav", file=io.BytesIO(b"x"))
            data = json.loads(asyncio.run(routes.voice_verify(file=up, session=FakeSession(), user=self.user)).body)
            self.assertEqual((data["match"], data["available"]), (True, False))

    def test_superadmin_owner_key_does_not_collide_with_tenant_user(self):
        from apps.voice_control.routes import _owner_key
        tenant = SimpleNamespace(id=1)
        central = SimpleNamespace(id=1, _control_row=object())
        self.assertEqual(_owner_key(tenant), "u:1")
        self.assertEqual(_owner_key(central), "c:1")
        self.assertNotEqual(_owner_key(tenant), _owner_key(central))

    def test_owner_markup_is_present(self):
        html = (ROOT / "templates/retail_admin/_voice_control.html").read_text()
        for needle in ('id="vc-owner-box"', 'id="vc-owner-state"', 'id="vc-owner-train"',
                       'id="vc-owner-reset"', "Boshqa ovozlar e’tiborga olinmaydi",
                       '"/retail-admin/voice/owner"', '"/retail-admin/voice/verify"'):
            self.assertIn(needle, html, needle)

    def test_ai_page_has_owner_training_dialog(self):
        html = (ROOT / "templates/retail_admin/ai.html").read_text()
        for needle in ('id="aic-owner-btn"', 'id="aic-owner-dlg"', 'id="aic-owner-status"',
                       'id="aic-owner-text"', 'id="aic-owner-rec"', 'id="aic-owner-reset"',
                       "Ovozimni o‘qitish", "Assalomu alaykum. Men o‘z ovozimni tizimga tanitmoqdaman",
                       "/retail-admin/voice/owner", "/enroll"):
            self.assertIn(needle, html, needle)
        self.assertIn("ownStart", html)
        self.assertIn("ownStopped", html)
        self.assertIn("ownerVerify", html)
        self.assertIn("/retail-admin/voice/verify", html)


if __name__ == "__main__":
    unittest.main()
