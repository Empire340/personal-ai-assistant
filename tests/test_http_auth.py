"""HTTP auth validation for the FastAPI layer (api/main.py + api/core.py).

Two layers, mirroring the existing test patterns:

1. Real ``core.verify_token`` with the Supabase HTTP call mocked at
   ``core.open_request`` (no network, no real keys): no/malformed
   Authorization header, invalid token, expired JWT (crafted ``exp`` in
   the past, rejected by the mocked Supabase ``/auth/v1/user`` exactly
   as the real service rejects it), the verified-token cache never
   serving past ``exp``, non-UUID identity, auth-service outage (502,
   not 401), and auth-not-configured (503).
2. Mocked ``core.verify_token`` per bearer token (the
   tests/test_admin_api.py pattern): every protected route rejects
   no-auth and invalid-token requests with 401, authenticated requests
   work, and one user cannot read/delete another user's resources.

Run: python -m unittest tests.test_http_auth
(requires fastapi + httpx; skipped cleanly when fastapi is absent,
like ApiHttpTests in tests/test_api.py).
"""
import base64
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.error
import uuid
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "api"))

import core  # noqa: E402

try:
    import fastapi  # noqa: F401
    from fastapi.routing import APIRoute
    from fastapi.testclient import TestClient
    HAS_FASTAPI = True
except Exception:
    HAS_FASTAPI = False

SUPABASE_URL = "https://auth-test.example.supabase.co"
ANON_KEY = "public-test-anon-key"  # fake; never a real credential


def make_jwt(sub, exp, email="user@example.com"):
    """Unsigned-shape JWT (header.payload.signature) with a real exp.

    verify_token never trusts the payload locally -- Supabase validates
    the signature/expiry server-side -- so a crafted token is exactly
    what an attacker/expired session would present.
    """
    def part(obj):
        raw = json.dumps(obj).encode()
        return base64.urlsafe_b64encode(raw).decode().rstrip("=")
    return (f"{part({'alg': 'HS256', 'typ': 'JWT'})}."
            f"{part({'sub': sub, 'exp': exp, 'email': email})}."
            "crafted-signature")


class _FakeResponse:
    def __init__(self, payload):
        self._body = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._body


def _http_error(code):
    return urllib.error.HTTPError(
        SUPABASE_URL + "/auth/v1/user", code, "error", hdrs=None, fp=None)


@unittest.skipUnless(HAS_FASTAPI, "fastapi not installed in this VM")
class RealVerifyTokenHttpTests(unittest.TestCase):
    """core.verify_token exercised for real; only Supabase HTTP mocked."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "PA_PROVIDER": "mock",
            "PA_STORE_BACKEND": "sqlite",
            "PA_DB_PATH": str(Path(self.tmp.name) / "personal_ai.db"),
            "SUPABASE_URL": SUPABASE_URL,
            "SUPABASE_ANON_KEY": ANON_KEY,
            "ADMIN_EMAIL": "admin@example.com",
            "PA_AUTH_CACHE_S": "30",
        })
        self.env.start()
        core._auth_cache.clear()
        core._request_token.set("")
        self.uid = str(uuid.uuid4())
        import main
        self.main = main
        self.client = TestClient(main.app, raise_server_exceptions=False)

    def tearDown(self):
        core._auth_cache.clear()
        core._request_token.set("")
        self.env.stop()
        self.tmp.cleanup()

    def test_api_docs_disabled_by_default(self):
        for path in ("/docs", "/redoc", "/openapi.json"):
            self.assertEqual(self.client.get(path).status_code, 404, path)

    def test_health_is_public(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["status"], "ok")
        self.assertTrue(resp.json()["auth_configured"])

    def test_no_or_malformed_auth_header_is_401_without_supabase_call(self):
        with mock.patch.object(core, "open_request") as open_req:
            for headers in ({}, {"Authorization": ""},
                            {"Authorization": "Bearer"},
                            {"Authorization": "Bearer "},
                            {"Authorization": "Token abc123"},
                            {"Authorization": "Basic abc123"}):
                resp = self.client.get("/me", headers=headers)
                self.assertEqual(resp.status_code, 401, headers)
                self.assertEqual(resp.json()["detail"],
                                 "Sign in required.")
            # Empty token short-circuits locally: no auth round trip.
            open_req.assert_not_called()

    def test_invalid_token_is_401_and_checked_with_supabase(self):
        seen = {}

        def reject(req, timeout=None):
            seen["url"] = req.full_url
            seen["apikey"] = req.get_header("Apikey")
            seen["auth"] = req.get_header("Authorization")
            raise _http_error(401)

        with mock.patch.object(core, "open_request", side_effect=reject):
            resp = self.client.get(
                "/me", headers={"Authorization": "Bearer not-a-real-token"})
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.json()["detail"],
                         "Session expired or invalid. Sign in again.")
        self.assertEqual(seen["url"], SUPABASE_URL + "/auth/v1/user")
        self.assertEqual(seen["apikey"], ANON_KEY)
        self.assertEqual(seen["auth"], "Bearer not-a-real-token")

    def test_expired_jwt_is_401(self):
        expired = make_jwt(self.uid, exp=int(time.time()) - 3600)
        # The exp claim really is in the past and parseable by core.
        self.assertLess(core._token_exp(expired), time.time())
        # Real Supabase answers 401 for an expired access token.
        with mock.patch.object(core, "open_request",
                               side_effect=_http_error(401)) as open_req:
            resp = self.client.get(
                "/me", headers={"Authorization": f"Bearer {expired}"})
            resp_chat = self.client.post(
                "/chat", json={"message": "hi"},
                headers={"Authorization": f"Bearer {expired}"})
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp_chat.status_code, 401)
        self.assertEqual(resp.json()["detail"],
                         "Session expired or invalid. Sign in again.")
        self.assertEqual(open_req.call_count, 2)  # never cached as valid

    def test_auth_cache_never_serves_past_token_exp(self):
        # Token verified while valid, then exp passes: the cache entry
        # is capped at exp, so the next request re-verifies (and the
        # now-expired token is rejected) instead of being served stale.
        token = make_jwt(self.uid, exp=int(time.time()) - 10)
        calls = []

        def first_ok_then_reject(req, timeout=None):
            calls.append(req)
            if len(calls) == 1:
                return _FakeResponse(
                    {"id": self.uid, "email": "user@example.com"})
            raise _http_error(401)

        with mock.patch.object(core, "open_request",
                               side_effect=first_ok_then_reject):
            resp = self.client.get(
                "/me", headers={"Authorization": f"Bearer {token}"})
            self.assertEqual(resp.status_code, 200)
            resp = self.client.get(
                "/me", headers={"Authorization": f"Bearer {token}"})
            self.assertEqual(resp.status_code, 401)
        self.assertEqual(len(calls), 2)

    def test_valid_token_works_and_is_cached_within_exp(self):
        token = make_jwt(self.uid, exp=int(time.time()) + 3600)
        calls = []

        def ok(req, timeout=None):
            calls.append(req)
            return _FakeResponse(
                {"id": self.uid, "email": "user@example.com"})

        with mock.patch.object(core, "open_request", side_effect=ok):
            # Scheme is case-insensitive; extra spaces are stripped.
            for header in (f"Bearer {token}", f"bearer {token}",
                           f"BEARER   {token}"):
                resp = self.client.get(
                    "/me", headers={"Authorization": header})
                self.assertEqual(resp.status_code, 200, header)
                self.assertEqual(resp.json()["id"], self.uid)
                self.assertEqual(resp.json()["email"], "user@example.com")
                self.assertFalse(resp.json()["is_admin"])
        self.assertEqual(len(calls), 1)  # cache hit after first verify

    def test_non_uuid_identity_from_auth_service_is_401(self):
        with mock.patch.object(
                core, "open_request",
                return_value=_FakeResponse(
                    {"id": "local:someone@example.com",
                     "email": "someone@example.com"})):
            resp = self.client.get(
                "/me", headers={"Authorization": "Bearer whatever"})
        self.assertEqual(resp.status_code, 401)

    def test_auth_service_outage_is_502_not_401(self):
        with mock.patch.object(
                core, "open_request",
                side_effect=urllib.error.URLError("connection refused")):
            resp = self.client.get(
                "/me", headers={"Authorization": "Bearer whatever"})
        self.assertEqual(resp.status_code, 502)


@unittest.skipUnless(HAS_FASTAPI, "fastapi not installed in this VM")
class AuthNotConfiguredHttpTests(unittest.TestCase):
    """No SUPABASE_URL/ANON_KEY: protected routes fail closed with 503
    (config check runs before the empty-token 401), health stays up."""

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
        core._auth_cache.clear()
        import main
        self.client = TestClient(main.app, raise_server_exceptions=False)

    def tearDown(self):
        core._auth_cache.clear()
        self.env.stop()
        self.tmp.cleanup()

    def test_protected_routes_fail_closed_503(self):
        resp = self.client.get("/health")
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.json()["auth_configured"])
        for headers in ({}, {"Authorization": "Bearer anything"}):
            self.assertEqual(
                self.client.get("/me", headers=headers).status_code, 503)
            self.assertEqual(
                self.client.post("/chat", json={"message": "hi"},
                                 headers=headers).status_code, 503)


# Every protected route with a valid body (so a 422 can never mask the
# auth result). Keys are (method, path template) and must exactly match
# the routes FastAPI reports as depending on main.current_user -- a new
# protected route without an entry here fails the sweep test.
PROTECTED_ROUTES = {
    ("GET", "/me"): None,
    ("POST", "/chat"): {"message": "hi"},
    ("POST", "/chat/stream"): {"message": "hi"},
    ("GET", "/conversations"): None,
    ("DELETE", "/conversations/{message_id}"): None,
    ("DELETE", "/conversations"): None,
    ("GET", "/memories"): None,
    ("POST", "/voice"): {"text": "hello"},
    ("POST", "/voice/preview-stream"): {"text": "hello"},
    ("GET", "/voice/formats/{voice_id}"): None,
    ("GET", "/voices/search"): None,
    ("POST", "/voices/clone"): None,
    ("POST", "/voice/tags"): {"text": "hello"},
    ("POST", "/image"): {"prompt": "a cat"},
    ("POST", "/image/background"): {"prompt": "beach",
                                     "image_base64": "aGVsbG8="},
    ("POST", "/reply"): {"incoming": "hello there"},
    ("POST", "/voice-chat"): {"transcript": "hello"},
    ("GET", "/admin/me"): None,
    ("GET", "/admin/status"): None,
    ("POST", "/admin/teach"): {"text": "x"},
    ("GET", "/admin/memories"): None,
    ("POST", "/admin/memories"): {"text": "x"},
    ("PATCH", "/admin/memories/{memory_id}"): {"text": "x"},
    ("DELETE", "/admin/memories/{memory_id}"): None,
    ("GET", "/admin/rules"): None,
    ("POST", "/admin/rules"): {"action_pattern": "tool.*"},
    ("PATCH", "/admin/rules/{rule_id}"): {"enabled": False},
    ("POST", "/admin/rules/{rule_id}/enable"): None,
    ("POST", "/admin/rules/{rule_id}/disable"): None,
    ("DELETE", "/admin/rules/{rule_id}"): None,
    ("PUT", "/admin/rules/settings"): {"require_approval_for_sensitive": True},
    ("GET", "/admin/rules/history"): None,
    ("POST", "/admin/rules/rollback"): {"version": 1},
    ("GET", "/admin/approvals"): None,
    ("POST", "/admin/approvals/{approval_id}/approve"): {},
    ("POST", "/admin/approvals/{approval_id}/deny"): {},
    ("GET", "/admin/config"): None,
    ("PUT", "/admin/config"): {"personality": {"tone": "warm"}},
    ("PATCH", "/admin/config"): {"personality": {"tone": "warm"}},
}

PUBLIC_PATHS = {"/health", "/health/backend-evidence",  # backend names only, no secrets
                "/auth/sign-in", "/auth/sign-up",
                "/auth/refresh"}  # docs/openapi OFF by default


def _concrete(path_template):
    return (path_template.replace("{message_id}", "1")
            .replace("{memory_id}", "1")
            .replace("{voice_id}", "voice-1")
            .replace("{rule_id}", "rule-1")
            .replace("{approval_id}", "approval-1"))


@unittest.skipUnless(HAS_FASTAPI, "fastapi not installed in this VM")
class MockedVerifyTokenHttpTests(unittest.TestCase):
    """verify_token faked per bearer token (test_admin_api.py pattern):
    identity comes only from the verified token."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "PA_PROVIDER": "mock",
            "PA_STORE_BACKEND": "sqlite",
            "PA_DB_PATH": str(Path(self.tmp.name) / "personal_ai.db"),
            "SUPABASE_URL": "",
            "SUPABASE_ANON_KEY": "",
            "ADMIN_EMAIL": "admin@example.com",
        })
        self.env.start()
        self.user_a = {"id": str(uuid.uuid4()), "email": "a@example.com"}
        self.user_b = {"id": str(uuid.uuid4()), "email": "b@example.com"}
        tokens = {"token-a": self.user_a, "token-b": self.user_b}

        def fake_verify(token):
            if token in tokens:
                return dict(tokens[token])
            raise core.ApiError(401, "Sign in required.")

        self.verify = mock.patch.object(
            core, "verify_token", side_effect=fake_verify)
        self.verify.start()
        import main
        self.main = main
        self.client = TestClient(main.app, raise_server_exceptions=False)
        self.headers_a = {"Authorization": "Bearer token-a"}
        self.headers_b = {"Authorization": "Bearer token-b"}

    def tearDown(self):
        self.verify.stop()
        self.env.stop()
        self.tmp.cleanup()

    def test_every_non_public_route_requires_current_user(self):
        protected = set()
        for route in self.main.app.routes:
            if not isinstance(route, APIRoute):
                continue
            deps = [d.call for d in route.dependant.dependencies]
            if self.main.current_user in deps:
                for method in route.methods - {"HEAD", "OPTIONS"}:
                    protected.add((method, route.path))
            else:
                self.assertIn(route.path, PUBLIC_PATHS,
                              f"{route.path} has no auth dependency")
        self.assertEqual(protected, set(PROTECTED_ROUTES))

    def test_all_protected_routes_401_without_or_with_bad_token(self):
        for (method, path), body in sorted(PROTECTED_ROUTES.items()):
            url = _concrete(path)
            for headers in ({}, {"Authorization": "Bearer wrong-token"}):
                resp = self.client.request(method, url, json=body,
                                           headers=headers)
                self.assertEqual(resp.status_code, 401,
                                 f"{method} {path} headers={headers}")

    def test_authenticated_requests_work(self):
        resp = self.client.get("/me", headers=self.headers_a)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["id"], self.user_a["id"])
        self.assertFalse(resp.json()["is_admin"])

        resp = self.client.post(
            "/chat", json={"message": "remember that my name is Ada"},
            headers=self.headers_a)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("reply", resp.json())

        resp = self.client.get("/conversations", headers=self.headers_a)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["messages"])

        resp = self.client.get("/memories", headers=self.headers_a)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()["memories"]), 1)

        # Authenticated but not admin: admin surface stays 403.
        resp = self.client.get("/admin/me", headers=self.headers_a)
        self.assertEqual(resp.status_code, 403)

    def test_cross_user_cannot_read_or_delete_others_resources(self):
        self.client.post(
            "/chat", json={"message": "remember that my name is Ada"},
            headers=self.headers_a)
        a_messages = self.client.get(
            "/conversations", headers=self.headers_a).json()["messages"]
        self.assertTrue(a_messages)
        a_message_id = a_messages[0]["id"]

        # B sees none of A's history or memories, even when B supplies
        # A's id/email in query or body fields (identity is token-only).
        resp = self.client.get(
            f"/conversations?user_id={self.user_a['id']}",
            headers=self.headers_b)
        self.assertEqual(resp.json()["messages"], [])
        resp = self.client.get("/memories", headers=self.headers_b)
        self.assertEqual(resp.json()["memories"], [])

        # B cannot delete A's message by id, nor clear A's history.
        resp = self.client.delete(f"/conversations/{a_message_id}",
                                  headers=self.headers_b)
        self.assertEqual(resp.status_code, 404)
        resp = self.client.delete("/conversations", headers=self.headers_b)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["count"], 0)

        # B chatting with spoofed identity fields writes to B, not A.
        resp = self.client.post(
            "/chat",
            json={"message": "hello from b",
                  "user_id": self.user_a["id"],
                  "email": "admin@example.com", "is_admin": True},
            headers=self.headers_b)
        self.assertEqual(resp.status_code, 200)

        # A's resources are untouched throughout.
        resp = self.client.get("/conversations", headers=self.headers_a)
        self.assertEqual([m["id"] for m in resp.json()["messages"]],
                         [m["id"] for m in a_messages])
        resp = self.client.get("/memories", headers=self.headers_a)
        self.assertEqual(len(resp.json()["memories"]), 1)

        # Owner can still delete his own message.
        resp = self.client.delete(f"/conversations/{a_message_id}",
                                  headers=self.headers_a)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["deleted"])

    def test_cross_user_cannot_fetch_others_voice_preview(self):
        voice_id = "voice-owned-by-a"
        core._voice_cache_put(voice_id, b"mp3-bytes", self.user_a["id"])
        try:
            resp = self.client.get(
                f"/voice/formats/{voice_id}?format=mp3",
                headers=self.headers_b)
            self.assertEqual(resp.status_code, 404)
            resp = self.client.get(
                f"/voice/formats/{voice_id}?format=mp3",
                headers=self.headers_a)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["voice_id"], voice_id)
        finally:
            with core._voice_cache_lock:
                core._voice_cache.pop(voice_id, None)


if __name__ == "__main__":
    unittest.main()
