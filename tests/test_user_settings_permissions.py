import io, json, os, sys, tempfile, unittest, urllib.error, uuid
from pathlib import Path
from unittest import mock
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT)); sys.path.insert(0,str(ROOT/"api"))
import core
from personal_ai.supabase_store import SupabaseStore, SupabaseStoreError
import base64
def jwt(uid):
    p=base64.urlsafe_b64encode(json.dumps({"sub":uid}).encode()).decode().rstrip("=")
    return f"h.{p}.s"
class UserEndpoints(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.env=mock.patch.dict(os.environ,{"PA_PROVIDER":"mock","PA_STORE_BACKEND":"sqlite","PA_DB_PATH":str(Path(self.tmp.name)/"db.sqlite")})
        self.env.start(); self.a={"id":str(uuid.uuid4()),"email":"a@example.com"}; self.b={"id":str(uuid.uuid4()),"email":"b@example.com"}
    def tearDown(self): self.env.stop(); self.tmp.cleanup()
    def test_settings_own_only_and_admin_key_blocked(self):
        core.user_update_settings(self.a,{"theme":"black","pace":2})
        self.assertEqual(core.user_get_settings(self.a)["settings"]["theme"],"black")
        self.assertNotIn("theme",core.user_get_settings(self.b)["settings"])
        with self.assertRaises(core.ApiError):
            core.user_update_settings(self.a,{core.ADMIN_CONFIG_SETTING_KEY:"x"})
        for reserved in ("user_id","is_admin"):
            with self.assertRaises(core.ApiError):
                core.user_update_settings(self.a,{reserved:"spoof","theme":"white"})
            self.assertNotIn(reserved,core.user_get_settings(self.a)["settings"])
        # Rejected batch writes nothing.
        self.assertEqual(core.user_get_settings(self.a)["settings"]["theme"],"black")
    def test_rules_history_rollback_own_only(self):
        r=core.user_create_rule(self.a,{"action_pattern":"tool.x","effect":"deny"})
        rid=r["rule"]["id"]; v=r["version"]
        self.assertEqual(len(core.user_list_rules(self.a)["rules"]),1)
        self.assertEqual(len(core.user_list_rules(self.b)["rules"]),0)
        core.user_set_rule_enabled(self.a,rid,False)
        self.assertTrue(core.user_rules_history(self.a)["history"])
        core.user_rules_rollback(self.a,v)
        self.assertTrue(core.user_list_rules(self.a)["rules"][0]["enabled"])
        with self.assertRaises(core.ApiError): core.admin_list_rules(self.a)
    def test_supabase_400_sanitized_diagnostics(self):
        uid=str(uuid.uuid4())
        store=SupabaseStore({"id":uid,"token":jwt(uid)},url="https://x.example",anon_key="k")
        body=json.dumps({"code":"42703","message":f"column messages.foo does not exist for {uid} a@example.com","hint":"check"}).encode()
        err=urllib.error.HTTPError("u",400,"bad",{},io.BytesIO(body))
        with mock.patch("personal_ai.supabase_store.open_request",side_effect=err):
            with self.assertRaises(SupabaseStoreError) as cm:
                store.recent_messages(5)
        msg=str(cm.exception)
        self.assertIn("42703",msg); self.assertIn("does not exist",msg)
        self.assertNotIn(uid,msg); self.assertNotIn("a@example.com",msg)
if __name__=="__main__": unittest.main()
