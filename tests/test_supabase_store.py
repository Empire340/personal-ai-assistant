import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from personal_ai.assistant import Assistant
from personal_ai.config import Config
from personal_ai.supabase_store import SupabaseStore, SupabaseStoreError


USER_ID = "11111111-1111-4111-8111-111111111111"


def jwt_for(user_id=USER_ID):
    payload = base64.urlsafe_b64encode(json.dumps({"sub": user_id}).encode()).decode().rstrip("=")
    return f"header.{payload}.signature"


def memory_row():
    return {
        "id": 27,
        "text": "My favorite color is blue",
        "kind": "fact",
        "status": "active",
        "confidence": 0.8,
        "source": "owner",
        "subject": "favorite_color",
        "value": "blue",
        "conflict_with_id": None,
        "supersedes_id": None,
        "created_at": "2026-12-29T12:00:00+00:00",
        "updated_at": "2026-12-29T12:00:00+00:00",
    }


class SupabaseStoreTests(unittest.TestCase):
    def make_store(self, user_id=USER_ID):
        return SupabaseStore({"id": user_id, "token": jwt_for(user_id)},
                             url="https://staging.example.supabase.co",
                             anon_key="public-test-key")

    def test_store_binds_signed_in_identity_and_rejects_mismatch(self):
        self.assertEqual(self.make_store().user_id, USER_ID)
        with self.assertRaises(SupabaseStoreError):
            SupabaseStore({"id": USER_ID, "token": jwt_for("22222222-2222-4222-8222-222222222222")},
                          url="https://staging.example.supabase.co", anon_key="public-test-key")

    def test_memory_insert_is_scoped_to_session_user(self):
        store = self.make_store()
        with patch.object(store, "_request", side_effect=[[memory_row()], []]) as request:
            memory = store.add_memory("My favorite color is blue", subject="favorite_color", value="blue")
        self.assertEqual(memory.id, 27)
        first_call = request.call_args_list[0]
        self.assertEqual(first_call.args, ("POST", "memories"))
        self.assertEqual(first_call.kwargs["body"]["user_id"], USER_ID)
        self.assertEqual(request.call_args_list[1].kwargs["body"]["user_id"], USER_ID)

    def test_reads_include_user_filter_in_addition_to_jwt_rls(self):
        store = self.make_store()
        with patch.object(store, "_request", return_value=[]) as request:
            self.assertEqual(store.list_memories("active"), [])
        query = request.call_args.kwargs["query"]
        self.assertEqual(query["user_id"], f"eq.{USER_ID}")
        self.assertEqual(query["status"], "eq.active")

    def test_sqlite_remains_default_and_browser_user_store_stays_separate(self):
        with tempfile.TemporaryDirectory() as temp_dir, patch.dict(
                os.environ, {"PA_DB_PATH": str(Path(temp_dir) / "personal_ai.db")}, clear=False):
            os.environ.pop("PA_STORE_BACKEND", None)
            config = Config.from_env()
            self.assertEqual(config.store_backend, "sqlite")
            assistant = Assistant.from_env(user_id=USER_ID)
            self.assertNotEqual(assistant.store.db_path, config.db_path)
            assistant.store.close()


if __name__ == "__main__":
    unittest.main()
