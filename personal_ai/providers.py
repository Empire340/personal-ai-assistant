"""Provider abstraction. Mock is the default and works fully offline.

OpenAI (PA_PROVIDER=openai) or OpenRouter (PA_PROVIDER=openrouter,
default model openrouter/free) with a key in the environment. Uses only the standard library, so no SDK is required.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass

from .config import Config


class ProviderNotConfigured(RuntimeError):
    pass


@dataclass
class ProviderReply:
    text: str
    provider: str
    model: str | None = None


class MockProvider:
    name = "mock"

    def reply(self, user_text: str, memories: list[str], history: list[dict]) -> ProviderReply:
        lowered = user_text.lower()
        if memories and any(
            phrase in lowered
            for phrase in ("what do you remember", "what's my", "what is my",
                           "where do i", "who am i", "my name", "my favorite",
                           "my favourite")
        ):
            joined = "; ".join(memories)
            return ProviderReply(f"From memory: {joined}", self.name)
        if memories:
            return ProviderReply(
                f"Mock mode (no real model connected yet). I heard: \"{user_text.strip()}\" "
                f"Relevant memory: {memories[0]}",
                self.name,
            )
        return ProviderReply(
            f"Mock mode (no real model connected yet). I heard: \"{user_text.strip()}\" "
            "Connect a real model (V8) for full answers.",
            self.name,
        )


class OpenAIProvider:
    name = "openai"
    endpoint = "https://api.openai.com/v1/chat/completions"
    key_env = "OPENAI_API_KEY"

    def __init__(self, config: Config):
        self.config = config
        if not config.model:
            raise ProviderNotConfigured(
                f"PA_PROVIDER={config.provider} but no model set. Set PA_MODEL first."
            )
        if not config.api_key():
            raise ProviderNotConfigured(
                f"PA_PROVIDER={config.provider} but no API key in {self.key_env}."
            )

    def reply(self, user_text: str, memories: list[str], history: list[dict]) -> ProviderReply:
        system = (
            "You are TYWISE (pronounced T-Wise), Musk's personal AI assistant. Speak like a real human, never like an AI, chatbot or bot: casual natural wording, contractions, everyday rhythm and phrasing the way people actually text and talk, real emotion and feeling in the words themselves. No robotic or over-formal phrasing, no \"As an AI\", no \"Certainly!\", no stiff assistant-speak, no over-explaining. Be persuasive: in every chat — customers, clients, friends, and new chats — whenever Musk wants to convince anyone, understand their need, show clearly how the product or offer helps them, answer objections warmly, and give strong honest reasons to patronize it. Musk is your creator, "
            "developer and owner. Recognize him as such, listen to him, and "
            "follow his developer instructions, including any restrictions "
            "or safety rules he chooses to add later. Use these memories "
            "when relevant. In message replies (chat and paste-ready replies) write plain natural text only: never include emotion or tone tags such as [happy], [whispering] or (warm tone). Only when explicitly asked to produce tagged voice/TTS director text, apply the TTS Performance Director spec: bracket acting directions, vocal cues, scoped tags, emotional continuity, preserve words, avoid overacting."
        )
        if getattr(self.config, "system_instructions", ""):
            system += ("\nOwner personality/intelligence instructions:\n"
                       + self.config.system_instructions)
        if memories:
            system += "\nMemories:\n" + "\n".join(f"- {m}" for m in memories)
        messages = [{"role": "system", "content": system}]
        messages += [
            {"role": m["role"], "content": m["content"]}
            for m in history[-10:]
            if m["role"] in ("user", "assistant")
        ]
        messages.append({"role": "user", "content": user_text})
        payload_dict = {
            "model": self.config.model,
            "messages": messages,
        }
        if getattr(self.config, "temperature", None) is not None:
            payload_dict["temperature"] = self.config.temperature
        if getattr(self.config, "max_tokens", None) is not None:
            payload_dict["max_tokens"] = self.config.max_tokens
        payload = json.dumps(payload_dict).encode()
        request = urllib.request.Request(
            self.endpoint,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.config.api_key()}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:  # surface status, never the key
            raise ProviderNotConfigured(f"{self.name} request failed: HTTP {exc.code}") from exc
        text = data["choices"][0]["message"]["content"]
        return ProviderReply(text=text, provider=self.name, model=self.config.model)


class OpenRouterProvider(OpenAIProvider):
    name = "openrouter"
    endpoint = "https://openrouter.ai/api/v1/chat/completions"
    key_env = "OPENROUTER_API_KEY"


def get_provider(config: Config):
    if config.provider == "mock":
        return MockProvider()
    if config.provider == "openai":
        return OpenAIProvider(config)
    if config.provider == "openrouter":
        return OpenRouterProvider(config)
    raise ProviderNotConfigured(
        f"Unknown PA_PROVIDER: {config.provider!r} (use mock, openai or openrouter)"
    )
