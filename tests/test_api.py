"""Phase 1 API tests: core logic (stdlib) + FastAPI layer when installed."""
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


class ApiCoreTests(unittest.TestCase):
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
        self.user_a = str(uuid.uuid4())
        self.user_b = str(uuid.uuid4())

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_health(self):
        result = core.health()
        self.assertEqual(result["status"], "ok")
        self.assertFalse(result["auth_configured"])
        self.assertEqual(result["provider"], "mock")

    def test_auth_not_configured_is_503(self):
        for fn in (core.sign_in, core.sign_up):
            with self.assertRaises(core.ApiError) as ctx:
                fn("a@example.com", "secret")
            self.assertEqual(ctx.exception.status, 503)
        with self.assertRaises(core.ApiError) as ctx:
            core.verify_token("anything")
        self.assertEqual(ctx.exception.status, 503)

    def test_chat_reply_and_memory(self):
        result = core.chat(self.user_a, "remember that my name is Ada")
        self.assertIn("Remembered", result["reply"])
        result = core.chat(self.user_a, "what is my name?")
        self.assertIn("Ada", result["reply"])
        memories = core.memories(self.user_a)["memories"]
        self.assertEqual(len(memories), 1)

    def test_per_user_isolation(self):
        core.chat(self.user_a, "remember that my name is Ada")
        self.assertEqual(core.memories(self.user_b)["memories"], [])
        self.assertEqual(core.conversations(self.user_b)["messages"], [])
        a_messages = core.conversations(self.user_a)["messages"]
        self.assertTrue(any("Ada" in m["content"] for m in a_messages))

    def test_empty_message_rejected(self):
        with self.assertRaises(core.ApiError) as ctx:
            core.chat(self.user_a, "   ")
        self.assertEqual(ctx.exception.status, 422)


try:
    import fastapi  # noqa: F401
    from fastapi.testclient import TestClient
    HAS_FASTAPI = True
except Exception:
    HAS_FASTAPI = False


@unittest.skipUnless(HAS_FASTAPI, "fastapi not installed in this VM")
class ApiHttpTests(unittest.TestCase):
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
        import main
        self.client = TestClient(main.app, raise_server_exceptions=False)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_health_endpoint(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "ok")

    def test_chat_without_token_rejected(self):
        resp = self.client.post("/chat", json={"message": "hi"})
        self.assertIn(resp.status_code, (401, 503))

    def test_sign_in_not_configured(self):
        resp = self.client.post(
            "/auth/sign-in",
            json={"email": "a@example.com", "password": "secret"})
        self.assertEqual(resp.status_code, 503)


if __name__ == "__main__":
    unittest.main()
