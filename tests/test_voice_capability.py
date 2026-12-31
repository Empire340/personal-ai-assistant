"""Live-voice capability: prompt knows the app can speak; /voice
default voice works for a non-admin without leaking reference IDs."""
import os
import unittest
from pathlib import Path
from unittest import mock

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api import core  # noqa: E402
from personal_ai.config import Config  # noqa: E402
from personal_ai.providers import GeminiProvider  # noqa: E402


class _FakeStore:
    def close(self):
        pass


class _FakeAssistant:
    def __init__(self):
        self.store = _FakeStore()
        self.permissions = None

    def execute_sensitive(self, action, fn):
        assert action == "tool.voice_generate"
        return fn()


class VoiceCapabilityPromptTests(unittest.TestCase):
    def test_system_prompt_knows_app_can_hear_and_speak(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "test"}):
            provider = GeminiProvider(Config(
                db_path=Path("/tmp/x.db"), provider="gemini",
                model="gemini-3.5-flash-lite"))
        system = provider._messages(
            "Can you respond back to me in voice?", [], [])[0]["content"]
        for phrase in ("live voice listening", "dictation",
                       "speaking your replies aloud",
                       "selected voice", "Voice Studio",
                       "Image Studio", "Smart Reply",
                       "Never claim you are text-only",
                       "cannot do audio"):
            self.assertIn(phrase, system)


class DefaultVoiceNonAdminTests(unittest.TestCase):
    def test_voice_preview_uses_server_default_for_non_admin(self):
        seen = {}

        def fake_tts(user_id, text, reference_id, *args, **kwargs):
            seen.update(user_id=user_id, text=text,
                        reference_id=reference_id)
            return "key123", {"audio": b"mp3-bytes"}

        with mock.patch.object(core, "assistant_for",
                               return_value=_FakeAssistant()), \
                mock.patch.object(core, "_tts_cached", fake_tts):
            payload = core.voice("non-admin-user", "Hello there.",
                                 reference_id=None, preview=True)
        # No reference sent by client -> server default voice applies
        # inside _tts_cached/_fish_tts_one; nothing admin-only needed.
        self.assertIsNone(seen["reference_id"])
        self.assertEqual(seen["user_id"], "non-admin-user")
        self.assertTrue(payload["audio_base64"])
        # Reference ID never leaks back to the client.
        self.assertNotIn("reference_id", payload)
        self.assertNotIn(core.DEFAULT_REFERENCE_ID, str(payload))

    def test_default_reference_resolves_without_env(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FISH_REFERENCE_ID", None)
            key = core._voice_cache_key("u", "hi", None)
        self.assertEqual(len(key), 64)


if __name__ == "__main__":
    unittest.main()
