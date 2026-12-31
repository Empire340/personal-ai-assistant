"""Gemini Flash primary -> Groq -> OpenRouter failover (no network)."""
import io
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from personal_ai.config import Config
from personal_ai.providers import (ChainProvider, GeminiProvider,
                                   GroqProvider, ProviderNotConfigured,
                                   get_provider)


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def _config(provider="gemini", model=None):
    return Config(db_path=Path("/tmp/x.db"), provider=provider, model=model,
                  api_key_env="GEMINI_API_KEY")


class GeminiGroqChainTests(unittest.TestCase):
    def test_config_defaults(self):
        with mock.patch.dict(os.environ, {"PA_PROVIDER": "gemini"},
                             clear=False):
            os.environ.pop("PA_MODEL", None)
            cfg = Config.from_env()
        self.assertEqual(cfg.model, "gemini-3.8-flash")
        self.assertEqual(cfg.api_key_env, "GEMINI_API_KEY")

    def test_chain_order_and_endpoints(self):
        env = {"GEMINI_API_KEY": "g", "GROQ_API_KEY": "q",
               "OPENROUTER_API_KEY": "o"}
        with mock.patch.dict(os.environ, env):
            provider = get_provider(_config())
        self.assertIsInstance(provider, ChainProvider)
        self.assertEqual([p.name for p in provider.providers],
                         ["gemini", "groq", "openrouter"])
        self.assertIn("generativelanguage.googleapis.com",
                      provider.providers[0].endpoint)
        self.assertEqual(provider.providers[0].config.model,
                         "gemini-3.8-flash")
        self.assertEqual(provider.providers[1].endpoint,
                         "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(provider.providers[1].config.model,
                         "openai/gpt-oss-20b")

    def test_missing_gemini_key_falls_to_groq(self):
        env = {"GROQ_API_KEY": "q", "OPENROUTER_API_KEY": "o"}
        with mock.patch.dict(os.environ, env):
            os.environ.pop("GEMINI_API_KEY", None)
            provider = get_provider(_config())
        self.assertEqual([p.name for p in provider.providers],
                         ["groq", "openrouter"])

    def test_no_keys_raises(self):
        with mock.patch.dict(os.environ, {}):
            for key in ("GEMINI_API_KEY", "GROQ_API_KEY",
                        "OPENROUTER_API_KEY"):
                os.environ.pop(key, None)
            with self.assertRaises(ProviderNotConfigured):
                get_provider(_config())

    def test_reply_failover_gemini_to_groq(self):
        calls = []

        def fake_open(request, timeout=None):
            calls.append(request.full_url)
            if "generativelanguage" in request.full_url:
                raise TimeoutError("slow")
            body = json.dumps({"choices": [{"message": {
                "content": "groq hi"}}]}).encode()
            return FakeResponse(body)

        env = {"GEMINI_API_KEY": "g", "GROQ_API_KEY": "q"}
        with mock.patch.dict(os.environ, env), \
                mock.patch("personal_ai.providers.open_request",
                           side_effect=fake_open):
            os.environ.pop("OPENROUTER_API_KEY", None)
            reply = get_provider(_config()).reply("unique-chain-1", [], [])
        self.assertEqual(reply.text, "groq hi")
        self.assertEqual(reply.provider, "groq")
        self.assertEqual(len(calls), 2)

    def test_stream_failover_and_payload(self):
        payloads = []

        def fake_open(request, timeout=None):
            payloads.append((request.full_url,
                             json.loads(request.data.decode())))
            if "generativelanguage" in request.full_url:
                raise TimeoutError("slow")
            lines = [b'data: {"choices":[{"delta":{"content":"Hel"}}]}\n',
                     b'data: {"choices":[{"delta":{"content":"lo"}}]}\n',
                     b"data: [DONE]\n"]
            return FakeResponse(b"".join(lines))

        env = {"GEMINI_API_KEY": "g", "GROQ_API_KEY": "q"}
        with mock.patch.dict(os.environ, env), \
                mock.patch("personal_ai.providers.open_request",
                           side_effect=fake_open):
            os.environ.pop("OPENROUTER_API_KEY", None)
            chunks = list(get_provider(_config()).reply_stream(
                "unique-chain-2", [], []))
        self.assertEqual(chunks, ["Hel", "lo"])
        gemini_payload = payloads[0][1]
        self.assertEqual(gemini_payload["model"], "gemini-3.8-flash")
        self.assertTrue(gemini_payload["stream"])
        self.assertEqual(gemini_payload["reasoning_effort"], "low")
        self.assertNotIn("provider", gemini_payload)  # OpenRouter-only

    def test_groq_alone_and_old_admin_model_ignored(self):
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "q"}):
            provider = get_provider(_config(
                "groq", "openai/gpt-oss-20b"))
        self.assertIsInstance(provider, GroqProvider)
        env = {"GEMINI_API_KEY": "g"}
        with mock.patch.dict(os.environ, env):
            for key in ("GROQ_API_KEY", "OPENROUTER_API_KEY",
                        "PA_GEMINI_MODEL"):
                os.environ.pop(key, None)
            provider = get_provider(_config(model="openrouter/free"))
        self.assertIsInstance(provider, GeminiProvider)
        self.assertEqual(provider.config.model, "gemini-3.8-flash")


if __name__ == "__main__":
    unittest.main()
