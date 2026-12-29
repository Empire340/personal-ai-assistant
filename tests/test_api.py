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
        def fake_urlopen(request, timeout=None):
            captured["payload"] = _json.loads(request.data.decode())
            body = _json.dumps({"choices": [{"message": {
                "content": "yeah, I'm on it"}}]}).encode()
            return FakeResponse(body)
        config = Config(db_path=Path("/tmp/x.db"), provider="openrouter",
                        model="test-model",
                        api_key_env="OPENROUTER_API_KEY")
        with mock.patch.dict(os.environ,
                             {"OPENROUTER_API_KEY": "test-key"}), \
             mock.patch("personal_ai.providers.urllib.request.urlopen",
                        side_effect=fake_urlopen):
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
        def fake_tts(text, reference_id=None):
            spoken["text"] = text
            return b"mp3bytes"
        with mock.patch.object(core, "assistant_for", return_value=fake), \
             mock.patch.object(core, "_fish_tts_raw", side_effect=fake_tts), \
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
        self.assertTrue(all(out["formats"].values()))

    def test_voice_chat_empty_and_audio_only(self):
        with self.assertRaises(core.ApiError) as ctx:
            core.voice_chat(self.user, "  ")
        self.assertEqual(ctx.exception.status, 422)
        with self.assertRaises(core.ApiError) as ctx:
            core.voice_chat(self.user, None, audio_base64="AAAA")
        self.assertEqual(ctx.exception.status, 501)

    def test_voice_chat_tts_failure_keeps_text_reply(self):
        with mock.patch.object(
                core, "_fish_tts_raw",
                side_effect=core.ApiError(503, "Voice is not configured.")):
            out = core.voice_chat(self.user, "hello")
        self.assertTrue(out["reply"].strip())
        self.assertIsNone(out["audio_base64"])
        self.assertEqual(out["audio_error"], "Voice is not configured.")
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


if __name__ == "__main__":
    unittest.main()
