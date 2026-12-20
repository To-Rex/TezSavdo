"""AppStore API'lari olib tashlangani va MinIO/util modullari mustaqil ishlashini tekshiruvchi testlar."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent


class AppStoreRemovedTests(unittest.TestCase):
    def test_no_appstore_directory_or_routes(self):
        self.assertFalse((ROOT / "apps" / "app_store").exists())
        with patch.dict(
            os.environ,
            {
                "CONTROL_DATABASE_URL": os.environ.get(
                    "CONTROL_DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x"
                ),
            },
        ):
            import app as main_app

        paths = [getattr(r, "path", "") for r in main_app.app.routes]
        self.assertFalse(any(p.startswith("/appstore") for p in paths), paths)
        self.assertNotIn("/appstore/", main_app._NO_GZIP_PREFIXES)

    def test_no_appstore_in_api_docs_or_robots(self):
        from apps import landing_seo
        from apps.retail_admin import api_docs

        section_keys = [key for key, _title, _tags in api_docs.SECTIONS]
        self.assertNotIn("appstore", section_keys)
        self.assertNotIn("GET /appstore/health", api_docs.NOTES)
        self.assertNotIn("/appstore", landing_seo.ROBOTS_RULES)

    def test_shared_modules_import_and_json_db_works(self):
        from config import minio as minio_cfg
        from services import minio_storage
        from utils.json_db import JsonDB
        from utils.response import success_response

        self.assertTrue(minio_cfg.MINIO_BUCKET)
        for fn in (
            "upload_bytes",
            "delete_file",
            "get_object",
            "stream_object",
            "get_object_stat",
            "file_exists",
            "move_object",
            "presigned_get_url",
            "list_keys",
        ):
            self.assertTrue(callable(getattr(minio_storage, fn)))

        self.assertEqual(
            success_response([1, 2], message="ok"),
            {"success": True, "data": [1, 2], "message": "ok"},
        )

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "items.json"
            self.assertEqual(JsonDB.read(path), [])
            JsonDB.write(path, [{"id": 1, "name": "test"}])
            self.assertEqual(JsonDB.read(path), [{"id": 1, "name": "test"}])

    def test_activity_service_uses_shared_utils(self):
        from apps.activity.routes import get_activities
        from apps.activity.services import activity_service

        with tempfile.TemporaryDirectory() as tmp:
            tmp_json = Path(tmp) / "activities.json"
            with patch.object(activity_service, "ACTIVITIES_JSON", tmp_json):
                activity_service.ActivityService.log("test_action", {"uz": "Salom", "ru": "Привет", "en": "Hello"})
                res = get_activities(lang="uz")
                self.assertTrue(res["success"])
                self.assertEqual(len(res["data"]), 1)
                self.assertEqual(res["data"][0]["message"], "Salom")
                activity_service.ActivityService.clear()
                self.assertEqual(get_activities(lang="uz")["data"], [])
