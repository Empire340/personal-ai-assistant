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

    def test_backend_evidence_reports_sqlite_without_secrets(self):
        result = core.backend_evidence()
        self.assertEqual(result["configured_store_backend"], "sqlite")
        self.assertEqual(result["browser_permissions_backend"], "sqlite")
        self.assertTrue(result["sqlite_mode_selected"])
        self.assertFalse(result["sqlite_is_active_fallback"])
        self.assertFalse(result["sqlite_fallback_on_supabase_error"])
        self.assertFalse(result["secrets_exposed"])
        self.assertNotIn("db_path", result)
        self.assertNotIn("SUPABASE_ANON_KEY", result)

    def test_backend_evidence_reports_supabase_permissions_and_no_fallback(self):
        with mock.patch.dict(os.environ, {
                "PA_STORE_BACKEND": "supabase",
                "SUPABASE_URL": "https://staging.example.supabase.co",
                "SUPABASE_ANON_KEY": "do-not-return-this"}):
            result = core.backend_evidence()
        self.assertEqual(result["configured_store_backend"], "supabase")
        self.assertEqual(result["browser_store_backend"], "supabase")
        self.assertEqual(result["browser_permissions_backend"], "supabase")
        self.assertEqual(result["admin_store_backend"], "supabase")
        self.assertEqual(result["admin_permissions_backend"], "supabase")
        self.assertFalse(result["sqlite_is_active_fallback"])
        self.assertFalse(result["sqlite_fallback_on_supabase_error"])
        self.assertNotIn("do-not-return-this", str(result))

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

    def test_history_permanent_until_user_deletes(self):
        core.chat(self.user_a, "hello history")
        saved = core.conversations(self.user_a)
        self.assertEqual(saved["retention"], "permanent_until_user_deletes")
        self.assertTrue(saved["messages"])
        first = saved["messages"][0]
        # Another user cannot delete it (own store, id not found there
        # or only affects his own empty history).
        try:
            core.delete_conversation_message(self.user_b, first["id"])
        except core.ApiError:
            pass
        self.assertTrue(core.conversations(self.user_a)["messages"])
        # Owner deletes one, then clears the rest himself.
        self.assertTrue(core.delete_conversation_message(
            self.user_a, first["id"])["deleted"])
        self.assertNotIn(first["id"], [m["id"] for m in
                         core.conversations(self.user_a)["messages"]])
        self.assertGreaterEqual(core.clear_conversations(self.user_a)["count"], 1)
        self.assertEqual(core.conversations(self.user_a)["messages"], [])

    def test_supabase_backend_wired_with_verified_jwt(self):
        # PA_STORE_BACKEND=supabase: assistant_for must build the cloud
        # store from the verified user's own JWT (RLS), never silently
        # fall back to SQLite, and fail 503 without a session token.
        import base64
        import json as _json

        def jwt_for(uid):
            payload = base64.urlsafe_b64encode(
                _json.dumps({"sub": uid}).encode()).decode().rstrip("=")
            return f"header.{payload}.signature"

        env = {"PA_STORE_BACKEND": "supabase",
               "SUPABASE_URL": "https://staging.example.supabase.co",
               "SUPABASE_ANON_KEY": "public-test-key"}
        with mock.patch.dict(os.environ, env):
            core._request_token.set("")
            with self.assertRaises(core.ApiError) as ctx:
                core.assistant_for(self.user_a)
            self.assertEqual(ctx.exception.status, 503)
            # Token for a different user is rejected, not mixed.
            with self.assertRaises(core.ApiError) as ctx:
                core.assistant_for(self.user_a, token=jwt_for(self.user_b))
            self.assertEqual(ctx.exception.status, 503)
            with mock.patch.object(
                    core.SupabaseStore, "get_setting", return_value=None):
                assistant = core.assistant_for(
                    self.user_a, token=jwt_for(self.user_a))
            self.assertIsInstance(assistant.store, core.SupabaseStore)
            self.assertEqual(assistant.store.user_id, self.user_a)
            self.assertIsInstance(assistant.permissions,
                                  core.SupabasePermissionManager)
            assistant.store.close()

    def test_supabase_store_failure_does_not_create_sqlite_fallback(self):
        import base64
        import json as _json
        from personal_ai.supabase_store import SupabaseStoreError

        payload = base64.urlsafe_b64encode(
            _json.dumps({"sub": self.user_a}).encode()).decode().rstrip("=")
        token = f"header.{payload}.signature"
        db_path = Path(self.tmp.name) / "must-not-be-created.db"
        with mock.patch.dict(os.environ, {
                "PA_STORE_BACKEND": "supabase",
                "PA_DB_PATH": str(db_path),
                "SUPABASE_URL": "https://staging.example.supabase.co",
                "SUPABASE_ANON_KEY": "public-test-key"}):
            token_ctx = core._request_token.set(token)
            try:
                with mock.patch.object(core.SupabaseStore, "get_setting",
                                       return_value=None), \
                     mock.patch.object(core.SupabaseStore, "_request",
                                       side_effect=SupabaseStoreError(
                                           "Supabase request failed with HTTP 503")):
                    with self.assertRaises(SupabaseStoreError):
                        core.memories(self.user_a)
            finally:
                core._request_token.reset(token_ctx)
        self.assertFalse(db_path.exists())
        self.assertFalse(Path(str(db_path) + ".users").exists())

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

    def test_backend_evidence_endpoint_is_public_and_secret_free(self):
        resp = self.client.get("/health/backend-evidence")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["browser_store_backend"], "sqlite")
        self.assertEqual(data["browser_permissions_backend"], "sqlite")
        self.assertFalse(data["sqlite_fallback_on_supabase_error"])
        self.assertFalse(data["secrets_exposed"])
        self.assertNotIn("db_path", data)

    def test_chat_without_token_rejected(self):
        resp = self.client.post("/chat", json={"message": "hi"})
        self.assertIn(resp.status_code, (401, 503))

    def test_supabase_token_bound_across_dependency_and_endpoint_threads(self):
        # Regression (live 503): sync dependency + sync endpoint each run
        # in FastAPI's threadpool with copied context, so a ContextVar set
        # inside verify_token() was lost before assistant_for() read it.
        # /me returned 200 while cloud routes said "needs a verified
        # session". The verified token must reach the endpoint context.
        import base64
        import json as _json
        uid = str(uuid.uuid4())
        payload = base64.urlsafe_b64encode(
            _json.dumps({"sub": uid}).encode()).decode().rstrip("=")
        token = f"header.{payload}.signature"

        def fake_verify(tok):
            core._request_token.set(tok)  # as real verify_token does
            return {"id": uid, "email": "staging@example.com"}

        env = {"PA_STORE_BACKEND": "supabase",
               "SUPABASE_URL": "https://staging.example.supabase.co",
               "SUPABASE_ANON_KEY": "public-test-key"}
        with mock.patch.dict(os.environ, env), \
             mock.patch.object(core, "verify_token", side_effect=fake_verify), \
             mock.patch.object(core.SupabaseStore, "get_setting",
                               return_value=None), \
             mock.patch.object(core.SupabaseStore, "list_memories",
                               return_value=[]):
            me = self.client.get(
                "/me", headers={"Authorization": f"Bearer {token}"})
            self.assertEqual(me.status_code, 200)
            resp = self.client.get(
                "/memories", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(resp.status_code, 200, resp.text)
        self.assertEqual(resp.json(), {"memories": []})

    def test_sign_in_not_configured(self):
        resp = self.client.post(
            "/auth/sign-in",
            json={"email": "a@example.com", "password": "secret"})
        self.assertEqual(resp.status_code, 503)


class Phase2StudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "PA_PROVIDER": "mock", "PA_STORE_BACKEND": "sqlite",
            "PA_DB_PATH": str(Path(self.tmp.name) / "personal_ai.db"),
            "FISH_API_KEY": "test-key",
        })
        self.env.start(); self.user = str(uuid.uuid4())
    def tearDown(self):
        self.env.stop(); self.tmp.cleanup()
    def test_voice_generates_formats(self):
        with mock.patch.object(core, "_fish_tts_raw", return_value=b"mp3bytes"), \
             mock.patch.object(core, "_convert", side_effect=lambda a,args: b"conv"), \
             mock.patch.object(core, "_convert_m4a", return_value=b"m4abytes"):
            out = core.voice(self.user, "Hello Musk")
        self.assertTrue(out["audio_base64"])
        self.assertEqual(set(out["formats"]), {"mp3", "ogg", "opus", "m4a"})
        self.assertTrue(out["formats"]["ogg"]); self.assertTrue(out["formats"]["m4a"])
        self.assertEqual(out["formats"]["opus"], out["formats"]["ogg"])
        self.assertEqual(out["missing_formats"], [])
    def test_voice_empty_rejected(self):
        with self.assertRaises(core.ApiError): core.voice(self.user, "  ")
    def test_voice_tags(self):
        out = core.voice_tags(self.user, "Hello there.")
        self.assertIn("[", out["text"]); self.assertIn("Hello", out["text"])
    def test_reply(self):
        out = core.reply(self.user, "Are we still on for tomorrow?", "Warm")
        self.assertTrue(out["reply"].strip())
    def test_reply_empty_rejected(self):
        with self.assertRaises(core.ApiError): core.reply(self.user, "")
    def test_image_validation_and_unconfigured_503(self):
        with self.assertRaises(core.ApiError) as ctx:
            core.image(self.user, "  ")
        self.assertEqual(ctx.exception.status, 422)
        with self.assertRaises(core.ApiError) as ctx:
            core.image(self.user, "a red orb", "huge")
        self.assertEqual(ctx.exception.status, 422)
        # Flag off (default): honest 503, never a fake success.
        with mock.patch.dict(os.environ, {"PA_IMAGE_ENABLED": ""}):
            with self.assertRaises(core.ApiError) as ctx:
                core.image(self.user, "a red orb")
        self.assertEqual(ctx.exception.status, 503)
    def test_image_gated_by_owner_deny_rule(self):
        assistant = core.assistant_for(self.user)
        try:
            assistant.permissions.add_rule(
                self.user, {"action_pattern": "tool.image_generate",
                            "effect": "deny"})
        finally:
            assistant.store.close()
        with mock.patch.dict(os.environ, {"PA_IMAGE_ENABLED": "1"}), \
             mock.patch.object(core.image_gen, "generate_image") as gen:
            with self.assertRaises(core.ApiError) as ctx:
                core.image(self.user, "a red orb")
        self.assertEqual(ctx.exception.status, 403)
        gen.assert_not_called()  # blocked before any provider call
    def test_image_success_passes_through(self):
        fake = {"image_base64": "AAAA", "content_type": "image/png",
                "provider": "cloudflare", "size": "square",
                "cached": False}
        with mock.patch.object(core.image_gen, "generate_image",
                               return_value=fake) as gen:
            out = core.image(self.user, "a red orb", "portrait")
        self.assertEqual(out, fake)
        gen.assert_called_once_with(self.user, "a red orb", "portrait")


    def test_image_background_validation_gate_and_success(self):
        with self.assertRaises(core.ApiError) as ctx:
            core.image_background(self.user, "  ", "AAAA")
        self.assertEqual(ctx.exception.status, 422)
        with self.assertRaises(core.ApiError) as ctx:
            core.image_background(self.user, "beach", "!!!not-b64!!!")
        self.assertEqual(ctx.exception.status, 422)
        fake = {"image_base64": "AAAA", "content_type": "image/png",
                "provider": "cloudflare", "size": "1024x768",
                "cached": False}
        with mock.patch.object(core.image_gen, "edit_image_background",
                               return_value=fake) as edit:
            out = core.image_background(
                self.user, "beach villa",
                __import__("base64").b64encode(b"photo").decode())
        self.assertEqual(out["provider"], "cloudflare")
        edit.assert_called_once_with(self.user, "beach villa", b"photo")


class StripEmotionTagsTests(unittest.TestCase):

    def test_strips_bracket_and_paren_tags(self):
        self.assertEqual(
            core.strip_emotion_tags(
                "[happy] Hello there! [whispering] It's a secret. "
                "(warm tone) Glad you're here."),
            "Hello there! It's a secret. Glad you're here.")
        self.assertEqual(
            core.strip_emotion_tags(
                "[calm but firm] We need to talk. [sighs] It matters."),
            "We need to talk. It matters.")
        self.assertEqual(
            core.strip_emotion_tags(
                "[with genuine excitement] We won! [quietly emotional] "
                "Thank you [long pause]."),
            "We won! Thank you.")
        self.assertEqual(
            core.strip_emotion_tags(
                "[speaker: 0] Hi. (in a warm tone) Welcome (laughing)."),
            "Hi. Welcome.")

    def test_strips_scoped_and_asterisk_tags(self):
        self.assertEqual(
            core.strip_emotion_tags(
                "<whisper>don't tell anyone</whisper> *laughs* ok"),
            "don't tell anyone ok")

    def test_preserves_normal_brackets(self):
        text = ("See [1] and [the report](https://example.com) "
                "(published in 2026). List: [apples, oranges], [TODO] "
                "fix `a[happy]` (see page 3), a[0], [2026-12-29], "
                "[meeting tomorrow] (bring the form). **happy** day.")
        self.assertEqual(core.strip_emotion_tags(text), text)

    def test_whitespace_tidied(self):
        self.assertEqual(core.strip_emotion_tags("Hello [sighs]."),
                         "Hello.")
        self.assertEqual(
            core.strip_emotion_tags("[calm]\nNext line."), "Next line.")


class _FakeStore:
    def close(self):
        pass


class _FakeAssistant:
    """Assistant stub whose model reply is full of tags."""
    def __init__(self, reply):
        self._reply = reply
        self.store = _FakeStore()
        self.permissions = None

    def chat(self, message):
        from types import SimpleNamespace
        return SimpleNamespace(reply=self._reply, provider="fake",
                               recalled=[])

    def execute_sensitive(self, action, fn):
        assert action == "tool.voice_generate"
        return fn()


class TaggedReplyOutputTests(unittest.TestCase):
    def test_chat_and_reply_outputs_have_no_tags(self):
        fake = _FakeAssistant("[happy] Sounds good (warm tone), see you "
                              "then! [laughs]")
        with mock.patch.object(core, "assistant_for", return_value=fake):
            self.assertEqual(core.chat("u", "hi")["reply"],
                             "Sounds good, see you then!")
            self.assertEqual(core.reply("u", "we on?")["reply"],
                             "Sounds good, see you then!")

    def test_reply_prompt_is_human_and_paste_ready(self):
        captured = {}
        fake = _FakeAssistant("yeah sounds good")
        original_chat = fake.chat
        def capturing_chat(message):
            captured["prompt"] = message
            return original_chat(message)
        fake.chat = capturing_chat
        with mock.patch.object(core, "assistant_for", return_value=fake):
            core.reply("u", "we still on for tonight?", "Like me")
        prompt = captured["prompt"]
        for phrase in ("real human", "contractions", "natural rhythm",
                       "never like an AI", "As an AI", "paste-ready",
                       "no emotion or tone tags"):
            self.assertIn(phrase, prompt)

    def test_brain_prompt_is_human_no_tags_in_messages(self):
        import io
        import json as _json
        from personal_ai.config import Config
        from personal_ai.providers import OpenRouterProvider
        captured = {}
        class FakeResponse(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
        def fake_open(request, timeout=None):
            captured["payload"] = _json.loads(request.data.decode())
            body = _json.dumps({"choices": [{"message": {
                "content": "yeah, I'm on it"}}]}).encode()
            return FakeResponse(body)
        config = Config(db_path=Path("/tmp/x.db"), provider="openrouter",
                        model="test-model",
                        api_key_env="OPENROUTER_API_KEY")
        with mock.patch.dict(os.environ,
                             {"OPENROUTER_API_KEY": "test-key"}), \
             mock.patch("personal_ai.providers.open_request",
                        side_effect=fake_open):
            OpenRouterProvider(config).reply("hi", [], [])
        system = captured["payload"]["messages"][0]["content"]
        for phrase in ("real human", "contractions", "never like an AI",
                       "As an AI", "never include emotion or tone tags"):
            self.assertIn(phrase, system)

    def test_reply_unwraps_quotes_for_paste(self):
        fake = _FakeAssistant('"[warm] Yeah, I\'m in."')
        with mock.patch.object(core, "assistant_for", return_value=fake):
            self.assertEqual(core.reply("u", "you in?")["reply"],
                             "Yeah, I'm in.")


class VoiceChatTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "PA_PROVIDER": "mock", "PA_STORE_BACKEND": "sqlite",
            "PA_DB_PATH": str(Path(self.tmp.name) / "personal_ai.db"),
            "FISH_API_KEY": "test-key",
        })
        self.env.start(); self.user = str(uuid.uuid4())

    def tearDown(self):
        self.env.stop(); self.tmp.cleanup()

    def test_voice_chat_reply_and_audio(self):
        fake = _FakeAssistant("[happy] Hey Musk, good to hear you.")
        spoken = {}
        def fake_tts(text, reference_id=None, adjustments=None, deadline=None, **k):
            spoken["text"] = text
            return b"ID3" + b"\x00" * 400
        with mock.patch.object(core, "assistant_for", return_value=fake), \
             mock.patch.object(core, "_fish_tts_one", side_effect=fake_tts), \
             mock.patch.object(core, "_cloudflare_tts",
                               side_effect=core.ApiError(503, "no cf")), \
             mock.patch.object(core, "_convert",
                               side_effect=lambda a, args: b"conv"), \
             mock.patch.object(core, "_convert_m4a",
                               return_value=b"m4abytes"):
            out = core.voice_chat(self.user, "hello there")
        self.assertEqual(out["transcript"], "hello there")
        self.assertEqual(out["reply"], "Hey Musk, good to hear you.")
        self.assertEqual(spoken["text"], "Hey Musk, good to hear you.")
        self.assertIsNone(out["audio_error"])
        self.assertEqual(set(out["formats"]), {"mp3", "ogg", "opus", "m4a"})
        # Preview-first: playback mp3 only, no ogg/m4a conversion upfront.
        self.assertTrue(out["formats"]["mp3"])
        self.assertIsNone(out["formats"]["ogg"])
        self.assertIsNone(out["formats"]["m4a"])

    def test_voice_chat_empty_and_audio_only(self):
        with self.assertRaises(core.ApiError) as ctx:
            core.voice_chat(self.user, "  ")
        self.assertEqual(ctx.exception.status, 422)
        with self.assertRaises(core.ApiError) as ctx:
            core.voice_chat(self.user, None, audio_base64="AAAA")
        self.assertEqual(ctx.exception.status, 501)

    def test_voice_chat_tts_failure_keeps_text_reply(self):
        with mock.patch.object(
                core, "_fish_tts_one",
                side_effect=core.ApiError(503, "Voice is not configured.")), \
             mock.patch.object(
                core, "_cloudflare_tts",
                side_effect=core.ApiError(503, "Cloudflare voice is not configured.")):
            out = core.voice_chat(self.user, "hello")
        self.assertTrue(out["reply"].strip())
        self.assertIsNone(out["audio_base64"])
        self.assertIn("Voice is not configured.", out["audio_error"])
        self.assertEqual(set(out["missing_formats"]),
                         {"mp3", "ogg", "opus", "m4a"})

    def test_voice_chat_owner_deny_rule_blocks_before_chat(self):
        assistant = core.assistant_for(self.user)
        try:
            assistant.permissions.add_rule(
                self.user, {"action_pattern": "tool.voice_generate",
                            "effect": "deny"})
        finally:
            assistant.store.close()
        with self.assertRaises(core.ApiError) as ctx:
            core.voice_chat(self.user, "hello")
        self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(core.conversations(self.user)["messages"], [])


class VoiceFormatsRealConversionTests(unittest.TestCase):
    def test_real_ffmpeg_ogg_opus_and_m4a(self):
        import base64
        import shutil
        import subprocess
        if not shutil.which("ffmpeg"):
            self.skipTest("ffmpeg not installed")
        mp3 = subprocess.run(
            ["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
             "sine=frequency=440:duration=1", "-c:a", "libmp3lame",
             "-f", "mp3", "pipe:1"], capture_output=True, timeout=60).stdout
        self.assertTrue(mp3)
        out = core._voice_formats(mp3)
        self.assertEqual(out["missing_formats"], [])
        ogg = base64.b64decode(out["formats"]["ogg"])
        m4a = base64.b64decode(out["formats"]["m4a"])
        self.assertTrue(ogg.startswith(b"OggS"))
        self.assertIn(b"ftypM4A", m4a[:16])
        self.assertEqual(out["formats"]["opus"], out["formats"]["ogg"])


class StreamingChatTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "PA_PROVIDER": "mock", "PA_STORE_BACKEND": "sqlite",
            "PA_DB_PATH": str(Path(self.tmp.name) / "personal_ai.db"),
        })
        self.env.start()
        self.user_a, self.user_b = str(uuid.uuid4()), str(uuid.uuid4())

    def tearDown(self):
        self.env.stop(); self.tmp.cleanup()

    def test_stream_remember_then_recall_and_isolation(self):
        events = list(core.chat_stream(
            self.user_a, "remember that my name is Ada"))
        self.assertEqual(events[-1]["type"], "done")
        self.assertIn("Remembered", events[-1]["reply"])
        events = list(core.chat_stream(self.user_a, "what is my name?"))
        deltas = "".join(e["text"] for e in events if e["type"] == "delta")
        self.assertIn("Ada", deltas)
        self.assertIn("Ada", events[-1]["reply"])
        self.assertEqual(len(core.memories(self.user_a)["memories"]), 1)
        self.assertEqual(core.conversations(self.user_b)["messages"], [])
        roles = [m["role"] for m in
                 core.conversations(self.user_a)["messages"]]
        self.assertEqual(roles, ["user", "assistant", "user", "assistant"])

    def test_stream_empty_rejected_eagerly(self):
        with self.assertRaises(core.ApiError) as ctx:
            core.chat_stream(self.user_a, "  ")
        self.assertEqual(ctx.exception.status, 422)

    def test_stream_tags_split_across_deltas_never_shown(self):
        assistant = core.assistant_for(self.user_a)

        class FakeProvider:
            name = "fake"
            def reply_stream(self, text, memories, history):
                yield "[hap"
                yield "py] Hello (warm"
                yield " tone) there! [laughs]"
        assistant.provider = FakeProvider()
        with mock.patch.object(core, "assistant_for",
                               return_value=assistant):
            events = list(core.chat_stream(self.user_a, "hi"))
        deltas = "".join(e["text"] for e in events if e["type"] == "delta")
        self.assertNotIn("[", deltas)
        self.assertNotIn("warm", deltas)
        self.assertEqual(events[-1]["reply"], "Hello there!")
        saved = core.conversations(self.user_a)["messages"]
        self.assertEqual(saved[-1]["content"], "Hello there!")


class ProviderStreamAndCapTests(unittest.TestCase):
    def _provider(self):
        from personal_ai.config import Config
        from personal_ai.providers import OpenRouterProvider
        config = Config(db_path=Path("/tmp/x.db"), provider="openrouter",
                        model="test-model",
                        api_key_env="OPENROUTER_API_KEY")
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "k"}):
            return OpenRouterProvider(config)

    def test_reply_stream_parses_sse_and_sends_stream_true(self):
        import io
        import json as _json
        captured = {}

        class FakeResponse(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        def fake_open(request, timeout=None):
            captured["payload"] = _json.loads(request.data.decode())
            lines = [
                b": OPENROUTER PROCESSING\n",
                b'data: {"choices":[{"delta":{"content":"Hel"}}]}\n',
                b"\n",
                b'data: {"choices":[{"delta":{"content":"lo"}}]}\n',
                b"data: [DONE]\n",
            ]
            return FakeResponse(b"".join(lines))

        history = [{"role": "user", "content": f"m{i}"} for i in range(20)]
        history.append({"role": "user", "content": "hi"})
        with mock.patch("personal_ai.providers.open_request",
                        side_effect=fake_open):
            chunks = list(self._provider().reply_stream("hi", [], history))
        self.assertEqual(chunks, ["Hel", "lo"])
        self.assertTrue(captured["payload"]["stream"])
        messages = captured["payload"]["messages"]
        # system + capped history (<=6, no duplicate current msg) + user
        self.assertLessEqual(len(messages), 8)
        self.assertEqual(messages[-1], {"role": "user", "content": "hi"})
        self.assertEqual(
            sum(1 for m in messages if m["content"] == "hi"), 1)


    def test_fast_routing_payload_and_caps(self):
        import io
        import json as _json
        captured = {}

        class FakeResponse(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        def fake_open(request, timeout=None):
            captured["payload"] = _json.loads(request.data.decode())
            body = _json.dumps({"choices": [{"message": {
                "content": "fast hi"}}]}).encode()
            return FakeResponse(body)

        history = [{"role": "assistant", "content": "x" * 2000}
                   for _ in range(10)]
        with mock.patch.dict(os.environ, {
                "PA_FAST_MODELS": "a/fast:free,paid/model,openrouter/free"}), \
                mock.patch("personal_ai.providers.open_request",
                           side_effect=fake_open):
            reply = self._provider().reply(
                "unique-fast-test", ["m" * 900] * 8, history)
        self.assertEqual(reply.text, "fast hi")
        payload = captured["payload"]
        self.assertEqual(payload["provider"]["sort"], "latency")
        self.assertEqual(payload["reasoning"],
                         {"effort": "minimal", "exclude": True})
        self.assertEqual(payload["max_tokens"], 160)  # adaptive short ask
        # Paid fallback entries are dropped: never silently paid.
        self.assertEqual(payload["models"],
                         ["a/fast:free", "openrouter/free"])
        total = sum(len(m["content"]) for m in payload["messages"])
        self.assertLess(total, 5200)  # was ~6900 before trimming

    def test_slow_model_fails_over_to_next_fast_free(self):
        import io
        import json as _json
        models = []

        class FakeResponse(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        def fake_open(request, timeout=None):
            payload = _json.loads(request.data.decode())
            models.append(payload["model"])
            self.assertLessEqual(timeout, 20)
            if len(models) == 1:
                raise TimeoutError("queued")
            return FakeResponse(_json.dumps({"choices": [{"message": {
                "content": "second model"}}]}).encode())

        with mock.patch.dict(os.environ, {
                "PA_FAST_MODELS": "a/slow:free,b/fast:free"}), \
                mock.patch("personal_ai.providers.open_request",
                           side_effect=fake_open):
            reply = self._provider().reply("failover-unique", [], [])
        self.assertEqual(reply.text, "second model")
        self.assertEqual(models, ["a/slow:free", "b/fast:free"])

    def test_exact_repeat_cache_replays_without_network(self):
        import io
        import json as _json
        calls = []

        class FakeResponse(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        def fake_open(request, timeout=None):
            calls.append(1)
            return FakeResponse(_json.dumps({"choices": [{"message": {
                "content": "cached reply"}}]}).encode())

        provider = self._provider()
        with mock.patch("personal_ai.providers.open_request",
                        side_effect=fake_open):
            first = provider.reply("cache-me-unique", [], [])
            second = provider.reply("cache-me-unique", [], [])
        self.assertEqual(first.text, second.text)
        self.assertEqual(len(calls), 1)


class KeepAliveTransportTests(unittest.TestCase):
    def test_connection_reused_and_http_error_preserved(self):
        import http.server
        import threading
        import urllib.error
        import urllib.request
        from personal_ai.providers import open_request
        connections = []

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            def do_GET(self):
                if self.path == "/fail":
                    body = b"nope"
                    self.send_response(401)
                else:
                    body = b"ok"
                    self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        orig_get_request = server.get_request
        def counting_get_request():
            connections.append(1)
            return orig_get_request()
        server.get_request = counting_get_request
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_address[1]}"
            for _ in range(3):
                with open_request(urllib.request.Request(base + "/"),
                                  timeout=5) as resp:
                    self.assertEqual(resp.read(), b"ok")
            self.assertEqual(len(connections), 1)  # one reused connection
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                open_request(urllib.request.Request(base + "/fail"),
                             timeout=5)
            self.assertEqual(ctx.exception.code, 401)
            self.assertEqual(ctx.exception.read(), b"nope")
        finally:
            server.shutdown()


class RefreshTests(unittest.TestCase):
    def test_refresh_returns_new_session(self):
        uid=str(uuid.uuid4())
        res={"access_token":"new","refresh_token":"rotated","expires_at":9999999999,"user":{"id":uid,"email":"a@b.c"}}
        with mock.patch.dict(os.environ,{"SUPABASE_URL":"https://x","SUPABASE_ANON_KEY":"k"}), mock.patch.object(core.pa_auth,"refresh_token_grant",return_value=res) as grant:
            out=core.refresh("old-refresh")
        grant.assert_called_once_with("old-refresh")
        self.assertEqual(out["access_token"],"new"); self.assertEqual(out["refresh_token"],"rotated"); self.assertEqual(out["expires_at"],9999999999)
    def test_refresh_empty_401(self):
        with mock.patch.dict(os.environ,{"SUPABASE_URL":"https://x","SUPABASE_ANON_KEY":"k"}):
            with self.assertRaises(core.ApiError) as c: core.refresh(" ")
        self.assertEqual(c.exception.status,401)

class VoicePreviewCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "PA_PROVIDER": "mock", "PA_STORE_BACKEND": "sqlite",
            "PA_DB_PATH": str(Path(self.tmp.name) / "personal_ai.db"),
            "FISH_API_KEY": "test-key",
        })
        self.env.start(); self.user = str(uuid.uuid4())
        core._voice_cache.clear()

    def tearDown(self):
        self.env.stop(); self.tmp.cleanup(); core._voice_cache.clear()

    def test_preview_then_lazy_formats_and_cache_hit(self):
        fish = mock.Mock(return_value=b"mp3bytes")
        with mock.patch.object(core, "_fish_tts_raw", fish), \
             mock.patch.object(core, "_convert",
                               side_effect=lambda a, args: b"conv"), \
             mock.patch.object(core, "_convert_m4a",
                               return_value=b"m4abytes"):
            preview = core.voice(self.user, "Hello Musk", preview=True)
            self.assertTrue(preview["audio_base64"])
            self.assertEqual(preview["pending_formats"],
                             ["ogg", "opus", "m4a"])
            self.assertIsNone(preview["formats"]["ogg"])
            full = core.voice_formats_for(self.user, preview["voice_id"])
            self.assertTrue(all(full["formats"].values()))
            self.assertEqual(full["missing_formats"], [])
            again = core.voice(self.user, "Hello Musk")  # cache hit
            self.assertTrue(all(again["formats"].values()))
        self.assertEqual(fish.call_count, 1)  # Fish called once only

    def test_lazy_formats_other_user_and_expired_404(self):
        with mock.patch.object(core, "_fish_tts_raw",
                               return_value=b"mp3bytes"):
            preview = core.voice(self.user, "Hello Musk", preview=True)
        with self.assertRaises(core.ApiError) as ctx:
            core.voice_formats_for(str(uuid.uuid4()),
                                   preview["voice_id"])
        self.assertEqual(ctx.exception.status, 404)
        with self.assertRaises(core.ApiError) as ctx:
            core.voice_formats_for(self.user, "0" * 64)
        self.assertEqual(ctx.exception.status, 404)
        core._voice_cache[preview["voice_id"]]["expires"] = 0
        with self.assertRaises(core.ApiError) as ctx:
            core.voice_formats_for(self.user, preview["voice_id"])
        self.assertEqual(ctx.exception.status, 404)

    def test_conversions_run_in_parallel(self):
        import time
        def slow_convert(audio, args):
            time.sleep(0.25)
            return b"conv"
        def slow_m4a(audio):
            time.sleep(0.25)
            return b"m4a"
        with mock.patch.object(core, "_convert", side_effect=slow_convert), \
             mock.patch.object(core, "_convert_m4a", side_effect=slow_m4a):
            start = time.perf_counter()
            out = core._voice_formats(b"mp3bytes")
            elapsed = time.perf_counter() - start
        self.assertEqual(out["missing_formats"], [])
        self.assertLess(elapsed, 0.45)  # sequential would be >= 0.50s

    def test_voice_adjustments_validated_and_wired(self):
        # Defaults = previous good sound; bad values are 422, and
        # no-effect Fish knobs (temperature etc.) are refused, not faked.
        self.assertEqual(core._validate_voice_adjustments(None),
                         core.VOICE_ADJUSTMENT_DEFAULTS)
        for bad in ({"volume_db": 99}, {"latency": "fast"},
                    {"mp3_bitrate": 96}, {"sample_rate": 48000},
                    {"normalize": "yes"}, {"language": "en US!"},
                    {"temperature": 0.5}, {"top_p": 0.5}):
            with self.assertRaises(core.ApiError) as ctx:
                core._validate_voice_adjustments(bad)
            self.assertEqual(ctx.exception.status, 422)
        # Adjustments reach the Fish payload; prosody is never sent
        # (free tier accepts only default speed/volume).
        seen = {}
        class Resp:
            def read(self): return b"mp3bytes"
            def __enter__(self): return self
            def __exit__(self, *exc): return False
        def fake_open(req, timeout=None):
            import json as _json
            seen.update(_json.loads(req.data.decode()))
            seen["model"] = req.headers.get("Model")
            return Resp()
        with mock.patch.object(core, "open_request", fake_open):
            core._fish_tts_one("Hello", "ref-x", {
                "latency": "normal", "mp3_bitrate": 192,
                "sample_rate": 32000, "normalize": False,
                "language": "es-MX", "volume_db": 3})
        self.assertEqual(seen["latency"], "normal")
        self.assertEqual(seen["mp3_bitrate"], 192)
        self.assertEqual(seen["sample_rate"], 32000)
        self.assertFalse(seen["normalize"])
        self.assertEqual(seen["language"], "es-MX")
        self.assertNotIn("prosody", seen)
        self.assertNotIn("temperature", seen)
        # Different adjustments = different cache entry / voice_id.
        fish = mock.Mock(return_value=b"mp3bytes")
        with mock.patch.object(core, "_fish_tts_raw", fish), \
             mock.patch.object(core, "_apply_voice_speed",
                               side_effect=lambda a, *args: a):
            one = core.voice(self.user, "Hello Musk", preview=True)
            two = core.voice(self.user, "Hello Musk", preview=True,
                             adjustments={"mp3_bitrate": 192})
        self.assertNotEqual(one["voice_id"], two["voice_id"])
        self.assertEqual(fish.call_count, 2)


class _FakeFishResponse:
    def __init__(self, payload):
        import json as _json
        self._raw = _json.dumps(payload).encode()
    def read(self):
        return self._raw
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        return False


class FishVoiceSearchCloneTests(unittest.TestCase):
    """Fish mocked at core.open_request: no network, no real key."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "PA_PROVIDER": "mock", "PA_STORE_BACKEND": "sqlite",
            "PA_DB_PATH": str(Path(self.tmp.name) / "personal_ai.db"),
            "FISH_API_KEY": "test-key",
        })
        self.env.start()
        self.user = str(uuid.uuid4())
        self.admin = {"id": str(uuid.uuid4()),
                      "email": core.DEFAULT_ADMIN_EMAIL}

    def tearDown(self):
        self.env.stop(); self.tmp.cleanup()

    def test_search_normalizes_fish_models(self):
        seen = {}
        def fake_open(req, timeout=60):
            seen["url"] = req.full_url
            seen["auth"] = req.get_header("Authorization")
            return _FakeFishResponse({
                "total": 1, "has_more": False, "items": [{
                    "_id": "abc123", "title": "Warm Narrator",
                    "description": "Calm", "tags": ["female"],
                    "languages": ["en"], "state": "trained",
                    "visibility": "public",
                    "author": {"nickname": "Fish Official"},
                    "samples": [{"title": "S", "text": "hi",
                                 "audio": "https://example.com/a.mp3"}],
                }, {"title": "no id, skipped"}]})
        with mock.patch.object(core, "open_request", side_effect=fake_open):
            out = core.voices_search(self.user, "warm narrator")
        self.assertIn("title=warm+narrator", seen["url"])
        self.assertTrue(seen["url"].startswith(
            "https://api.fish.audio/model?"))
        self.assertEqual(seen["auth"], "Bearer test-key")
        self.assertEqual(len(out["voices"]), 1)
        voice = out["voices"][0]
        self.assertEqual(voice["reference_id"], "abc123")
        self.assertEqual(voice["name"], "Warm Narrator")
        self.assertEqual(voice["samples"][0]["audio"],
                         "https://example.com/a.mp3")

    def test_search_missing_key_503_and_fish_error_502(self):
        with mock.patch.dict(os.environ, {"FISH_API_KEY": ""}):
            with self.assertRaises(core.ApiError) as ctx:
                core.voices_search(self.user, "x")
            self.assertEqual(ctx.exception.status, 503)
        import urllib.error
        def denied(req, timeout=60):
            raise urllib.error.HTTPError(req.full_url, 401, "no", {}, None)
        with mock.patch.object(core, "open_request", side_effect=denied):
            with self.assertRaises(core.ApiError) as ctx:
                core.voices_search(self.user, "x")
        self.assertEqual(ctx.exception.status, 502)
        self.assertIn("API key", ctx.exception.detail)

    def test_clone_creates_private_model(self):
        seen = {}
        def fake_open(req, timeout=60):
            seen["url"] = req.full_url
            seen["body"] = req.data
            seen["type"] = req.get_header("Content-type")
            return _FakeFishResponse({
                "_id": "clone42", "title": "My Voice",
                "state": "trained", "visibility": "private",
                "languages": ["en"], "tags": []})
        with mock.patch.object(core, "open_request", side_effect=fake_open):
            out = core.voice_clone(
                self.admin, "My Voice", b"fake-audio-bytes",
                filename="me.mp3", content_type="audio/mpeg",
                consent=True, transcript="hello world")
        self.assertEqual(out["reference_id"], "clone42")
        self.assertTrue(out["ready"])
        self.assertEqual(seen["url"], "https://api.fish.audio/model")
        self.assertIn("multipart/form-data", seen["type"])
        for needle in (b'name="type"', b"tts", b'name="title"',
                       b"My Voice", b"train_mode", b"fast",
                       b"visibility", b"private", b'name="voices"',
                       b"fake-audio-bytes", b"hello world"):
            self.assertIn(needle, seen["body"])

    def test_clone_gates_and_validation(self):
        fish = mock.Mock(side_effect=AssertionError("Fish must not run"))
        with mock.patch.object(core, "open_request", fish):
            # Non-admin: creates models on the owner's Fish account.
            with self.assertRaises(core.ApiError) as ctx:
                core.voice_clone({"id": self.user,
                                  "email": "other@example.com"},
                                 "V", b"audio", filename="a.mp3",
                                 consent=True)
            self.assertEqual(ctx.exception.status, 403)
            # Consent is required.
            with self.assertRaises(core.ApiError) as ctx:
                core.voice_clone(self.admin, "V", b"audio",
                                 filename="a.mp3", consent=False)
            self.assertEqual(ctx.exception.status, 422)
            # Bad format / empty sample / no name.
            for kwargs in ({"filename": "a.txt"},
                           {"filename": "a.mp3"}):
                with self.assertRaises(core.ApiError):
                    core.voice_clone(self.admin, "V",
                                     b"" if kwargs["filename"]
                                     == "a.mp3" else b"audio",
                                     consent=True, **kwargs)
            with self.assertRaises(core.ApiError):
                core.voice_clone(self.admin, "  ", b"audio",
                                 filename="a.mp3", consent=True)
        fish.assert_not_called()

    def _synthetic_mov(self, seconds=32, audio=True):
        """Real .mov bytes via ffmpeg lavfi (stereo AAC + video),
        like an iPhone clip Safari could not decode."""
        import subprocess
        exe = core._ffmpeg_executable()
        if not exe:
            self.skipTest("ffmpeg not available")
        out = Path(self.tmp.name) / "synth.mov"
        argv = [exe, "-hide_banner", "-v", "error", "-y",
                "-f", "lavfi", "-i",
                f"testsrc=duration={seconds}:size=64x64:rate=5"]
        if audio:
            argv += ["-f", "lavfi", "-i",
                     "sine=frequency=440:sample_rate=48000:"
                     f"duration={seconds}",
                     "-map", "0:v", "-map", "1:a",
                     "-c:v", "mpeg4", "-c:a", "aac", "-ac", "2"]
        else:
            argv += ["-map", "0:v", "-c:v", "mpeg4"]
        argv += ["-shortest", str(out)]
        subprocess.run(argv, check=True, capture_output=True,
                       timeout=60)
        return out.read_bytes()

    def test_clone_video_extracted_server_side_then_fish(self):
        # iPhone Safari decodeAudioData failed: original .mov
        # uploads, server extracts mono 24kHz <=30s WAV, Fish gets
        # only that WAV (never the raw video).
        mov = self._synthetic_mov(seconds=32)
        seen = {}
        def fake_open(req, timeout=60):
            seen["body"] = req.data
            return _FakeFishResponse({
                "_id": "movclone1", "title": "My Voice",
                "state": "training", "visibility": "private"})
        with mock.patch.object(core, "open_request",
                               side_effect=fake_open):
            out = core.voice_clone(
                self.admin, "My Voice", mov,
                filename="677df562-5a00-4c5c.mov",
                content_type="video/quicktime", consent=True)
        self.assertEqual(out["reference_id"], "movclone1")
        self.assertTrue(out["extracted_from_video"])
        self.assertIn(b"voice-sample.wav", seen["body"])
        self.assertIn(b"audio/wav", seen["body"])
        self.assertIn(b"RIFF", seen["body"])
        self.assertNotIn(mov[:64], seen["body"])
        # Extracted WAV itself: mono, 24 kHz, trimmed to 30s.
        import io, wave
        wav = core._extract_clone_audio(mov, "mov")
        with wave.open(io.BytesIO(wav)) as handle:
            self.assertEqual(handle.getnchannels(), 1)
            self.assertEqual(handle.getframerate(), 24000)
            seconds = handle.getnframes() / handle.getframerate()
        self.assertLessEqual(seconds, 30.1)
        self.assertGreater(seconds, 29.0)

    def test_clone_video_multipart_roundtrip(self):
        mov = self._synthetic_mov(seconds=3)
        body, content_type = core._multipart_body(
            [("name", "Uploaded Voice"), ("consent", "true")],
            "audio", "clip.mov", "video/quicktime", mov)
        with mock.patch.object(
                core, "open_request",
                side_effect=lambda req, timeout=60: _FakeFishResponse(
                    {"_id": "movup1", "title": "Uploaded Voice",
                     "state": "training", "visibility": "private"})):
            out = core.voice_clone_multipart(self.admin, body,
                                             content_type)
        self.assertEqual(out["reference_id"], "movup1")
        self.assertTrue(out["extracted_from_video"])

    def test_clone_bad_video_honest_error_fish_not_called(self):
        fish = mock.Mock(side_effect=AssertionError("Fish must not run"))
        with mock.patch.object(core, "open_request", fish):
            # Corrupt bytes with a video name/type.
            with self.assertRaises(core.ApiError) as ctx:
                core.voice_clone(self.admin, "V", b"not a video",
                                 filename="clip.mov",
                                 content_type="video/quicktime",
                                 consent=True)
            self.assertEqual(ctx.exception.status, 422)
            self.assertIn("extract", ctx.exception.detail)
            # Real video with no audio track.
            silent = self._synthetic_mov(seconds=2, audio=False)
            with self.assertRaises(core.ApiError) as ctx:
                core.voice_clone(self.admin, "V", silent,
                                 filename="clip.mp4",
                                 content_type="video/mp4",
                                 consent=True)
            self.assertEqual(ctx.exception.status, 422)
            # Unknown container still rejected plainly.
            with self.assertRaises(core.ApiError) as ctx:
                core.voice_clone(self.admin, "V", b"data",
                                 filename="clip.avi",
                                 content_type="video/x-msvideo",
                                 consent=True)
            self.assertEqual(ctx.exception.status, 422)
        fish.assert_not_called()

    def test_clone_video_gates_before_extraction(self):
        extract = mock.Mock(
            side_effect=AssertionError("extract must not run"))
        fish = mock.Mock(side_effect=AssertionError("Fish must not run"))
        with mock.patch.object(core, "_extract_clone_audio", extract), \
                mock.patch.object(core, "open_request", fish):
            # Consent checkbox still required for video.
            with self.assertRaises(core.ApiError) as ctx:
                core.voice_clone(self.admin, "V", b"video",
                                 filename="clip.mov", consent=False)
            self.assertEqual(ctx.exception.status, 422)
            self.assertIn("permission", ctx.exception.detail)
            # Non-admin still blocked.
            with self.assertRaises(core.ApiError) as ctx:
                core.voice_clone({"id": self.user,
                                  "email": "other@example.com"},
                                 "V", b"video", filename="clip.mov",
                                 consent=True)
            self.assertEqual(ctx.exception.status, 403)
            # Oversize video: 413 before extraction.
            with mock.patch.object(core, "CLONE_VIDEO_MAX_BYTES", 4):
                with self.assertRaises(core.ApiError) as ctx:
                    core.voice_clone(self.admin, "V", b"12345",
                                     filename="clip.mov",
                                     consent=True)
            self.assertEqual(ctx.exception.status, 413)
            self.assertIn("64 MB", ctx.exception.detail)
        extract.assert_not_called()
        fish.assert_not_called()

    def test_clone_extract_argv_safe_timeout_and_cleanup(self):
        import subprocess
        seen = {}
        def fake_run(argv, **kwargs):
            seen["argv"] = argv
            seen["kwargs"] = kwargs
            raise subprocess.TimeoutExpired(argv, kwargs.get("timeout"))
        with mock.patch.object(core, "_ffmpeg_executable",
                               return_value="/usr/bin/ffmpeg"), \
                mock.patch.object(core._subprocess, "run",
                                  side_effect=fake_run):
            with self.assertRaises(core.ApiError) as ctx:
                core._extract_clone_audio(b"video-bytes", "mov")
        self.assertEqual(ctx.exception.status, 504)
        argv = seen["argv"]
        self.assertIsInstance(argv, list)  # no shell string
        self.assertNotIn("shell", seen["kwargs"])
        self.assertIn("-protocol_whitelist", argv)
        self.assertEqual(argv[argv.index("-t") + 1], "30")
        self.assertEqual(argv[argv.index("-ac") + 1], "1")
        self.assertEqual(argv[argv.index("-ar") + 1], "24000")
        src = argv[argv.index("-i") + 1]
        self.assertTrue(src.endswith("input.mov"))
        self.assertFalse(Path(src).exists())  # temp dir cleaned
        self.assertGreater(seen["kwargs"]["timeout"], 0)
        # No ffmpeg anywhere: honest 503, not a fake success.
        with mock.patch.object(core, "_ffmpeg_executable",
                               return_value=None):
            with self.assertRaises(core.ApiError) as ctx:
                core._extract_clone_audio(b"video", "mov")
        self.assertEqual(ctx.exception.status, 503)
        self.assertIn("m4a", ctx.exception.detail)

    def test_clone_extracted_wav_still_accepted(self):
        seen = {}
        def fake_open(req, timeout=60):
            seen["body"] = req.data
            return _FakeFishResponse({
                "_id": "wavclone1", "title": "My Voice",
                "state": "training", "visibility": "private"})
        with mock.patch.object(core, "open_request",
                               side_effect=fake_open):
            out = core.voice_clone(
                self.admin, "My Voice", b"RIFF....WAVEfmt ",
                filename="677df562.wav", content_type="audio/wav",
                consent=True)
        self.assertEqual(out["reference_id"], "wavclone1")
        self.assertFalse(out["extracted_from_video"])
        self.assertIn(b"voice-sample.wav", seen["body"])
        self.assertIn(b"audio/wav", seen["body"])

    def test_clone_fish_failure_is_not_fake_success(self):
        for payload in ({"state": "failed", "_id": "x"},
                        {"state": "trained"}):  # no id
            with mock.patch.object(
                    core, "open_request",
                    side_effect=lambda req, timeout=60, p=payload:
                    _FakeFishResponse(p)):
                with self.assertRaises(core.ApiError) as ctx:
                    core.voice_clone(self.admin, "V", b"audio",
                                     filename="a.wav", consent=True)
            self.assertEqual(ctx.exception.status, 502)

    def test_clone_multipart_roundtrip(self):
        body, content_type = core._multipart_body(
            [("name", "Uploaded Voice"), ("consent", "true")],
            "audio", "sample.m4a", "audio/mp4", b"\x00\x01audio")
        with mock.patch.object(
                core, "open_request",
                side_effect=lambda req, timeout=60: _FakeFishResponse(
                    {"_id": "up1", "title": "Uploaded Voice",
                     "state": "training", "visibility": "private"})):
            out = core.voice_clone_multipart(self.admin, body,
                                             content_type)
        self.assertEqual(out["reference_id"], "up1")
        self.assertEqual(out["state"], "training")
        self.assertFalse(out["ready"])  # honest: not trained yet
        with self.assertRaises(core.ApiError) as ctx:
            core.voice_clone_multipart(self.admin, b"junk", "text/plain")
        self.assertEqual(ctx.exception.status, 422)

    def test_owner_deny_rule_blocks_search(self):
        assistant = core.assistant_for(self.user)
        try:
            assistant.permissions.add_rule(
                self.user, {"action_pattern": "tool.voice_generate",
                            "effect": "deny"})
        finally:
            assistant.store.close()
        fish = mock.Mock(side_effect=AssertionError("Fish must not run"))
        with mock.patch.object(core, "open_request", fish):
            with self.assertRaises(core.ApiError) as ctx:
                core.voices_search(self.user, "x")
        self.assertEqual(ctx.exception.status, 403)
        fish.assert_not_called()


class PreviewFirstSingleFormatTests(unittest.TestCase):
    """Musk flow: preview mp3 only, listen, then convert ONLY the
    chosen download/share format — never all formats upfront."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "PA_PROVIDER": "mock", "PA_STORE_BACKEND": "sqlite",
            "PA_DB_PATH": str(Path(self.tmp.name) / "personal_ai.db"),
            "FISH_API_KEY": "test-key",
        })
        self.env.start(); self.user = str(uuid.uuid4())
        core._voice_cache.clear()

    def tearDown(self):
        self.env.stop(); self.tmp.cleanup(); core._voice_cache.clear()

    def test_preview_then_only_chosen_format_converts(self):
        ogg = mock.Mock(return_value=b"oggbytes")
        m4a = mock.Mock(return_value=b"m4abytes")
        with mock.patch.object(core, "_fish_tts_one",
                               return_value=b"ID3" + b"\x00" * 400), \
             mock.patch.object(core, "_cloudflare_tts",
                               side_effect=core.ApiError(503, "no cf")), \
             mock.patch.object(core, "_convert", ogg), \
             mock.patch.object(core, "_convert_m4a", m4a):
            preview = core.voice(self.user, "Hello", preview=True)
            self.assertTrue(preview["formats"]["mp3"])
            self.assertIsNone(preview["formats"]["ogg"])
            ogg.assert_not_called(); m4a.assert_not_called()
            # WhatsApp pick: ogg only, m4a still untouched.
            out = core.voice_formats_for(self.user, preview["voice_id"],
                                         format="ogg")
            self.assertTrue(out["formats"]["ogg"])
            self.assertIsNone(out["formats"]["m4a"])
            self.assertIsNone(out["formats"]["mp3"])
            ogg.assert_called_once(); m4a.assert_not_called()
            # Signal pick later: m4a only, ogg not reconverted.
            out = core.voice_formats_for(self.user, preview["voice_id"],
                                         format="m4a")
            self.assertTrue(out["formats"]["m4a"])
            ogg.assert_called_once(); m4a.assert_called_once()

    def test_voice_single_format_and_invalid_format(self):
        ogg = mock.Mock(return_value=b"oggbytes")
        m4a = mock.Mock(return_value=b"m4abytes")
        with mock.patch.object(core, "_fish_tts_one",
                               return_value=b"ID3" + b"\x00" * 400), \
             mock.patch.object(core, "_cloudflare_tts",
                               side_effect=core.ApiError(503, "no cf")), \
             mock.patch.object(core, "_convert", ogg), \
             mock.patch.object(core, "_convert_m4a", m4a):
            out = core.voice(self.user, "Hello", format="opus")
            self.assertTrue(out["formats"]["opus"])
            self.assertIsNone(out["formats"]["m4a"])
            ogg.assert_called_once(); m4a.assert_not_called()
            with self.assertRaises(core.ApiError) as ctx:
                core.voice(self.user, "Hello", format="flac")
            self.assertEqual(ctx.exception.status, 422)
            with self.assertRaises(core.ApiError):
                core.voice_formats_for(self.user, out["voice_id"],
                                       format="flac")

    def test_voice_pace_generation_preview_share_and_validation(self):
        # Pace steers Fish generation (direction + pauses), never
        # pitch/tempo post-processing Musk rejected.
        fish = mock.Mock(return_value=b"mp3bytes")
        seen = []
        def fake_convert(audio, args):
            seen.append((audio, list(args)))
            return b"conv"
        long_text = ("Well I do not know if you truly mean to make me "
                     "angry or not but you still have not done what I "
                     "asked and that was supposed to make me happy "
                     "because I waited a long time")
        with mock.patch.object(core, "_fish_tts_raw", fish), \
             mock.patch.object(core, "_convert", side_effect=fake_convert), \
             mock.patch.object(core, "_convert_m4a", return_value=b"m4a"):
            preview = core.voice(self.user, long_text, preview=True, pace=-3)
            self.assertEqual(preview["pace"], -3.0)
            import base64 as _b64
            self.assertEqual(_b64.b64decode(preview["audio_base64"]),
                             b"mp3bytes")  # no post-processed audio
            directed = fish.call_args[0][0]
            self.assertIn("very calm and gentle", directed)
            self.assertIn("speaking slowly", directed)
            self.assertTrue("[long pause]" in directed
                            or "[deep breath]" in directed)
            self.assertNotIn("lower-pitched", directed)
            self.assertFalse(any("atempo" in a or "rubberband" in a
                                 for _, args in seen for a in args))
            out = core.voice_formats_for(self.user, preview["voice_id"],
                                         format="ogg")
            self.assertTrue(out["formats"]["ogg"])
            fast = core.voice(self.user, long_text, preview=True, pace=3)
            self.assertEqual(fast["pace"], 3.0)
            self.assertNotEqual(fast["voice_id"], preview["voice_id"])
            self.assertIn("speaking fast and smoothly",
                          fish.call_args[0][0])
            # Legacy speed/pitch map to generation pace, not audio FX.
            legacy = core.voice(self.user, "Hello", preview=True,
                                speed=0.75)
            self.assertEqual(legacy["pace"], -1.0)
            for bad_pace in (-4, 4, "calm"):
                with self.assertRaises(core.ApiError) as ctx:
                    core.voice(self.user, "Hello", pace=bad_pace)
                self.assertEqual(ctx.exception.status, 422)

    def test_voice_chat_converts_nothing(self):
        ogg = mock.Mock(side_effect=AssertionError("no ogg upfront"))
        m4a = mock.Mock(side_effect=AssertionError("no m4a upfront"))
        with mock.patch.object(core, "_fish_tts_one",
                               return_value=b"ID3" + b"\x00" * 400), \
             mock.patch.object(core, "_cloudflare_tts",
                               side_effect=core.ApiError(503, "no cf")), \
             mock.patch.object(core, "_convert", ogg), \
             mock.patch.object(core, "_convert_m4a", m4a):
            out = core.voice_chat(self.user, "hello")
        self.assertTrue(out["audio_base64"])
        self.assertTrue(out["formats"]["mp3"])
        self.assertIsNone(out["formats"]["ogg"])
        self.assertIsNone(out["formats"]["m4a"])


class VoiceSpeedTests(unittest.TestCase):
    def test_chunks_split_on_sentences(self):
        text = " ".join(f"Sentence number {i} is here now."
                        for i in range(30))
        chunks = core._split_voice_chunks(text)
        self.assertGreater(len(chunks), 1)
        # Small first preview chunk; later chunks merge sentences up
        # to 600 chars so long notes are a few Fish calls, not ~11
        # self-queueing ones (Jan 2 long-note timeout).
        self.assertLessEqual(len(chunks[0]), 160)
        self.assertTrue(all(len(c) <= 600 for c in chunks[1:]))
        self.assertLessEqual(len(chunks), 4)
        self.assertEqual(core._split_voice_chunks("Hi."), ["Hi."])

    def test_expanded_1600_char_note_is_few_chunks(self):
        # Jan 2 live case shape: ~1,000-char tagged message, Calm &
        # slow, pace/tag expansion past ~1,600 chars. It must chunk
        # into a small first preview + a few large later calls that
        # fit one bounded-parallel wave, words fully preserved.
        import re as _re
        text = " ".join(
            f"[warmly] Sentence number {i} is here now, and it "
            f"makes me happy today." for i in range(12))
        directed = core._fish_pace_direction(text, -2)
        self.assertGreater(len(directed), 1500)
        chunks = core._anchored_chunks(directed)
        self.assertLessEqual(len(chunks), 5)
        plain = lambda s: _re.sub(r"\[[^\]]*\]", " ", s).split()
        self.assertEqual(plain(" ".join(chunks)), plain(directed))
        self.assertLessEqual(len(plain(chunks[0])), 30)  # small first
        for chunk in chunks[1:]:
            # 600-char merge + steady anchor, well under Fish ~1000.
            self.assertLessEqual(len(chunk), 700)
            self.assertEqual(chunk.count("["), chunk.count("]"))

    def test_fish_chunk_timeout_scales_with_chunk_length(self):
        self.assertEqual(core._fish_chunk_timeout("x" * 100), 90.0)
        self.assertEqual(core._fish_chunk_timeout("x" * 200), 90.0)
        self.assertGreater(core._fish_chunk_timeout("x" * 400), 90.0)
        self.assertEqual(core._fish_chunk_timeout("x" * 600), 180.0)
        self.assertEqual(core._fish_chunk_timeout("x" * 900), 180.0)

    def test_long_note_synthesizes_in_parallel(self):
        import threading as _th, time as _t
        text = " ".join(f"Sentence number {i} is here now today."
                        for i in range(40))
        calls = []
        active = [0, 0]  # current, max concurrent Fish calls
        lock = _th.Lock()
        def fake(chunk, ref=None, adjustments=None):
            with lock:
                calls.append(chunk)
                active[0] += 1
                active[1] = max(active[1], active[0])
            _t.sleep(0.3)
            with lock:
                active[0] -= 1
            return b"mp3"
        start = _t.time()
        with mock.patch.object(core, "_fish_tts_one", side_effect=fake), \
             mock.patch.object(core, "_concat_mp3",
                               side_effect=lambda p: b"".join(p)):
            out = core._fish_tts_raw(text)
        elapsed = _t.time() - start
        self.assertGreaterEqual(len(calls), 3)
        self.assertLess(elapsed, 0.3 * len(calls) * 0.75)  # parallel
        # Bounded: never more than 3 Fish calls at once for one note,
        # so chunks do not queue at Fish behind their own siblings.
        self.assertLessEqual(active[1], core._VOICE_CHUNK_PARALLEL)
        self.assertEqual(out, b"mp3" * len(calls))

    def test_fish_payload_low_latency(self):
        seen = {}
        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b"audio"
        def fake_open(req, timeout=None):
            import json as _json
            seen.update(_json.loads(req.data)); seen["timeout"] = timeout
            return Resp()
        with mock.patch.dict(os.environ, {"FISH_API_KEY": "test"}), \
             mock.patch.object(core, "open_request", side_effect=fake_open):
            self.assertEqual(core._fish_tts_one("Hello"), b"audio")
        # Minimal known-good payload: defaults omitted, no chunking
        # knobs (s3 manages chunking). Single attempt, up to 90s:
        # direct s3-pro-free succeeded in 44s on 2026-12-30 while the
        # old 25s cap always failed a >25s free-tier queue.
        self.assertEqual(set(seen) - {"timeout"},
                         {"text", "reference_id", "format",
                          "mp3_bitrate"})
        # Explicit 64 kbps: omitting it let Fish use its higher
        # default bitrate (bigger, slower audio than UI promised).
        self.assertEqual(seen["mp3_bitrate"], 64)
        self.assertEqual(seen["timeout"], 90.0)

    def test_fish_timeout_single_attempt_then_fails_fast_on_duplicate(self):
        payloads = []
        timeouts = []
        def fake_open(req, timeout=None):
            import json as _json
            payloads.append(_json.loads(req.data))
            timeouts.append(timeout)
            raise TimeoutError("timed out")
        core._fish_failures.clear()
        with mock.patch.dict(os.environ, {"FISH_API_KEY": "test"}), \
             mock.patch.object(core, "open_request", side_effect=fake_open):
            with self.assertRaises(core.ApiError) as ctx:
                core._fish_tts_one("Hello", "ref-x",
                                   {"latency": "normal", "language": "en"})
            self.assertIn("no reply within 90 seconds",
                          ctx.exception.detail)
            # ONE attempt only: no plain-payload regeneration.
            self.assertEqual(len(payloads), 1)
            self.assertEqual(timeouts, [90.0])
            self.assertEqual(payloads[0]["latency"], "normal")
            # Immediate duplicate (stream -> JSON fallback) fails fast
            # without calling Fish again.
            with self.assertRaises(core.ApiError):
                core._fish_tts_one("Hello", "ref-x",
                                   {"latency": "normal", "language": "en"})
            self.assertEqual(len(payloads), 1)
        core._fish_failures.clear()

    def test_fish_timeout_env_capped_at_90(self):
        with mock.patch.dict(os.environ, {"PA_FISH_TIMEOUT": "300"}):
            self.assertEqual(core._fish_timeout(), 90.0)
        with mock.patch.dict(os.environ, {"PA_FISH_TIMEOUT": "junk"}):
            self.assertEqual(core._fish_timeout(), 90.0)

    def test_fish_concurrent_duplicate_shares_one_call(self):
        import threading as _th, time as _t
        calls = []
        class Resp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b"audio"
        def slow_open(req, timeout=None):
            calls.append(1); _t.sleep(0.3); return Resp()
        core._fish_failures.clear()
        results = []
        with mock.patch.dict(os.environ, {"FISH_API_KEY": "test"}), \
             mock.patch.object(core, "open_request",
                               side_effect=slow_open):
            threads = [_th.Thread(
                target=lambda: results.append(
                    core._fish_tts_one("Hello", "ref-x")))
                for _ in range(3)]
            for t in threads: t.start()
            for t in threads: t.join()
        self.assertEqual(results, [b"audio"] * 3)
        self.assertEqual(len(calls), 1)  # no duplicate regeneration
        core._fish_failures.clear()

    def test_fish_rate_limit_and_400_not_retried(self):
        import io, urllib.error as _ue
        for code, status in ((429, 429), (400, 502)):
            calls = []
            def failing(req, timeout=None, code=code):
                calls.append(1)
                raise _ue.HTTPError(req.full_url, code, "no", {},
                                    io.BytesIO(b"{}"))
            core._fish_failures.clear()
            with mock.patch.dict(os.environ, {"FISH_API_KEY": "test"}), \
                 mock.patch.object(core, "open_request",
                                   side_effect=failing):
                with self.assertRaises(core.ApiError) as ctx:
                    core._fish_tts_one("Hello", "ref-x",
                                       {"mp3_bitrate": 192})
                self.assertEqual(ctx.exception.status, status)
                self.assertEqual(len(calls), 1)  # single attempt
            core._fish_failures.clear()

    def test_pace_direction_calm_left_fast_right(self):
        self.assertIn("calm and gentle", core._fish_pace_direction("Hi", -1.5))
        self.assertIn("breath breaks", core._fish_pace_direction("Hi", -3))
        self.assertIn("fast and smoothly", core._fish_pace_direction("Hi", 3))
        self.assertEqual(core._fish_pace_direction("Hi", 0), "Hi")
        self.assertEqual(core._validate_voice_pace(1.24), 1.0)
        self.assertEqual(core._validate_voice_pace(-2.76), -3.0)
        self.assertEqual(core._resolve_voice_pace(None, 1.5, None), 1.5)
        self.assertEqual(core._resolve_voice_pace(-2, 2.0, 3), -2.0)

    def test_preview_stream_yields_first_chunk_and_caches(self):
        import time as _t
        text = " ".join(f"Sentence number {i} is here now today."
                        for i in range(20))
        def fake(chunk, ref=None, adjustments=None):
            _t.sleep(0.2); return b"mp3:" + chunk[:4].encode()
        with mock.patch.object(core, "_fish_tts_one", side_effect=fake), \
             mock.patch.object(core, "_fish_tts_stream",
                               side_effect=lambda c, r=None, a=None:
                               iter([fake(c)])), \
             mock.patch.object(core, "_concat_mp3",
                               side_effect=lambda parts: b"|".join(parts)):
            voice_id, stream = core.voice_preview_stream("stream-user", text)
            start = _t.time(); first = next(stream)
            first_at = _t.time() - start
            rest = b"".join(stream)
        self.assertTrue(first.startswith(b"mp3:"))
        self.assertLess(first_at, 0.45)  # first chunk, not whole note
        self.assertIn(b"mp3:", rest)
        entry = core._voice_cache_get(voice_id)
        self.assertIsNotNone(entry)
        self.assertEqual(entry["user_id"], "stream-user")

    def test_long_tagged_calm_note_is_never_truncated(self):
        # Jan 2 bug: a 934-char tagged note at Calm & slow expands
        # (pace direction + pauses + steady anchoring) well past
        # 1000 chars; chunking used to cap at [:1000] and silently
        # cut the note mid-message, then cache the partial audio.
        import re as _re
        text = " ".join(
            f"[warmly] Sentence number {i} is here now, and it "
            f"makes me happy today." for i in range(14))
        self.assertGreater(len(text), 900)
        directed = core._fish_pace_direction(text, -2)
        self.assertGreater(len(directed), 1000)  # expansion is real
        chunks = core._anchored_chunks(directed)
        plain = lambda s: _re.sub(r"\[[^\]]*\]", " ", s).split()
        self.assertEqual(plain(" ".join(chunks)), plain(directed))
        self.assertIn("number 13", chunks[-1])

    def test_preview_stream_marker_and_complete_cache(self):
        text = " ".join(f"Sentence number {i} is here now today."
                        for i in range(20))
        def fake(chunk, ref=None, adjustments=None):
            return b"mp3:" + chunk[:4].encode()
        with mock.patch.object(core, "_fish_tts_one", side_effect=fake), \
             mock.patch.object(core, "_fish_tts_stream",
                               side_effect=lambda c, r=None, a=None:
                               iter([fake(c)])), \
             mock.patch.object(core, "_concat_mp3",
                               side_effect=lambda parts: b"|".join(parts)):
            voice_id, stream = core.voice_preview_stream(
                "marker-user", text)
            body = b"".join(stream)
        self.assertTrue(body.endswith(core.VOICE_STREAM_END_MARKER))
        entry = core._voice_cache_get(voice_id)
        self.assertIsNotNone(entry)
        self.assertNotIn(core.VOICE_STREAM_END_MARKER, entry["audio"])

    def test_later_chunk_failure_no_marker_no_cache(self):
        text = " ".join(f"Sentence number {i} is here now today."
                        for i in range(20))
        calls = []
        def fake(chunk, ref=None, adjustments=None):
            calls.append(chunk)
            # Later chunks are large now (600 chars): this note has
            # two of them, so fail the second later chunk.
            if len(calls) > 1:
                raise core.ApiError(502, "Fish Audio took too long.")
            return b"mp3:" + chunk[:4].encode()
        with mock.patch.object(core, "_fish_tts_one", side_effect=fake), \
             mock.patch.object(core, "_fish_tts_stream",
                               side_effect=lambda c, r=None, a=None:
                               iter([b"mp3:first"])):
            voice_id, stream = core.voice_preview_stream(
                "fail-user", text)
            received = []
            with self.assertRaises(core.ApiError):
                for piece in stream:
                    received.append(piece)
        # Partial audio may have streamed for preview, but it is
        # never marked complete and never cached as the note.
        self.assertNotIn(core.VOICE_STREAM_END_MARKER, b"".join(received))
        self.assertIsNone(core._voice_cache_get(voice_id))

    def test_concat_and_ogg_conversion_keep_full_duration(self):
        import shutil, subprocess, tempfile
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg/ffprobe not available")
        def tone(freq, seconds=5):
            proc = subprocess.run(
                ["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                 f"sine=frequency={freq}:duration={seconds}",
                 "-codec:a", "libmp3lame", "-b:a", "64k", "-f", "mp3",
                 "pipe:1"], capture_output=True, timeout=30)
            return proc.stdout
        def duration(audio, suffix):
            with tempfile.NamedTemporaryFile(suffix=suffix) as tmp:
                tmp.write(audio); tmp.flush()
                proc = subprocess.run(
                    ["ffprobe", "-v", "error", "-show_entries",
                     "format=duration", "-of", "csv=p=0", tmp.name],
                    capture_output=True, timeout=30)
            return float(proc.stdout.decode().strip())
        parts = [tone(400), tone(500), tone(600)]
        joined = core._concat_mp3(parts)
        self.assertGreater(duration(joined, ".mp3"), 14.0)
        ogg = core._convert(
            joined, ["-ac", "1", "-ar", "48000", "-c:a", "libopus",
                     "-b:a", "32k", "-f", "ogg"])
        self.assertTrue(ogg)
        self.assertGreater(duration(ogg, ".ogg"), 14.0)

    def test_first_sentence_chunk_lands_first(self):
        text = ("Hello there friend. This is a second sentence that "
                "keeps going with more words to say today. And a "
                "third sentence follows here now.")
        chunks = core._split_voice_chunks(text)
        self.assertEqual(chunks[0], "Hello there friend.")
        self.assertGreater(len(chunks), 1)
        # Pace direction tags are never sliced in half by chunking.
        for pace in (-2, 2):
            directed = core._fish_pace_direction(text, pace)
            for chunk in core._anchored_chunks(directed):
                self.assertEqual(chunk.count("["), chunk.count("]"),
                                 chunk)
                self.assertTrue(
                    chunk.split("]")[-1].strip(), chunk)

    def test_pace_preview_streams_first_chunk(self):
        import time as _t
        text = ("Hello there friend. This is a second sentence that "
                "keeps going with more words to say today. And a "
                "third sentence follows here now.")
        seen = []
        def fake(chunk, ref=None, adjustments=None):
            seen.append(chunk); _t.sleep(0.25)
            return b"mp3:" + chunk[-12:].encode()
        with mock.patch.object(core, "_fish_tts_one",
                               side_effect=fake), \
             mock.patch.object(core, "_fish_tts_stream",
                               side_effect=lambda c, r=None, a=None:
                               iter([fake(c)])), \
             mock.patch.object(core, "_concat_mp3",
                               side_effect=lambda parts:
                               b"|".join(parts)):
            voice_id, stream = core.voice_preview_stream(
                "pace-stream-user", text, pace=-2)
            start = _t.time(); first = next(stream)
            first_at = _t.time() - start
            rest = b"".join(stream)
        # Pace no longer waits for the whole note: first chunk at
        # ~one Fish call, chunks ran in parallel.
        self.assertLess(first_at, 0.45)
        self.assertTrue(first.startswith(b"mp3:"))
        self.assertIn(b"mp3:", rest)
        self.assertTrue(any("calm and gentle" in c for c in seen))
        self.assertIsNotNone(core._voice_cache_get(voice_id))

    def test_first_chunk_clause_split_lands_sooner(self):
        text = ("Hello there my friend, this opening sentence keeps "
                "going with many more words to say today. Then a "
                "second sentence follows here with more words.")
        chunks = core._split_voice_chunks(text)
        self.assertLessEqual(len(chunks[0]), 75)
        self.assertTrue(chunks[0].endswith(","))
        self.assertIn("second sentence", " ".join(chunks))

    def test_fish_stream_yields_bytes_before_complete(self):
        import time as _t
        pieces = [b"aaa", b"bbb", b"ccc"]
        class Resp:
            def __init__(self): self.i = 0
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read1(self, n=-1):
                if self.i >= len(pieces): return b""
                _t.sleep(0.15)
                piece = pieces[self.i]; self.i += 1; return piece
        with mock.patch.dict(os.environ, {"FISH_API_KEY": "test"}), \
             mock.patch.object(core, "open_request",
                               return_value=Resp()):
            stream = core._fish_tts_stream("Stream speed test unique")
            start = _t.time(); first = next(stream)
            first_at = _t.time() - start
            rest = b"".join(stream)
        self.assertEqual(first, b"aaa")
        self.assertLess(first_at, 0.3)  # first bytes, not whole chunk
        self.assertEqual(first + rest, b"aaabbbccc")

    def test_prewarm_pools_connection(self):
        from personal_ai import providers
        fake_conn = mock.Mock()
        with mock.patch.object(providers, "_proxy_configured",
                               return_value=False), \
             mock.patch.object(providers.http.client,
                               "HTTPSConnection",
                               return_value=fake_conn), \
             mock.patch.dict(providers._pool, {}, clear=True):
            self.assertTrue(providers.prewarm_connection(
                "https://api.fish.audio/v1/tts"))
            fake_conn.connect.assert_called_once()
            self.assertEqual(
                providers._pool[("https", "api.fish.audio", 443)],
                [fake_conn])


if __name__ == "__main__":
    unittest.main()
