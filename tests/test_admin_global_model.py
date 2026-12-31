"""Global admin model selection: all users, exact lock or Automatic."""
import os
import sys
import tempfile
import unittest
import uuid
from dataclasses import replace
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "api"))

import core  # noqa: E402
from personal_ai.config import Config  # noqa: E402
from personal_ai.providers import ChainProvider, GeminiProvider, get_provider  # noqa: E402
from personal_ai.supabase_store import SupabaseStoreError  # noqa: E402

ADMIN = {"id": str(uuid.uuid4()), "email": "muskbillboard@gmail.com"}
OTHER = {"id": str(uuid.uuid4()), "email": "someone@example.com"}


class GlobalModelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "PA_PROVIDER": "mock",
            "PA_STORE_BACKEND": "sqlite",
            "PA_DB_PATH": str(Path(self.tmp.name) / "personal_ai.db"),
            "SUPABASE_URL": "", "SUPABASE_ANON_KEY": "",
            "GEMINI_API_KEY": "test-gemini",
            "CLOUDFLARE_ACCOUNT_ID": "test-account",
            "CLOUDFLARE_API_TOKEN": "test-cloudflare",
        })
        self.env.start()
        for key in ("GROQ_API_KEY", "OPENROUTER_API_KEY", "ADMIN_EMAIL"):
            os.environ.pop(key, None)
        self.admin = dict(ADMIN, id=str(uuid.uuid4()))
        self.other = dict(OTHER, id=str(uuid.uuid4()))

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_catalog_validation_and_legacy_normalize(self):
        for value in ("", "automatic", "gemini-3.8-flash",
                      "cloudflare:@cf/google/gemma-4-26b-a4b-it"):
            result = core.admin_update_config(
                self.admin, {"intelligence": {"model": value}}, partial=True)
            self.assertIn(result["global_model"],
                          {item["value"] for item in core.ADMIN_MODEL_CATALOG})
        with self.assertRaises(core.ApiError) as ctx:
            core.admin_update_config(
                self.admin, {"intelligence": {"model": "openai:gpt-5"}},
                partial=True)
        self.assertEqual(ctx.exception.status, 422)

    def test_particular_model_locks_every_user_no_fallback(self):
        payload = core.admin_update_config(
            self.admin,
            {"intelligence": {"model": "gemini:gemini-3.8-flash"}},
            partial=True)
        self.assertEqual(payload["global_model"], "gemini:gemini-3.8-flash")
        self.assertTrue(payload["global_model_locked"])
        self.assertEqual(payload["global_model_scope"], "all_users")
        self.assertTrue(payload["global_model_saved"])

        other = core.assistant_for(self.other["id"])
        try:
            self.assertEqual(other.config.model_selection,
                             "gemini:gemini-3.8-flash")
            self.assertEqual(other.config.model, "gemini-3.8-flash")
            self.assertTrue(other.config.model_locked)
        finally:
            other.store.close()

        # Exact Gemini lock is a single provider, never the chain.
        locked = replace(Config.from_env(), provider="gemini",
                         model="gemini-3.8-flash",
                         api_key_env="GEMINI_API_KEY",
                         model_selection="gemini:gemini-3.8-flash",
                         model_locked=True)
        provider = get_provider(locked)
        self.assertIsInstance(provider, GeminiProvider)
        self.assertNotIsInstance(provider, ChainProvider)

    def test_automatic_chain_for_every_user(self):
        core.admin_update_config(
            self.admin,
            {"intelligence": {"model": "groq:openai/gpt-oss-20b"}},
            partial=True)
        payload = core.admin_update_config(
            self.admin, {"intelligence": {"model": "automatic"}},
            partial=True)
        self.assertFalse(payload["global_model_locked"])
        other = core.assistant_for(self.other["id"])
        try:
            self.assertEqual(other.config.model_selection, "automatic")
            self.assertFalse(other.config.model_locked)
            self.assertEqual(other.config.model, "gemini-3.5-flash-lite")
        finally:
            other.store.close()
        automatic = replace(Config.from_env(), provider="gemini",
                            model="gemini-3.5-flash-lite",
                            api_key_env="GEMINI_API_KEY",
                            model_selection="automatic", model_locked=False)
        self.assertIsInstance(get_provider(automatic), ChainProvider)

    def test_apply_specific_provider_and_key_env(self):
        class FakeStore:
            def get_setting(self, key, default=None):
                return None
        base = replace(Config.from_env(), provider="gemini",
                       store_backend="sqlite")
        with mock.patch.object(core, "_global_model_state", return_value={
                "value": "cloudflare:@cf/google/gemma-4-26b-a4b-it"}):
            applied = core._apply_stored_config(FakeStore(), base)
        self.assertEqual(applied.provider, "cloudflare")
        self.assertEqual(applied.model, "@cf/google/gemma-4-26b-a4b-it")
        self.assertEqual(applied.api_key_env, "CLOUDFLARE_API_TOKEN")
        self.assertTrue(applied.model_locked)

    def test_non_admin_cannot_write_global_model(self):
        with self.assertRaises(core.ApiError) as ctx:
            core.admin_update_config(
                self.other,
                {"intelligence": {"model": "gemini:gemini-3.8-flash"}},
                partial=True)
        self.assertEqual(ctx.exception.status, 403)
        with self.assertRaises(core.ApiError):
            core.user_update_settings(
                self.other, {"model_selection": "gemini:gemini-3.8-flash"})

    def test_payload_only_automatic_and_configured(self):
        payload = core.admin_get_config(self.admin)
        values = [item["value"] for item in payload["models"]]
        self.assertEqual(values, [
            "automatic",
            "gemini:gemini-3.5-flash-lite",
            "gemini:gemini-3.8-flash",
            "cloudflare:@cf/google/gemma-4-26b-a4b-it",
        ])  # Groq/OpenRouter unconfigured: not shown.
        for item in payload["models"]:
            self.assertEqual(set(item), {"value", "label", "provider",
                                         "model", "configured", "hint"})
        self.assertNotIn("test-gemini", str(payload))

    def test_missing_supabase_migration_fails_safe_automatic(self):
        class MissingStore:
            def get_global_setting(self, key, default=None):
                raise SupabaseStoreError(
                    "Supabase request failed with HTTP 404 "
                    "(code=PGRST205 message=app_global_settings schema cache)")
            def get_setting(self, key, default=None):
                return None
        config = replace(Config.from_env(), provider="gemini",
                         store_backend="supabase")
        state = core._global_model_state(MissingStore(), config)
        self.assertEqual(state["value"], "automatic")
        self.assertTrue(state["migration_required"])
        applied = core._apply_stored_config(MissingStore(), config)
        self.assertEqual(applied.model_selection, "automatic")
        self.assertFalse(applied.model_locked)
        payload = core._config_payload(MissingStore(), state)
        self.assertTrue(payload["global_model_migration_required"])
        self.assertEqual(payload["config"]["intelligence"]["model"],
                         "automatic")

    def test_migration_rls_admin_email_write_authenticated_read(self):
        sql = (ROOT / "supabase" / "migrations" /
               "202612310003_app_global_settings.sql").read_text()
        self.assertIn("app_global_settings", sql)
        self.assertIn("for select to authenticated", sql)
        self.assertIn("muskbillboard@gmail.com", sql)
        self.assertIn("auth.jwt() ->> 'email'", sql)
        self.assertIn("force row level security", sql)


if __name__ == "__main__":
    unittest.main()
