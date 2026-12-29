"""Stage 3: owner-configurable restrictions & permissions foundation.

Separate from the intelligence and personality layers. This module imposes
no behaviour rules of its own: with no owner rules configured, every action
is allowed, and normal conversation (``chat`` / ``chat.*`` /
``conversation.*``) is never gated. The owner adds/edits/enables/disables
rules; each change is a new versioned config snapshot with history and
rollback.

Approvals are single-use, bound to one user + action + resource, and expire.
Expiry is configurable, in precedence order: per-request ``ttl_seconds``,
per-rule ``approval_ttl_seconds``, the owner's versioned
``approval_ttl_seconds`` setting, then the manager default (15 minutes).
A pending approval must be decided before it expires; approving starts a
fresh expiry window of the same TTL for using it. Expired, reused, denied,
pending, wrong-action/resource/user, or unknown approval ids are rejected
explicitly -- they never silently fall through to a fresh approval.

Sensitive actions (``tool.*``, ``sensitive.*``, ``admin.*``, ``account.*``,
``payment.*``, ``social.post*``, ``memory.delete*``) fail closed if the
permission store/config cannot be read. The owner may also turn on the
versioned ``require_approval_for_sensitive`` setting so sensitive actions
need approval even without a matching rule; it is off by default so
existing behaviour is preserved.

Essential security (independent, non-bypassable, not owner-configurable):
- a non-empty user_id is required for every operation. Callers MUST pass
  the user_id from the authenticated session, never from client input;
- only the owner (actor == user_id) may change configs or decide approvals;
  reads also reject a mismatched actor when one is supplied;
- configs, approvals and audit rows are isolated per user_id;
- the audit log is append-only through this API (no update/delete) and
  stores only a hash reference to approval ids, never the usable id;
- secret-looking keys are refused in rule metadata.
These protect authentication/isolation only. They add no restrictions on
model behaviour or normal conversation.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import sqlite3
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

EFFECTS = ("allow", "deny", "require_approval")
_SECRET_HINTS = ("password", "secret", "token", "api_key", "apikey", "credential")
DEFAULT_APPROVAL_TTL_SECONDS = 900  # 15 minutes
MAX_APPROVAL_TTL_SECONDS = 30 * 24 * 3600
_TTL_UNSET = object()
CONVERSATION_PREFIXES = ("chat", "conversation")
SENSITIVE_PREFIXES = (
    "tool.", "sensitive.", "admin.", "account.", "payment.",
    "social.post", "memory.delete",
)

MIGRATION_SQL = """
CREATE TABLE IF NOT EXISTS restriction_configs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version > 0),
    is_current INTEGER NOT NULL DEFAULT 0,
    config_json TEXT NOT NULL,
    change_note TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(user_id, version)
);
CREATE TABLE IF NOT EXISTS approval_requests (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    action TEXT NOT NULL,
    resource TEXT,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending','approved','denied','used','expired')),
    requested_by TEXT NOT NULL,
    decided_by TEXT,
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    decided_at TEXT,
    expires_at TEXT,
    ttl_seconds INTEGER CHECK (ttl_seconds IS NULL OR ttl_seconds > 0)
);
CREATE TABLE IF NOT EXISTS permission_audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    actor TEXT NOT NULL,
    event_type TEXT NOT NULL,
    action TEXT NOT NULL DEFAULT '',
    decision TEXT NOT NULL DEFAULT '',
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_restriction_configs_user
    ON restriction_configs(user_id, version);
CREATE INDEX IF NOT EXISTS idx_approval_requests_user
    ON approval_requests(user_id, status);
CREATE INDEX IF NOT EXISTS idx_permission_audit_user
    ON permission_audit_log(user_id, id);
"""


def _now_dt() -> datetime:
    return datetime.now(timezone.utc)


def _now() -> str:
    return _now_dt().isoformat(timespec="seconds")


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _validate_ttl(ttl) -> int | None:
    if ttl is None:
        return None
    if isinstance(ttl, bool) or not isinstance(ttl, (int, float)) or int(ttl) != ttl:
        raise ValueError("approval ttl_seconds must be a whole number of seconds or None")
    ttl = int(ttl)
    if ttl <= 0 or ttl > MAX_APPROVAL_TTL_SECONDS:
        raise ValueError(
            f"approval ttl_seconds must be between 1 and {MAX_APPROVAL_TTL_SECONDS}")
    return ttl


def is_conversation_action(action: str) -> bool:
    return any(action == p or action.startswith(p + ".")
               for p in CONVERSATION_PREFIXES)


def is_sensitive_action(action: str) -> bool:
    return any(action.startswith(p) for p in SENSITIVE_PREFIXES)


class PermissionError_(Exception):
    """Base for permission failures."""


class PermissionDenied(PermissionError_):
    def __init__(self, decision: "Decision"):
        super().__init__(decision.reason)
        self.decision = decision


class ApprovalRequired(PermissionError_):
    def __init__(self, decision: "Decision", approval_id: str | None = None):
        super().__init__(decision.reason)
        self.decision = decision
        self.approval_id = approval_id


class InvalidApproval(PermissionDenied):
    """Expired, reused, denied, pending, mismatched or unknown approval."""


@dataclass
class Rule:
    action_pattern: str
    effect: str = "deny"  # allow | deny | require_approval
    enabled: bool = True
    description: str = ""
    priority: int = 0
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    metadata: dict = field(default_factory=dict)
    # Optional per-rule approval lifetime (seconds); None = owner/default TTL.
    approval_ttl_seconds: int | None = None

    def validate(self) -> None:
        if not self.action_pattern or not self.action_pattern.strip():
            raise ValueError("action_pattern is required")
        if self.effect not in EFFECTS:
            raise ValueError(f"effect must be one of {EFFECTS}")
        _validate_ttl(self.approval_ttl_seconds)
        for key in self.metadata:
            if any(hint in key.lower() for hint in _SECRET_HINTS):
                raise ValueError("secrets must not be stored in rule metadata")


@dataclass
class Decision:
    allowed: bool
    effect: str  # allow | deny | require_approval
    action: str
    user_id: str
    rule_id: str | None = None
    reason: str = ""
    approval_error: str | None = None  # set when a supplied approval was invalid


@dataclass
class Approval:
    id: str
    user_id: str
    action: str
    resource: str | None
    status: str
    requested_by: str
    decided_by: str | None
    reason: str
    created_at: str
    decided_at: str | None
    expires_at: str | None = None
    ttl_seconds: int | None = None

    @property
    def is_expired(self) -> bool:
        expires = _parse_ts(self.expires_at)
        return bool(expires and _now_dt() >= expires
                    and self.status in ("pending", "approved"))


class PermissionManager:
    """Versioned owner restrictions + permission checks + approvals + audit.

    Accepts a sqlite3 connection, a Store (uses its connection), or a path.
    ``approval_ttl_seconds`` is the manager-level default approval lifetime.
    """

    def __init__(self, source, *, approval_ttl_seconds=DEFAULT_APPROVAL_TTL_SECONDS):
        self.default_ttl = _validate_ttl(approval_ttl_seconds)
        if isinstance(source, sqlite3.Connection):
            self.conn = source
        elif hasattr(source, "conn"):
            self.conn = source.conn
        else:
            path = Path(source)
            if str(path) != ":memory:":
                path.parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(MIGRATION_SQL)
        self._migrate()
        self.conn.commit()

    def _migrate(self) -> None:
        """Upgrade pre-expiry databases in place, preserving rows.

        Legacy pending/approved approvals receive the default 15-minute
        expiry window from migration time instead of living forever.
        """
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(approval_requests)")}
        schema = self.conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table'"
            " AND name='approval_requests'").fetchone()[0]
        if "expires_at" not in cols or "'expired'" not in schema:
            self.conn.executescript("""
                ALTER TABLE approval_requests RENAME TO approval_requests_old;
                CREATE TABLE approval_requests (
                    id TEXT PRIMARY KEY, user_id TEXT NOT NULL,
                    action TEXT NOT NULL, resource TEXT,
                    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN
                        ('pending','approved','denied','used','expired')),
                    requested_by TEXT NOT NULL, decided_by TEXT,
                    reason TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
                    decided_at TEXT, expires_at TEXT,
                    ttl_seconds INTEGER CHECK (ttl_seconds IS NULL OR ttl_seconds > 0)
                );
                INSERT INTO approval_requests(id,user_id,action,resource,status,
                    requested_by,decided_by,reason,created_at,decided_at,
                    expires_at,ttl_seconds)
                    SELECT id,user_id,action,resource,status,requested_by,
                    decided_by,reason,created_at,decided_at,
                    CASE WHEN status IN ('pending','approved')
                         THEN strftime('%Y-%m-%dT%H:%M:%S+00:00','now','+900 seconds') END,
                    CASE WHEN status IN ('pending','approved') THEN 900 END
                    FROM approval_requests_old;
                DROP TABLE approval_requests_old;
                CREATE INDEX IF NOT EXISTS idx_approval_requests_user
                    ON approval_requests(user_id, status);
                CREATE INDEX IF NOT EXISTS idx_approval_requests_expiry
                    ON approval_requests(status, expires_at);
            """)
        self.conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_approval_requests_expiry"
            " ON approval_requests(status, expires_at)")
        # Exactly one current config per user (dedupe legacy rows first).
        self.conn.execute(
            "UPDATE restriction_configs SET is_current=0 WHERE is_current=1 AND id NOT IN"
            " (SELECT MAX(id) FROM restriction_configs WHERE is_current=1 GROUP BY user_id)")
        self.conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_restriction_configs_one_current"
            " ON restriction_configs(user_id) WHERE is_current=1")

    # -- essential security ------------------------------------------------
    @staticmethod
    def _require_user(user_id: str) -> str:
        if not user_id or not str(user_id).strip():
            raise PermissionError_("authenticated user_id is required")
        return str(user_id)

    def _require_owner(self, user_id: str, actor: str | None) -> str:
        user_id = self._require_user(user_id)
        actor = actor or user_id
        if actor != user_id:
            raise PermissionError_("only the owner may change their own configuration")
        return actor

    def _check_actor(self, user_id: str, actor: str | None) -> None:
        if actor is not None and actor != user_id:
            raise PermissionError_("cross-user access is not permitted")

    # -- audit (append-only) -------------------------------------------------
    @staticmethod
    def _approval_ref(approval_id: str | None) -> str | None:
        if not approval_id:
            return None
        return hashlib.sha256(str(approval_id).encode()).hexdigest()[:12]

    def _audit(self, user_id, actor, event_type, action="", decision="", detail=None):
        detail = dict(detail or {})
        if "approval_id" in detail:  # never store the usable approval id
            detail["approval_ref"] = self._approval_ref(detail.pop("approval_id"))
        self.conn.execute(
            "INSERT INTO permission_audit_log(user_id, actor, event_type, action,"
            " decision, detail_json, created_at) VALUES (?,?,?,?,?,?,?)",
            (user_id, actor, event_type, action, decision,
             json.dumps(detail), _now()),
        )
        self.conn.commit()

    def audit_log(self, user_id: str, limit: int = 100,
                  *, actor: str | None = None) -> list[dict]:
        user_id = self._require_user(user_id)
        self._check_actor(user_id, actor)
        rows = self.conn.execute(
            "SELECT * FROM permission_audit_log WHERE user_id=? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]

    # -- versioned config ----------------------------------------------------
    def get_config(self, user_id: str, *, actor: str | None = None) -> dict:
        user_id = self._require_user(user_id)
        self._check_actor(user_id, actor)
        row = self.conn.execute(
            "SELECT * FROM restriction_configs WHERE user_id=? AND is_current=1",
            (user_id,),
        ).fetchone()
        if row is None:
            return {"user_id": user_id, "version": 0, "rules": [], "settings": {}}
        config = json.loads(row["config_json"])
        return {"user_id": user_id, "version": row["version"],
                "rules": config.get("rules", []),
                "settings": config.get("settings", {})}

    def history(self, user_id: str, *, actor: str | None = None) -> list[dict]:
        user_id = self._require_user(user_id)
        self._check_actor(user_id, actor)
        rows = self.conn.execute(
            "SELECT version, is_current, change_note, created_by, created_at,"
            " config_json FROM restriction_configs WHERE user_id=? ORDER BY version",
            (user_id,),
        ).fetchall()
        return [{**{k: r[k] for k in
                    ("version", "is_current", "change_note", "created_by", "created_at")},
                 "rules": json.loads(r["config_json"]).get("rules", []),
                 "settings": json.loads(r["config_json"]).get("settings", {})}
                for r in rows]

    def _save_version(self, user_id, actor, rules, note, settings=None) -> dict:
        for rule in rules:
            Rule(**rule).validate()
        if settings is None:
            settings = self.get_config(user_id)["settings"]
        settings = self._validate_settings(settings)
        row = self.conn.execute(
            "SELECT COALESCE(MAX(version),0) AS v FROM restriction_configs WHERE user_id=?",
            (user_id,),
        ).fetchone()
        version = row["v"] + 1
        self.conn.execute(
            "UPDATE restriction_configs SET is_current=0 WHERE user_id=?", (user_id,))
        self.conn.execute(
            "INSERT INTO restriction_configs(user_id, version, is_current, config_json,"
            " change_note, created_by, created_at) VALUES (?,?,1,?,?,?,?)",
            (user_id, version, json.dumps({"rules": rules, "settings": settings}),
             note, actor, _now()),
        )
        self.conn.commit()
        self._audit(user_id, actor, "config_change", decision=f"version:{version}",
                    detail={"note": note, "rule_count": len(rules)})
        return self.get_config(user_id)

    @staticmethod
    def _validate_settings(settings: dict) -> dict:
        settings = dict(settings or {})
        unknown = set(settings) - {"approval_ttl_seconds",
                                   "require_approval_for_sensitive"}
        if unknown:
            raise ValueError(f"unknown settings: {sorted(unknown)}")
        if "approval_ttl_seconds" in settings:
            settings["approval_ttl_seconds"] = _validate_ttl(
                settings["approval_ttl_seconds"])
        if "require_approval_for_sensitive" in settings:
            settings["require_approval_for_sensitive"] = bool(
                settings["require_approval_for_sensitive"])
        return settings

    def update_settings(self, user_id: str, *, actor: str | None = None,
                        **settings) -> dict:
        """Versioned owner settings (approval TTL, sensitive-action policy)."""
        actor = self._require_owner(user_id, actor)
        merged = {**self.get_config(user_id)["settings"], **settings}
        return self._save_version(user_id, actor,
                                  self.get_config(user_id)["rules"],
                                  "update settings", settings=merged)

    def set_approval_ttl(self, user_id: str, ttl_seconds, *,
                         actor: str | None = None) -> dict:
        return self.update_settings(user_id, actor=actor,
                                    approval_ttl_seconds=_validate_ttl(ttl_seconds))

    def add_rule(self, user_id: str, rule: Rule | dict, *, actor: str | None = None) -> dict:
        actor = self._require_owner(user_id, actor)
        rule = rule if isinstance(rule, Rule) else Rule(**rule)
        rule.validate()
        rules = self.get_config(user_id)["rules"] + [asdict(rule)]
        return self._save_version(user_id, actor, rules, f"add rule {rule.id}")

    def edit_rule(self, user_id: str, rule_id: str, *, actor: str | None = None,
                  **changes) -> dict:
        actor = self._require_owner(user_id, actor)
        if "id" in changes:
            raise ValueError("rule id cannot be changed")
        rules = self.get_config(user_id)["rules"]
        for rule in rules:
            if rule["id"] == rule_id:
                rule.update(changes)
                Rule(**rule).validate()  # unknown fields raise TypeError
                return self._save_version(user_id, actor, rules, f"edit rule {rule_id}")
        raise KeyError(f"no rule {rule_id} for this user")

    def set_rule_enabled(self, user_id: str, rule_id: str, enabled: bool,
                         *, actor: str | None = None) -> dict:
        return self.edit_rule(user_id, rule_id, actor=actor, enabled=bool(enabled))

    def remove_rule(self, user_id: str, rule_id: str, *, actor: str | None = None) -> dict:
        actor = self._require_owner(user_id, actor)
        current = self.get_config(user_id)["rules"]
        rules = [r for r in current if r["id"] != rule_id]
        if len(rules) == len(current):
            raise KeyError(f"no rule {rule_id} for this user")
        return self._save_version(user_id, actor, rules, f"remove rule {rule_id}")

    def rollback(self, user_id: str, version: int, *, actor: str | None = None) -> dict:
        """Restore an earlier version (rules + settings) as a new version."""
        actor = self._require_owner(user_id, actor)
        row = self.conn.execute(
            "SELECT config_json FROM restriction_configs WHERE user_id=? AND version=?",
            (user_id, version),
        ).fetchone()
        if row is None:
            raise KeyError(f"no version {version} for this user")
        config = json.loads(row["config_json"])
        return self._save_version(user_id, actor, config.get("rules", []),
                                  f"rollback to version {version}",
                                  settings=config.get("settings", {}))

    # -- permission checks ---------------------------------------------------
    def _effective_ttl(self, user_id, rule=None, override=None, *, _override_set=False):
        if _override_set:
            return _validate_ttl(override)
        if rule is not None and rule.get("approval_ttl_seconds") is not None:
            return _validate_ttl(rule["approval_ttl_seconds"])
        settings = self.get_config(user_id)["settings"]
        if "approval_ttl_seconds" in settings:
            return _validate_ttl(settings["approval_ttl_seconds"])
        return self.default_ttl

    def check(self, user_id: str, action: str, *, resource: str | None = None,
              actor: str | None = None, approval_id: str | None = None) -> Decision:
        user_id = self._require_user(user_id)
        actor = actor or user_id
        if actor != user_id:
            decision = Decision(False, "deny", action, user_id,
                                reason="cross-user access is not permitted")
            self._audit(user_id, actor, "permission_check", action, "deny",
                        {"resource": resource, "reason": decision.reason})
            return decision
        if is_conversation_action(action):
            # Normal conversation is unrestricted, even under a deny-all rule.
            return Decision(True, "allow", action, user_id,
                            reason="normal conversation is unrestricted")
        try:
            config = self.get_config(user_id)
            rules = [r for r in config["rules"] if r.get("enabled", True)]
            matching = [r for r in rules
                        if fnmatch.fnmatchcase(action, r["action_pattern"])]
            for rule in matching:
                Rule(**rule).validate()
        except Exception as exc:  # fail closed for sensitive actions only
            if is_sensitive_action(action):
                decision = Decision(False, "deny", action, user_id,
                                    reason="permission store unavailable; "
                                           "sensitive action denied")
                try:
                    self._audit(user_id, actor, "permission_check", action, "deny",
                                {"resource": resource, "error": type(exc).__name__})
                except Exception:
                    pass
                return decision
            return Decision(True, "allow", action, user_id,
                            reason="no owner rule restricts this action")
        if not matching:
            if (is_sensitive_action(action)
                    and config["settings"].get("require_approval_for_sensitive")):
                effect, rule_id = "require_approval", None
                reason = "owner setting: sensitive actions require approval"
                return self._approval_decision(user_id, actor, action, resource,
                                               approval_id, rule_id, reason, None)
            decision = Decision(True, "allow", action, user_id,
                                reason="no owner rule restricts this action")
            if approval_id:
                # An approval was presented but none is needed; do not consume it.
                decision.reason += "; approval not consumed"
        else:
            # Highest priority wins; on a tie deny > require_approval > allow.
            rank = {"deny": 2, "require_approval": 1, "allow": 0}
            best = max(matching, key=lambda r: (r.get("priority", 0), rank[r["effect"]]))
            effect = best["effect"]
            if effect == "require_approval":
                return self._approval_decision(
                    user_id, actor, action, resource, approval_id, best["id"],
                    best.get("description") or "owner rule: require_approval", best)
            decision = Decision(effect == "allow", effect, action, user_id, best["id"],
                                best.get("description") or f"owner rule: {effect}")
        self._audit(user_id, actor, "permission_check", action, decision.effect,
                    {"resource": resource, "rule_id": decision.rule_id})
        return decision

    def _approval_decision(self, user_id, actor, action, resource,
                           approval_id, rule_id, reason, rule) -> Decision:
        if approval_id:
            error = self._consume_approval(user_id, approval_id, action, resource)
            if error is None:
                decision = Decision(True, "allow", action, user_id, rule_id,
                                    "owner approval granted")
                self._audit(user_id, actor, "permission_check", action, "allow",
                            {"resource": resource, "rule_id": rule_id,
                             "approval_id": approval_id})
                return decision
            decision = Decision(False, "deny", action, user_id, rule_id,
                                reason=f"approval rejected: {error}",
                                approval_error=error)
            self._audit(user_id, actor, "permission_check", action, "deny",
                        {"resource": resource, "rule_id": rule_id,
                         "approval_id": approval_id, "approval_error": error})
            return decision
        decision = Decision(False, "require_approval", action, user_id,
                            rule_id, reason)
        self._audit(user_id, actor, "permission_check", action, "require_approval",
                    {"resource": resource, "rule_id": rule_id})
        return decision

    def require(self, user_id: str, action: str, **kwargs) -> Decision:
        ttl_override = kwargs.pop("ttl_seconds", None)
        ttl_set = ttl_override is not None
        decision = self.check(user_id, action, **kwargs)
        if decision.approval_error:
            raise InvalidApproval(decision)
        if decision.effect == "deny":
            raise PermissionDenied(decision)
        if decision.effect == "require_approval":
            rule = None
            if decision.rule_id:
                rule = next((r for r in self.get_config(user_id)["rules"]
                             if r["id"] == decision.rule_id), None)
            ttl = self._effective_ttl(user_id, rule, ttl_override,
                                      _override_set=ttl_set)
            approval = self.request_approval(
                user_id, action, resource=kwargs.get("resource"), ttl_seconds=ttl)
            raise ApprovalRequired(decision, approval.id)
        return decision

    def execute(self, user_id: str, action: str, fn, **kwargs):
        """Run fn() only after the permission check passes."""
        self.require(user_id, action, **kwargs)
        return fn()

    # -- approval workflow -----------------------------------------------------
    def request_approval(self, user_id: str, action: str, *,
                         resource: str | None = None,
                         requested_by: str | None = None, reason: str = "",
                         ttl_seconds=_TTL_UNSET) -> Approval:
        user_id = self._require_user(user_id)
        # Unset ttl: resolve owner setting/manager default. Explicit None
        # means the owner chose no expiry for this approval.
        if ttl_seconds is _TTL_UNSET:
            ttl = self._effective_ttl(user_id)
        else:
            ttl = _validate_ttl(ttl_seconds)
        approval_id = uuid.uuid4().hex
        expires_at = ((_now_dt() + timedelta(seconds=ttl)).isoformat(timespec="seconds")
                      if ttl is not None else None)
        self.conn.execute(
            "INSERT INTO approval_requests(id, user_id, action, resource, status,"
            " requested_by, reason, created_at, expires_at, ttl_seconds)"
            " VALUES (?,?,?,?,'pending',?,?,?,?,?)",
            (approval_id, user_id, action, resource, requested_by or user_id,
             reason, _now(), expires_at, ttl),
        )
        self.conn.commit()
        self._audit(user_id, requested_by or user_id, "approval_requested", action,
                    "pending", {"approval_id": approval_id, "resource": resource,
                                "expires_at": expires_at})
        return self.get_approval(user_id, approval_id)

    def _expire_if_needed(self, row) -> str:
        """Mark a pending/approved approval expired; return current status."""
        status = row["status"]
        expires = _parse_ts(row["expires_at"])
        if status in ("pending", "approved") and expires and _now_dt() >= expires:
            cur = self.conn.execute(
                "UPDATE approval_requests SET status='expired'"
                " WHERE id=? AND user_id=? AND status=?",
                (row["id"], row["user_id"], status))
            self.conn.commit()
            if cur.rowcount == 1:
                self._audit(row["user_id"], row["user_id"], "approval_expired",
                            row["action"], "expired",
                            {"approval_id": row["id"]})
                return "expired"
            fresh = self.conn.execute(
                "SELECT status FROM approval_requests WHERE id=? AND user_id=?",
                (row["id"], row["user_id"])).fetchone()
            return fresh["status"] if fresh else status
        return status

    def get_approval(self, user_id: str, approval_id: str,
                     *, actor: str | None = None) -> Approval:
        user_id = self._require_user(user_id)
        self._check_actor(user_id, actor)
        row = self.conn.execute(
            "SELECT * FROM approval_requests WHERE id=? AND user_id=?",
            (approval_id, user_id),
        ).fetchone()
        if row is None:
            raise KeyError("approval not found for this user")
        status = self._expire_if_needed(row)
        data = dict(row)
        data["status"] = status
        return Approval(**data)

    def list_approvals(self, user_id: str, status: str | None = None,
                       *, actor: str | None = None) -> list[Approval]:
        user_id = self._require_user(user_id)
        self._check_actor(user_id, actor)
        rows = self.conn.execute(
            "SELECT * FROM approval_requests WHERE user_id=? ORDER BY created_at, id",
            (user_id,)).fetchall()
        approvals = []
        for row in rows:
            data = dict(row)
            data["status"] = self._expire_if_needed(row)
            approvals.append(Approval(**data))
        if status:
            approvals = [a for a in approvals if a.status == status]
        return approvals

    def decide_approval(self, user_id: str, approval_id: str, approve: bool, *,
                        actor: str | None = None, reason: str = "") -> Approval:
        actor = self._require_owner(user_id, actor)
        approval = self.get_approval(user_id, approval_id)  # expires it if due
        if approval.status == "expired":
            raise InvalidApproval(Decision(
                False, "deny", approval.action, user_id,
                reason="approval expired before it was decided",
                approval_error="expired"))
        if approval.status != "pending":
            raise ValueError(f"approval already {approval.status}")
        status = "approved" if approve else "denied"
        # Approving starts a fresh use-window of the same TTL.
        expires_at = approval.expires_at
        if approve and approval.ttl_seconds is not None:
            expires_at = (_now_dt() + timedelta(
                seconds=approval.ttl_seconds)).isoformat(timespec="seconds")
        cur = self.conn.execute(
            "UPDATE approval_requests SET status=?, decided_by=?, reason=?,"
            " decided_at=?, expires_at=? WHERE id=? AND user_id=?"
            " AND status='pending'"
            " AND (expires_at IS NULL OR expires_at > ?)",
            (status, actor, reason, _now(), expires_at, approval_id, user_id, _now()),
        )
        self.conn.commit()
        if cur.rowcount != 1:  # raced with expiry/decision
            current = self.get_approval(user_id, approval_id)
            if current.status == "expired":
                raise InvalidApproval(Decision(
                    False, "deny", approval.action, user_id,
                    reason="approval expired before it was decided",
                    approval_error="expired"))
            raise ValueError(f"approval already {current.status}")
        self._audit(user_id, actor, "approval_decided", approval.action, status,
                    {"approval_id": approval_id, "expires_at": expires_at})
        return self.get_approval(user_id, approval_id)

    def _consume_approval(self, user_id: str, approval_id: str, action: str,
                          resource: str | None = None) -> str | None:
        """Atomically consume an approval. None = ok, else rejection reason."""
        if not approval_id or not str(approval_id).strip():
            return "missing approval id"
        row = self.conn.execute(
            "SELECT * FROM approval_requests WHERE id=? AND user_id=?",
            (approval_id, user_id)).fetchone()
        if row is None:
            # Unknown id, or another user's approval: indistinguishable.
            return "unknown approval"
        status = self._expire_if_needed(row)
        if status == "expired":
            return "expired"
        if status == "used":
            return "already used"
        if status == "denied":
            return "denied by owner"
        if status == "pending":
            return "not yet approved"
        if row["action"] != action:
            return "approval is for a different action"
        if row["resource"] is not None and row["resource"] != resource:
            return "approval is for a different resource"
        cur = self.conn.execute(
            "UPDATE approval_requests SET status='used'"
            " WHERE id=? AND user_id=? AND action=? AND status='approved'"
            " AND (resource IS NULL OR resource IS ?)"
            " AND (expires_at IS NULL OR expires_at > ?)",
            (approval_id, user_id, action, resource, _now()),
        )
        self.conn.commit()
        if cur.rowcount != 1:
            fresh = self.conn.execute(
                "SELECT * FROM approval_requests WHERE id=? AND user_id=?",
                (approval_id, user_id)).fetchone()
            if fresh is None:
                return "unknown approval"
            fresh_status = self._expire_if_needed(fresh)
            return {"expired": "expired", "used": "already used"}.get(
                fresh_status, f"approval is {fresh_status}")
        return None
