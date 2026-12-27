"""Supabase auth via REST. Keys from env/Secrets only."""
import os, json, urllib.request
def _cfg(): return os.environ.get("SUPABASE_URL","").rstrip("/"), os.environ.get("SUPABASE_ANON_KEY","")
def configured(): u,k=_cfg(); return bool(u and k)
def _post(path,payload):
    u,k=_cfg(); req=urllib.request.Request(u+path,data=json.dumps(payload).encode(),headers={"apikey":k,"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=30) as r: return json.loads(r.read() or b"{}")
def sign_up(email,password): return _post("/auth/v1/signup",{"email":email,"password":password})
def sign_in(email,password): return _post("/auth/v1/token?grant_type=password",{"email":email,"password":password})
def is_admin(email): return bool(email) and email.lower()==os.environ.get("ADMIN_EMAIL","").lower()
