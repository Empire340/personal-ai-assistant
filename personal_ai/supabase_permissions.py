"""Durable PermissionManager backend over Supabase PostgREST + RLS.

Used only when PA_STORE_BACKEND=supabase. Every request carries the
verified user's JWT (via SupabaseStore), so Postgres RLS
(auth.uid() = user_id) is the isolation boundary; the user_id filters
here are an additional scoping check. All owner-rule logic — versioned
history/rollback, approval expiry, single-use consumption, fail-closed
sensitive actions, append-only audit — is inherited unchanged from
PermissionManager; only the storage primitives differ.

Tables/policies: supabase/migrations/202612300002_personal_ai_permissions_rls.sql
(restriction_configs, approval_requests, permission_audit_log).
No service-role key is used anywhere.
"""

from __future__ import annotations

from .permissions import (DEFAULT_APPROVAL_TTL_SECONDS, PermissionError_,
                          PermissionManager, _now, _validate_ttl)
from .supabase_store import SupabaseStore, SupabaseStoreError


class SupabasePermissionManager(PermissionManager):
    """PermissionManager bound to one authenticated Supabase user."""

    def __init__(self, store: SupabaseStore, *,
                 approval_ttl_seconds=DEFAULT_APPROVAL_TTL_SECONDS):
        if not isinstance(store, SupabaseStore):
            raise TypeError("SupabasePermissionManager requires a SupabaseStore")
        self.store = store
        self.bound_user_id = store.user_id
        self.default_ttl = _validate_ttl(approval_ttl_seconds)
        self.conn = None  # no local SQLite in durable mode

    # -- identity binding --------------------------------------------------
    def _require_user(self, user_id: str) -> str:  # type: ignore[override]
        user_id = PermissionManager._require_user(user_id)
        if user_id != self.bound_user_id:
            # The JWT can only ever act as its own user; anything else is
            # a wiring bug or cross-user attempt. Fail closed.
            raise PermissionError_("cross-user access is not permitted")
        return user_id

    def _audit(self, user_id, actor, event_type, action="", decision="",
               detail=None):
        if user_id != self.bound_user_id:
            return  # cannot (and must not) write another user's audit row
        super()._audit(user_id, actor, event_type, action, decision, detail)

    # -- audit -------------------------------------------------------------
    def _audit_insert(self, row: dict) -> None:
        self.store._request("POST", "permission_audit_log", body={
            "user_id": row["user_id"], "actor": row["actor"],
            "event_type": row["event_type"], "action": row["action"],
            "decision": row["decision"], "detail_json": row["detail"],
            "created_at": row["created_at"],
        }, prefer="return=minimal")

    def _audit_rows(self, user_id, limit):
        rows = self.store._request(
            "GET", "permission_audit_log",
            query=self.store._owned(select="*", order="id.desc",
                                    limit=str(int(limit))))
        return list(reversed(rows))

    # -- versioned config ----------------------------------------------------
    def _current_config_row(self, user_id):
        rows = self.store._request(
            "GET", "restriction_configs",
            query=self.store._owned(select="*", is_current="eq.true",
                                    order="version.desc", limit="1"))
        if not rows:  # crash between clear/insert: latest version wins
            rows = self.store._request(
                "GET", "restriction_configs",
                query=self.store._owned(select="*", order="version.desc",
                                        limit="1"))
        return rows[0] if rows else None

    def _history_rows(self, user_id):
        return self.store._request(
            "GET", "restriction_configs",
            query=self.store._owned(
                select="version,is_current,change_note,created_by,"
                       "created_at,config_json",
                order="version.asc"))

    def _config_row_version(self, user_id, version):
        rows = self.store._request(
            "GET", "restriction_configs",
            query=self.store._owned(select="config_json",
                                    version=f"eq.{int(version)}", limit="1"))
        return rows[0] if rows else None

    def _save_version_row(self, user_id, actor, config, note) -> int:
        # Clear current, then insert the next version. A concurrent save
        # can collide on unique(user_id, version): recompute and retry.
        # If the insert still fails, get_config falls back to the latest
        # version, so rules are never silently lost.
        last_error = None
        for _ in range(3):
            rows = self.store._request(
                "GET", "restriction_configs",
                query=self.store._owned(select="version",
                                        order="version.desc", limit="1"))
            version = (rows[0]["version"] if rows else 0) + 1
            self.store._request(
                "PATCH", "restriction_configs",
                query=self.store._owned(is_current="eq.true"),
                body={"is_current": False}, prefer="return=minimal")
            try:
                self.store._request("POST", "restriction_configs", body={
                    "user_id": user_id, "version": version,
                    "is_current": True, "config_json": config,
                    "change_note": note, "created_by": actor,
                    "created_at": _now(),
                }, prefer="return=minimal")
                return version
            except SupabaseStoreError as exc:
                last_error = exc
                if "409" not in str(exc):
                    raise
        raise last_error  # type: ignore[misc]

    # -- approvals -----------------------------------------------------------
    def _approval_insert(self, row: dict) -> None:
        self.store._request("POST", "approval_requests", body={
            "id": row["id"], "user_id": row["user_id"],
            "action": row["action"], "resource": row["resource"],
            "status": "pending", "requested_by": row["requested_by"],
            "reason": row["reason"], "created_at": row["created_at"],
            "expires_at": row["expires_at"],
            "ttl_seconds": row["ttl_seconds"],
        }, prefer="return=minimal")

    def _approval_row(self, user_id, approval_id):
        rows = self.store._request(
            "GET", "approval_requests",
            query=self.store._owned(select="*", id=f"eq.{approval_id}",
                                    limit="1"))
        return rows[0] if rows else None

    def _approval_rows(self, user_id):
        return self.store._request(
            "GET", "approval_requests",
            query=self.store._owned(select="*", order="created_at.asc,id.asc"))

    def _approval_update(self, user_id, approval_id, fields, *,
                         status=None, action=None, resource_any=False,
                         resource=None, expires_gt_or_null=None,
                         expires_lte=None) -> int:
        """Conditional PATCH; PostgREST applies filters atomically, so a
        single-use approval can be consumed exactly once."""
        query = self.store._owned(id=f"eq.{approval_id}", select="id")
        if status is not None:
            query["status"] = f"eq.{status}"
        if action is not None:
            query["action"] = f"eq.{action}"
        ors = []
        if resource_any:
            if resource is None:
                query["resource"] = "is.null"
            else:  # row resource must be NULL or exactly this resource
                ors.append(f"(resource.is.null,resource.eq.{resource})")
        if expires_gt_or_null is not None:
            ors.append(f"(expires_at.is.null,"
                       f"expires_at.gt.{expires_gt_or_null})")
        if ors:
            query["or"] = ors if len(ors) > 1 else ors[0]
        if expires_lte is not None:
            query["expires_at"] = f"lte.{expires_lte}"
        rows = self.store._request(
            "PATCH", "approval_requests", query=query, body=fields,
            prefer="return=representation")
        return len(rows) if isinstance(rows, list) else 0
