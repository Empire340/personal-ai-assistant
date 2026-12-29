import unittest
from pathlib import Path


MIGRATION = (Path(__file__).resolve().parents[1]
            / "supabase/migrations/202612290001_personal_ai_store_rls.sql")


class MigrationPolicyPreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sql = MIGRATION.read_text(encoding="utf-8").lower()

    def test_inventory_and_guard_precede_all_schema_changes(self):
        inventory = self.sql.index("from pg_policies")
        guard = self.sql.index("do $policy_preflight$")
        first_schema_change = self.sql.index("alter table public.memories")
        self.assertLess(inventory, guard)
        self.assertLess(guard, first_schema_change)
        self.assertIn("permissive = 'permissive'", self.sql[guard:first_schema_change])
        self.assertIn("raise exception", self.sql[guard:first_schema_change])

    def test_all_four_target_tables_are_inventoried(self):
        inventory = self.sql[:self.sql.index("do $policy_preflight$")]
        for table in ("memories", "messages", "app_learning_events", "app_settings"):
            self.assertIn(f"'{table}'", inventory)

    def test_legacy_owner_policies_are_checked_then_replaced(self):
        guard = self.sql[:self.sql.index("alter table public.memories")]
        migration_body = self.sql[self.sql.index("alter table public.memories"):]
        self.assertIn("p.policyname = 'own memories'", guard)
        self.assertIn("p.policyname = 'own messages'", guard)
        self.assertIn("using_expr = 'auth.uid()=user_id'", guard)
        self.assertIn('drop policy if exists "own memories" on public.memories', migration_body)
        self.assertIn('drop policy if exists "own messages" on public.messages', migration_body)


if __name__ == "__main__":
    unittest.main()
