#!/usr/bin/env python3
"""Live PostgREST RLS validation for the Supabase *staging* project only.

Env-driven, stdlib-only, no secrets in code or output. Evidence JSON is
redacted (tokens/passwords/keys never written; bodies truncated).

Required env for the full two-user run:
  STAGING_SUPABASE_URL        e.g. https://knthfbbiutmceehehxzh.supabase.co
  STAGING_SUPABASE_ANON_KEY   publishable/anon key of the STAGING project
  STAGING_USER_A_EMAIL        default staging-user-a@example.com
  STAGING_USER_A_PASSWORD
  STAGING_USER_B_EMAIL        default staging-user-b@example.com
  STAGING_USER_B_PASSWORD

Modes:
  (default)        anon probes + two-user isolation checks
  --anon-only      anon probes only (needs anon key)
  --probe-no-key   unauthenticated probes with NO apikey header at all
                   (records gateway behaviour; cannot prove RLS)

Exit codes: 0 = all run checks passed, 1 = a check failed,
            2 = blocked (missing env / refused target).

Safety: refuses the known production project ref. Never point this at
production. Stage-3 tables have no DELETE grant by design, so marker rows
created there remain in staging (labelled with a unique run marker).
Store-table marker rows are deleted by their owner at the end.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

STAGING_REF = "knthfbbiutmceehehxzh"
PRODUCTION_REF = "tpnsotgloysdfxpnkqwe"  # empire-personal-ai; never target
STORE_TABLES = ["memories", "messages", "app_settings", "app_learning_events"]
STAGE3_TABLES = ["restriction_configs", "approval_requests",
                 "permission_audit_log"]
ALL_TABLES = STORE_TABLES + STAGE3_TABLES


def redact(obj):
    if isinstance(obj, dict):
        return {k: ("<redacted>" if any(s in k.lower() for s in
                ("token", "password", "apikey", "api_key", "secret"))
                else redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact(v) for v in obj[:5]]
    if isinstance(obj, str) and len(obj) > 300:
        return obj[:300] + "...<truncated>"
    return obj


class Client:
    def __init__(self, base, anon_key=None):
        self.base = base.rstrip("/")
        self.anon_key = anon_key
        self.evidence = []

    def call(self, name, method, path, jwt=None, body=None, prefer=None,
             send_key=True):
        url = self.base + path
        headers = {"Accept": "application/json",
                   "Content-Type": "application/json"}
        if send_key and self.anon_key:
            headers["apikey"] = self.anon_key
            headers["Authorization"] = f"Bearer {jwt or self.anon_key}"
        elif jwt:
            headers["Authorization"] = f"Bearer {jwt}"
        if prefer:
            headers["Prefer"] = prefer
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, headers=headers,
                                     method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                raw, status = r.read().decode("utf-8", "replace"), r.status
        except urllib.error.HTTPError as e:
            raw, status = e.read().decode("utf-8", "replace"), e.code
        except Exception as e:  # network/DNS/TLS: record, don't crash run
            raw, status = f"{type(e).__name__}: {e}", 0
        try:
            parsed = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            parsed = raw[:300]
        self.evidence.append({"check": name, "method": method, "path": path,
                              "status": status, "body": redact(parsed)})
        return status, parsed


class Runner:
    def __init__(self, client):
        self.c = client
        self.results = []

    def check(self, name, ok, detail=""):
        self.results.append({"check": name, "pass": bool(ok),
                             "detail": detail})
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")
        return ok


def no_rows(status, body):
    """True when a read exposed nothing (error, or empty list)."""
    return status >= 400 or body == [] or body is None


def rejected(status, body):
    return status in (400, 401, 403, 404, 409, 422) or body == []


def anon_probes(r: Runner, send_key: bool):
    for t in ALL_TABLES:
        s, b = r.c.call(f"anon_select_{t}", "GET",
                        f"/rest/v1/{t}?select=*&limit=1", send_key=send_key)
        r.check(f"anon select {t} exposes no rows", no_rows(s, b),
                f"status={s}")
    if send_key:  # write probe only meaningful with the anon role present
        s, b = r.c.call("anon_insert_memories", "POST", "/rest/v1/memories",
                        body={"text": "anon-probe-should-fail"})
        r.check("anon insert memories rejected", rejected(s, b),
                f"status={s}")
        s, b = r.c.call("bad_jwt_select_memories", "GET",
                        "/rest/v1/memories?select=*&limit=1",
                        jwt="invalid.jwt.token")
        r.check("invalid JWT select memories exposes no rows",
                no_rows(s, b), f"status={s}")


def sign_in(r: Runner, label, email, password):
    s, b = r.c.call(f"sign_in_{label}", "POST",
                    "/auth/v1/token?grant_type=password",
                    body={"email": email, "password": password})
    ok = s == 200 and isinstance(b, dict) and bool(b.get("access_token"))
    r.check(f"sign in {label} ({email})", ok, f"status={s}")
    if not ok:
        return None, None
    return b["access_token"], (b.get("user") or {}).get("id")


def store_table_checks(r: Runner, marker, jwt_a, uid_a, jwt_b, uid_b):
    """Own-row CRUD + cross-user read/update/delete/insert-for-other."""
    specs = {
        "memories": ({"user_id": uid_a, "text": marker, "kind": "fact"},
                     {"text": marker + "-tampered"}),
        "messages": ({"user_id": uid_a, "role": "user", "content": marker},
                     {"content": marker + "-tampered"}),
        "app_learning_events": ({"user_id": uid_a, "event": marker},
                                {"event": marker + "-tampered"}),
        "app_settings": ({"user_id": uid_a, "key": marker, "value": "a"},
                         {"value": "tampered"}),
    }
    for table, (row, patch) in specs.items():
        s, b = r.c.call(f"a_insert_{table}", "POST", f"/rest/v1/{table}",
                        jwt=jwt_a, body=row,
                        prefer="return=representation")
        created = b[0] if isinstance(b, list) and b else {}
        r.check(f"A inserts own {table}", s in (200, 201) and bool(created),
                f"status={s}")
        if not created:
            continue
        if table == "app_settings":
            ident = (f"user_id=eq.{uid_a}&key=eq."
                     f"{urllib.parse.quote(marker)}")
        else:
            ident = f"id=eq.{created.get('id')}"
        s, b = r.c.call(f"b_read_{table}", "GET",
                        f"/rest/v1/{table}?select=*&{ident}", jwt=jwt_b)
        r.check(f"B cannot read A's {table} row", no_rows(s, b),
                f"status={s}")
        s, b = r.c.call(f"b_update_{table}", "PATCH",
                        f"/rest/v1/{table}?{ident}", jwt=jwt_b, body=patch,
                        prefer="return=representation")
        r.check(f"B cannot update A's {table} row", no_rows(s, b),
                f"status={s}")
        s, b = r.c.call(f"b_delete_{table}", "DELETE",
                        f"/rest/v1/{table}?{ident}", jwt=jwt_b,
                        prefer="return=representation")
        r.check(f"B cannot delete A's {table} row", no_rows(s, b),
                f"status={s}")
        forged = dict(row)
        if table == "app_settings":
            forged["key"] = marker + "-forged"
        s, b = r.c.call(f"b_insert_for_a_{table}", "POST",
                        f"/rest/v1/{table}", jwt=jwt_b, body=forged,
                        prefer="return=representation")
        r.check(f"B cannot insert {table} as A",
                s >= 400, f"status={s}")
        s, b = r.c.call(f"a_verify_{table}", "GET",
                        f"/rest/v1/{table}?select=*&{ident}", jwt=jwt_a)
        intact = (isinstance(b, list) and len(b) == 1 and
                  marker in json.dumps(b) and "tampered" not in json.dumps(b))
        r.check(f"A's {table} row intact after B attempts", intact,
                f"status={s}")
        s, b = r.c.call(f"a_delete_{table}", "DELETE",
                        f"/rest/v1/{table}?{ident}", jwt=jwt_a,
                        prefer="return=representation")
        r.check(f"A deletes own {table} row (cleanup)",
                s in (200, 204), f"status={s}")


def stage3_checks(r: Runner, marker, jwt_a, uid_a, jwt_b, uid_b):
    version = int(time.time()) % 2_000_000_000
    specs = {
        "restriction_configs": (
            {"user_id": uid_a, "version": version, "is_current": False,
             "config_json": {"marker": marker}, "created_by": uid_a},
            {"is_current": True}),
        "approval_requests": (
            {"user_id": uid_a, "action": marker, "requested_by": uid_a},
            {"status": "approved", "decided_by": uid_b}),
        "permission_audit_log": (
            {"user_id": uid_a, "actor": uid_a, "event_type": marker},
            {"event_type": marker + "-tampered"}),
    }
    for table, (row, patch) in specs.items():
        s, b = r.c.call(f"a_insert_{table}", "POST", f"/rest/v1/{table}",
                        jwt=jwt_a, body=row,
                        prefer="return=representation")
        created = b[0] if isinstance(b, list) and b else {}
        r.check(f"A inserts own {table}", s in (200, 201) and bool(created),
                f"status={s}")
        if not created:
            continue
        ident = f"id=eq.{created.get('id')}"
        s, b = r.c.call(f"b_read_{table}", "GET",
                        f"/rest/v1/{table}?select=*&{ident}", jwt=jwt_b)
        r.check(f"B cannot read A's {table} row", no_rows(s, b),
                f"status={s}")
        s, b = r.c.call(f"b_update_{table}", "PATCH",
                        f"/rest/v1/{table}?{ident}", jwt=jwt_b, body=patch,
                        prefer="return=representation")
        r.check(f"B cannot update A's {table} row", no_rows(s, b),
                f"status={s}")
        s, b = r.c.call(f"b_delete_{table}", "DELETE",
                        f"/rest/v1/{table}?{ident}", jwt=jwt_b,
                        prefer="return=representation")
        r.check(f"B cannot delete A's {table} row", no_rows(s, b),
                f"status={s}")
        forged = dict(row)
        for k in ("user_id", "created_by", "requested_by", "actor"):
            if k in forged:
                forged[k] = uid_a  # B forging A's identity must fail
        if table == "restriction_configs":
            forged["version"] = version + 1
        s, b = r.c.call(f"b_insert_for_a_{table}", "POST",
                        f"/rest/v1/{table}", jwt=jwt_b, body=forged,
                        prefer="return=representation")
        r.check(f"B cannot insert {table} as A", s >= 400, f"status={s}")
        s, b = r.c.call(f"a_verify_{table}", "GET",
                        f"/rest/v1/{table}?select=*&{ident}", jwt=jwt_a)
        intact = (isinstance(b, list) and len(b) == 1 and
                  "tampered" not in json.dumps(b))
        r.check(f"A's {table} row intact (marker row remains: "
                f"no DELETE grant by design)", intact, f"status={s}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--anon-only", action="store_true")
    ap.add_argument("--probe-no-key", action="store_true")
    ap.add_argument("--evidence", default="staging-rls-evidence.json")
    args = ap.parse_args()

    url = os.environ.get("STAGING_SUPABASE_URL",
                         f"https://{STAGING_REF}.supabase.co")
    anon_key = os.environ.get("STAGING_SUPABASE_ANON_KEY", "")
    if PRODUCTION_REF in url:
        print("REFUSED: target is the production project ref.")
        return 2
    if STAGING_REF not in url and \
            os.environ.get("ALLOW_NON_STAGING") != "1":
        print(f"REFUSED: {url} is not the staging ref {STAGING_REF} "
              "(set ALLOW_NON_STAGING=1 only for another staging project).")
        return 2

    client = Client(url, anon_key or None)
    r = Runner(client)
    marker = f"rls-validate-{uuid.uuid4().hex[:12]}"
    blocked = []

    if args.probe_no_key:
        anon_probes(r, send_key=False)
    elif not anon_key:
        blocked.append("STAGING_SUPABASE_ANON_KEY unset: PostgREST gateway "
                       "returns 401 'No API key found' without it, so table "
                       "existence/RLS cannot be probed.")
        anon_probes(r, send_key=False)  # still record gateway evidence
    else:
        anon_probes(r, send_key=True)
        if not args.anon_only:
            email_a = os.environ.get("STAGING_USER_A_EMAIL",
                                     "staging-user-a@example.com")
            email_b = os.environ.get("STAGING_USER_B_EMAIL",
                                     "staging-user-b@example.com")
            pw_a = os.environ.get("STAGING_USER_A_PASSWORD", "")
            pw_b = os.environ.get("STAGING_USER_B_PASSWORD", "")
            if not pw_a or not pw_b:
                blocked.append("STAGING_USER_A_PASSWORD / "
                               "STAGING_USER_B_PASSWORD unset: two-user "
                               "live PostgREST checks cannot run.")
            else:
                jwt_a, uid_a = sign_in(r, "a", email_a, pw_a)
                jwt_b, uid_b = sign_in(r, "b", email_b, pw_b)
                if jwt_a and jwt_b and uid_a and uid_b:
                    r.check("A and B are distinct users", uid_a != uid_b)
                    store_table_checks(r, marker, jwt_a, uid_a, jwt_b, uid_b)
                    stage3_checks(r, marker, jwt_a, uid_a, jwt_b, uid_b)
                else:
                    blocked.append("sign-in failed for A and/or B "
                                   "(see evidence statuses).")

    failed = [x for x in r.results if not x["pass"]]
    summary = {
        "target": url, "staging_ref": STAGING_REF, "marker": marker,
        "mode": ("probe-no-key" if args.probe_no_key else
                 "anon-only" if args.anon_only else "full"),
        "anon_key_present": bool(anon_key),
        "checks_run": len(r.results),
        "checks_passed": len(r.results) - len(failed),
        "checks_failed": len(failed),
        "blocked": blocked,
        "results": r.results,
        "evidence": client.evidence,
    }
    with open(args.evidence, "w") as f:
        json.dump(summary, f, indent=2)
    print(f"\nEvidence (redacted): {args.evidence}")
    print(f"{summary['checks_passed']}/{summary['checks_run']} checks passed"
          + (f"; BLOCKED: {'; '.join(blocked)}" if blocked else ""))
    if failed:
        return 1
    return 2 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
