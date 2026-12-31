"""Gemini -> Cloudflare -> Groq -> OpenRouter failover (no network)."""
import io
import json
import os
import unittest
from pathlib import Path
from unittest import mock

from personal_ai.config import Config
from personal_ai.providers import (ChainProvider, CloudflareProvider,
                                   GeminiProvider, GroqProvider,
                                   ProviderNotConfigured, get_provider)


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
        self.assertEqual(cfg.model, "gemini-3.5-flash-lite")
        self.assertEqual(cfg.api_key_env, "GEMINI_API_KEY")

    def test_chain_order_and_endpoints(self):
        env = {"GEMINI_API_KEY": "g", "CLOUDFLARE_ACCOUNT_ID": "acct1",
               "CLOUDFLARE_API_TOKEN": "c", "GROQ_API_KEY": "q",
               "OPENROUTER_API_KEY": "o"}
        with mock.patch.dict(os.environ, env):
            provider = get_provider(_config())
        self.assertIsInstance(provider, ChainProvider)
        # OpenRouter fast candidates race as separate entries.
        self.assertEqual([p.name for p in provider.providers],
                         ["gemini", "cloudflare", "groq"] + ["openrouter"] * 4)
        self.assertIn("generativelanguage.googleapis.com",
                      provider.providers[0].endpoint)
        self.assertEqual(provider.providers[0].config.model,
                         "gemini-3.5-flash-lite")
        self.assertEqual(
            provider.providers[1].endpoint,
            "https://api.cloudflare.com/client/v4/accounts/acct1"
            "/ai/v1/chat/completions")
        self.assertEqual(provider.providers[1].config.model,
                         "@cf/google/gemma-4-26b-a4b-it")
        self.assertEqual(provider.providers[2].endpoint,
                         "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(provider.providers[2].config.model,
                         "openai/gpt-oss-20b")

    def test_missing_gemini_key_falls_to_cloudflare(self):
        env = {"CLOUDFLARE_ACCOUNT_ID": "acct1",
               "CLOUDFLARE_API_TOKEN": "c", "GROQ_API_KEY": "q",
               "OPENROUTER_API_KEY": "o"}
        with mock.patch.dict(os.environ, env):
            os.environ.pop("GEMINI_API_KEY", None)
            provider = get_provider(_config())
        self.assertEqual([p.name for p in provider.providers],
                         ["cloudflare", "groq"] + ["openrouter"] * 4)

    def test_no_keys_raises(self):
        with mock.patch.dict(os.environ, {}):
            for key in ("GEMINI_API_KEY", "CLOUDFLARE_ACCOUNT_ID",
                        "CLOUDFLARE_API_TOKEN", "GROQ_API_KEY",
                        "OPENROUTER_API_KEY"):
                os.environ.pop(key, None)
            with self.assertRaises(ProviderNotConfigured):
                get_provider(_config())

    def test_reply_failover_gemini_to_cloudflare(self):
        calls = []

        def fake_open(request, timeout=None):
            calls.append(request.full_url)
            if "generativelanguage" in request.full_url:
                raise TimeoutError("slow")
            body = json.dumps({"choices": [{"message": {
                "content": "cf hi"}}]}).encode()
            return FakeResponse(body)

        env = {"GEMINI_API_KEY": "g", "CLOUDFLARE_ACCOUNT_ID": "acct1",
               "CLOUDFLARE_API_TOKEN": "c"}
        with mock.patch.dict(os.environ, env), \
                mock.patch("personal_ai.providers.open_request",
                           side_effect=fake_open):
            for key in ("GROQ_API_KEY", "OPENROUTER_API_KEY"):
                os.environ.pop(key, None)
            reply = get_provider(_config()).reply("unique-chain-1", [], [])
        self.assertEqual(reply.text, "cf hi")
        self.assertEqual(reply.provider, "cloudflare")
        self.assertIn("api.cloudflare.com", calls[1])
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

        env = {"GEMINI_API_KEY": "g", "CLOUDFLARE_ACCOUNT_ID": "acct1",
               "CLOUDFLARE_API_TOKEN": "c"}
        with mock.patch.dict(os.environ, env), \
                mock.patch("personal_ai.providers.open_request",
                           side_effect=fake_open):
            for key in ("GROQ_API_KEY", "OPENROUTER_API_KEY"):
                os.environ.pop(key, None)
            chunks = list(get_provider(_config()).reply_stream(
                "unique-chain-2", [], []))
        self.assertEqual(chunks, ["Hel", "lo"])
        gemini_payload = payloads[0][1]
        self.assertEqual(gemini_payload["model"], "gemini-3.5-flash-lite")
        self.assertTrue(gemini_payload["stream"])
        self.assertEqual(gemini_payload["reasoning_effort"], "minimal")
        self.assertNotIn("provider", gemini_payload)  # OpenRouter-only
        cf_payload = payloads[1][1]
        self.assertEqual(cf_payload["model"],
                         "@cf/google/gemma-4-26b-a4b-it")
        self.assertTrue(cf_payload["stream"])
        self.assertNotIn("reasoning_effort", cf_payload)

    def test_groq_alone_and_old_admin_model_ignored(self):
        with mock.patch.dict(os.environ, {"GROQ_API_KEY": "q"}):
            provider = get_provider(_config(
                "groq", "openai/gpt-oss-20b"))
        self.assertIsInstance(provider, GroqProvider)
        env = {"GEMINI_API_KEY": "g"}
        with mock.patch.dict(os.environ, env):
            for key in ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN",
                        "GROQ_API_KEY", "OPENROUTER_API_KEY",
                        "PA_GEMINI_MODEL"):
                os.environ.pop(key, None)
            provider = get_provider(_config(model="openrouter/free"))
        self.assertIsInstance(provider, GeminiProvider)
        self.assertEqual(provider.config.model, "gemini-3.5-flash-lite")


    def test_cloudflare_needs_both_account_and_token(self):
        env = {"GEMINI_API_KEY": "g", "CLOUDFLARE_API_TOKEN": "c",
               "GROQ_API_KEY": "q"}
        with mock.patch.dict(os.environ, env):
            os.environ.pop("CLOUDFLARE_ACCOUNT_ID", None)
            os.environ.pop("OPENROUTER_API_KEY", None)
            provider = get_provider(_config())
        self.assertEqual([p.name for p in provider.providers],
                         ["gemini", "groq"])

    def test_cloudflare_alone_config(self):
        with mock.patch.dict(os.environ, {
                "PA_PROVIDER": "cloudflare",
                "CLOUDFLARE_ACCOUNT_ID": "acct1",
                "CLOUDFLARE_API_TOKEN": "c"}):
            os.environ.pop("PA_MODEL", None)
            cfg = Config.from_env()
            provider = get_provider(cfg)
        self.assertEqual(cfg.model, "@cf/google/gemma-4-26b-a4b-it")
        self.assertEqual(cfg.api_key_env, "CLOUDFLARE_API_TOKEN")
        self.assertIsInstance(provider, CloudflareProvider)


if __name__ == "__main__":
    unittest.main()
