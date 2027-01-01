"""Live TTS race: Fish selected voice vs Cloudflare Aura (mocked).

No network, no real keys. Studio mode must stay Fish-only.
"""
import os
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from api import core  # noqa: E402

MP3 = b"ID3" + b"\x00" * 400
MP3_B = b"\xff\xfb" + b"\x11" * 400


class LiveTtsRaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "PA_PROVIDER": "mock", "PA_STORE_BACKEND": "sqlite",
            "PA_DB_PATH": str(Path(self.tmp.name) / "personal_ai.db"),
            "FISH_API_KEY": "test-key",
            "CLOUDFLARE_ACCOUNT_ID": "acct-test",
            "CLOUDFLARE_API_TOKEN": "token-test",
        })
        self.env.start()
        self.user = str(uuid.uuid4())
        core._voice_cache.clear()
        core._tts_attempts.clear()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()
        core._voice_cache.clear()

    def test_fast_cloudflare_beats_slow_fish(self):
        def slow_fish(*a, **k):
            time.sleep(1.0)
            return MP3
        start = time.perf_counter()
        with mock.patch.object(core, "_fish_tts_one", side_effect=slow_fish), \
             mock.patch.object(core, "_cloudflare_tts", return_value=MP3_B):
            out = core.voice(self.user, "Hello there.", preview=True,
                             mode="live")
        self.assertLess(time.perf_counter() - start, 0.8)
        self.assertEqual(out["provider"], "cloudflare")
        self.assertEqual(out["tts_provider"], "cloudflare")
        self.assertTrue(out["audio_base64"])

    def test_gemini_primary_fast_win_never_starts_fish(self):
        fish = mock.Mock(return_value=MP3)
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "g-test"}), \
             mock.patch.object(core, "_fish_tts_one", fish), \
             mock.patch.object(core, "_gemini_tts", return_value=MP3_B), \
             mock.patch.object(core, "_cloudflare_tts",
                               side_effect=core.ApiError(502, "CF.")), \
             mock.patch.object(core, "_groq_tts",
                               side_effect=core.ApiError(502, "Groq.")):
            out = core.voice(self.user, "Hello there.", preview=True,
                             mode="live")
        self.assertEqual(out["provider"], "gemini")
        fish.assert_not_called()
        fish_attempt = [a for a in core.last_tts_attempts()
                        if a["provider"] == "fish"][-1]
        self.assertEqual(fish_attempt["outcome"], "not_started")
        self.assertEqual(fish_attempt["error_class"],
                         "FastWinnerBeforeFishGrace")

    def test_fish_starts_after_grace_when_fast_providers_slow(self):
        def slow_gemini(text, deadline=None, **k):
            time.sleep(1.0)
            return MP3_B
        fish = mock.Mock(return_value=MP3)
        with mock.patch.dict(os.environ,
                             {"GEMINI_API_KEY": "g-test",
                              "PA_LIVE_TTS_FISH_GRACE_S": "0.05"}), \
             mock.patch.object(core, "_fish_tts_one", fish), \
             mock.patch.object(core, "_gemini_tts",
                               side_effect=slow_gemini), \
             mock.patch.object(core, "_cloudflare_tts",
                               side_effect=core.ApiError(502, "CF.")), \
             mock.patch.object(core, "_groq_tts",
                               side_effect=core.ApiError(502, "Groq.")):
            start = time.perf_counter()
            out = core.voice(self.user, "Hello there.", preview=True,
                             mode="live")
        self.assertEqual(out["provider"], "fish")
        fish.assert_called_once()
        self.assertLess(time.perf_counter() - start, 0.8)

    def test_fast_fish_wins_and_keeps_selected_voice(self):
        def slow_cf(text, **k):
            time.sleep(1.0)
            return MP3_B
        fish = mock.Mock(return_value=MP3)
        with mock.patch.dict(os.environ,
                             {"PA_LIVE_TTS_FISH_GRACE_S": "0"}), \
             mock.patch.object(core, "_fish_tts_one", fish), \
             mock.patch.object(core, "_cloudflare_tts", side_effect=slow_cf):
            out = core.voice(self.user, "Hello there.", preview=True,
                             mode="live", reference_id="ref-selected")
        self.assertEqual(out["provider"], "fish")
        self.assertEqual(fish.call_args.args[1], "ref-selected")

    def test_fish_failure_falls_back_to_cloudflare(self):
        with mock.patch.object(
                core, "_fish_tts_one",
                side_effect=core.ApiError(502, "Fish down.")), \
             mock.patch.object(core, "_cloudflare_tts", return_value=MP3_B):
            out = core.voice(self.user, "Hello there.", preview=True,
                             mode="live")
        self.assertEqual(out["provider"], "cloudflare")

    def test_invalid_audio_never_wins(self):
        with mock.patch.object(core, "_fish_tts_one",
                               return_value=b"<html>error</html>"), \
             mock.patch.object(core, "_cloudflare_tts", return_value=MP3_B):
            out = core.voice(self.user, "Hello there.", preview=True,
                             mode="live")
        self.assertEqual(out["provider"], "cloudflare")

    def test_both_fail_is_honest_error(self):
        with mock.patch.object(
                core, "_fish_tts_one",
                side_effect=core.ApiError(502, "Fish down.")), \
             mock.patch.object(
                core, "_cloudflare_tts",
                side_effect=core.ApiError(502, "Cloudflare down.")):
            with self.assertRaises(core.ApiError) as ctx:
                core.voice(self.user, "Hello there.", preview=True,
                           mode="live")
        self.assertIn("Fish down", ctx.exception.detail)
        self.assertIn("Cloudflare down", ctx.exception.detail)

    def test_race_timeout(self):
        def slow(*a, **k):
            time.sleep(2.0)
            return MP3
        with mock.patch.dict(os.environ, {"PA_LIVE_TTS_TIMEOUT_S": "2"}), \
             mock.patch.object(core, "_live_tts_timeout", return_value=0.3), \
             mock.patch.object(core, "_fish_tts_one", side_effect=slow), \
             mock.patch.object(core, "_cloudflare_tts", side_effect=slow):
            start = time.perf_counter()
            with self.assertRaises(core.ApiError) as ctx:
                core.voice(self.user, "Hello there.", preview=True,
                           mode="live")
        self.assertLess(time.perf_counter() - start, 1.5)
        self.assertIn("too long", ctx.exception.detail)

    def test_studio_mode_never_calls_cloudflare(self):
        cf = mock.Mock(return_value=MP3_B)
        with mock.patch.object(core, "_fish_tts_raw", return_value=MP3), \
             mock.patch.object(core, "_cloudflare_tts", cf):
            out = core.voice(self.user, "Studio note.", preview=True)
        cf.assert_not_called()
        self.assertEqual(out["provider"], "fish")

    def test_cloudflare_audio_not_served_as_studio_note(self):
        # Aura wins live; the same text in Studio must still call Fish
        # (separate cache key), never silently substitute Aura audio.
        with mock.patch.object(
                core, "_fish_tts_one",
                side_effect=core.ApiError(502, "Fish down.")), \
             mock.patch.object(core, "_cloudflare_tts", return_value=MP3_B):
            live = core.voice(self.user, "Same text.", preview=True,
                              mode="live")
        self.assertEqual(live["provider"], "cloudflare")
        fish = mock.Mock(return_value=MP3)
        with mock.patch.object(core, "_fish_tts_raw", fish):
            studio = core.voice(self.user, "Same text.", preview=True)
        fish.assert_called_once()
        self.assertEqual(studio["provider"], "fish")
        self.assertNotEqual(live["voice_id"], studio["voice_id"])

    def test_cloudflare_request_shape_and_binary_mp3(self):
        seen = {}

        class Resp:
            headers = {"Content-Type": "audio/mpeg"}
            status = 200
            _sent = False
            def read(self, amt=None):
                if self._sent: return b""
                self._sent = True
                return MP3_B
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False

        def fake_open(req, timeout=None):
            import json
            seen["url"] = req.full_url
            seen["body"] = json.loads(req.data.decode())
            seen["auth"] = req.get_header("Authorization")
            return Resp()

        with mock.patch.object(core, "open_request", side_effect=fake_open):
            audio = core._cloudflare_tts("Hello there.")
        self.assertEqual(audio, MP3_B)
        self.assertIn("/ai/run/@cf/deepgram/aura-2-en", seen["url"])
        self.assertEqual(seen["body"]["text"], "Hello there.")
        # Minimal documented payload only. Explicit
        # encoding="mp3"/container="none" caused production
        # HTTP 400s; Aura defaults already return MPEG.
        self.assertEqual(set(seen["body"]), {"text", "speaker"})
        self.assertIn(seen["body"]["speaker"], core._CF_TTS_SPEAKERS)
        self.assertTrue(seen["auth"].startswith("Bearer "))


    def test_cloudflare_json_envelope(self):
        import base64, json
        body = json.dumps({"success": True, "result": {
            "audio": base64.b64encode(MP3_B).decode()}}).encode()
        class Resp:
            headers = {"Content-Type": "application/json"}
            status = 200
            _sent = False
            def read(self, amt=None):
                if self._sent: return b""
                self._sent = True
                return body
            def __enter__(self): return self
            def __exit__(self, *exc): return False
        with mock.patch.object(core, "open_request",
                               return_value=Resp()):
            self.assertEqual(core._cloudflare_tts("Hi."), MP3_B)

    def test_drip_feed_body_hits_total_deadline(self):
        # Per-recv socket timeouts reset on every chunk; the total
        # deadline must still cut a drip-feeding provider.
        class Drip:
            headers = {"Content-Type": "audio/mpeg"}
            status = 200
            closed = False
            def read1(self, amt=-1):
                time.sleep(0.05)
                return b"\xff\xfb" + b"\x00" * 100
            def close(self): self.closed = True
            def __enter__(self): return self
            def __exit__(self, *exc): return False
        drip = Drip()
        start = time.perf_counter()
        with mock.patch.object(core, "open_request", return_value=drip):
            with self.assertRaises(core.ApiError) as ctx:
                core._cloudflare_tts(
                    "Hi.", deadline=time.monotonic() + 0.2)
        self.assertLess(time.perf_counter() - start, 1.0)
        self.assertEqual(ctx.exception.error_class, "TimeoutError")
        self.assertTrue(drip.closed)

    def test_gemini_tts_shape_and_pcm_parse(self):
        import base64, json
        seen = {}
        body = json.dumps({"candidates": [{"content": {"parts": [
            {"inlineData": {"mimeType": "audio/L16;rate=24000",
                            "data": base64.b64encode(
                                b"\x01\x00" * 1000).decode()}}]}}]}
        ).encode()
        class Resp:
            headers = {"Content-Type": "application/json"}
            status = 200
            _sent = False
            def read(self, amt=None):
                if self._sent: return b""
                self._sent = True
                return body
            def __enter__(self): return self
            def __exit__(self, *exc): return False
        def fake_open(req, timeout=None):
            seen["url"] = req.full_url
            seen["body"] = json.loads(req.data.decode())
            seen["key"] = req.get_header("X-goog-api-key")
            return Resp()
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "g-test"}), \
             mock.patch.object(core, "open_request",
                               side_effect=fake_open), \
             mock.patch.object(core, "_to_mp3",
                               return_value=MP3) as conv:
            self.assertEqual(core._gemini_tts("Hello."), MP3)
        self.assertIn("gemini-2.5-flash-preview-tts:generateContent",
                      seen["url"])
        cfg = seen["body"]["generationConfig"]
        self.assertEqual(cfg["responseModalities"], ["AUDIO"])
        self.assertEqual(
            cfg["speechConfig"]["voiceConfig"]
               ["prebuiltVoiceConfig"]["voiceName"], "Charon")
        self.assertEqual(conv.call_args.args[3][-3:],
                         ["24000", "-ac", "1"])

    def test_groq_tts_shape_and_wav(self):
        import json
        seen = {}
        wav = b"RIFF" + b"\x00" * 1000
        class Resp:
            headers = {"Content-Type": "audio/wav"}
            status = 200
            _sent = False
            def read(self, amt=None):
                if self._sent: return b""
                self._sent = True
                return wav
            def __enter__(self): return self
            def __exit__(self, *exc): return False
        def fake_open(req, timeout=None):
            seen["url"] = req.full_url
            seen["body"] = json.loads(req.data.decode())
            return Resp()
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "q-test"}), \
             mock.patch.object(core, "open_request",
                               side_effect=fake_open), \
             mock.patch.object(core, "_to_mp3", return_value=MP3):
            self.assertEqual(core._groq_tts("Hello."), MP3)
        self.assertTrue(seen["url"].endswith("/audio/speech"))
        self.assertEqual(seen["body"]["model"],
                         "canopylabs/orpheus-v1-english")
        self.assertEqual(seen["body"]["voice"], "troy")
        self.assertEqual(seen["body"]["response_format"], "wav")
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "q-test"}):
            with self.assertRaises(core.ApiError):
                core._groq_tts("x" * 201)

    def test_gemini_wins_when_fish_and_cloudflare_fail(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "g-test"}), \
             mock.patch.object(core, "_fish_tts_one",
                               side_effect=core.ApiError(502, "Fish.")), \
             mock.patch.object(core, "_cloudflare_tts",
                               side_effect=core.ApiError(502, "CF.")), \
             mock.patch.object(core, "_gemini_tts", return_value=MP3_B):
            out = core.voice(self.user, "Hello there.", preview=True,
                             mode="live")
        self.assertEqual(out["provider"], "gemini")

    def test_diagnostics_recorded_without_text(self):
        core._tts_attempts.clear()
        with mock.patch.dict(os.environ,
                             {"PA_LIVE_TTS_FISH_GRACE_S": "0"}), \
             mock.patch.object(
                core, "_fish_tts_one",
                side_effect=core.ApiError(502, "Fish down.",
                                          http_status=429,
                                          error_class="HTTPError")), \
             mock.patch.object(
                core, "_cloudflare_tts",
                side_effect=lambda text, deadline=None, **k: (
                    time.sleep(0.05), MP3_B)[1]):
            core.voice(self.user, "Secret sentence here.",
                       preview=True, mode="live")
        # Loser diagnostics may land just after the winner returns.
        for _ in range(50):
            attempts = core.last_tts_attempts()
            if any(a["provider"] == "fish" for a in attempts):
                break
            time.sleep(0.01)
        by = {a["provider"]: a for a in attempts}
        self.assertEqual(by["cloudflare"]["outcome"], "success")
        self.assertEqual(by["fish"]["status"], 429)
        self.assertEqual(by["fish"]["error_class"], "HTTPError")
        self.assertNotIn("Secret", str(attempts))

    def test_saturated_fish_gate_skips_not_queues(self):
        acquired = [core._fish_tts_gate.acquire(blocking=False)
                    for _ in range(4)]
        try:
            start = time.perf_counter()
            with mock.patch.object(core, "_cloudflare_tts",
                                   return_value=MP3_B):
                out = core.voice(self.user, "Hello there.",
                                 preview=True, mode="live")
            self.assertLess(time.perf_counter() - start, 1.0)
            self.assertEqual(out["provider"], "cloudflare")
        finally:
            for ok in acquired:
                if ok:
                    core._fish_tts_gate.release()

    def test_cloudflare_400_safe_code_and_category(self):
        import io, json, urllib.error
        body = json.dumps({"success": False, "errors": [{
            "code": 7003,
            "message": "Invalid encoding/container for secret text"}]}
        ).encode()
        def fake_open(req, timeout=None):
            raise urllib.error.HTTPError(
                req.full_url, 400, "Bad Request", {}, io.BytesIO(body))
        with mock.patch.object(core, "open_request",
                               side_effect=fake_open):
            with self.assertRaises(core.ApiError) as ctx:
                core._cloudflare_tts("Secret sentence.")
        self.assertEqual(ctx.exception.http_status, 400)
        self.assertEqual(ctx.exception.error_code, 7003)
        self.assertEqual(ctx.exception.error_category,
                         "invalid_audio_format")
        self.assertNotIn("secret", ctx.exception.detail.lower())
        self.assertNotIn("Secret", str(ctx.exception.__dict__))

    def test_safe_provider_error_categories(self):
        code, category = core._safe_provider_error(
            b'{"error":{"code":"bad_speaker","message":"unknown speaker"}}')
        self.assertEqual((code, category),
                         ("bad_speaker", "invalid_speaker"))
        code, category = core._safe_provider_error(b"not json")
        self.assertEqual((code, category), (None, "http_error"))

    def test_gemini_aura_groq_start_together_losers_cancelled(self):
        import threading
        barrier = threading.Barrier(3)
        cancelled = []

        def racer(name, delay, audio):
            def fn(text, deadline=None, cancel_event=None):
                barrier.wait(timeout=2)  # all three start together
                if delay:
                    # Cooperative loser: wakes the moment the
                    # winner cancels the race.
                    if cancel_event.wait(timeout=2):
                        cancelled.append(name)
                    return audio
                time.sleep(0.05)
                return audio
            return fn

        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "g-test",
                                          "GROQ_API_KEY": "q-test"}), \
             mock.patch.object(core, "_gemini_tts",
                               side_effect=racer("gemini", 0, MP3_B)), \
             mock.patch.object(core, "_cloudflare_tts",
                               side_effect=racer("cloudflare", 1, MP3)), \
             mock.patch.object(core, "_groq_tts",
                               side_effect=racer("groq", 1, MP3)):
            start = time.perf_counter()
            out = core.voice(self.user, "Race together now.",
                             preview=True, mode="live")
        self.assertLess(time.perf_counter() - start, 1.0)
        self.assertEqual(out["provider"], "gemini")
        self.assertEqual(out["tts_provider"], "gemini")
        for _ in range(100):
            if len(cancelled) == 2:
                break
            time.sleep(0.01)
        self.assertEqual(sorted(cancelled), ["cloudflare", "groq"])
        for _ in range(100):
            attempts = core.last_tts_attempts()
            outcomes = {a["provider"]: a["outcome"] for a in attempts}
            if outcomes.get("cloudflare") == "cancelled" and \
                    outcomes.get("groq") == "cancelled":
                break
            time.sleep(0.01)
        self.assertEqual(outcomes["gemini"], "success")
        self.assertEqual(outcomes["cloudflare"], "cancelled")
        self.assertEqual(outcomes["groq"], "cancelled")

    def test_groq_only_races_when_configured_and_short(self):
        groq = mock.Mock(return_value=MP3)
        # Not configured: never started, no diagnostics noise.
        with mock.patch.object(core, "_groq_tts", groq), \
             mock.patch.object(core, "_cloudflare_tts",
                               return_value=MP3_B):
            out = core.voice(self.user, "No groq key here.",
                             preview=True, mode="live")
        self.assertEqual(out["provider"], "cloudflare")
        groq.assert_not_called()
        self.assertNotIn("groq", {a["provider"]
                                  for a in core.last_tts_attempts()})
        # Configured but over Orpheus 200-char cap: skipped, Aura wins.
        core._voice_cache.clear()
        core._tts_attempts.clear()
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "q-test"}), \
             mock.patch.object(core, "_groq_tts", groq), \
             mock.patch.object(core, "_cloudflare_tts",
                               return_value=MP3_B):
            out = core.voice(self.user, "Long sentence. " * 20,
                             preview=True, mode="live")
        self.assertEqual(out["provider"], "cloudflare")
        groq.assert_not_called()

    def test_invalid_audio_recorded_as_error_not_success(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "g-test"}), \
             mock.patch.object(core, "_gemini_tts",
                               return_value=b"<html>nope</html>"), \
             mock.patch.object(core, "_cloudflare_tts",
                               side_effect=lambda text, **k: (
                                   time.sleep(0.05), MP3_B)[1]):
            out = core.voice(self.user, "Invalid first.",
                             preview=True, mode="live")
        self.assertEqual(out["provider"], "cloudflare")
        gemini = [a for a in core.last_tts_attempts()
                  if a["provider"] == "gemini"][-1]
        self.assertEqual(gemini["outcome"], "error")
        self.assertEqual(gemini["error_class"], "InvalidAudio")

    def test_bad_mode_rejected(self):
        with self.assertRaises(core.ApiError) as ctx:
            core.voice(self.user, "Hello.", preview=True, mode="fast")
        self.assertEqual(ctx.exception.status, 422)


if __name__ == "__main__":
    unittest.main()
