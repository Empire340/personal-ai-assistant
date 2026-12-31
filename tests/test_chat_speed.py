"""Chat speed: parallel store ops, config caches, adaptive tokens."""
import json
import os
import sys
import time
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "api"))

import core  # noqa: E402
from personal_ai.assistant import Assistant  # noqa: E402
from personal_ai.config import Config  # noqa: E402
from personal_ai.providers import GeminiProvider, GroqProvider  # noqa: E402
from personal_ai.store import Memory  # noqa: E402
from personal_ai.supabase_store import SupabaseStore  # noqa: E402
import base64  # noqa: E402


def memory(text="favorite color blue"):
    return Memory(id=1, text=text, kind="fact", status="active",
                  confidence=0.8, source="owner", subject="favorite_color",
                  value="blue", conflict_with_id=None, supersedes_id=None,
                  created_at="2026-12-31T00:00:00+00:00",
                  updated_at="2026-12-31T00:00:00+00:00")


class SlowStore:
    concurrent_safe = True
    user_id = "11111111-1111-4111-8111-111111111111"
    url = "https://slow.example.supabase.co"
    def __init__(self, delay=0.25):
        self.delay = delay
        self.saved = []
        self.global_value = "automatic"
        self.global_reads = 0
        self.setting_reads = 0
    def add_message(self, role, content):
        time.sleep(self.delay); self.saved.append((role, content))
    def recall(self, query, limit=5):
        time.sleep(self.delay); return [memory()]
    def recent_messages(self, limit=20):
        time.sleep(self.delay)
        return [{"role": "user", "content": "earlier"}]
    def get_global_setting(self, key, default=None):
        self.global_reads += 1; time.sleep(self.delay)
        return self.global_value
    def set_global_setting(self, key, value):
        self.global_value = value
    def get_setting(self, key, default=None):
        self.setting_reads += 1; time.sleep(self.delay)
        return None
    def close(self):
        pass


class FastProvider:
    name = "gemini"
    def reply(self, *_):
        return SimpleNamespace(text="fast reply", provider="gemini")
    def reply_stream(self, *_):
        yield "fast "
        yield "reply"


class SpeedTests(unittest.TestCase):
    def setUp(self):
        core._invalidate_config_caches()

    def tearDown(self):
        core._invalidate_config_caches()

    def test_stream_store_ops_overlap_not_serial(self):
        store = SlowStore(0.25)
        assistant = Assistant(store, provider=FastProvider(),
                              config=Config(db_path=Path("/tmp/x.db")))
        started = time.monotonic()
        events = list(core._chat_stream_events(assistant, "hello there"))
        elapsed = time.monotonic() - started
        # Serial would be 3x0.25 + save 0.25 = 1.0s; parallel ~0.5s.
        self.assertLess(elapsed, 0.8)
        self.assertEqual(events[-1]["reply"], "fast reply")
        self.assertIn(("user", "hello there"), store.saved)
        self.assertIn(("assistant", "fast reply"), store.saved)
        timings = core.last_chat_timings()
        self.assertIn("store_parallel_ms", timings)
        self.assertIn("provider_first_text_ms", timings)

    def test_assistant_chat_store_ops_overlap(self):
        store = SlowStore(0.25)
        assistant = Assistant(store, provider=FastProvider(),
                              config=Config(db_path=Path("/tmp/x.db")))
        started = time.monotonic()
        result = assistant.chat("hello there")
        self.assertLess(time.monotonic() - started, 0.8)
        self.assertEqual(result.reply, "fast reply")
        self.assertIn("store_parallel_ms", assistant.last_chat_timings)

    def test_config_reads_overlap_and_cache(self):
        store = SlowStore(0.25)
        config = replace(Config(db_path=Path("/tmp/x.db")),
                         provider="gemini", store_backend="supabase",
                         model="gemini-3.5-flash-lite")
        started = time.monotonic()
        applied = core._apply_stored_config(store, config)
        # Two 0.25s reads overlapped, not 0.5s serial.
        self.assertLess(time.monotonic() - started, 0.45)
        self.assertEqual(applied.model_selection, "automatic")
        reads = (store.global_reads, store.setting_reads)
        core._apply_stored_config(store, config)  # cache hits
        self.assertEqual((store.global_reads, store.setting_reads), reads)

    def test_global_cache_invalidated_on_admin_write(self):
        store = SlowStore(0)
        config = replace(Config(db_path=Path("/tmp/x.db")),
                         provider="gemini", store_backend="supabase")
        self.assertEqual(core._global_model_state(store, config)["value"],
                         "automatic")
        state = core._write_global_model(
            store, "gemini:gemini-3.8-flash", config)
        self.assertTrue(state["saved"])
        # Next read sees the lock immediately, not after TTL.
        self.assertEqual(core._global_model_state(store, config)["value"],
                         "gemini:gemini-3.8-flash")

    def test_adaptive_max_tokens_and_reasoning(self):
        cfg = Config(db_path=Path("/tmp/x.db"), provider="gemini",
                     model="gemini-3.5-flash-lite")
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "g",
                                          "GROQ_API_KEY": "g"}):
            os.environ.pop("PA_MAX_TOKENS", None)
            os.environ.pop("PA_GEMINI_REASONING_EFFORT", None)
            os.environ.pop("PA_GROQ_REASONING_EFFORT", None)
            gemini = GeminiProvider(cfg)
            gemini._request("Reply with exactly: OK", [], [], stream=True)
            self.assertEqual(gemini._last_payload["max_tokens"], 160)
            self.assertEqual(
                gemini._last_payload["reasoning_effort"], "minimal")
            gemini._request("Explain in detail " + "x" * 200, [], [],
                            stream=True)
            self.assertEqual(gemini._last_payload["max_tokens"], 1200)
            groq = GroqProvider(replace(cfg, provider="groq",
                                        model="openai/gpt-oss-20b"))
            groq._request("hi", [], [], stream=True)
            self.assertEqual(groq._last_payload["reasoning_effort"], "low")

    def test_supabase_recall_targeted_query(self):
        payload = base64.urlsafe_b64encode(json.dumps(
            {"sub": SlowStore.user_id}).encode()).decode().rstrip("=")
        store = SupabaseStore(
            {"id": SlowStore.user_id, "token": f"h.{payload}.s"},
            url="https://staging.example.supabase.co", anon_key="k")
        row = memory().__dict__
        with mock.patch.object(store, "_request",
                               return_value=[row]) as request:
            recalled = store.recall("what is my favorite color")
        self.assertEqual([m.id for m in recalled], [1])
        query = request.call_args.kwargs["query"]
        self.assertIn("text.ilike.*color*", query["or"])
        self.assertEqual(query["status"], "eq.active")
        self.assertEqual(query["user_id"], f"eq.{SlowStore.user_id}")


if __name__ == "__main__":
    unittest.main()
