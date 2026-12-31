"""Automatic provider racing: slow first must not block fast second."""
import io
import json
import os
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from personal_ai.config import Config
from personal_ai.providers import (ChainProvider, GeminiProvider,
                                   ProviderNotConfigured, ProviderReply,
                                   get_provider, last_provider_attempts)


class Fake:
    def __init__(self, name, delay=0, text=None, chunks=None, error=None):
        self.name = name
        self.config = SimpleNamespace(model=f"{name}-model")
        self.delay, self.text, self.chunks, self.error = delay, text, chunks, error
        self.calls = 0

    def reply(self, *_):
        self.calls += 1
        time.sleep(self.delay)
        if self.error:
            raise self.error
        return ProviderReply(self.text, self.name, self.config.model)

    def reply_stream(self, *_):
        self.calls += 1
        time.sleep(self.delay)
        if self.error:
            raise self.error
        yield from (self.chunks or [])


class RaceTests(unittest.TestCase):
    def test_reply_fast_second_wins(self):
        os.environ["PA_RACE_STAGGER_MS"] = "0"
        self.addCleanup(os.environ.pop, "PA_RACE_STAGGER_MS", None)
        chain = ChainProvider([
            Fake("gemini", delay=0.6, text="slow"),
            Fake("cloudflare", delay=0.01, text="fast")])
        started = time.monotonic()
        reply = chain.reply("q", [], [])
        self.assertLess(time.monotonic() - started, 0.35)
        self.assertEqual((reply.text, reply.provider, reply.model),
                         ("fast", "cloudflare", "cloudflare-model"))
        self.assertEqual(chain.name, "cloudflare")
        self.assertTrue(any(a["outcome"] == "abandoned"
                            for a in last_provider_attempts()))

    def test_stream_winner_only_no_duplicate(self):
        os.environ["PA_RACE_STAGGER_MS"] = "0"
        self.addCleanup(os.environ.pop, "PA_RACE_STAGGER_MS", None)
        chain = ChainProvider([
            Fake("gemini", delay=0.5, chunks=["slow1", "slow2"]),
            Fake("groq", delay=0.01, chunks=["fast1", "", "fast2"])])
        started = time.monotonic()
        chunks = list(chain.reply_stream("q", [], []))
        self.assertLess(time.monotonic() - started, 0.35)
        self.assertEqual(chunks, ["fast1", "fast2"])
        self.assertEqual(chain.last_provider, "groq")

    def test_all_fail_reply_and_stream(self):
        os.environ["PA_RACE_STAGGER_MS"] = "0"
        self.addCleanup(os.environ.pop, "PA_RACE_STAGGER_MS", None)
        chain = ChainProvider([
            Fake("gemini", error=TimeoutError("x")),
            Fake("groq", error=ValueError("y"))])
        with self.assertRaises(ProviderNotConfigured):
            chain.reply("q", [], [])
        with self.assertRaises(ProviderNotConfigured):
            list(chain.reply_stream("q", [], []))

    def test_locked_gemini_single_provider(self):
        cfg = Config(db_path=Path("/tmp/x.db"), provider="gemini",
                     model="gemini-3.8-flash", model_locked=True,
                     model_selection="gemini:gemini-3.8-flash")
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "g",
                                          "OPENROUTER_API_KEY": "o"}):
            provider = get_provider(cfg)
        self.assertIsInstance(provider, GeminiProvider)
        self.assertNotIsInstance(provider, ChainProvider)

    def test_first_text_deadline_despite_keepalives(self):
        # Keepalive lines arriving past deadline must not reset it.
        cfg = Config(db_path=Path("/tmp/x.db"), provider="gemini",
                     model="gemini-3.5-flash-lite")
        lines = []
        class SlowKeepalive(io.BytesIO):
            def readline(self, limit=-1):
                time.sleep(0.08)
                return b": keepalive\n"
            def __enter__(self): return self
            def __exit__(self, *a): return False
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "g",
                                          "PA_STREAM_TIMEOUT_S": "0"}), \
                mock.patch("personal_ai.providers.open_request",
                           return_value=SlowKeepalive()):
            # env 0 falls back to default in _env_int usage; patch timeout
            # by calling _stream_once directly with 0.15s.
            provider = GeminiProvider(cfg)
            started = time.monotonic()
            with self.assertRaises(TimeoutError):
                list(provider._stream_once(object(), 0.15, []))
            self.assertLess(time.monotonic() - started, 0.5)

    def test_default_timeouts_and_openrouter_candidates_raced(self):
        env = {"GEMINI_API_KEY": "g", "OPENROUTER_API_KEY": "o"}
        with mock.patch.dict(os.environ, env):
            for key in ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN",
                        "GROQ_API_KEY", "PA_FAST_MODELS"):
                os.environ.pop(key, None)
            chain = get_provider(Config(
                db_path=Path("/tmp/x.db"), provider="gemini",
                model="gemini-3.5-flash-lite"))
        names = [p.name for p in chain.providers]
        self.assertEqual(names[0], "gemini")
        self.assertEqual(names.count("openrouter"), 4)
        self.assertTrue(all(getattr(p, "_single_candidate", False)
                            for p in chain.providers[1:]))
        src = Path("personal_ai/providers.py").read_text()
        self.assertIn('PA_STREAM_TIMEOUT_S", 6', src)
        self.assertIn('PA_MODEL_TIMEOUT_S", 10', src)


if __name__ == "__main__":
    unittest.main()


class StaggerTests(unittest.TestCase):
    def setUp(self):
        os.environ["PA_RACE_STAGGER_MS"] = "300"
        self.addCleanup(os.environ.pop, "PA_RACE_STAGGER_MS", None)

    def test_fast_primary_never_calls_fallbacks(self):
        primary = Fake("gemini", delay=0.01, text="Timing test OK")
        fallback = Fake("cloudflare", delay=0.01, text="other")
        chain = ChainProvider([primary, fallback])
        started = time.monotonic()
        reply = chain.reply("q", [], [])
        self.assertEqual(reply.text, "Timing test OK")
        self.assertLess(time.monotonic() - started, 0.25)
        time.sleep(0.4)  # past stagger: still never invoked
        self.assertEqual(fallback.calls, 0)
        self.assertTrue(any(a["outcome"] == "not_started"
                            for a in last_provider_attempts()))

    def test_slow_primary_fallback_joins_after_stagger(self):
        primary = Fake("gemini", delay=2, text="slow")
        fallback = Fake("cloudflare", delay=0.01, text="fast")
        chain = ChainProvider([primary, fallback])
        started = time.monotonic()
        reply = chain.reply("q", [], [])
        elapsed = time.monotonic() - started
        self.assertEqual(reply.text, "fast")
        self.assertGreaterEqual(elapsed, 0.28)  # head start honored
        self.assertLess(elapsed, 0.8)           # then fast failover

    def test_primary_failure_releases_fallbacks_immediately(self):
        primary = Fake("gemini", delay=0.01, error=TimeoutError("x"))
        fallback = Fake("groq", delay=0.01, text="rescued")
        chain = ChainProvider([primary, fallback])
        started = time.monotonic()
        self.assertEqual(chain.reply("q", [], []).text, "rescued")
        self.assertLess(time.monotonic() - started, 0.25)

    def test_stream_fast_primary_skips_fallback(self):
        primary = Fake("gemini", delay=0.01, chunks=["Timing test OK"])
        fallback = Fake("groq", delay=0.01, chunks=["other"])
        chain = ChainProvider([primary, fallback])
        self.assertEqual(list(chain.reply_stream("q", [], [])),
                         ["Timing test OK"])
        time.sleep(0.4)
        self.assertEqual(fallback.calls, 0)
