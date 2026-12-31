"""Google sign-up/sign-in: Supabase authorize URL, origin allowlist."""
import os
import sys
import unittest
import urllib.parse
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))
import core  # noqa: E402

ENV = {
    "SUPABASE_URL": "https://staging.example.supabase.co",
    "SUPABASE_ANON_KEY": "public-test-key",
    "PA_CORS_ORIGINS": "https://musk-ai.pages.dev,http://localhost:3000",
}


class GoogleAuthUrlTests(unittest.TestCase):
    def test_allowed_origin_builds_supabase_google_url(self):
        with patch.dict(os.environ, ENV):
            result = core.google_auth_url("https://musk-ai.pages.dev")
        parsed = urllib.parse.urlparse(result["url"])
        self.assertEqual(parsed.scheme, "https")
        self.assertEqual(parsed.netloc, "staging.example.supabase.co")
        self.assertEqual(parsed.path, "/auth/v1/authorize")
        query = urllib.parse.parse_qs(parsed.query)
        self.assertEqual(query["provider"], ["google"])
        self.assertEqual(query["redirect_to"],
                         ["https://musk-ai.pages.dev/sign-in"])

    def test_trailing_slash_origin_accepted(self):
        with patch.dict(os.environ, ENV):
            result = core.google_auth_url("http://localhost:3000/")
        self.assertIn("redirect_to=http%3A%2F%2Flocalhost%3A3000"
                      "%2Fsign-in", result["url"])

    def test_unlisted_origin_rejected_no_open_redirect(self):
        with patch.dict(os.environ, ENV):
            for origin in ("https://evil.example",
                           "https://musk-ai.pages.dev.evil.example",
                           "https://musk-ai.pages.dev/sign-in",
                           "https://user@musk-ai.pages.dev",
                           "javascript:alert(1)", "", None):
                with self.assertRaises(core.ApiError) as ctx:
                    core.google_auth_url(origin)
                self.assertEqual(ctx.exception.status, 400)

    def test_unconfigured_auth_is_503(self):
        with patch.dict(os.environ, {"SUPABASE_URL": "",
                                     "SUPABASE_ANON_KEY": ""}):
            with self.assertRaises(core.ApiError) as ctx:
                core.google_auth_url("https://musk-ai.pages.dev")
            self.assertEqual(ctx.exception.status, 503)

    def test_route_registered(self):
        main = (Path(__file__).resolve().parent.parent
                / "api" / "main.py").read_text()
        self.assertIn('@app.get("/auth/google-url")', main)
        self.assertIn("core.google_auth_url(origin)", main)


if __name__ == "__main__":
    unittest.main()
