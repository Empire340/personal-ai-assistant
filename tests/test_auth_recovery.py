"""Sign-in specific errors, forgot/resend/reset, no enumeration."""
import io
import os
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))
import core  # noqa: E402

ENV = {
    "SUPABASE_URL": "https://staging.example.supabase.co",
    "SUPABASE_ANON_KEY": "public-test-key",
    "PA_CORS_ORIGINS": "https://musk-ai.pages.dev,http://localhost:3000",
}
ORIGIN = "https://musk-ai.pages.dev"


def http_error(status, body):
    return urllib.error.HTTPError(
        "https://staging.example.supabase.co/auth/v1/token", status,
        "err", hdrs=None, fp=io.BytesIO(body.encode()))


class SignInErrorTests(unittest.TestCase):
    def sign_in_error(self, status, body):
        with patch.dict(os.environ, ENV), patch.object(
                core.pa_auth, "sign_in", side_effect=http_error(status, body)):
            with self.assertRaises(core.ApiError) as ctx:
                core.sign_in("dndksnssn@gmail.com", "whatever1")
        return ctx.exception

    def test_invalid_credentials_specific_no_enumeration(self):
        e = self.sign_in_error(
            400, '{"error_code":"invalid_credentials",'
                 '"msg":"Invalid login credentials"}')
        self.assertEqual(e.status, 401)
        self.assertEqual(e.public_code, "invalid_credentials")
        self.assertIn("Continue with Google", e.detail)
        self.assertIn("Forgot password", e.detail)

    def test_unconfirmed_email_offers_resend(self):
        e = self.sign_in_error(
            400, '{"error_code":"email_not_confirmed",'
                 '"msg":"Email not confirmed"}')
        self.assertEqual(e.status, 403)
        self.assertEqual(e.public_code, "email_not_confirmed")
        self.assertIn("Resend confirmation", e.detail)

    def test_rate_limit(self):
        e = self.sign_in_error(
            429, '{"error_code":"over_request_rate_limit","msg":"slow down"}')
        self.assertEqual(e.status, 429)
        self.assertEqual(e.public_code, "rate_limited")

    def test_upstream_body_never_echoed(self):
        e = self.sign_in_error(500, '{"msg":"secret upstream detail"}')
        self.assertNotIn("secret upstream", e.detail)


class RecoveryTests(unittest.TestCase):
    def test_forgot_password_generic_and_allowlisted_redirect(self):
        with patch.dict(os.environ, ENV), patch.object(
                core.pa_auth, "recover_password") as recover:
            out = core.forgot_password("User@Example.com", ORIGIN)
        recover.assert_called_once_with(
            "user@example.com", ORIGIN + "/reset-password")
        self.assertIn("If an account exists", out["detail"])

    def test_forgot_password_unknown_account_same_response(self):
        err = http_error(400, '{"error_code":"user_not_found","msg":"no"}')
        with patch.dict(os.environ, ENV), patch.object(
                core.pa_auth, "recover_password", side_effect=err):
            out = core.forgot_password("ghost@example.com", ORIGIN)
        self.assertIn("If an account exists", out["detail"])

    def test_forgot_password_bad_origin_rejected(self):
        with patch.dict(os.environ, ENV):
            with self.assertRaises(core.ApiError) as ctx:
                core.forgot_password("a@b.com", "https://evil.example")
        self.assertEqual(ctx.exception.public_code, "origin_not_allowed")

    def test_resend_confirmation_generic(self):
        with patch.dict(os.environ, ENV), patch.object(
                core.pa_auth, "resend_confirmation") as resend:
            out = core.resend_confirmation("a@b.com", ORIGIN)
        resend.assert_called_once_with("a@b.com", ORIGIN + "/sign-in")
        self.assertIn("If an account exists", out["detail"])

    def test_reset_password_verifies_then_updates(self):
        with patch.dict(os.environ, ENV), patch.object(
                core, "verify_token",
                return_value={"id": "u", "email": "a@b.com"}), patch.object(
                core.pa_auth, "update_password") as update:
            out = core.reset_password("recovery-token", "newpass123")
        update.assert_called_once_with("recovery-token", "newpass123")
        self.assertIn("Password updated", out["detail"])

    def test_reset_password_weak_and_missing_token(self):
        with patch.dict(os.environ, ENV):
            with self.assertRaises(core.ApiError) as ctx:
                core.reset_password("tok", "short")
            self.assertEqual(ctx.exception.public_code, "weak_password")
            with self.assertRaises(core.ApiError) as ctx:
                core.reset_password("", "longenough1")
            self.assertEqual(ctx.exception.public_code, "reset_link_expired")

    def test_routes_registered(self):
        main = (Path(__file__).resolve().parent.parent
                / "api" / "main.py").read_text()
        for route in ("/auth/forgot-password", "/auth/resend-confirmation",
                      "/auth/reset-password"):
            self.assertIn(f'@app.post("{route}")', main)
        self.assertIn('"code"', main)  # public_code surfaced to client


if __name__ == "__main__":
    unittest.main()
