"""Supabase PostgREST store used only when PA_STORE_BACKEND=supabase.

Every request uses the user's Supabase access token and the public anon key.
Postgres RLS is the authorization boundary; the user_id predicates here are
an additional scoping check, not a replacement for RLS.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import os
import re
import sqlite3
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from .auth import refresh_session
from .providers import open_request
from .store import Memory, _now, tokens


log = logging.getLogger(__name__)


def _sanitized_pg_error(exc) -> str:
    """PostgREST code/message only, scrubbed (no tokens/UUIDs/emails)."""
    try:
        data = json.loads(exc.read() or b"{}")
    except Exception:
        return ""
    parts = []
    for key in ("code", "message", "hint"):
        val = str(data.get(key) or "").strip()
        if val:
            val = re.sub(r"[0-9a-fA-F-]{36}", "<id>", val)
            val = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "<email>", val)
            val = re.sub(r"eyJ[\w.-]+", "<token>", val)
            parts.append(f"{key}={val[:160]}")
    return " ".join(parts)


class SupabaseStoreError(RuntimeError):
    """Sanitized remote-store failure; response bodies and tokens stay private."""


def _jwt_subject(token: str) -> str:
    """Read the JWT subject for binding the session to its UI identity.

    Supabase verifies the JWT signature on every database request. This local
    decode only catches accidental identity/session mismatches early.
    """
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload.encode("ascii")))
        return str(UUID(str(claims["sub"])))
    except (IndexError, KeyError, ValueError, TypeError,
            json.JSONDecodeError, binascii.Error):
        raise SupabaseStoreError("Supabase session token has no valid user identity") from None


class SupabaseStore:
    """Implementation of the app Store methods over Supabase REST and RLS."""

    # Independent PostgREST calls may run in parallel threads; each
    # request carries the same verified JWT and RLS still scopes rows.
    concurrent_safe = True
    _MEMORY_FIELDS = ("id,text,kind,status,confidence,source,subject,"
                      "value,conflict_with_id,supersedes_id,created_at,"
                      "updated_at")

    def __init__(self, session: dict, *, url: str | None = None, anon_key: str | None = None):
        self.session = session
        self.url = (url or os.environ.get("SUPABASE_URL", "")).rstrip("/")
        self.anon_key = anon_key or os.environ.get("SUPABASE_ANON_KEY", "")
        if not self.url or not self.anon_key:
            raise SupabaseStoreError("SUPABASE_URL and SUPABASE_ANON_KEY are required")
        token = session.get("token") if isinstance(session, dict) else None
        user_id = session.get("id") if isinstance(session, dict) else None
        if not token or not user_id:
            raise SupabaseStoreError("An authenticated Supabase user session is required")
        try:
            self.user_id = str(UUID(str(user_id)))
        except (ValueError, TypeError, AttributeError):
            raise SupabaseStoreError("The Supabase user identity is invalid") from None
        if _jwt_subject(token) != self.user_id:
            raise SupabaseStoreError("The Supabase token and user identity do not match")
        self._refresh_lock = threading.Lock()

    def close(self) -> None:
        return None

    def _request_once(self, method: str, table: str, *, query=None, body=None,
                      prefer: str | None = None):
        query = query or {}
        url = f"{self.url}/rest/v1/{table}"
        if query:
            url += "?" + urllib.parse.urlencode(query, doseq=True, safe="(),.*")
        payload = None if body is None else json.dumps(body).encode("utf-8")
        headers = {
            "apikey": self.anon_key,
            "Authorization": f"Bearer {self.session['token']}",
            "Accept": "application/json",
        }
        if payload is not None:
            headers["Content-Type"] = "application/json"
        if prefer:
            headers["Prefer"] = prefer
        request = urllib.request.Request(url, data=payload, headers=headers, method=method)
        try:
            timeout = float(os.environ.get("PA_SUPABASE_TIMEOUT_S", "10"))
            with open_request(request, timeout=timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as exc:
            raise exc
        return json.loads(raw) if raw else []

    def _request(self, method: str, table: str, *, query=None, body=None,
                 prefer: str | None = None):
        token_before = self.session.get("token")
        try:
            return self._request_once(method, table, query=query, body=body, prefer=prefer)
        except urllib.error.HTTPError as exc:
            # Parallel calls may all 401 on an expired JWT: refresh once
            # under lock; waiters retry with the already-rotated token.
            refreshed = False
            if exc.code == 401:
                with self._refresh_lock:
                    refreshed = (self.session.get("token") != token_before
                                 or refresh_session(self.session))
            if exc.code == 401 and refreshed:
                try:
                    return self._request_once(method, table, query=query, body=body, prefer=prefer)
                except urllib.error.HTTPError as retry:
                    detail = _sanitized_pg_error(retry)
                    log.warning("supabase %s %s HTTP %s %s", method, table, retry.code, detail)
                    raise SupabaseStoreError(
                        f"Supabase request failed with HTTP {retry.code}"
                        + (f" ({detail})" if detail else "")) from None
            detail = _sanitized_pg_error(exc)
            log.warning("supabase %s %s HTTP %s %s", method, table, exc.code, detail)
            raise SupabaseStoreError(
                f"Supabase request failed with HTTP {exc.code}"
                + (f" ({detail})" if detail else "")) from None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            raise SupabaseStoreError("Could not complete the Supabase data request") from None

    def _owned(self, **filters):
        return {"user_id": f"eq.{self.user_id}", **filters}

    # -- settings ---------------------------------------------------------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        rows = self._request("GET", "app_settings", query=self._owned(
            select="value", key=f"eq.{key}", limit="1"))
        return rows[0]["value"] if rows else default

    def set_setting(self, key: str, value: str) -> None:
        self._request("POST", "app_settings", query={"on_conflict": "user_id,key"},
                      body={"user_id": self.user_id, "key": key, "value": value},
                      prefer="resolution=merge-duplicates,return=minimal")

    def list_settings(self) -> dict:
        rows = self._request("GET", "app_settings", query=self._owned(
            select="key,value", order="key.asc"))
        return {r["key"]: r["value"] for r in rows}

    # -- global settings (admin-written, authenticated-readable) -------
    def get_global_setting(self, key: str, default: str | None = None) -> str | None:
        rows = self._request("GET", "app_global_settings", query={
            "select": "value", "key": f"eq.{key}", "limit": "1"})
        return rows[0]["value"] if rows else default

    def set_global_setting(self, key: str, value: str) -> None:
        # RLS allows this only for the verified admin email claim;
        # updated_by must be the caller's own auth.uid().
        self._request("POST", "app_global_settings",
                      query={"on_conflict": "key"},
                      body={"key": key, "value": value,
                            "updated_by": self.user_id},
                      prefer="resolution=merge-duplicates,return=minimal")

    def get_bool(self, key: str, default: bool = True) -> bool:
        raw = self.get_setting(key)
        return default if raw is None else raw.strip().lower() in ("1", "true", "yes", "on")

    def set_bool(self, key: str, value: bool) -> None:
        self.set_setting(key, "true" if value else "false")

    # -- memories ---------------------------------------------------------
    @staticmethod
    def _memory(row: dict | None) -> Memory | None:
        if not row:
            return None
        return Memory(**{key: row.get(key) for key in Memory.__dataclass_fields__})

    def add_memory(self, text: str, *, kind: str = "fact", status: str = "active",
                   confidence: float = 0.8, source: str = "owner",
                   subject: str | None = None, value: str | None = None,
                   conflict_with_id: int | None = None,
                   supersedes_id: int | None = None) -> Memory:
        now = _now()
        row = self._request("POST", "memories", body={
            "user_id": self.user_id, "text": text.strip(), "kind": kind,
            "status": status, "confidence": confidence, "source": source,
            "subject": subject, "value": value,
            "conflict_with_id": conflict_with_id, "supersedes_id": supersedes_id,
            "created_at": now, "updated_at": now,
        }, prefer="return=representation")
        if not row:
            raise SupabaseStoreError("Supabase did not return the saved memory")
        memory = self._memory(row[0])
        assert memory is not None
        self.log_event(f"memory_{status}", memory.id, text.strip()[:200])
        return memory

    def get_memory(self, memory_id: int) -> Memory | None:
        rows = self._request("GET", "memories", query=self._owned(
            select=self._MEMORY_FIELDS, id=f"eq.{int(memory_id)}", limit="1"))
        return self._memory(rows[0]) if rows else None

    def list_memories(self, status: str | None = None) -> list[Memory]:
        query = self._owned(select=self._MEMORY_FIELDS, order="id.asc")
        if status:
            query["status"] = f"eq.{status}"
        return [self._memory(row) for row in self._request("GET", "memories", query=query)]

    def set_status(self, memory_id: int, status: str) -> Memory:
        self._request("PATCH", "memories", query=self._owned(
            id=f"eq.{int(memory_id)}"), body={"status": status, "updated_at": _now()},
            prefer="return=minimal")
        self.log_event(f"memory_{status}", memory_id)
        memory = self.get_memory(memory_id)
        if memory is None:
            raise ValueError("Memory not found for this user")
        return memory

    def edit_memory(self, memory_id: int, text: str, subject=None, value=None,
                    conflict_with_id: int | None = None) -> Memory:
        self._request("PATCH", "memories", query=self._owned(
            id=f"eq.{int(memory_id)}"), body={
                "text": text.strip(), "subject": subject, "value": value,
                "conflict_with_id": conflict_with_id, "updated_at": _now(),
            }, prefer="return=minimal")
        self.log_event("memory_edited", memory_id, text.strip()[:200])
        memory = self.get_memory(memory_id)
        if memory is None:
            raise ValueError("Memory not found for this user")
        return memory

    def active_by_subject(self, subject: str) -> Memory | None:
        rows = self._request("GET", "memories", query=self._owned(
            select=self._MEMORY_FIELDS, subject=f"eq.{subject}", status="eq.active",
            order="id.desc", limit="1"))
        return self._memory(rows[0]) if rows else None

    def recall(self, query: str, limit: int = 5) -> list[Memory]:
        query_tokens = tokens(query)
        if query_tokens:
            # Targeted PostgREST filter instead of fetching every active
            # memory on every chat. tokens() yields [a-z0-9] only, so
            # the ilike patterns need no escaping. Scoring below is
            # unchanged; cap candidates well above the recall limit.
            clauses = ",".join(
                f"text.ilike.*{t}*,subject.ilike.*{t}*"
                for t in sorted(query_tokens)[:8])
            rows = self._request("GET", "memories", query=self._owned(
                select=self._MEMORY_FIELDS, status="eq.active",
                **{"or": f"({clauses})"}, order="id.desc", limit="100"))
            candidates = [self._memory(r) for r in rows]
        else:
            candidates = self.list_memories("active")
        scored: list[tuple[int, Memory]] = []
        for memory in candidates:
            score = len(query_tokens & tokens(memory.text))
            if memory.subject and memory.subject.replace("_", " ") in query.lower():
                score += 2
            if score:
                scored.append((score, memory))
        scored.sort(key=lambda pair: (-pair[0], pair[1].id))
        return [memory for _, memory in scored[:limit]]

    def forget_matching(self, query: str) -> list[Memory]:
        query_tokens = tokens(query)
        forgotten = []
        for memory in self.list_memories():
            if (memory.status in ("active", "pending") and query_tokens
                    and query_tokens <= tokens(memory.text)):
                forgotten.append(self.set_status(memory.id, "forgotten"))
        return forgotten

    def purge_forgotten(self) -> int:
        rows = self._request("DELETE", "memories", query=self._owned(
            status="eq.forgotten", select="id"), prefer="return=representation")
        return len(rows) if isinstance(rows, list) else 0

    # -- messages / learning events --------------------------------------
    def add_message(self, role: str, content: str) -> None:
        self._request("POST", "messages", body={
            "user_id": self.user_id, "role": role, "content": content,
            "created_at": _now(),
        }, prefer="return=minimal")

    def recent_messages(self, limit: int = 20) -> list[dict]:
        # Permanent history, user-scoped; deleted only by the user.
        # Paginate: PostgREST caps rows per response (default 1000), so a
        # single limit=10000 request would silently truncate long history.
        rows: list[dict] = []
        page = 1000
        while len(rows) < limit:
            batch = self._request("GET", "messages", query=self._owned(
                select="id,role,content,created_at", order="id.desc",
                limit=str(min(page, limit - len(rows))),
                offset=str(len(rows))))
            if not isinstance(batch, list) or not batch:
                break
            rows.extend(batch)
            if len(batch) < page:
                break
        return list(reversed(rows[:limit]))

    def delete_message(self, message_id: int) -> bool:
        rows = self._request("DELETE", "messages", query=self._owned(
            id=f"eq.{int(message_id)}", select="id"),
            prefer="return=representation")
        return bool(rows)

    def delete_all_messages(self) -> int:
        rows = self._request("DELETE", "messages", query=self._owned(
            select="id"), prefer="return=representation")
        return len(rows) if isinstance(rows, list) else 0

    def log_event(self, event: str, memory_id: int | None = None, detail: str = "") -> None:
        self._request("POST", "app_learning_events", body={
            "user_id": self.user_id, "event": event, "memory_id": memory_id,
            "detail": detail, "created_at": _now(),
        }, prefer="return=minimal")

    def learning_events(self, limit: int = 50) -> list[dict]:
        return self._request("GET", "app_learning_events", query=self._owned(
            select="*", order="id.desc", limit=str(limit)))

    # -- export / import / backup ----------------------------------------
    def export_dict(self) -> dict:
        settings = self._request("GET", "app_settings", query=self._owned(
            select="key,value", order="key.asc"))
        return {
            "version": 1,
            "exported_at": _now(),
            "settings": {row["key"]: row["value"] for row in settings},
            "memories": [memory.to_dict() for memory in self.list_memories()],
            "messages": self.recent_messages(limit=100000),
            "learning_events": self.learning_events(limit=100000),
        }

    def import_dict(self, data: dict, *, replace: bool = False) -> int:
        if data.get("version") != 1 or "memories" not in data:
            raise ValueError("Unsupported backup format")
        if replace:
            for table in ("memories", "messages", "app_learning_events", "app_settings"):
                self._request("DELETE", table, query=self._owned(), prefer="return=minimal")
        count = 0
        for item in data["memories"]:
            self.add_memory(
                item["text"], kind=item.get("kind", "fact"),
                status=item.get("status", "active"),
                confidence=item.get("confidence", 0.8),
                source=item.get("source", "import"), subject=item.get("subject"),
                value=item.get("value"),
            )
            count += 1
        for message in data.get("messages") or []:
            self.add_message(message.get("role", "user"), message.get("content", ""))
        for key, value in (data.get("settings") or {}).items():
            self.set_setting(key, str(value))
        self.log_event("import", None, f"{count} memories")
        return count

    def backup_db(self, dest_dir: str | Path) -> Path:
        """Write a per-user JSON export; Supabase snapshots stay in Supabase."""
        dest_dir = Path(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        dest = dest_dir / f"personal_ai_export_{stamp}.json"
        dest.write_text(json.dumps(self.export_dict(), indent=2), encoding="utf-8")
        return dest

    def export_json(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.export_dict(), indent=2), encoding="utf-8")
        return path
