"""Discord direct voice-note send: mocked Discord, no live calls."""
import base64
import io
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

CHANNEL = "1473474881285787917"
AUDIO = b"OggS" + b"\x00" * 23 + b"OpusHead" + b"\x01" * 64
WAVEFORM = base64.b64encode(bytes([10, 80, 200, 40])).decode()
FAKE_TOKEN = "fake-bot-token-for-tests-only"


class _FakeStore:
    def close(self):
        pass


class _FakeAssistant:
    store = _FakeStore()

    def execute_sensitive(self, action, fn):
        assert action == "tool.voice_generate"
        return fn()


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def _http_error(code, payload):
    return urllib.error.HTTPError(
        "https://discord.com/api/v10/channels/x/messages", code,
        "error", {}, io.BytesIO(json.dumps(payload).encode()))


class DiscordVoiceTests(unittest.TestCase):
    def setUp(self):
        self.user = str(uuid.uuid4())
        self.env = mock.patch.dict(
            os.environ, {"DISCORD_BOT_TOKEN": FAKE_TOKEN})
        self.env.start()
        self.assistant = mock.patch.object(
            core, "assistant_for", return_value=_FakeAssistant())
        self.assistant.start()

    def tearDown(self):
        self.assistant.stop()
        self.env.stop()

    def send(self, **overrides):
        kwargs = dict(channel_id=CHANNEL, audio=AUDIO,
                      filename="voice message.ogg",
                      content_type="audio/ogg", duration_secs=4.5,
                      waveform=WAVEFORM)
        kwargs.update(overrides)
        return core.discord_send_voice(self.user, **kwargs)

    def test_success_posts_native_voice_message(self):
        captured = {}

        def fake_open(req, timeout=60):
            captured["url"] = req.full_url
            captured["headers"] = dict(req.header_items())
            captured["body"] = req.data
            return _Resp(json.dumps(
                {"id": "123456789012345678", "flags": 8192}).encode())

        with mock.patch.object(core, "open_request", fake_open):
            result = self.send()
        self.assertTrue(result["sent"])
        self.assertEqual(result["channel_id"], CHANNEL)
        self.assertEqual(
            captured["url"],
            f"https://discord.com/api/v10/channels/{CHANNEL}/messages")
        headers = {k.lower(): v for k, v in captured["headers"].items()}
        self.assertEqual(headers["authorization"], f"Bot {FAKE_TOKEN}")
        body = captured["body"]
        self.assertIn(b'"flags": 8192', body)
        self.assertIn(b'"duration_secs": 4.5', body)
        self.assertIn(WAVEFORM.encode(), body)
        self.assertIn(b'filename="voice message.ogg"', body)
        self.assertIn(AUDIO, body)
        self.assertNotIn(b'"content"', body)
        self.assertNotIn(FAKE_TOKEN, str(result))

    def test_missing_token_is_clear_503_and_no_call(self):
        with mock.patch.dict(os.environ, {"DISCORD_BOT_TOKEN": ""}), \
                mock.patch.object(core, "open_request") as opener:
            with self.assertRaises(core.ApiError) as ctx:
                self.send()
        self.assertEqual(ctx.exception.status, 503)
        self.assertIn("DISCORD_BOT_TOKEN is missing",
                      ctx.exception.detail)
        opener.assert_not_called()

    def test_unknown_channel_and_no_permission_errors(self):
        cases = [
            (404, {"code": 10003}, 404, "could not find that channel"),
            (403, {"code": 50001}, 403, "cannot post in that channel"),
            (403, {"code": 50013}, 403, "Attach Files"),
            (401, {"code": 0}, 502, "rejected the bot token"),
        ]
        for status, payload, expected, text in cases:
            with self.subTest(status=status, payload=payload):
                def fake_open(req, timeout=60, _s=status, _p=payload):
                    raise _http_error(_s, _p)
                with mock.patch.object(core, "open_request", fake_open):
                    with self.assertRaises(core.ApiError) as ctx:
                        self.send()
                self.assertEqual(ctx.exception.status, expected)
                self.assertIn(text, ctx.exception.detail)
                self.assertNotIn(FAKE_TOKEN, ctx.exception.detail)

    def test_validation_rejects_bad_inputs_before_discord(self):
        bad = [
            dict(channel_id="123"),
            dict(channel_id="not-a-channel"),
            dict(audio=b""),
            dict(audio=b"not ogg opus at all"),
            dict(duration_secs=0),
            dict(duration_secs="soon"),
            dict(waveform="!!!not-base64!!!"),
            dict(waveform=""),
        ]
        with mock.patch.object(core, "open_request") as opener:
            for overrides in bad:
                with self.subTest(overrides=overrides):
                    with self.assertRaises(core.ApiError) as ctx:
                        self.send(**overrides)
                    self.assertEqual(ctx.exception.status, 422)
        opener.assert_not_called()

    def test_multipart_round_trip(self):
        body, content_type = core._multipart_body(
            [("channel_id", CHANNEL), ("duration_secs", "4.5"),
             ("waveform", WAVEFORM)],
            "audio", "voice message.ogg", "audio/ogg", AUDIO)
        with mock.patch.object(
                core, "open_request",
                return_value=_Resp(json.dumps(
                    {"id": "9", "flags": 8192}).encode())):
            result = core.discord_send_voice_multipart(
                self.user, body, content_type)
        self.assertTrue(result["sent"])

    def test_unmarked_attachment_is_not_fake_success(self):
        with mock.patch.object(
                core, "open_request",
                return_value=_Resp(json.dumps(
                    {"id": "9", "flags": 0}).encode())):
            with self.assertRaises(core.ApiError) as ctx:
                self.send()
        self.assertEqual(ctx.exception.status, 502)
        self.assertIn("did not mark it as a native voice message",
                      ctx.exception.detail)


if __name__ == "__main__":
    unittest.main()
