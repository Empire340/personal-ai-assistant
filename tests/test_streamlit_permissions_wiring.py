"""Stage 3 deployment-readiness: Streamlit identity/permission wiring.

Static wiring checks (Streamlit UI itself is not run here) plus unit tests
for authenticated user-id extraction. No behavioural restrictions are added:
normal chat must stay direct and unrestricted.
"""
import pathlib
import unittest

from personal_ai.auth import authenticated_user_id, user_id_from_response

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = (ROOT / "app.py").read_text()
STREAMLIT_APP = (ROOT / "streamlit_app.py").read_text()


class AuthenticatedUserIdTests(unittest.TestCase):
    # Branch (codex/security-isolation) stricter auth is correct: only a
    # Supabase-issued UUID is an identity. No email fallback (form input is
    # unverified; sign-up awaiting confirmation must not create a session).
    UID = "11111111-1111-4111-8111-111111111111"

    def test_supabase_user_object_uuid_wins(self):
        res = {"access_token": "x", "user": {"id": self.UID, "email": "a@b.c"}}
        self.assertEqual(user_id_from_response(res), self.UID)

    def test_top_level_uuid(self):
        self.assertEqual(user_id_from_response({"id": self.UID}), self.UID)

    def test_no_email_fallback_and_non_uuid_rejected(self):
        self.assertEqual(user_id_from_response({}), "")
        self.assertEqual(user_id_from_response(None), "")
        self.assertEqual(user_id_from_response({"user": {"id": "attacker-chosen"}}), "")
        self.assertEqual(user_id_from_response({"id": "uuid-9"}), "")

    def test_session_identity_requires_token_or_verified_admin(self):
        self.assertEqual(authenticated_user_id({"id": self.UID, "token": "t"}), self.UID)
        self.assertEqual(authenticated_user_id({"id": self.UID}), "")
        self.assertEqual(authenticated_user_id({"id": "local:a@b.c", "token": "t"}), "")
        self.assertEqual(authenticated_user_id({"id": "email:a@b.c", "token": "t"}), "")
        admin = {"id": "admin:a@b.c"}
        self.assertEqual(authenticated_user_id(admin), "")
        self.assertEqual(authenticated_user_id(admin, admin_ok=True), "admin:a@b.c")


class StreamlitWiringTests(unittest.TestCase):
    def test_app_files_identical(self):
        self.assertEqual(APP, STREAMLIT_APP)

    def test_authenticated_id_captured_at_sign_in(self):
        self.assertIn("_uid=_uid_from_res(_res)", APP)
        self.assertNotIn("_uid_from_res(_res,_email)", APP)
        self.assertIn('"id":"admin:"', APP)
        self.assertIn("_session_user_id()", APP)
        self.assertIn("assistant.user_id = _auth_uid", APP)
        self.assertIn("SupabasePermissionManager(store)", APP)
        self.assertIn("PermissionManager(store))", APP)

    def test_sensitive_operations_gated(self):
        for action in ("tool.voice_generate", "memory.delete",
                       "sensitive.social_connect", "admin.create_user",
                       "admin.view_as_customer", "account.backup",
                       "account.export"):
            self.assertIn(f'_sensitive("{action}"', APP, action)

    def test_normal_chat_unrestricted_and_direct(self):
        self.assertIn("result = assistant.chat(prompt)", APP)
        self.assertNotIn('_sensitive("chat', APP)
        self.assertNotIn("execute_sensitive(\"chat", APP)

    def test_service_role_key_never_loaded_or_shipped_to_client(self):
        self.assertNotIn("SUPABASE_SERVICE_KEY", APP)
        mobile = (ROOT / "mobile" / "App.js").read_text()
        self.assertNotIn("SERVICE", mobile)
        self.assertIn("EXPO_PUBLIC_SUPABASE_ANON_KEY", mobile)

    def test_admin_settings_password_no_literal_fallback(self):
        self.assertNotIn('os.environ.get("ADMIN_PASSWORD", "ADMIN_PASSWORD_HASH")', APP)
        self.assertNotIn('_os3.environ.get("ADMIN_PASSWORD", "ADMIN_PASSWORD_HASH")', APP)


if __name__ == "__main__":
    unittest.main()
