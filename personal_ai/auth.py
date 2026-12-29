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

def user_id_from_response(res, email=""):
    """Authenticated user id from a Supabase auth response (server-side only).

    Never take user_id from client input. Falls back to a namespaced email
    identity only when Supabase returns no user object (e.g. sign-up pending
    email confirmation), so permission rows stay isolated per account.
    """
    if isinstance(res, dict):
        user = res.get("user") if isinstance(res.get("user"), dict) else {}
        uid = user.get("id") or res.get("id")
        if uid:
            return str(uid)
    return "email:" + email.strip().lower() if email and email.strip() else ""
