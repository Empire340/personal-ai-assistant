"""Configuration from environment variables."""

from __future__ import annotations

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

    @classmethod
    def from_env(cls) -> "Config":
        db = os.environ.get("PA_DB_PATH") or str(BASE_DIR / "data" / "personal_ai.db")
        provider = (os.environ.get("PA_PROVIDER") or "mock").strip().lower()
        model = os.environ.get("PA_MODEL") or os.environ.get("OPENAI_MODEL")
        if provider == "openrouter" and not model:
            model = "openrouter/free"
        return cls(
            db_path=Path(db),
            provider=provider,
            model=model,
            api_key_env="OPENROUTER_API_KEY" if provider == "openrouter" else "OPENAI_API_KEY",
        )

    def api_key(self) -> str | None:
        return os.environ.get(self.api_key_env) or None
