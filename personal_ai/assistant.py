"""Assistant orchestration: chat, memory, corrections, and forgetting.

Owner-directed build: no approval gates, review requirements, learning
pauses, secret-storage blocks, or other safety restrictions are imposed by
this module. Features of that kind are added only if the owner asks for them.
"""

from __future__ import annotations

import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .config import Config
from .providers import get_provider
from .permissions import PermissionManager
from .supabase_permissions import SupabasePermissionManager
from .store import Memory, Store
from .supabase_store import SupabaseStore

_SUBJECT_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bmy name is (.+)", re.I), "name"),
    (re.compile(r"\bi (?:live|am based) in (.+)", re.I), "location"),
    (re.compile(r"\bmy (?:favorite|favourite) (\w+) is (.+)", re.I), "favorite_{}"),
    (re.compile(r"\bmy timezone is (.+)", re.I), "timezone"),
    (re.compile(r"\bi prefer (.+)", re.I), "preference"),
    (re.compile(r"\bmy (\w+) is (.+)", re.I), "{}"),
]

_REMEMBER_RE = re.compile(r"^(?:please\s+)?remember(?:\s+that)?\s+(.+)", re.I)
_CORRECTION_RE = re.compile(r"^(?:correction|actually|no,?)\s*[:,]?\s+(.+)", re.I)
_FORGET_RE = re.compile(r"^(?:please\s+)?forget(?:\s+about)?\s+(.+)", re.I)


def extract_subject(text: str) -> tuple[str | None, str | None]:
    cleaned = text.strip().rstrip(".")
    for pattern, template in _SUBJECT_PATTERNS:
        match = pattern.search(cleaned)
        if not match:
            continue
        groups = [g.strip().rstrip(".") for g in match.groups()]
        if "{}" in template:
            subject = template.format(groups[0].lower())
            value = groups[1] if len(groups) > 1 else groups[0]
        else:
            subject, value = template, groups[0]
        return subject, value.lower()
    return None, None


@dataclass
class LearnResult:
    status: str  # active | duplicate | empty
    memory: Memory | None = None
    message: str = ""


@dataclass
class ChatResult:
    reply: str
    learn: LearnResult | None = None
    recalled: list[Memory] = field(default_factory=list)
    provider: str = "mock"



def parallel_store_calls(store, calls: dict) -> dict:
    """Run independent store calls concurrently when the store is
    concurrent-safe (Supabase HTTP); SQLite keeps sequential order on
    its single connection. Results keyed as `calls`; first exception
    propagates after all settle (durability errors are never hidden).
    """
    if len(calls) < 2 or not getattr(store, "concurrent_safe", False):
        return {name: fn() for name, fn in calls.items()}
    results, errors = {}, {}
    def run(name, fn):
        try:
            results[name] = fn()
        except Exception as exc:  # surfaced below, in call order
            errors[name] = exc
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        list(pool.map(lambda item: run(*item), calls.items()))
    for name in calls:
        if name in errors:
            raise errors[name]
    return results

class Assistant:
    def __init__(self, store: Store, provider=None, config: Config | None = None,
                 permissions=None, user_id: str = "owner"):
        self.store = store
        self.config = config or Config.from_env()
        self.provider = provider if provider is not None else get_provider(self.config)
        # Stage 3 (optional): owner-configurable restrictions. None = unchanged
        # behaviour; no rules are imposed unless the owner configured them.
        self.permissions = permissions
        self.user_id = user_id
        self.last_chat_timings: dict = {}

    def execute_tool(self, name: str, fn, *, approval_id: str | None = None):
        """Run a tool/sensitive action after the owner's permission check."""
        return self.execute_sensitive(f"tool.{name}", fn, approval_id=approval_id)

    def execute_sensitive(self, action: str, fn, *, approval_id: str | None = None,
                          resource: str | None = None):
        """Run a sensitive action (tool/payment/admin/social-post/...) only
        after the owner's permission check. Normal chat() is never gated."""
        if self.permissions is None:
            return fn()
        return self.permissions.execute(
            self.user_id, action, fn, approval_id=approval_id, resource=resource)

    @classmethod
    def from_env(cls, user_id: str | None = None, session: dict | None = None) -> "Assistant":
        config = Config.from_env()
        if config.store_backend not in ("sqlite", "supabase"):
            raise ValueError("PA_STORE_BACKEND must be sqlite or supabase")
        if config.store_backend == "supabase":
            # A verified admin is a Supabase Auth user (UUID + JWT, admin
            # email checked by the caller) and uses Supabase like everyone
            # else. The separate Streamlit "admin:" password identity has
            # no Supabase JWT, so it cannot satisfy RLS: fail explicitly
            # instead of silently falling back to local SQLite.
            if not user_id or user_id.startswith("admin:"):
                raise ValueError(
                    "PA_STORE_BACKEND=supabase requires a verified Supabase "
                    "session (including for admin); the separate admin "
                    "password identity has no Supabase JWT and SQLite "
                    "fallback is disabled. Sign in with the verified "
                    "Supabase admin account.")
            store = SupabaseStore(session or {})
            if store.user_id != user_id:
                raise ValueError("Supabase session does not match the user")
            # Durable permissions: owner rules/approvals/audit live in
            # Supabase behind RLS, bound to this user's JWT.
            permissions = SupabasePermissionManager(store)
            return cls(store, config=config, permissions=permissions, user_id=user_id)
        # Browser sessions use a private SQLite file by default. The CLI keeps
        # its owner-only shared path for backward compatibility.
        db_path = config.db_path_for_user(user_id) if user_id else config.db_path
        return cls(Store(db_path), config=config, user_id=user_id or "owner")

    def learn(self, text: str, *, kind: str = "fact", source: str = "owner") -> LearnResult:
        text = text.strip()
        if not text:
            return LearnResult("empty", None, "Nothing to learn.")

        subject, value = extract_subject(text)
        existing = self.store.active_by_subject(subject) if subject else None
        if existing and value and existing.value == value:
            return LearnResult("duplicate", existing, "Already remembered.")
        for memory in self.store.list_memories("active"):
            if memory.text.strip().lower() == text.lower():
                return LearnResult("duplicate", memory, "Already remembered.")

        supersedes_id = None
        if existing and value and existing.value != value:
            supersedes_id = existing.id
            self.store.set_status(existing.id, "superseded")

        memory = self.store.add_memory(
            text,
            kind=kind,
            status="active",
            source=source,
            subject=subject,
            value=value,
            supersedes_id=supersedes_id,
        )
        return LearnResult("active", memory, "Remembered.")

    def correct(self, text: str) -> LearnResult:
        return self.learn(text, kind="correction", source="owner_correction")

    def forget(self, query: str) -> list[Memory]:
        if query.strip().lower() in ("everything", "all", "all memories", "it all"):
            forgotten = [
                self.store.set_status(memory.id, "forgotten")
                for memory in self.store.list_memories()
                if memory.status in ("active", "pending")
            ]
            self.store.log_event("forget_all", None, f"{len(forgotten)} forgotten")
            return forgotten
        forgotten = self.store.forget_matching(query)
        self.store.log_event("forget", None, f"{query}: {len(forgotten)} forgotten")
        return forgotten

    def chat(self, user_text: str) -> ChatResult:
        started = time.monotonic()
        timings: dict = {}
        self.last_chat_timings = timings
        user_text = user_text.strip()

        remember = _REMEMBER_RE.match(user_text)
        correction = _CORRECTION_RE.match(user_text)
        forget = _FORGET_RE.match(user_text)

        if forget or remember or correction:
            _t = time.monotonic()
            self.store.add_message("user", user_text)
            timings["add_user_ms"] = int((time.monotonic() - _t) * 1000)
        if forget:
            forgotten = self.forget(forget.group(1))
            reply = (
                f"Forgotten {len(forgotten)} matching memor"
                f"{'y' if len(forgotten) == 1 else 'ies'}."
                if forgotten else "I found no matching memory to forget."
            )
            self.store.add_message("assistant", reply)
            return ChatResult(reply, provider=self.provider.name)

        if remember:
            learn_result = self.learn(remember.group(1))
            self.store.add_message("assistant", learn_result.message)
            return ChatResult(
                learn_result.message,
                learn=learn_result,
                provider=self.provider.name,
            )

        if correction and extract_subject(correction.group(1))[0]:
            learn_result = self.correct(correction.group(1))
            self.store.add_message("assistant", learn_result.message)
            return ChatResult(
                learn_result.message,
                learn=learn_result,
                provider=self.provider.name,
            )

        # User save + recall + history are independent reads/writes on
        # different tables: overlap them (Supabase), join all before
        # the provider call so durability/isolation are unchanged.
        _t = time.monotonic()
        got = parallel_store_calls(self.store, {
            "add_user": lambda: self.store.add_message("user", user_text),
            "recalled": lambda: self.store.recall(user_text),
            "history": lambda: self.store.recent_messages(limit=5),
        })
        timings["store_parallel_ms"] = int((time.monotonic() - _t) * 1000)
        recalled, history = got["recalled"], got["history"]
        _t = time.monotonic()
        provider_reply = self.provider.reply(
            user_text, [memory.text for memory in recalled], history
        )
        timings["provider_ms"] = int((time.monotonic() - _t) * 1000)
        timings["provider"] = provider_reply.provider
        _t = time.monotonic()
        self.store.add_message("assistant", provider_reply.text)
        timings["save_assistant_ms"] = int((time.monotonic() - _t) * 1000)
        timings["total_ms"] = int((time.monotonic() - started) * 1000)
        return ChatResult(
            provider_reply.text,
            recalled=recalled,
            provider=provider_reply.provider,
        )
