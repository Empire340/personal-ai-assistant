import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from personal_ai.assistant import Assistant
from personal_ai.auth import authenticated_user_id, user_id_from_response
from personal_ai.config import Config
from personal_ai.permissions import PermissionManager


class UserStorageIsolationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.db_path = Path(self.temp_dir.name) / "personal_ai.db"
        self.env_patch = patch.dict(
            os.environ,
            {"PA_DB_PATH": str(self.db_path), "PA_PROVIDER": "mock"},
        )
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

    def test_browser_accounts_use_distinct_storage_and_exports(self):
        alice = Assistant.from_env(user_id="11111111-1111-4111-8111-111111111111")
        bob = Assistant.from_env(user_id="22222222-2222-4222-8222-222222222222")
        self.addCleanup(alice.store.close)
        self.addCleanup(bob.store.close)

        alice.learn("My favorite color is violet")
        alice.store.add_message("user", "Alice's private message")
        alice.store.set_setting("personality", "warm")
        bob.learn("My favorite color is green")
        bob.store.add_message("user", "Bob's private message")

        self.assertNotEqual(alice.store.db_path, bob.store.db_path)
        self.assertEqual(alice.store.db_path.parent.name, "personal_ai.db.users")
        self.assertNotIn("11111111", str(alice.store.db_path))
        self.assertNotIn("22222222", str(bob.store.db_path))
        self.assertEqual([m.text for m in alice.store.list_memories()],
                         ["My favorite color is violet"])
        self.assertEqual([m.text for m in bob.store.list_memories()],
                         ["My favorite color is green"])
        self.assertEqual(alice.store.recent_messages()[0]["content"],
                         "Alice's private message")
        self.assertEqual(bob.store.recent_messages()[0]["content"],
                         "Bob's private message")
        self.assertEqual(alice.store.get_setting("personality"), "warm")
        self.assertIsNone(bob.store.get_setting("personality"))
        self.assertEqual(len(alice.store.learning_events()), 1)
        self.assertEqual(len(bob.store.learning_events()), 1)

        alice_permissions = PermissionManager(alice.store)
        bob_permissions = PermissionManager(bob.store)
        alice_permissions.add_rule(
            alice.user_id,
            {"action_pattern": "tool.voice_generate", "effect": "deny"},
        )
        self.assertEqual(len(alice_permissions.get_config(alice.user_id)["rules"]), 1)
        self.assertEqual(bob_permissions.get_config(bob.user_id)["rules"], [])
        self.assertEqual(alice.store.export_dict()["memories"][0]["text"],
                         "My favorite color is violet")
        self.assertEqual(bob.store.export_dict()["memories"][0]["text"],
                         "My favorite color is green")

        alice_backup = alice.store.backup_db(Path(self.temp_dir.name) / "alice-backups")
        backup_store = type(alice.store)(alice_backup)
        self.addCleanup(backup_store.close)
        self.assertEqual([m.text for m in backup_store.list_memories()],
                         ["My favorite color is violet"])
        self.assertNotIn("My favorite color is green",
                         [m.text for m in backup_store.list_memories()])

    def test_legacy_cli_database_is_not_reused_for_browser_accounts(self):
        legacy = Assistant.from_env()
        web_user = Assistant.from_env(user_id="33333333-3333-4333-8333-333333333333")
        self.addCleanup(legacy.store.close)
        self.addCleanup(web_user.store.close)

        legacy.learn("Legacy shared record")

        self.assertEqual([m.text for m in legacy.store.list_memories()],
                         ["Legacy shared record"])
        self.assertEqual(web_user.store.list_memories(), [])
        self.assertNotEqual(legacy.store.db_path, web_user.store.db_path)

    def test_user_path_requires_a_nonempty_identity(self):
        config = Config.from_env()
        with self.assertRaises(ValueError):
            config.db_path_for_user(" ")


class AuthenticationIdentityTests(unittest.TestCase):
    def test_supabase_id_must_be_a_uuid(self):
        res = {"user": {"id": "11111111-1111-4111-8111-111111111111"}}
        self.assertEqual(user_id_from_response(res), res["user"]["id"])
        self.assertEqual(user_id_from_response({"user": {"id": "attacker-chosen"}}), "")
        self.assertEqual(user_id_from_response({}), "")

    def test_session_identity_requires_token_or_verified_admin(self):
        user = {
            "id": "11111111-1111-4111-8111-111111111111",
            "token": "supabase-session-token",
        }
        self.assertEqual(authenticated_user_id(user), user["id"])
        self.assertEqual(authenticated_user_id({"id": user["id"]}), "")
        self.assertEqual(authenticated_user_id({"id": "local:owner@example.com"}), "")
        admin = {"id": "admin:owner@example.com"}
        self.assertEqual(authenticated_user_id(admin), "")
        self.assertEqual(authenticated_user_id(admin, admin_ok=True), admin["id"])


if __name__ == "__main__":
    unittest.main()
