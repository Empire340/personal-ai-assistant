#!/usr/bin/env python3
"""Phase B preparation: two-user SQLite isolation evidence (local only).

Simulates two independent Supabase Auth accounts (UUID identities) against
branch code with SQLite default backend + mock provider. No network, no
Supabase, no live app. Covers memory, chat, exports, account switching,
record-ID isolation, settings, permissions, stale-session rejection.

Run: python3 scripts/phase_b_two_user_isolation.py
Exit 0 = all checks pass.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

A = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"
checks = []


def check(name, cond, detail=""):
    checks.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  ({detail})" if detail else ""))


def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["PA_DB_PATH"] = str(Path(tmp) / "personal_ai.db")
        os.environ["PA_PROVIDER"] = "mock"
        os.environ.pop("PA_STORE_BACKEND", None)  # SQLite default (Phase B)
        from personal_ai.assistant import Assistant
        from personal_ai.auth import authenticated_user_id
        from personal_ai.permissions import PermissionManager

        alice = Assistant.from_env(user_id=A)
        bob = Assistant.from_env(user_id=B)

        # Memory + chat (real Assistant.chat path, mock provider)
        alice.chat("remember that my favorite color is violet")
        bob.chat("remember that my favorite color is green")
        alice.chat("Alice private chat line")
        bob.chat("Bob private chat line")
        check("memory isolation",
              [m.text for m in alice.store.list_memories()] == ["my favorite color is violet"]
              and [m.text for m in bob.store.list_memories()] == ["my favorite color is green"])
        a_msgs = [m["content"] for m in alice.store.recent_messages()]
        b_msgs = [m["content"] for m in bob.store.recent_messages()]
        check("chat isolation",
              "Alice private chat line" in a_msgs and "Bob private chat line" not in a_msgs
              and "Bob private chat line" in b_msgs and "Alice private chat line" not in b_msgs)
        check("distinct private DB files, UUID not in path",
              alice.store.db_path != bob.store.db_path
              and A not in str(alice.store.db_path) and B not in str(bob.store.db_path))

        # Record-ID isolation: same numeric id exists in both DBs; acting via
        # Bob's store must never touch Alice's record, and vice versa.
        a_mem = alice.store.list_memories()[0]
        bob.store.set_status(a_mem.id, "forgotten")  # hits Bob's own row id only
        check("record-ID isolation (set_status)",
              alice.store.get_memory(a_mem.id).status == "active")
        bob.store.edit_memory(a_mem.id, "tampered")
        check("record-ID isolation (edit)",
              alice.store.get_memory(a_mem.id).text == "my favorite color is violet")
        # restore Bob's own row after the record-ID probes above
        bob.store.set_status(a_mem.id, "active")
        bob.store.edit_memory(a_mem.id, "my favorite color is green")
        check("forget isolation", alice.forget("green") == []
              and bob.store.list_memories()[0].text == "my favorite color is green")

        # Exports contain only own data
        # memories+messages only: learning_events legitimately log Alice's
        # own forget("green") query text, which is not Bob's data leaking.
        a_exp = json.dumps({k: alice.store.export_dict()[k] for k in ("memories", "messages")})
        b_exp = json.dumps({k: bob.store.export_dict()[k] for k in ("memories", "messages")})
        check("export isolation",
              "violet" in a_exp and "green" not in a_exp and "Bob private" not in a_exp
              and "green" in b_exp and "violet" not in b_exp and "Alice private" not in b_exp)

        # Settings + permissions isolation
        alice.store.set_setting("personality", "warm")
        check("settings isolation", bob.store.get_setting("personality") is None)
        pa, pb = PermissionManager(alice.store), PermissionManager(bob.store)
        pa.add_rule(A, {"action_pattern": "tool.voice_generate", "effect": "deny"})
        check("permissions isolation",
              len(pa.get_config(A)["rules"]) == 1 and pb.get_config(B)["rules"] == [])

        # Account switching (mirrors app.py: identity change closes old
        # assistant, new assistant bound to new UUID; switching back intact)
        alice.store.close(); bob.store.close()
        session = {"assistant": Assistant.from_env(user_id=A), "assistant_user_id": A}
        for uid, expect in ((B, "green"), (A, "violet")):
            if session["assistant_user_id"] != uid:
                session["assistant"].store.close()
                session = {"assistant": Assistant.from_env(user_id=uid),
                           "assistant_user_id": uid}
            texts = [m.text for m in session["assistant"].store.list_memories()]
            check(f"account switch -> {uid[:4]} sees only own memory",
                  texts == [f"my favorite color is {expect}"])
        session["assistant"].store.close()

        # Stale / forged session identities rejected (stricter branch auth)
        check("stale local:/email: session rejected",
              authenticated_user_id({"id": "local:a@b.c", "token": "t"}) == ""
              and authenticated_user_id({"id": "email:a@b.c", "token": "t"}) == "")
        check("UUID without token rejected", authenticated_user_id({"id": A}) == "")
        check("UUID with token accepted",
              authenticated_user_id({"id": A, "token": "t"}) == A)

    failed = [c for c in checks if not c[1]]
    print(f"\n{len(checks) - len(failed)}/{len(checks)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
