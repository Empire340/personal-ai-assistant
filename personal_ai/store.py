"""SQLite store: memories, messages, learning events, and settings.

New memories are active immediately. Legacy pending memories are activated
when an older database is opened.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'fact',
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','active','rejected','superseded','forgotten')),
    confidence REAL NOT NULL DEFAULT 0.8,
    source TEXT NOT NULL DEFAULT 'owner',
    subject TEXT,
    value TEXT,
    conflict_with_id INTEGER REFERENCES memories(id),
    supersedes_id INTEGER REFERENCES memories(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL CHECK (role IN ('user','assistant','system')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS learning_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event TEXT NOT NULL,
    memory_id INTEGER REFERENCES memories(id),
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_memories_status ON memories(status);
CREATE INDEX IF NOT EXISTS idx_memories_subject ON memories(subject);
"""

DEFAULT_SETTINGS = {}

_STOPWORDS = {
    "the", "a", "an", "is", "are", "my", "i", "me", "to", "of", "in", "on",
    "what", "do", "you", "remember", "that", "and", "for", "it", "this",
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in _STOPWORDS}


@dataclass
class Memory:
    id: int
    text: str
    kind: str
    status: str
    confidence: float
    source: str
    subject: str | None
    value: str | None
    conflict_with_id: int | None
    supersedes_id: int | None
    created_at: str
    updated_at: str

    def to_dict(self) -> dict:
        return asdict(self)


class Store:
    def __init__(self, db_path: str | Path):
        self.db_path = Path(db_path)
        if str(db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        # Fast, durable-enough settings for a chat store on a small host.
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.execute("PRAGMA temp_store=MEMORY")
        # Schema/legacy migration once per database (user_version marker),
        # not on every request's Store() construction.
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if version < 1:
            self.conn.executescript(SCHEMA)
            for key, value in DEFAULT_SETTINGS.items():
                self.conn.execute(
                    "INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)",
                    (key, value))
            self.conn.execute(
                "DELETE FROM settings WHERE key IN "
                "('learning_enabled', 'require_review')")
            self.conn.execute(
                "UPDATE memories SET status='active' WHERE status='pending'")
            self.conn.execute("PRAGMA user_version=1")
            self.conn.commit()
        elif self.conn.execute(
                "SELECT 1 FROM memories WHERE status='pending' LIMIT 1"
        ).fetchone():
            # Legacy pending rows can still appear in an old database.
            self.conn.execute(
                "UPDATE memories SET status='active' WHERE status='pending'")
            self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    # -- settings ---------------------------------------------------------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def list_settings(self) -> dict:
        return {r[0]: r[1] for r in self.conn.execute(
            "SELECT key, value FROM settings ORDER BY key")}

    def set_setting(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        self.conn.commit()

    def get_bool(self, key: str, default: bool = True) -> bool:
        raw = self.get_setting(key)
        return default if raw is None else raw.strip().lower() in ("1", "true", "yes", "on")

    def set_bool(self, key: str, value: bool) -> None:
        self.set_setting(key, "true" if value else "false")

    # -- memories ---------------------------------------------------------
    def _row(self, row: sqlite3.Row | None) -> Memory | None:
        return Memory(**dict(row)) if row else None

    def add_memory(
        self,
        text: str,
        *,
        kind: str = "fact",
        status: str = "active",
        confidence: float = 0.8,
        source: str = "owner",
        subject: str | None = None,
        value: str | None = None,
        conflict_with_id: int | None = None,
        supersedes_id: int | None = None,
    ) -> Memory:
        now = _now()
        cur = self.conn.execute(
            "INSERT INTO memories(text, kind, status, confidence, source, subject,"
            " value, conflict_with_id, supersedes_id, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (text.strip(), kind, status, confidence, source, subject, value,
             conflict_with_id, supersedes_id, now, now),
        )
        self.conn.commit()
        memory = self.get_memory(cur.lastrowid)
        assert memory is not None
        self.log_event(f"memory_{status}", memory.id, text.strip()[:200])
        return memory

    def get_memory(self, memory_id: int) -> Memory | None:
        return self._row(
            self.conn.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
        )

    def list_memories(self, status: str | None = None) -> list[Memory]:
        if status:
            rows = self.conn.execute(
                "SELECT * FROM memories WHERE status=? ORDER BY id", (status,)
            ).fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM memories ORDER BY id").fetchall()
        return [Memory(**dict(r)) for r in rows]

    def set_status(self, memory_id: int, status: str) -> Memory:
        self.conn.execute(
            "UPDATE memories SET status=?, updated_at=? WHERE id=?",
            (status, _now(), memory_id),
        )
        self.conn.commit()
        self.log_event(f"memory_{status}", memory_id)
        memory = self.get_memory(memory_id)
        assert memory is not None
        return memory

    def edit_memory(self, memory_id: int, text: str, subject=None, value=None,
                    conflict_with_id: int | None = None) -> Memory:
        self.conn.execute(
            "UPDATE memories SET text=?, subject=?, value=?, conflict_with_id=?,"
            " updated_at=? WHERE id=?",
            (text.strip(), subject, value, conflict_with_id, _now(), memory_id),
        )
        self.conn.commit()
        self.log_event("memory_edited", memory_id, text.strip()[:200])
        memory = self.get_memory(memory_id)
        assert memory is not None
        return memory

    def active_by_subject(self, subject: str) -> Memory | None:
        return self._row(
            self.conn.execute(
                "SELECT * FROM memories WHERE status='active' AND subject=? ORDER BY id DESC",
                (subject,),
            ).fetchone()
        )

    def recall(self, query: str, limit: int = 5) -> list[Memory]:
        """Keyword-overlap recall over active memories only."""
        query_tokens = tokens(query)
        scored: list[tuple[int, Memory]] = []
        for memory in self.list_memories("active"):
            score = len(query_tokens & tokens(memory.text))
            if memory.subject and memory.subject.replace("_", " ") in query.lower():
                score += 2
            if score:
                scored.append((score, memory))
        scored.sort(key=lambda pair: (-pair[0], pair[1].id))
        return [m for _, m in scored[:limit]]

    def forget_matching(self, query: str) -> list[Memory]:
        """Soft-forget active/pending memories matching the query terms."""
        query_tokens = tokens(query)
        forgotten = []
        for memory in self.list_memories():
            if memory.status not in ("active", "pending"):
                continue
            if query_tokens and query_tokens <= tokens(memory.text):
                forgotten.append(self.set_status(memory.id, "forgotten"))
        return forgotten

    def purge_forgotten(self) -> int:
        cur = self.conn.execute("DELETE FROM memories WHERE status='forgotten'")
        self.conn.commit()
        return cur.rowcount

    # -- messages / events --------------------------------------------------
    def add_message(self, role: str, content: str) -> None:
        self.conn.execute(
            "INSERT INTO messages(role, content, created_at) VALUES (?,?,?)",
            (role, content, _now()),
        )
        self.conn.commit()

    def recent_messages(self, limit: int = 20) -> list[dict]:
        # History is permanent: no expiry/auto-delete. Rows are removed
        # only when the user explicitly deletes them (below).
        rows = self.conn.execute(
            "SELECT id, role, content, created_at FROM messages ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def delete_message(self, message_id: int) -> bool:
        cur = self.conn.execute("DELETE FROM messages WHERE id=?", (int(message_id),))
        self.conn.commit()
        return cur.rowcount > 0

    def delete_all_messages(self) -> int:
        cur = self.conn.execute("DELETE FROM messages")
        self.conn.commit()
        return cur.rowcount

    def log_event(self, event: str, memory_id: int | None = None, detail: str = "") -> None:
        self.conn.execute(
            "INSERT INTO learning_events(event, memory_id, detail, created_at) VALUES (?,?,?,?)",
            (event, memory_id, detail, _now()),
        )
        self.conn.commit()

    def learning_events(self, limit: int = 50) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM learning_events ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    # -- export / import ----------------------------------------------------
    def export_dict(self) -> dict:
        return {
            "version": 1,
            "exported_at": _now(),
            "settings": {
                r["key"]: r["value"]
                for r in self.conn.execute("SELECT key, value FROM settings").fetchall()
            },
            "memories": [m.to_dict() for m in self.list_memories()],
            "messages": self.recent_messages(limit=100000),
            "learning_events": self.learning_events(limit=100000),
        }

    def import_dict(self, data: dict, *, replace: bool = False) -> int:
        if data.get("version") != 1 or "memories" not in data:
            raise ValueError("Unsupported backup format")
        if replace:
            self.conn.execute("DELETE FROM memories")
            self.conn.execute("DELETE FROM messages")
            self.conn.execute("DELETE FROM learning_events")
        count = 0
        for item in data["memories"]:
            self.conn.execute(
                "INSERT INTO memories(text, kind, status, confidence, source, subject,"
                " value, conflict_with_id, supersedes_id, created_at, updated_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (item["text"], item.get("kind", "fact"), item.get("status", "active"),
                 item.get("confidence", 0.8), item.get("source", "import"),
                 item.get("subject"), item.get("value"), None, None,
                 item.get("created_at", _now()), _now()),
            )
            count += 1
        for message in data.get("messages") or []:
            self.conn.execute(
                "INSERT INTO messages(role, content, created_at) VALUES (?,?,?)",
                (message.get("role", "user"), message.get("content", ""),
                 message.get("created_at", _now())),
            )
        for event in data.get("learning_events") or []:
            self.conn.execute(
                "INSERT INTO learning_events(event, memory_id, detail, created_at)"
                " VALUES (?,?,?,?)",
                (event.get("event", "imported"), None,
                 event.get("detail", ""), event.get("created_at", _now())),
            )
        for key, value in (data.get("settings") or {}).items():
            self.set_setting(key, str(value))
        self.conn.commit()
        self.log_event("import", None, f"{count} memories")
        return count

    def backup_db(self, dest_dir: str | Path) -> Path:
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        dest = dest_dir / f"personal_ai_backup_{stamp}.db"
        target = sqlite3.connect(str(dest))
        try:
            self.conn.backup(target)
        finally:
            target.close()
        self.log_event("backup", None, str(dest))
        return dest

    def export_json(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.export_dict(), indent=2), encoding="utf-8")
        return path
