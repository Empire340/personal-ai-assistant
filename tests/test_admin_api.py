"""Owner Control / Admin API tests.

Core-level tests always run (stdlib only, same mock env pattern as
tests/test_api.py). HTTP tests run when FastAPI is installed, mocking
core.verify_token so identity comes from a fake verified token exactly
as it does from Supabase in production.
"""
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

ADMIN = {"id": str(uuid.uuid4()), "email": "muskbillboard@gmail.com"}
OTHER = {"id": str(uuid.uuid4()), "email": "someone@example.com"}


class AdminCoreBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "PA_PROVIDER": "mock",
            "PA_STORE_BACKEND": "sqlite",
            "PA_DB_PATH": str(Path(self.tmp.name) / "personal_ai.db"),
            "SUPABASE_URL": "",
            "SUPABASE_ANON_KEY": "",
        })
        self.env.start()
        os.environ.pop("ADMIN_EMAIL", None)
        self.admin = dict(ADMIN, id=str(uuid.uuid4()))
        self.other = dict(OTHER, id=str(uuid.uuid4()))

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()


class AdminIdentityTests(AdminCoreBase):
    def test_default_admin_email_and_case_insensitive(self):
        self.assertEqual(core.admin_email(), "muskbillboard@gmail.com")
        self.assertTrue(core.is_admin_user(
            {"id": "x", "email": " MuskBillboard@Gmail.com "}))
        self.assertFalse(core.is_admin_user(self.other))
        self.assertFalse(core.is_admin_user({"id": "x"}))
        self.assertFalse(core.is_admin_user(None))

    def test_admin_email_env_override(self):
        with mock.patch.dict(os.environ,
                             {"ADMIN_EMAIL": "Owner@Example.com"}):
            self.assertEqual(core.admin_email(), "owner@example.com")
            self.assertFalse(core.is_admin_user(self.admin))
            self.assertTrue(core.is_admin_user(
                {"id": "x", "email": "owner@example.com"}))

    def test_non_admin_403_on_every_admin_function(self):
        calls = [
            lambda u: core.admin_status(u),
            lambda u: core.admin_teach(u, "hello"),
            lambda u: core.admin_list_memories(u),
            lambda u: core.admin_update_memory(u, 1, text="x"),
            lambda u: core.admin_delete_memory(u, 1),
            lambda u: core.admin_list_rules(u),
            lambda u: core.admin_create_rule(
                u, {"action_pattern": "tool.*", "effect": "deny"}),
            lambda u: core.admin_update_rule(u, "r1", {"enabled": False}),
            lambda u: core.admin_set_rule_enabled(u, "r1", False),
            lambda u: core.admin_delete_rule(u, "r1"),
            lambda u: core.admin_update_rule_settings(
                u, {"require_approval_for_sensitive": True}),
            lambda u: core.admin_rules_history(u),
            lambda u: core.admin_rules_rollback(u, 1),
            lambda u: core.admin_list_approvals(u),
            lambda u: core.admin_decide_approval(u, "a1", True),
            lambda u: core.admin_get_config(u),
            lambda u: core.admin_update_config(u, {}),
        ]
        for call in calls:
            with self.assertRaises(core.ApiError) as ctx:
                call(self.other)
            self.assertEqual(ctx.exception.status, 403)
        # Nothing was created in the other user's store either.
        self.assertEqual(core.memories(self.other["id"])["memories"], [])


class AdminTeachAndMemoryTests(AdminCoreBase):
    def test_status(self):
        status = core.admin_status(self.admin)
        self.assertTrue(status["is_admin"])
        self.assertEqual(status["email"], "muskbillboard@gmail.com")
        self.assertEqual(status["memory_count"], 0)
        self.assertEqual(status["rule_count"], 0)
        self.assertEqual(status["config"]["personality"]["name"], "T-Wise")

    def test_teach_then_recalled_and_listed(self):
        out = core.admin_teach(
            self.admin, "my launch code word is Falcon", kind="knowledge")
        self.assertEqual(out["status"], "active")
        self.assertEqual(out["memory"]["kind"], "knowledge")
        self.assertEqual(out["memory"]["source"], "admin_teach")
        memories = core.admin_list_memories(self.admin)["memories"]
        self.assertEqual(len(memories), 1)
        # Duplicate teach is a no-op duplicate, not a second memory.
        again = core.admin_teach(
            self.admin, "my launch code word is Falcon", kind="knowledge")
        self.assertEqual(again["status"], "duplicate")
        self.assertEqual(
            len(core.admin_list_memories(self.admin)["memories"]), 1)
        # Taught knowledge is in the admin's store only.
        self.assertEqual(core.memories(self.other["id"])["memories"], [])

    def test_teach_empty_and_bad_kind_rejected(self):
        for args in (("", "fact"), ("x", "bad kind!")):
            with self.assertRaises(core.ApiError) as ctx:
                core.admin_teach(self.admin, *args)
            self.assertEqual(ctx.exception.status, 422)

    def test_edit_and_delete_memory(self):
        memory = core.admin_teach(self.admin, "my favorite color is blue",
                                  )["memory"]
        edited = core.admin_update_memory(
            self.admin, memory["id"], text="my favorite color is gold",
            kind="preference")["memory"]
        self.assertEqual(edited["text"], "my favorite color is gold")
        self.assertEqual(edited["kind"], "preference")
        deleted = core.admin_delete_memory(self.admin, memory["id"])
        self.assertTrue(deleted["deleted"])
        self.assertEqual(core.admin_list_memories(self.admin)["memories"],
                         [])
        forgotten = core.admin_list_memories(
            self.admin, "forgotten")["memories"]
        self.assertEqual(len(forgotten), 1)
        # Permanent delete removes the row.
        core.admin_delete_memory(self.admin, memory["id"], permanent=True)
        self.assertEqual(
            core.admin_list_memories(self.admin, "all")["memories"], [])

    def test_memory_not_found_and_bad_status(self):
        for call in (lambda: core.admin_update_memory(
                         self.admin, 999, text="x"),
                     lambda: core.admin_delete_memory(self.admin, 999)):
            with self.assertRaises(core.ApiError) as ctx:
                call()
            self.assertEqual(ctx.exception.status, 404)
        with self.assertRaises(core.ApiError) as ctx:
            core.admin_list_memories(self.admin, "bogus")
        self.assertEqual(ctx.exception.status, 422)


class AdminRulesTests(AdminCoreBase):
    def test_rule_crud_enable_disable(self):
        created = core.admin_create_rule(self.admin, {
            "action_pattern": "tool.voice_generate", "effect": "deny",
            "description": "no voice for now"})
        rule = created["rule"]
        self.assertTrue(rule["enabled"])
        self.assertEqual(created["version"], 1)
        self.assertEqual(len(core.admin_list_rules(self.admin)["rules"]), 1)

        disabled = core.admin_set_rule_enabled(
            self.admin, rule["id"], False)
        self.assertFalse(disabled["rule"]["enabled"])
        enabled = core.admin_update_rule(
            self.admin, rule["id"],
            {"enabled": True, "effect": "require_approval"})
        self.assertTrue(enabled["rule"]["enabled"])
        self.assertEqual(enabled["rule"]["effect"], "require_approval")

        deleted = core.admin_delete_rule(self.admin, rule["id"])
        self.assertTrue(deleted["deleted"])
        self.assertEqual(core.admin_list_rules(self.admin)["rules"], [])

    def test_rule_validation_and_not_found(self):
        bad = [
            {"action_pattern": "", "effect": "deny"},
            {"action_pattern": "tool.*", "effect": "block"},
            {"action_pattern": "tool.*", "effect": "deny",
             "metadata": {"api_key": "nope"}},
            {"action_pattern": "tool.*", "surprise": 1},
        ]
        for rule in bad:
            with self.assertRaises(core.ApiError) as ctx:
                core.admin_create_rule(self.admin, rule)
            self.assertEqual(ctx.exception.status, 422)
        with self.assertRaises(core.ApiError) as ctx:
            core.admin_delete_rule(self.admin, "missing")
        self.assertEqual(ctx.exception.status, 404)

    def test_owner_rule_actually_gates_voice(self):
        core.admin_create_rule(self.admin, {
            "action_pattern": "tool.voice_generate", "effect": "deny"})
        with mock.patch.dict(os.environ, {"FISH_API_KEY": "test-key"}):
            with self.assertRaises(core.ApiError) as ctx:
                core.voice(self.admin["id"], "hello")
        self.assertEqual(ctx.exception.status, 403)

    def test_settings_history_rollback_and_approvals(self):
        core.admin_create_rule(self.admin, {
            "action_pattern": "payment.*",
            "effect": "require_approval"})
        updated = core.admin_update_rule_settings(self.admin, {
            "approval_ttl_seconds": 600,
            "require_approval_for_sensitive": True})
        self.assertEqual(updated["settings"]["approval_ttl_seconds"], 600)
        self.assertTrue(
            updated["settings"]["require_approval_for_sensitive"])
        history = core.admin_rules_history(self.admin)["history"]
        self.assertEqual([h["version"] for h in history], [1, 2])
        rolled = core.admin_rules_rollback(self.admin, 1)
        self.assertEqual(rolled["version"], 3)
        self.assertEqual(rolled["settings"], {})

        assistant = core.assistant_for(self.admin["id"])
        try:
            approval = assistant.permissions.request_approval(
                self.admin["id"], "payment.send")
        finally:
            assistant.store.close()
        pending = core.admin_list_approvals(self.admin, "pending")
        self.assertEqual(len(pending["approvals"]), 1)
        decided = core.admin_decide_approval(
            self.admin, approval.id, True, "go ahead")
        self.assertEqual(decided["approval"]["status"], "approved")


class AdminConfigTests(AdminCoreBase):
    def test_get_defaults_put_and_patch(self):
        config = core.admin_get_config(self.admin)
        self.assertTrue(config["applied"])
        self.assertEqual(config["config"], core.DEFAULT_ADMIN_CONFIG)

        put = core.admin_update_config(self.admin, {
            "personality": {"name": "T-Wise", "tone": "warm and direct",
                            "instructions": "Keep answers short."},
            "intelligence": {"model": "some/model", "temperature": 0.7,
                             "max_tokens": 800,
                             "instructions": "Think step by step."}})
        self.assertEqual(put["config"]["personality"]["tone"],
                         "warm and direct")
        self.assertEqual(put["config"]["intelligence"]["temperature"], 0.7)

        patched = core.admin_update_config(
            self.admin, {"personality": {"style": "casual"}},
            partial=True)
        self.assertEqual(patched["config"]["personality"]["style"],
                         "casual")
        # PATCH merges: earlier values survive.
        self.assertEqual(patched["config"]["personality"]["tone"],
                         "warm and direct")
        self.assertEqual(patched["config"]["intelligence"]["model"],
                         "some/model")

        # PUT replaces: omitted fields fall back to defaults.
        replaced = core.admin_update_config(
            self.admin, {"personality": {"tone": "formal"}})
        self.assertEqual(replaced["config"]["intelligence"]["model"], "")
        self.assertEqual(replaced["config"]["personality"]["style"], "")

    def test_config_validation(self):
        bad = [
            {"personality": {"mood": "happy"}},
            {"voice": {"tone": "warm"}},
            {"intelligence": {"temperature": 3}},
            {"intelligence": {"temperature": True}},
            {"intelligence": {"max_tokens": 0}},
            {"personality": {"tone": 5}},
            {"personality": {"instructions": "x" * 4001}},
        ]
        for data in bad:
            with self.assertRaises(core.ApiError) as ctx:
                core.admin_update_config(self.admin, data)
            self.assertEqual(ctx.exception.status, 422)

    def test_config_applied_to_admin_assistant_only(self):
        core.admin_update_config(self.admin, {
            "personality": {"tone": "warm and direct",
                            "instructions": "Keep answers short."},
            "intelligence": {"model": "some/model", "temperature": 0.7,
                             "max_tokens": 800}})
        assistant = core.assistant_for(self.admin["id"])
        try:
            self.assertEqual(assistant.config.model, "some/model")
            self.assertEqual(assistant.config.temperature, 0.7)
            self.assertEqual(assistant.config.max_tokens, 800)
            self.assertIn("warm and direct",
                          assistant.config.system_instructions)
            self.assertIn("Keep answers short.",
                          assistant.config.system_instructions)
        finally:
            assistant.store.close()
        other = core.assistant_for(self.other["id"])
        try:
            self.assertEqual(other.config.system_instructions, "")
            self.assertIsNone(other.config.temperature)
        finally:
            other.store.close()
        # Chat still works for the admin with config applied.
        self.assertTrue(core.chat(self.admin["id"], "hello")["reply"])


try:
    import fastapi  # noqa: F401
    from fastapi.testclient import TestClient
    HAS_FASTAPI = True
except Exception:
    HAS_FASTAPI = False


@unittest.skipUnless(HAS_FASTAPI, "fastapi not installed in this VM")
class AdminHttpTests(unittest.TestCase):
    """Mock-auth pattern: verify_token is faked per bearer token, so the
    verified identity (not any body field) drives admin access."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "PA_PROVIDER": "mock",
            "PA_STORE_BACKEND": "sqlite",
            "PA_DB_PATH": str(Path(self.tmp.name) / "personal_ai.db"),
        })
        self.env.start()
        os.environ.pop("ADMIN_EMAIL", None)
        self.admin = dict(ADMIN, id=str(uuid.uuid4()))
        self.other = dict(OTHER, id=str(uuid.uuid4()))
        tokens = {"admin-token": self.admin, "user-token": self.other}

        def fake_verify(token):
            if token in tokens:
                return dict(tokens[token])
            raise core.ApiError(401, "Sign in required.")

        self.verify = mock.patch.object(
            core, "verify_token", side_effect=fake_verify)
        self.verify.start()
        import main
        self.client = TestClient(main.app, raise_server_exceptions=False)
        self.admin_headers = {"Authorization": "Bearer admin-token"}
        self.user_headers = {"Authorization": "Bearer user-token"}

    def tearDown(self):
        self.verify.stop()
        self.env.stop()
        self.tmp.cleanup()

    def test_non_admin_403_on_all_admin_routes(self):
        routes = [
            ("GET", "/admin/me", None), ("GET", "/admin/status", None),
            ("POST", "/admin/teach", {"text": "x"}),
            ("GET", "/admin/memories", None),
            ("POST", "/admin/memories", {"text": "x"}),
            ("PATCH", "/admin/memories/1", {"text": "x"}),
            ("DELETE", "/admin/memories/1", None),
            ("GET", "/admin/rules", None),
            ("POST", "/admin/rules", {"action_pattern": "tool.*"}),
            ("PATCH", "/admin/rules/r1", {"enabled": False}),
            ("POST", "/admin/rules/r1/enable", None),
            ("POST", "/admin/rules/r1/disable", None),
            ("DELETE", "/admin/rules/r1", None),
            ("PUT", "/admin/rules/settings",
             {"require_approval_for_sensitive": True}),
            ("GET", "/admin/rules/history", None),
            ("POST", "/admin/rules/rollback", {"version": 1}),
            ("GET", "/admin/approvals", None),
            ("POST", "/admin/approvals/a1/approve", {}),
            ("POST", "/admin/approvals/a1/deny", {}),
            ("GET", "/admin/config", None),
            ("PUT", "/admin/config", {"personality": {"tone": "warm"}}),
            ("PATCH", "/admin/config", {"personality": {"tone": "warm"}}),
        ]
        for method, path, body in routes:
            resp = self.client.request(
                method, path, json=body, headers=self.user_headers)
            self.assertEqual(resp.status_code, 403, f"{method} {path}")
        # No token at all: 401, never admin.
        resp = self.client.get("/admin/me")
        self.assertEqual(resp.status_code, 401)

    def test_body_identity_fields_cannot_spoof_admin(self):
        resp = self.client.post(
            "/admin/teach",
            json={"text": "spoof", "email": "muskbillboard@gmail.com",
                  "user_id": self.admin["id"], "is_admin": True},
            headers=self.user_headers)
        self.assertEqual(resp.status_code, 403)

    def test_admin_http_flow(self):
        resp = self.client.get("/me", headers=self.admin_headers)
        self.assertTrue(resp.json()["is_admin"])
        resp = self.client.get("/me", headers=self.user_headers)
        self.assertFalse(resp.json()["is_admin"])

        resp = self.client.get("/admin/me", headers=self.admin_headers)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["is_admin"])

        resp = self.client.post(
            "/admin/teach", json={"text": "my dog is named Rex",
                                  "kind": "knowledge"},
            headers=self.admin_headers)
        self.assertEqual(resp.status_code, 200)
        memory_id = resp.json()["memory"]["id"]

        resp = self.client.patch(
            f"/admin/memories/{memory_id}",
            json={"text": "my dog is named Max"},
            headers=self.admin_headers)
        self.assertEqual(resp.json()["memory"]["text"],
                         "my dog is named Max")

        resp = self.client.post(
            "/admin/rules",
            json={"action_pattern": "payment.*",
                  "effect": "require_approval"},
            headers=self.admin_headers)
        self.assertEqual(resp.status_code, 201)
        rule_id = resp.json()["rule"]["id"]

        resp = self.client.post(f"/admin/rules/{rule_id}/disable",
                                headers=self.admin_headers)
        self.assertFalse(resp.json()["rule"]["enabled"])
        resp = self.client.delete(f"/admin/rules/{rule_id}",
                                  headers=self.admin_headers)
        self.assertTrue(resp.json()["deleted"])

        resp = self.client.put(
            "/admin/config",
            json={"personality": {"tone": "warm and direct"}},
            headers=self.admin_headers)
        self.assertEqual(resp.json()["config"]["personality"]["tone"],
                         "warm and direct")

        resp = self.client.delete(f"/admin/memories/{memory_id}",
                                  headers=self.admin_headers)
        self.assertTrue(resp.json()["deleted"])


if __name__ == "__main__":
    unittest.main()
