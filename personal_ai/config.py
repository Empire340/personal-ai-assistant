"""Configuration from environment variables."""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    db_path: Path
    provider: str = "mock"
    model: str | None = None
    api_key_env: str = "OPENAI_API_KEY"
    store_backend: str = "sqlite"
    # Owner personality/intelligence config (set via the Admin API, stored
    # in the owner's private DB, applied by api/core.assistant_for).
    system_instructions: str = ""
    temperature: float | None = None
    max_tokens: int | None = None
    # Global admin model selection: "automatic" = failover chain for
    # every user; any provider:model value locks every user to that
    # exact model with no fallback.
    model_selection: str = "automatic"
    model_locked: bool = False

    @classmethod
    def from_env(cls) -> "Config":
        db = os.environ.get("PA_DB_PATH") or str(BASE_DIR / "data" / "personal_ai.db")
        provider = (os.environ.get("PA_PROVIDER") or "mock").strip().lower()
        model = os.environ.get("PA_MODEL") or os.environ.get("OPENAI_MODEL")
        if provider == "openrouter" and not model:
            model = "openrouter/free"
        if provider == "gemini" and not model:
            model = "gemini-3.5-flash-lite"
        if provider == "cloudflare" and not model:
            model = "@cf/google/gemma-4-26b-a4b-it"
        if provider == "groq" and not model:
            model = "openai/gpt-oss-20b"
        return cls(
            db_path=Path(db),
            provider=provider,
            model=model,
            api_key_env={
                "openrouter": "OPENROUTER_API_KEY",
                "gemini": "GEMINI_API_KEY",
                "cloudflare": "CLOUDFLARE_API_TOKEN",
                "groq": "GROQ_API_KEY",
            }.get(provider, "OPENAI_API_KEY"),
            store_backend=(os.environ.get("PA_STORE_BACKEND") or "sqlite").strip().lower(),
        )

    def api_key(self) -> str | None:
        return os.environ.get(self.api_key_env) or None

    def db_path_for_user(self, user_id: str) -> Path:
        """Return a stable, private SQLite file path for one trusted identity.

        The user's raw identity is never used as a filesystem path. The
        original ``db_path`` remains available to the CLI and existing
        single-owner workflows; the web app uses this method after auth.
        """
        if not isinstance(user_id, str) or not user_id.strip():
            raise ValueError("A trusted user_id is required for user storage")
        digest = hashlib.sha256(user_id.strip().encode("utf-8")).hexdigest()
        return self.db_path.parent / f"{self.db_path.name}.users" / f"{digest}.db"
