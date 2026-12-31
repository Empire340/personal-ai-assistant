"""Durable permissions: Supabase backend over a fake PostgREST/RLS layer.

The fake enforces the same boundary as RLS: a store bound to user A can
only see/write rows with user_id=A, whatever filters it sends. Restart =
new SupabasePermissionManager over the same fake database.
"""
import base64
import copy
import json
import unittest

from personal_ai.permissions import (ApprovalRequired, InvalidApproval,
                                     PermissionDenied, PermissionError_)
from personal_ai.supabase_permissions import SupabasePermissionManager
from personal_ai.supabase_store import SupabaseStore, SupabaseStoreError

A = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"


def jwt_for(user_id):
    payload = base64.urlsafe_b64encode(
        json.dumps({"sub": user_id}).encode()).decode().rstrip("=")
    return f"header.{payload}.signature"


class FakePostgrest:
    """Shared tables; each store's _request is RLS-scoped to its user."""

    def __init__(self):
        self.tables = {"restriction_configs": [], "approval_requests": [],
                       "permission_audit_log": []}
        self.seq = 0
        self.fail = False

    def bind(self, store):
        store._request = lambda method, table, query=None, body=None, \
            prefer=None: self.handle(store.user_id, method, table,
                                     query or {}, body)
        return store

    def _match(self, row, query):
        for key, value in query.items():
            if key in ("select", "order", "limit", "offset", "on_conflict"):
                continue
            if key == "or":
                for group in (value if isinstance(value, list) else [value]):
                    inner = group[1:-1]
                    parts, depth, cur = [], 0, ""
                    for ch in inner:
                        if ch == "," and depth == 0:
                            parts.append(cur); cur = ""
                        else:
                            depth += ch == "("
                            depth -= ch == ")"
                            cur += ch
                    parts.append(cur)
                    if not any(self._cond(row, p) for p in parts):
                        return False
                continue
            if not self._cond(row, f"{key}.{value}"):
                return False
        return True

    @staticmethod
    def _cond(row, cond):
        field, op, val = cond.split(".", 2)
        actual = row.get(field)
        if op == "is":
            return actual is None
        if op == "eq":
            return str(actual).lower() == val.lower() if isinstance(
                actual, bool) else str(actual) == val
        if op == "gt":
            return actual is not None and str(actual) > val
        if op == "lte":
            return actual is not None and str(actual) <= val
        raise AssertionError(cond)

    def handle(self, uid, method, table, query, body):
        if self.fail:
            raise SupabaseStoreError("Supabase request failed with HTTP 503")
        rows = self.tables[table]
        if method == "POST":
            if body.get("user_id") != uid:  # RLS insert check
                raise SupabaseStoreError("Supabase request failed with HTTP 403")
            if table == "restriction_configs" and any(
                    r["user_id"] == uid and r["version"] == body["version"]
                    for r in rows):
                raise SupabaseStoreError("Supabase request failed with HTTP 409")
            self.seq += 1
            row = {"id": self.seq, **copy.deepcopy(body)}
            if table == "approval_requests":
                row["id"] = body["id"]
                row.setdefault("decided_by", None)
                row.setdefault("decided_at", None)
            rows.append(row)
            return [copy.deepcopy(row)]
        visible = [r for r in rows if r["user_id"] == uid]  # RLS
        matched = [r for r in visible if self._match(r, query)]
        if method == "GET":
            order = query.get("order", "")
            for spec in reversed(order.split(",")) if order else []:
                field, _, direction = spec.partition(".")
                matched.sort(key=lambda r: (str(r.get(field)), r["id"]),
                             reverse=direction == "desc")
            if "limit" in query:
                matched = matched[:int(query["limit"])]
            return copy.deepcopy(matched)
        if method == "PATCH":
            for row in matched:
                row.update(copy.deepcopy(body))
            return copy.deepcopy(matched)
        raise AssertionError(method)


def manager(db, user_id):
    store = SupabaseStore({"id": user_id, "token": jwt_for(user_id)},
                          url="https://staging.example.supabase.co",
                          anon_key="public-test-key")
    return SupabasePermissionManager(db.bind(store))


class SupabasePermissionsTests(unittest.TestCase):
    def setUp(self):
        self.db = FakePostgrest()
        self.a = manager(self.db, A)
        self.b = manager(self.db, B)

    def test_rules_history_rollback_survive_restart(self):
        self.a.add_rule(A, {"action_pattern": "tool.delete",
                            "effect": "require_approval"})
        self.a.update_settings(A, require_approval_for_sensitive=True)
        restarted = manager(self.db, A)  # API restart, same database
        config = restarted.get_config(A)
        self.assertEqual(config["version"], 2)
        self.assertEqual(len(config["rules"]), 1)
        self.assertTrue(config["settings"]["require_approval_for_sensitive"])
        self.assertEqual(len(restarted.history(A)), 2)
        rolled = restarted.rollback(A, 1)
        self.assertEqual(rolled["version"], 3)
        self.assertEqual(rolled["settings"], {})
        rule_id = rolled["rules"][0]["id"]
        restarted.set_rule_enabled(A, rule_id, False)
        self.assertFalse(manager(self.db, A).get_config(A)["rules"][0]["enabled"])
        restarted.remove_rule(A, rule_id)
        self.assertEqual(manager(self.db, A).get_config(A)["rules"], [])

    def test_two_user_isolation(self):
        self.a.add_rule(A, {"action_pattern": "tool.*", "effect": "deny"})
        self.assertEqual(self.b.get_config(B)["rules"], [])
        self.assertTrue(self.b.check(B, "tool.delete").allowed)
        self.assertFalse(self.a.check(A, "tool.delete").allowed)
        with self.assertRaises(PermissionError_):
            self.b.get_config(A)  # bound JWT cannot act as another user
        with self.assertRaises(PermissionError_):
            self.b.add_rule(A, {"action_pattern": "x", "effect": "allow"})
        approval = self.a.request_approval(A, "tool.delete")
        with self.assertRaises(KeyError):
            self.b.get_approval(B, approval.id)
        self.assertEqual(self.b.list_approvals(B), [])
        self.assertEqual(
            [r for r in self.b.audit_log(B) if r["user_id"] == A], [])

    def test_approval_single_use_expiry_and_decide(self):
        self.a.add_rule(A, {"action_pattern": "tool.delete",
                            "effect": "require_approval"})
        with self.assertRaises(ApprovalRequired) as ctx:
            self.a.require(A, "tool.delete", resource="file-1")
        approval_id = ctx.exception.approval_id
        self.assertFalse(self.a.check(
            A, "tool.delete", resource="file-1",
            approval_id=approval_id).allowed)  # pending
        manager(self.db, A).decide_approval(A, approval_id, True)
        self.assertTrue(manager(self.db, A).check(
            A, "tool.delete", resource="file-1",
            approval_id=approval_id).allowed)
        reused = self.a.check(A, "tool.delete", resource="file-1",
                              approval_id=approval_id)
        self.assertFalse(reused.allowed)
        self.assertEqual(reused.approval_error, "already used")
        expired = self.a.request_approval(A, "tool.delete", ttl_seconds=1)
        row = next(r for r in self.db.tables["approval_requests"]
                   if r["id"] == expired.id)
        row["expires_at"] = "2000-01-01T00:00:00+00:00"
        with self.assertRaises(InvalidApproval):
            self.a.decide_approval(A, expired.id, True)
        self.assertEqual(self.a.get_approval(A, expired.id).status, "expired")

    def test_fail_closed_when_store_unavailable(self):
        self.db.fail = True
        decision = self.a.check(A, "tool.delete")
        self.assertFalse(decision.allowed)
        self.assertIn("denied", decision.reason)
        self.assertTrue(self.a.check(A, "chat.message").allowed)
        with self.assertRaises(PermissionDenied):
            self.a.require(A, "payment.send")


if __name__ == "__main__":
    unittest.main()
