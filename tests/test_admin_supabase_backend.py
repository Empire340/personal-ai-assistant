"""Verified admin uses Supabase in supabase mode; no silent SQLite fallback."""
import base64
import json
import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "api"))

import core  # noqa: E402
from personal_ai.assistant import Assistant  # noqa: E402
from personal_ai.supabase_permissions import SupabasePermissionManager  # noqa: E402
from personal_ai.supabase_store import SupabaseStore  # noqa: E402

ADMIN_ID = str(uuid.uuid4())


def jwt_for(uid):
    payload = base64.urlsafe_b64encode(
        json.dumps({"sub": uid}).encode()).decode().rstrip("=")
    return f"header.{payload}.signature"


class AdminSupabaseBackendTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp.name) / "must-not-be-created.db"
        self.env = mock.patch.dict(os.environ, {
            "PA_PROVIDER": "mock",
            "PA_STORE_BACKEND": "supabase",
            "PA_DB_PATH": str(self.db_path),
            "SUPABASE_URL": "https://staging.example.supabase.co",
            "SUPABASE_ANON_KEY": "public-test-key",
            "ADMIN_EMAIL": "owner@example.com",
        })
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def assert_no_sqlite_created(self):
        self.assertFalse(self.db_path.exists())
        self.assertFalse(Path(str(self.db_path) + ".users").exists())

    def test_verified_admin_api_assistant_is_supabase(self):
        user = {"id": ADMIN_ID, "email": "owner@example.com"}
        self.assertEqual(core.require_admin(user), ADMIN_ID)
        with mock.patch.object(core.SupabaseStore, "get_setting",
                               return_value=None):
            assistant = core.assistant_for(ADMIN_ID, token=jwt_for(ADMIN_ID))
        self.assertIsInstance(assistant.store, SupabaseStore)
        self.assertIsInstance(assistant.permissions, SupabasePermissionManager)
        self.assertEqual(assistant.store.user_id, ADMIN_ID)
        assistant.store.close()
        self.assert_no_sqlite_created()

    def test_verified_admin_from_env_is_supabase(self):
        session = {"id": ADMIN_ID, "token": jwt_for(ADMIN_ID),
                   "email": "owner@example.com"}
        assistant = Assistant.from_env(user_id=ADMIN_ID, session=session)
        self.assertIsInstance(assistant.store, SupabaseStore)
        self.assertIsInstance(assistant.permissions, SupabasePermissionManager)
        assistant.store.close()
        self.assert_no_sqlite_created()

    def test_separate_admin_password_identity_fails_no_fallback(self):
        with self.assertRaisesRegex(ValueError, "SQLite fallback is disabled"):
            Assistant.from_env(user_id="admin:owner@example.com",
                               session={"id": "admin:owner@example.com"})
        self.assert_no_sqlite_created()

    def test_supabase_mode_without_session_fails_no_fallback(self):
        with self.assertRaisesRegex(ValueError, "verified Supabase"):
            Assistant.from_env()
        self.assert_no_sqlite_created()

    def test_backend_evidence_admin_supabase(self):
        result = core.backend_evidence()
        self.assertEqual(result["admin_store_backend"], "supabase")
        self.assertEqual(result["admin_permissions_backend"], "supabase")
        self.assertFalse(result["sqlite_fallback_on_supabase_error"])
        self.assertFalse(result["sqlite_is_active_fallback"])


if __name__ == "__main__":
    unittest.main()
