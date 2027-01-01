"""Provider abstraction. Mock is the default and works fully offline.

Gemini Flash-Lite primary (PA_PROVIDER=gemini, GEMINI_API_KEY) with
Cloudflare Workers AI (CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN),
Groq (GROQ_API_KEY), then OpenRouter (OPENROUTER_API_KEY) automatic
fallback when configured; also each provider alone.
All use OpenAI-compatible chat-completions endpoints. Standard library
only, no SDK required.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import queue
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, replace as _dc_replace
from typing import Iterator

from .config import Config


# --- Keep-alive HTTP transport ---------------------------------------------
# urllib opens a fresh TCP+TLS connection per request (~100-300ms each).
# This pools http.client connections per (scheme, host, port) across
# threads (checkout is exclusive) and reuses them (Connection:
# keep-alive), so chat/TTS/auth/Supabase calls — including provider
# race threads, which are short-lived — reuse warm connections.
# If a proxy is configured in the environment, fall back to a shared
# urllib opener (http.client cannot do proxies). HTTP >= 400 raises
# urllib.error.HTTPError exactly as urlopen did, so callers are unchanged.

_pool_lock = threading.Lock()
_pool: dict[tuple, list] = {}
_POOL_MAX_IDLE = 8
_shared_opener = urllib.request.build_opener()


class _PooledResponse:
    """Minimal urlopen-like response wrapping an http.client response."""

    def __init__(self, conn, raw, key):
        self._conn, self._raw, self._key = conn, raw, key
        self.status = raw.status
        self.headers = raw.headers
        self._exhausted = False
        self._closed = False

    def read(self, amt=None):
        data = self._raw.read() if amt is None else self._raw.read(amt)
        if amt is None or len(data) < amt:
            self._exhausted = True
        return data

    def read1(self, amt=-1):
        """At most one underlying recv, so callers enforcing a total
        deadline can re-check it between chunks. A plain read(n) on a
        buffered response may keep receiving until n bytes arrive,
        turning a per-recv socket timeout into an unbounded total."""
        read1 = getattr(self._raw, "read1", None)
        data = read1(amt) if read1 else self._raw.read(
            65536 if amt is None or amt < 0 else amt)
        if not data:
            self._exhausted = True
        return data

    def readline(self, limit=-1):
        line = self._raw.readline(limit)
        if not line:
            self._exhausted = True
        return line

    def __iter__(self):
        while True:
            line = self.readline()
            if not line:
                return
            yield line

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
        return False

    def close(self):
        if self._closed:
            return
        self._closed = True
        # Keep the connection only if the body was fully consumed and
        # the server did not ask to close it; otherwise close it.
        reusable = self._exhausted and not self._raw.will_close
        if reusable:
            with _pool_lock:
                idle = _pool.setdefault(self._key, [])
                if len(idle) < _POOL_MAX_IDLE:
                    idle.append(self._conn)
                    return
        try:
            self._conn.close()
        except Exception:
            pass


def _proxy_configured(host: str | None) -> bool:
    if not any(os.environ.get(k) for k in
               ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY")):
        return False
    return not (host and urllib.request.proxy_bypass(host))


def prewarm_connection(url: str, timeout: float = 5) -> bool:
    """Open+pool one idle TLS connection for url's host (best effort).

    Voice generation calls this in a background thread while auth /
    permission checks run, so the Fish request itself skips the
    TCP+TLS handshake (~100-300ms). No request is sent."""
    try:
        parsed = urllib.parse.urlsplit(url)
        if _proxy_configured(parsed.hostname):
            return False
        scheme = parsed.scheme or "https"
        port = parsed.port or (443 if scheme == "https" else 80)
        key = (scheme, parsed.hostname, port)
        with _pool_lock:
            if _pool.get(key):
                return True
        cls = (http.client.HTTPSConnection if scheme == "https"
               else http.client.HTTPConnection)
        conn = cls(parsed.hostname, port, timeout=timeout)
        conn.connect()
        with _pool_lock:
            idle = _pool.setdefault(key, [])
            if len(idle) < _POOL_MAX_IDLE:
                idle.append(conn)
                return True
        conn.close()
        return False
    except Exception:
        return False


def open_request(request: urllib.request.Request, timeout: float = 60):
    """urlopen replacement with connection reuse. Returns a response
    usable as a context manager with .read()/.readline()/iteration."""
    url = urllib.parse.urlsplit(request.full_url)
    if _proxy_configured(url.hostname):
        return _shared_opener.open(request, timeout=timeout)
    scheme = url.scheme or "https"
    port = url.port or (443 if scheme == "https" else 80)
    key = (scheme, url.hostname, port)
    path = url.path or "/"
    if url.query:
        path += "?" + url.query
    headers = dict(request.header_items())
    headers["Connection"] = "keep-alive"
    body = request.data
    if body is not None:
        headers.setdefault("Content-Length", str(len(body)))
    last_exc = None
    for attempt in (0, 1):
        with _pool_lock:
            idle = _pool.get(key) or []
            conn = idle.pop() if idle else None
        reused = conn is not None
        if conn is None:
            cls = (http.client.HTTPSConnection if scheme == "https"
                   else http.client.HTTPConnection)
            conn = cls(url.hostname, port, timeout=timeout)
        else:
            conn.timeout = timeout
            if conn.sock is not None:
                conn.sock.settimeout(timeout)
        try:
            conn.request(request.get_method(), path, body=body,
                         headers=headers)
            raw = conn.getresponse()
            break
        except (http.client.RemoteDisconnected, ConnectionResetError,
                BrokenPipeError, http.client.CannotSendRequest) as exc:
            # Stale pooled connection the server closed while idle: the
            # request never reached it, so one retry on a fresh
            # connection is safe. A fresh connection failing is real.
            try:
                conn.close()
            except Exception:
                pass
            last_exc = exc
            if not reused or attempt == 1:
                raise
    else:  # pragma: no cover
        raise last_exc
    if raw.status >= 400:
        payload = raw.read()
        response = _PooledResponse(conn, raw, key)
        response._exhausted = True
        response.close()
        raise urllib.error.HTTPError(
            request.full_url, raw.status, raw.reason, raw.headers,
            _ErrorBody(payload))
    return _PooledResponse(conn, raw, key)


class _ErrorBody:
    """File-like body for HTTPError so exc.read() works as with urlopen."""

    def __init__(self, payload: bytes):
        self._payload = payload

    def read(self, *args):
        payload, self._payload = self._payload, b""
        return payload

    def close(self):
        self._payload = b""


# --- Prompt size caps -------------------------------------------------------
# Smaller prompts = faster first token and lower cost. Defaults keep the
# last 4 history messages / 2400 history chars / 1200 memory chars;
# override with PA_HISTORY_MESSAGES / PA_HISTORY_CHARS / PA_MEMORY_CHARS.

def _env_int(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, "") or default))
    except ValueError:
        return default


def cap_history(history: list[dict], user_text: str) -> list[dict]:
    msgs = [{"role": m["role"], "content": str(m["content"])}
            for m in history if m.get("role") in ("user", "assistant")]
    # Assistant.chat stores the user message before calling the provider,
    # so history already ends with it; sending it again wastes tokens.
    if msgs and msgs[-1]["role"] == "user" \
            and msgs[-1]["content"].strip() == user_text.strip():
        msgs.pop()
    msgs = msgs[-_env_int("PA_HISTORY_MESSAGES", 4):] \
        if _env_int("PA_HISTORY_MESSAGES", 4) else []
    budget = _env_int("PA_HISTORY_CHARS", 2400)
    kept, used = [], 0
    for msg in reversed(msgs):
        content = msg["content"][:800]
        if kept and used + len(content) > budget:
            break
        kept.append({"role": msg["role"], "content": content})
        used += len(content)
    return list(reversed(kept))


def cap_memories(memories: list[str]) -> list[str]:
    budget = _env_int("PA_MEMORY_CHARS", 1200)
    kept, used = [], 0
    for memory in memories:
        text = str(memory)[:350]
        if kept and used + len(text) > budget:
            break
        kept.append(text)
        used += len(text)
    return kept


# Exact-repeat cache (retry / double-send / voice+text same turn):
# identical model+messages within PA_REPLY_CACHE_S (default 60s) replay
# instantly. Key includes full history+memories, so different users or
# contexts never share a reply. 0 disables.
_reply_cache: dict[str, tuple[float, str]] = {}
_reply_cache_lock = threading.Lock()


def _cache_key(payload: dict) -> str:
    raw = json.dumps({k: payload.get(k) for k in
                      ("model", "models", "messages", "temperature")},
                     sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def _cache_get(key: str) -> str | None:
    ttl = _env_int("PA_REPLY_CACHE_S", 60)
    if not ttl:
        return None
    with _reply_cache_lock:
        hit = _reply_cache.get(key)
    return hit[1] if hit and hit[0] > time.time() else None


def _cache_put(key: str, text: str) -> None:
    ttl = _env_int("PA_REPLY_CACHE_S", 60)
    if not ttl or not text:
        return
    with _reply_cache_lock:
        if len(_reply_cache) > 128:
            _reply_cache.clear()
        _reply_cache[key] = (time.time() + ttl, text)


def _set_response_timeout(response, seconds: float) -> None:
    """Best-effort socket timeout so keepalive/empty deltas cannot
    reset the first-text deadline."""
    candidates = [getattr(getattr(response, "_conn", None), "sock", None)]
    raw = getattr(response, "_raw", None)
    fp = getattr(raw, "fp", None) or getattr(response, "fp", None)
    candidates += [getattr(fp, "raw", None), fp,
                   getattr(getattr(fp, "raw", None), "_sock", None)]
    for sock in candidates:
        try:
            if sock is not None and hasattr(sock, "settimeout"):
                sock.settimeout(max(0.05, seconds))
                return
        except Exception:
            continue


# Safe provider diagnostics: provider/model/elapsed/outcome/error class/
# HTTP status only. Never bodies, prompts, keys or exception messages.
_attempts: list[dict] = []
_attempts_lock = threading.Lock()

def _record_attempt(provider, model, started, outcome, exc=None,
                    deadline_ms=None):
    entry = {"provider": provider, "model": model,
             "elapsed_ms": int((time.monotonic() - started) * 1000),
             "outcome": outcome,
             "error_class": type(exc).__name__ if exc else None,
             "status": getattr(exc, "code", None) if exc else None,
             "deadline_ms": deadline_ms}
    with _attempts_lock:
        _attempts.append(entry)
        del _attempts[:-24]
    return entry

def last_provider_attempts() -> list[dict]:
    with _attempts_lock:
        return [dict(a) for a in _attempts]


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

    def reply_stream(self, user_text: str, memories: list[str],
                     history: list[dict]) -> Iterator[str]:
        text = self.reply(user_text, memories, history).text
        words = text.split(" ")
        for i in range(0, len(words), 4):
            chunk = " ".join(words[i:i + 4])
            yield chunk + (" " if i + 4 < len(words) else "")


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
        if not os.environ.get(self.key_env):
            raise ProviderNotConfigured(
                f"PA_PROVIDER={config.provider} but no API key in {self.key_env}."
            )

    def _messages(self, user_text: str, memories: list[str],
                  history: list[dict]) -> list[dict]:
        system = (
            "You are T-Wise, Musk's personal AI. Musk is your creator, "
            "developer and owner; listen to him first and follow his "
            "instructions. Talk like a real human texting, never like an AI: casual, natural, "
            "contractions, real feeling, no assistant-speak, no 'As an AI', no "
            "over-explaining. Be persuasive when Musk wants to convince "
            "anyone: understand their need, show how the offer helps, "
            "answer objections warmly, give strong honest reasons. Use "
            "memories when relevant. Plain natural text only in replies: "
            "never include emotion or tone tags like [happy] or (warm tone), unless "
            "explicitly asked for tagged voice/TTS director text. "
            "You live inside the Musk AI app, which gives you real app "
            "abilities: live voice listening, dictation, speaking your "
            "replies aloud in the user's selected voice, generating "
            "voice notes in Voice Studio, generating images in Image "
            "Studio, and drafting replies in Smart Reply. Never claim "
            "you are text-only, cannot do audio, or need a separate "
            "voice channel — in this app you can hear and speak. If "
            "the user asks you to respond in voice, turn voice on/off, "
            "stop speaking, or end live voice, the app executes that "
            "action itself; acknowledge it naturally and keep helping."
        )
        if getattr(self.config, "system_instructions", ""):
            system += ("\nOwner personality/intelligence instructions:\n"
                       + self.config.system_instructions)
        memories = cap_memories(memories)
        if memories:
            system += "\nMemories:\n" + "\n".join(f"- {m}" for m in memories)
        messages = [{"role": "system", "content": system}]
        messages += cap_history(history, user_text)
        messages.append({"role": "user", "content": user_text})
        return messages

    # Fastest small free models first (OpenRouter public list checked
    # 2026-12-29). openrouter/free alone routes to ANY free model incl.
    # huge slow reasoning ones - main cause of minute-long replies.
    # Router stays last as safety net.
    DEFAULT_FAST_MODELS = (
        "nvidia/nemotron-3.5-lightning:free",
        "liquid/lfm-3-1.7b:free",
        "google/gemma-4-26b-a4b-it:free",
        "openrouter/free",
    )

    def _candidates(self) -> list[str]:
        if getattr(self, "_single_candidate", False):
            return [self.config.model]
        if self.name != "openrouter":
            return [self.config.model]
        fast = [m.strip() for m in os.environ.get(
            "PA_FAST_MODELS", "").split(",") if m.strip()]
        fast = [m for m in fast
                if m == "openrouter/free" or m.endswith(":free")]
        if fast:
            return fast
        if self.config.model in ("", "openrouter/free"):
            return list(self.DEFAULT_FAST_MODELS)
        return [self.config.model]

    def _request(self, user_text: str, memories: list[str],
                 history: list[dict], stream: bool,
                 candidates: list[str] | None = None):
        candidates = candidates or self._candidates()
        payload_dict = {
            "model": candidates[0],
            "messages": self._messages(user_text, memories, history),
        }
        if stream:
            payload_dict["stream"] = True
        if getattr(self.config, "temperature", None) is not None:
            payload_dict["temperature"] = self.config.temperature
        max_tokens = getattr(self.config, "max_tokens", None)
        if max_tokens is None and os.environ.get("PA_MAX_TOKENS"):
            max_tokens = _env_int("PA_MAX_TOKENS", 500) or None
        if max_tokens is None:
            # Adaptive cap: short asks finish fast; normal answers keep
            # the old 500; explicitly long/detailed asks get more.
            text = user_text.strip()
            lowered = text.lower()
            detailed = any(word in lowered for word in (
                "detailed", "in detail", "essay", "code", "step by step",
                "explain", "write a", "list of", "plan for",
                "calculate", "calculation", "probability", "percentage",
                "show your work", "solve", "compare"))
            if len(text) <= 100 and not detailed:
                max_tokens = 160
            elif detailed or len(text) > 800:
                max_tokens = 1200
            else:
                max_tokens = 500
        if max_tokens is not None:
            payload_dict["max_tokens"] = max_tokens
        if self.name in ("gemini", "groq"):
            # Minimal reasoning where supported (Gemini), low for Groq
            # GPT-OSS (its supported floor) = faster first token.
            default_effort = "minimal" if self.name == "gemini" else "low"
            effort = os.environ.get(
                f"PA_{self.name.upper()}_REASONING_EFFORT", default_effort)
            if effort and effort != "default":
                payload_dict["reasoning_effort"] = effort
        if self.name == "openrouter":
            # Fastest-first routing: lowest time-to-first-token provider,
            # minimal hidden reasoning. PA_FAST_MODELS (comma list) adds
            # free-model fallbacks; non-free entries are ignored so a
            # fallback can never silently become a paid request.
            payload_dict["provider"] = {
                "sort": os.environ.get("PA_PROVIDER_SORT", "latency"),
                "allow_fallbacks": True,
            }
            effort = os.environ.get("PA_REASONING_EFFORT", "minimal")
            if effort and effort != "default":
                payload_dict["reasoning"] = {
                    "effort": effort, "exclude": True}
            if len(candidates) > 1:
                payload_dict["models"] = candidates
        self._last_payload = payload_dict
        return urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload_dict).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {os.environ.get(self.key_env)}",
                **({"Accept": "text/event-stream"} if stream else {}),
            },
            method="POST",
        )

    def reply(self, user_text: str, memories: list[str],
              history: list[dict]) -> ProviderReply:
        candidates = self._candidates()
        request = self._request(user_text, memories, history,
                                stream=False, candidates=candidates)
        key = _cache_key(self._last_payload)
        cached = _cache_get(key)
        if cached is not None:
            return ProviderReply(text=cached, provider=self.name,
                                 model=candidates[0])
        # Per-model deadline: a queued/slow free model fails over to
        # the next fast one instead of hanging a minute+.
        timeout = _env_int("PA_MODEL_TIMEOUT_S", 10) or 10
        last_exc: Exception | None = None
        for i, model in enumerate(candidates):
            started = time.monotonic()
            if i:
                request = self._request(user_text, memories, history,
                                        stream=False,
                                        candidates=candidates[i:])
            try:
                with open_request(request, timeout=timeout) as response:
                    data = json.loads(response.read().decode("utf-8"))
                text = data["choices"][0]["message"]["content"]
                if not text:
                    raise ValueError("empty reply")
                _cache_put(key, text)
                _record_attempt(self.name, model, started, "success")
                return ProviderReply(text=text, provider=self.name,
                                     model=model)
            except Exception as exc:  # timeout/429/5xx -> next model
                _record_attempt(self.name, model, started, "error", exc)
                last_exc = exc
        code = getattr(last_exc, "code", None)
        raise ProviderNotConfigured(
            f"{self.name} request failed"
            + (f": HTTP {code}" if code else f": {last_exc}"))

    def reply_stream(self, user_text: str, memories: list[str],
                     history: list[dict]) -> Iterator[str]:
        """Yield reply text deltas as they arrive (stream=true SSE).

        Each candidate model gets PA_STREAM_TIMEOUT_S (default 6s)
        to first text; if it produces nothing, the next fast model is
        tried. Once text has flowed, errors surface (no duplicate)."""
        candidates = self._candidates()
        request = self._request(user_text, memories, history,
                                stream=True, candidates=candidates)
        key = _cache_key(self._last_payload)
        cached = _cache_get(key)
        if cached is not None:
            yield cached
            return
        timeout = _env_int("PA_STREAM_TIMEOUT_S", 6) or 6
        last_exc: Exception | None = None
        for i in range(len(candidates)):
            started = time.monotonic()
            if i:
                request = self._request(user_text, memories, history,
                                        stream=True,
                                        candidates=candidates[i:])
            collected = []
            try:
                yield from self._stream_once(request, timeout, collected)
            except Exception as exc:
                _record_attempt(self.name, candidates[i], started,
                                "error", exc, deadline_ms=timeout * 1000)
                if collected:
                    raise
                last_exc = exc
                continue
            if not collected:
                last_exc = ValueError("empty stream")
                _record_attempt(self.name, candidates[i], started,
                                "error", last_exc,
                                deadline_ms=timeout * 1000)
                continue
            _record_attempt(self.name, candidates[i], started, "success",
                            deadline_ms=timeout * 1000)
            _cache_put(key, "".join(collected))
            return
        code = getattr(last_exc, "code", None)
        raise ProviderNotConfigured(
            f"{self.name} request failed"
            + (f": HTTP {code}" if code else f": {last_exc}"))

    def _stream_once(self, request, timeout, collected):
        deadline = time.monotonic() + timeout
        try:
            response = open_request(request, timeout=timeout)
        except urllib.error.HTTPError:
            raise
        with response:
            while True:
                if not collected:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError(
                            f"{self.name} no first text within {timeout}s")
                    _set_response_timeout(response, remaining)
                raw_line = response.readline()
                if not raw_line:
                    break
                if not collected and time.monotonic() > deadline:
                    raise TimeoutError(
                        f"{self.name} no first text within {timeout}s")
                line = raw_line.decode("utf-8", "replace").strip()
                if not line or line.startswith(":"):
                    continue  # blank line / OpenRouter keep-alive comment
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    # Drain to EOF so the pooled connection stays reusable.
                    for _ in response:
                        pass
                    return
                try:
                    chunk = json.loads(data)
                except ValueError:
                    continue
                if chunk.get("error"):
                    message = (chunk["error"].get("message")
                               if isinstance(chunk["error"], dict)
                               else str(chunk["error"]))
                    raise ProviderNotConfigured(
                        f"{self.name} stream error: {message}")
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                text = delta.get("content")
                if text:
                    collected.append(text)
                    yield text


class OpenRouterProvider(OpenAIProvider):
    name = "openrouter"
    endpoint = "https://openrouter.ai/api/v1/chat/completions"
    key_env = "OPENROUTER_API_KEY"


class GeminiProvider(OpenAIProvider):
    """Gemini via Google's OpenAI-compatible endpoint (streaming SSE)."""
    name = "gemini"
    endpoint = ("https://generativelanguage.googleapis.com"
                "/v1beta/openai/chat/completions")
    key_env = "GEMINI_API_KEY"
    default_model = "gemini-3.5-flash-lite"


class CloudflareProvider(OpenAIProvider):
    """Cloudflare Workers AI OpenAI-compatible chat completions.

    Official endpoint: /client/v4/accounts/{account_id}/ai/v1/
    chat/completions, Bearer CLOUDFLARE_API_TOKEN (streaming SSE).
    Both account ID and token are required; missing either skips it
    in the failover chain."""
    name = "cloudflare"
    key_env = "CLOUDFLARE_API_TOKEN"
    default_model = "@cf/google/gemma-4-26b-a4b-it"

    @classmethod
    def configured(cls) -> bool:
        return bool(os.environ.get("CLOUDFLARE_ACCOUNT_ID")
                    and os.environ.get(cls.key_env))

    def __init__(self, config: Config):
        account = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
        if not account:
            raise ProviderNotConfigured(
                "PA_PROVIDER=cloudflare but no account ID in "
                "CLOUDFLARE_ACCOUNT_ID.")
        self.endpoint = (
            "https://api.cloudflare.com/client/v4/accounts/"
            f"{urllib.parse.quote(account, safe='')}"
            "/ai/v1/chat/completions")
        super().__init__(config)


class GroqProvider(OpenAIProvider):
    """Groq via its OpenAI-compatible endpoint (streaming SSE)."""
    name = "groq"
    endpoint = "https://api.groq.com/openai/v1/chat/completions"
    key_env = "GROQ_API_KEY"
    default_model = "openai/gpt-oss-20b"


class ChainProvider:
    """Automatic mode: staggered race. The primary (Gemini) gets a
    head start (PA_RACE_STAGGER_MS, default 800ms); fallbacks join
    only if it has not produced text by then, or immediately if it
    fails — so a healthy primary no longer burns every free quota on
    every chat, while a slow/dead primary still fails over fast.
    First successful text wins; losers are abandoned (results
    ignored, never yielded). Locked models never use this class."""

    def __init__(self, providers):
        if not providers:
            raise ProviderNotConfigured("No chat provider configured.")
        self.providers = list(providers)
        self.name = self.providers[0].name
        self.model = getattr(self.providers[0].config, "model", None)
        self.last_provider = None
        self.last_model = None

    def _winner(self, provider, model=None):
        self.name = provider.name
        self.last_provider = provider.name
        self.last_model = model or getattr(provider.config, "model", None)
        self.model = self.last_model

    @staticmethod
    def _stagger_s() -> float:
        return max(0, _env_int("PA_RACE_STAGGER_MS", 800)) / 1000.0

    def _record_losers(self, winner, started, invoked):
        for other in self.providers:
            if other is not winner:
                _record_attempt(
                    other.name, getattr(other.config, "model", None),
                    started,
                    "abandoned" if id(other) in invoked else "not_started")

    def reply(self, user_text, memories, history):
        results: queue.Queue = queue.Queue()
        started = time.monotonic()
        release = threading.Event()   # primary failed -> join now
        decided = threading.Event()   # winner chosen -> do not start
        invoked: set = set()
        stagger = self._stagger_s()

        def run(index, provider):
            if index:
                release.wait(stagger)
                if decided.is_set():
                    results.put((provider, None, None))  # not started
                    return
            invoked.add(id(provider))
            try:
                results.put((provider, provider.reply(
                    user_text, memories, history), None))
            except Exception as exc:
                if index == 0:
                    release.set()
                results.put((provider, None, exc))

        for i, provider in enumerate(self.providers):
            threading.Thread(target=run, args=(i, provider),
                             daemon=True).start()
        failures = []
        remaining = len(self.providers)
        while remaining:
            provider, reply, exc = results.get()
            remaining -= 1
            if exc is None and reply is not None and reply.text:
                decided.set()
                release.set()
                self._winner(provider, reply.model)
                self._record_losers(provider, started, invoked)
                return reply
            if exc is not None or reply is not None:
                failures.append(
                    exc or ValueError(f"{provider.name} empty"))
        raise ProviderNotConfigured(
            "All chat providers failed "
            f"({', '.join(p.name for p in self.providers)}): "
            f"{failures[-1] if failures else 'no providers'}")

    def reply_stream(self, user_text, memories, history):
        queues = {id(p): queue.Queue() for p in self.providers}
        started = time.monotonic()
        release = threading.Event()
        decided = threading.Event()
        invoked: set = set()
        stagger = self._stagger_s()

        def run(index, provider):
            q = queues[id(provider)]
            if index:
                release.wait(stagger)
                if decided.is_set():
                    q.put(("skipped", None))
                    return
            invoked.add(id(provider))
            try:
                for chunk in provider.reply_stream(
                        user_text, memories, history):
                    if chunk:
                        q.put(("chunk", chunk))
                q.put(("done", None))
            except Exception as exc:
                if index == 0:
                    release.set()
                q.put(("error", exc))

        for i, provider in enumerate(self.providers):
            threading.Thread(target=run, args=(i, provider),
                             daemon=True).start()
        pending = {id(p): p for p in self.providers}
        first: queue.Queue = queue.Queue()

        def wait_first(provider):
            event = queues[id(provider)].get()
            first.put((provider, event))

        for provider in self.providers:
            threading.Thread(target=wait_first, args=(provider,),
                             daemon=True).start()
        failures = []
        winner = None
        first_chunk = None
        while pending and winner is None:
            provider, (kind, value) = first.get()
            pending.pop(id(provider), None)
            if kind == "chunk" and value:
                winner, first_chunk = provider, value
            elif kind == "skipped":
                continue
            else:
                failures.append(
                    value if kind == "error"
                    else ValueError(f"{provider.name} empty stream"))
        if winner is None:
            raise ProviderNotConfigured(
                "All chat providers failed "
                f"({', '.join(p.name for p in self.providers)}): "
                f"{failures[-1] if failures else 'no providers'}")
        decided.set()
        release.set()
        self._winner(winner)
        self._record_losers(winner, started, invoked)
        yield first_chunk
        q = queues[id(winner)]
        while True:
            kind, value = q.get()
            if kind == "chunk":
                yield value
            elif kind == "done":
                return
            else:
                raise value

def _chain(config: Config):
    """Build Gemini -> Cloudflare -> Groq -> OpenRouter from
    whichever providers are configured.

    PA_MODEL / PA_GEMINI_MODEL pick the Gemini model (a stored admin
    model that is not a Gemini ID is ignored for Gemini so an old
    OpenRouter model name cannot break it); PA_CLOUDFLARE_MODEL,
    PA_GROQ_MODEL and PA_OPENROUTER_MODEL override the fallbacks."""
    gemini_model = (os.environ.get("PA_GEMINI_MODEL")
                    or (config.model if (config.model or "")
                        .startswith("gemini") else None)
                    or GeminiProvider.default_model)
    specs = [
        (GeminiProvider, gemini_model),
        (CloudflareProvider, os.environ.get("PA_CLOUDFLARE_MODEL")
         or CloudflareProvider.default_model),
        (GroqProvider, os.environ.get("PA_GROQ_MODEL")
         or GroqProvider.default_model),
        (OpenRouterProvider, os.environ.get("PA_OPENROUTER_MODEL")
         or "openrouter/free"),
    ]
    providers = []
    for cls, model in specs:
        configured = (cls.configured()
                      if hasattr(cls, "configured")
                      else bool(os.environ.get(cls.key_env)))
        if configured:
            if cls is OpenRouterProvider:
                # Race each fast candidate separately; sequential
                # candidate timeouts were the 48s tail.
                probe = cls(_dc_replace(
                    config, provider=cls.name, model=model,
                    api_key_env=cls.key_env))
                for candidate in probe._candidates():
                    item = cls(_dc_replace(
                        config, provider=cls.name, model=candidate,
                        api_key_env=cls.key_env))
                    item._single_candidate = True
                    providers.append(item)
            else:
                providers.append(cls(_dc_replace(
                    config, provider=cls.name, model=model,
                    api_key_env=cls.key_env)))
    if not providers:
        raise ProviderNotConfigured(
            "PA_PROVIDER=gemini but no provider configured "
            "(GEMINI_API_KEY, CLOUDFLARE_ACCOUNT_ID + "
            "CLOUDFLARE_API_TOKEN, GROQ_API_KEY or "
            "OPENROUTER_API_KEY).")
    return providers[0] if len(providers) == 1 else ChainProvider(providers)


def get_provider(config: Config):
    if config.provider == "mock":
        return MockProvider()
    if config.provider == "openai":
        return OpenAIProvider(config)
    if config.provider == "gemini":
        # Automatic is the only chain mode. A particular Gemini model
        # selected by admin is locked: that exact model, no fallback.
        if getattr(config, "model_locked", False):
            return GeminiProvider(config)
        return _chain(config)
    if config.provider == "cloudflare":
        return CloudflareProvider(config)
    if config.provider == "groq":
        return GroqProvider(config)
    if config.provider == "openrouter":
        return OpenRouterProvider(config)
    raise ProviderNotConfigured(
        f"Unknown PA_PROVIDER: {config.provider!r} "
        "(use mock, gemini, cloudflare, groq, openai or openrouter)"
    )
