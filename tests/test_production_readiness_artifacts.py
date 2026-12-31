import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ProductionReadinessArtifactsTest(unittest.TestCase):
    def test_web_lock_matches_manifest_and_docker_uses_ci(self):
        manifest = json.loads((ROOT / "web/package.json").read_text())
        lock = json.loads((ROOT / "web/package-lock.json").read_text())
        self.assertEqual(lock["lockfileVersion"], 3)
        self.assertEqual(lock["packages"][""]["dependencies"], manifest["dependencies"])
        self.assertEqual(lock["packages"][""]["devDependencies"], manifest["devDependencies"])
        dockerfile = (ROOT / "web/Dockerfile").read_text()
        self.assertIn("COPY package.json package-lock.json", dockerfile)
        self.assertIn("npm ci", dockerfile)
        self.assertNotIn("npm install", dockerfile)

    def test_supabase_permission_migration_guards_history_approvals_and_audit(self):
        sql = (ROOT / "migrations/20261231_permission_invariants.sql").read_text()
        self.assertIn("restriction config history is immutable", sql)
        self.assertIn("approval has expired", sql)
        self.assertIn("invalid approval status transition", sql)
        self.assertIn("permission audit log is append-only", sql)
        self.assertIn("before update on public.approval_requests", sql.lower())


if __name__ == "__main__":
    unittest.main()
