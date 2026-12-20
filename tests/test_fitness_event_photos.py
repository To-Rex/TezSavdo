"""Terminal hodisasi surati — sof qoidalar (bazasiz). `apps/fitness/event_photos.py`.

  * rejim: 0 — olinmaydi, 1 — faqat notanish va rad etilgan (STANDART), 2 — barcha o'tishlar ham;
  * surat qayta kodlanadi — EXIF (joy, qurilma) va boshqa metama'lumot saqlanmaydi, o'lcham chegaralanadi;
  * ro'yxat uchun kichik nusxa; o'chirishda ikkalasi ham ketadi.
"""
from __future__ import annotations

import io
import unittest

from apps.fitness import event_photos as ep
from apps.fitness import settings as fs
from apps.fitness.photos import PhotoError
from apps.product.images import MemoryImageStore


def jpeg_with_exif(size=(1600, 1200)) -> bytes:
    from PIL import Image

    image = Image.effect_noise(size, 30).convert("RGB")
    exif = Image.Exif()
    exif[0x010F] = "MAXFIY-QURILMA"          # Make
    buf = io.BytesIO()
    image.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


class ModeTests(unittest.TestCase):
    def test_default_is_strangers_and_denied_only(self):
        mode = fs.normalize({})["event_photo_mode"]
        self.assertEqual(mode, ep.MODE_DENIED)
        self.assertTrue(ep.wanted(mode, "STRANGER"))
        self.assertTrue(ep.wanted(mode, "FACE_DENIED"))
        self.assertFalse(ep.wanted(mode, "FACE_OK"))
        self.assertFalse(ep.wanted(mode, "CARD_OK"))

    def test_all_and_off(self):
        self.assertTrue(ep.wanted(ep.MODE_ALL, "FACE_OK") and ep.wanted(ep.MODE_ALL, "STRANGER"))
        self.assertFalse(ep.wanted(ep.MODE_ALL, "UNKNOWN"))
        self.assertFalse(any(ep.wanted(ep.MODE_OFF, k) for k in ("STRANGER", "FACE_DENIED", "FACE_OK")))

    def test_settings_limits(self):
        self.assertEqual(fs.normalize({})["event_photo_days"], 30)
        self.assertEqual(fs.validate({"event_photo_mode": 3}), "invalid_setting")
        self.assertEqual(fs.validate({"event_photo_days": 0}), "invalid_setting")
        self.assertIsNone(fs.validate({"event_photo_mode": 2, "event_photo_days": 365}))
        self.assertNotIn("event_photo_mode", fs.from_dict({}).__dict__)      # biznes-qoida emas


class StorageTests(unittest.TestCase):
    def test_picture_is_reencoded_without_metadata_and_resized(self):
        from PIL import Image

        out = ep.to_jpeg(jpeg_with_exif())
        image = Image.open(io.BytesIO(out))
        self.assertEqual(image.format, "JPEG")
        self.assertLessEqual(max(image.size), ep.MAX_SIDE)
        self.assertNotIn(b"MAXFIY-QURILMA", out)
        self.assertFalse(image.getexif())

    def test_save_load_and_remove_both_sizes(self):
        store = MemoryImageStore()
        key = ep.save(store, tenant_id=7, event_id=42, raw=jpeg_with_exif())
        self.assertEqual(key, "fitness/7/events/42.jpg")
        self.assertEqual(set(store.objects), {key, "fitness/7/events/42-t.jpg"})
        big, small = ep.load(store, key), ep.load(store, key, thumb=True)
        self.assertLess(len(small), len(big))
        ep.remove(store, key)
        self.assertEqual(store.objects, {})
        self.assertIsNone(ep.load(store, key))
        ep.remove(store, key)                         # ikkinchi marta — xato emas

    def test_bad_input_is_refused(self):
        for raw in (b"", b"surat emas", b"\xff" * (ep.MAX_UPLOAD + 1)):
            with self.assertRaises(PhotoError):
                ep.to_jpeg(raw)


if __name__ == "__main__":
    unittest.main()
