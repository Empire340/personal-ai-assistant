"""POST /transcribe speech-to-text (core.transcribe, HTTP mocked).

Cloudflare Workers AI Whisper primary, Gemini generateContent
inlineData fallback. No network, no real keys: core.open_request is
mocked and requests are inspected for URL/headers/payload shape.
"""
import base64
import json
import os
import sys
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
    from fastapi.testclient import TestClient
    HAS_FASTAPI = True
except Exception:
    HAS_FASTAPI = False

AUDIO = base64.b64encode(b"fake-webm-audio-bytes").decode()
CF_ENV = {"CLOUDFLARE_ACCOUNT_ID": "acct-test",
          "CLOUDFLARE_API_TOKEN": "cf-test-token",
          "GEMINI_API_KEY": "gemini-test-key"}


class _FakeResponse:
    def __init__(self, payload):
        self._body = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._body


def _request_json(req):
    return json.loads(req.data.decode())


class TranscribeCoreTests(unittest.TestCase):
    def setUp(self):
        self.user = str(uuid.uuid4())
        self.env = mock.patch.dict(os.environ, CF_ENV)
        self.env.start()
        os.environ.pop("PA_TRANSCRIBE_MODEL", None)
        os.environ.pop("PA_TRANSCRIBE_TIMEOUT_S", None)

    def tearDown(self):
        self.env.stop()

    def test_cloudflare_success(self):
        seen = {}

        def fake_open(req, timeout=None):
            seen["url"] = req.full_url
            seen["headers"] = dict(req.header_items())
            seen["body"] = _request_json(req)
            seen["timeout"] = timeout
            return _FakeResponse({
                "success": True,
                "result": {"text": "Hello Musk AI",
                           "word_count": 3, "words": []}})

        with mock.patch.object(core, "open_request", fake_open):
            result = core.transcribe(
                self.user, AUDIO, "audio/webm;codecs=opus")
        self.assertEqual(result, {"transcript": "Hello Musk AI",
                                  "provider": "cloudflare"})
        self.assertEqual(
            seen["url"],
            "https://api.cloudflare.com/client/v4/accounts/acct-test"
            "/ai/run/@cf/openai/whisper-large-v3-turbo")
        self.assertEqual(seen["body"], {"audio": AUDIO})
        self.assertEqual(seen["headers"].get("Authorization"),
                         "Bearer cf-test-token")
        self.assertTrue(seen["timeout"] and seen["timeout"] > 0)

    def test_cloudflare_segments_shape(self):
        payload = {"success": True, "result": {"segments": [
            {"text": "first part"}, {"text": "second part"}]}}
        with mock.patch.object(
                core, "open_request",
                lambda req, timeout=None: _FakeResponse(payload)):
            result = core.transcribe(self.user, AUDIO, "audio/ogg")
        self.assertEqual(result["transcript"], "first part second part")
        self.assertEqual(result["provider"], "cloudflare")

    def test_gemini_fallback_on_cloudflare_http_error(self):
        calls = []

        def fake_open(req, timeout=None):
            calls.append(req)
            if "api.cloudflare.com" in req.full_url:
                raise urllib.error.HTTPError(
                    req.full_url, 500, "boom cf-test-token",
                    hdrs=None, fp=None)
            return _FakeResponse({"candidates": [{"content": {
                "parts": [{"text": "Fallback transcript"}]}}]})

        with mock.patch.object(core, "open_request", fake_open):
            result = core.transcribe(
                self.user, AUDIO, "audio/webm;codecs=opus")
        self.assertEqual(result, {"transcript": "Fallback transcript",
                                  "provider": "gemini"})
        self.assertEqual(len(calls), 2)
        gemini_req = calls[1]
        self.assertIn("generativelanguage.googleapis.com/v1beta/models/"
                      "gemini-3.5-flash-lite:generateContent",
                      gemini_req.full_url)
        self.assertNotIn("gemini-test-key", gemini_req.full_url)
        headers = dict(gemini_req.header_items())
        self.assertEqual(headers.get("X-goog-api-key"),
                         "gemini-test-key")
        parts = _request_json(gemini_req)["contents"][0]["parts"]
        inline = [p["inlineData"] for p in parts if "inlineData" in p]
        self.assertEqual(inline, [{"mimeType": "audio/webm",
                                   "data": AUDIO}])

    def test_gemini_only_when_cloudflare_unconfigured(self):
        env = {"CLOUDFLARE_ACCOUNT_ID": "", "CLOUDFLARE_API_TOKEN": "",
               "PA_TRANSCRIBE_MODEL": "gemini-custom-model"}
        calls = []

        def fake_open(req, timeout=None):
            calls.append(req.full_url)
            return _FakeResponse({"candidates": [{"content": {
                "parts": [{"text": "Only Gemini"}]}}]})

        with mock.patch.dict(os.environ, env), mock.patch.object(
                core, "open_request", fake_open):
            result = core.transcribe(self.user, AUDIO, "audio/m4a")
        self.assertEqual(result["provider"], "gemini")
        self.assertEqual(len(calls), 1)
        self.assertIn("gemini-custom-model:generateContent", calls[0])

    def test_both_fail_sanitized_502(self):
        def fake_open(req, timeout=None):
            raise urllib.error.HTTPError(
                req.full_url, 503, "secret cf-test-token gemini-test-key",
                hdrs=None, fp=None)

        with mock.patch.object(core, "open_request", fake_open):
            with self.assertRaises(core.ApiError) as ctx:
                core.transcribe(self.user, AUDIO, "audio/wav")
        self.assertEqual(ctx.exception.status, 502)
        self.assertNotIn("cf-test-token", ctx.exception.detail)
        self.assertNotIn("gemini-test-key", ctx.exception.detail)
        self.assertNotIn("acct-test", ctx.exception.detail)

    def test_unconfigured_503(self):
        env = {"CLOUDFLARE_ACCOUNT_ID": "", "CLOUDFLARE_API_TOKEN": "",
               "GEMINI_API_KEY": ""}
        with mock.patch.dict(os.environ, env):
            with self.assertRaises(core.ApiError) as ctx:
                core.transcribe(self.user, AUDIO, "audio/wav")
        self.assertEqual(ctx.exception.status, 503)

    def test_validation(self):
        cases = [
            ("", "audio/webm", 422),          # empty audio
            ("!!!not-base64!!!", "audio/webm", 422),
            (AUDIO, "video/mp4", 415),        # unsupported type
            (AUDIO, "", 415),
            (AUDIO, None, 415),
        ]
        for audio, mime, status in cases:
            with self.subTest(mime=mime, audio=audio[:8]):
                with self.assertRaises(core.ApiError) as ctx:
                    core.transcribe(self.user, audio, mime)
                self.assertEqual(ctx.exception.status, status)

    def test_oversize_413(self):
        big = base64.b64encode(
            b"x" * (core.TRANSCRIBE_MAX_BYTES + 1)).decode()
        with self.assertRaises(core.ApiError) as ctx:
            core.transcribe(self.user, big, "audio/webm")
        self.assertEqual(ctx.exception.status, 413)

    def test_data_url_and_codec_params_accepted(self):
        payload = {"success": True, "result": {"text": "ok"}}
        with mock.patch.object(
                core, "open_request",
                lambda req, timeout=None: _FakeResponse(payload)):
            result = core.transcribe(
                self.user, f"data:audio/ogg;base64,{AUDIO}",
                "audio/ogg; codecs=opus")
        self.assertEqual(result["transcript"], "ok")


class TranscribeRouteTests(unittest.TestCase):
    def test_route_registered_with_current_user_auth(self):
        source = (ROOT / "api" / "main.py").read_text()
        self.assertIn('@app.post("/transcribe")', source)
        self.assertIn("class TranscribeRequest(BaseModel):", source)
        self.assertIn("audio_base64: str", source)
        self.assertIn("mime_type: str", source)
        route = source.split('@app.post("/transcribe")', 1)[1]
        self.assertIn("Depends(current_user)", route.split("@app.", 1)[0])
        self.assertIn("core.transcribe(", route)

    @unittest.skipUnless(HAS_FASTAPI, "fastapi not installed in this VM")
    def test_route_requires_auth_and_transcribes(self):
        import main
        client = TestClient(main.app, raise_server_exceptions=False)
        body = {"audio_base64": AUDIO, "mime_type": "audio/webm"}
        # No bearer token -> verify_token rejects before core.transcribe.
        with mock.patch.object(
                core, "verify_token",
                side_effect=core.ApiError(401, "Sign in required.")):
            resp = client.post("/transcribe", json=body)
        self.assertEqual(resp.status_code, 401)
        # Verified user -> reaches core.transcribe with verified id only.
        user = {"id": str(uuid.uuid4()), "email": "user@example.com"}
        with mock.patch.object(core, "verify_token", return_value=user), \
                mock.patch.object(
                    core, "transcribe",
                    return_value={"transcript": "hi",
                                  "provider": "cloudflare"}) as spy:
            resp = client.post(
                "/transcribe", json=body,
                headers={"Authorization": "Bearer test-token"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), {"transcript": "hi",
                                       "provider": "cloudflare"})
        spy.assert_called_once_with(user["id"], AUDIO, "audio/webm")


if __name__ == "__main__":
    unittest.main()
