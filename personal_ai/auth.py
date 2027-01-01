"""Supabase auth via REST. Keys from env/Secrets only."""
import os, json, urllib.request
from .providers import open_request
from uuid import UUID
def _cfg(): return os.environ.get("SUPABASE_URL","").rstrip("/"), os.environ.get("SUPABASE_ANON_KEY","")
def configured(): u,k=_cfg(); return bool(u and k)
def _request(path,payload,method="POST",access_token=""):
    u,k=_cfg(); headers={"apikey":k,"Content-Type":"application/json"}
    if access_token: headers["Authorization"]="Bearer "+access_token
    req=urllib.request.Request(u+path,data=json.dumps(payload).encode(),headers=headers,method=method)
    with open_request(req,timeout=15) as r: return json.loads(r.read() or b"{}")
def _post(path,payload): return _request(path,payload)
def sign_up(email,password): return _post("/auth/v1/signup",{"email":email,"password":password})
def sign_in(email,password): return _post("/auth/v1/token?grant_type=password",{"email":email,"password":password})
def refresh_token_grant(refresh_token): return _post("/auth/v1/token?grant_type=refresh_token",{"refresh_token":refresh_token})
def recover_password(email,redirect_to): return _post("/auth/v1/recover",{"email":email,"redirect_to":redirect_to})
def resend_confirmation(email,redirect_to): return _post("/auth/v1/resend",{"type":"signup","email":email,"redirect_to":redirect_to})
def update_password(access_token,password): return _request("/auth/v1/user",{"password":password},method="PUT",access_token=access_token)

def refresh_session(session):
    """Refresh a mutable in-memory Supabase session after an expired JWT."""
    refresh_token = session.get("refresh_token") if isinstance(session, dict) else None
    if not refresh_token:
        return False
    try:
        result = _post("/auth/v1/token?grant_type=refresh_token",
                       {"refresh_token": refresh_token})
    except Exception:
        return False
    if not isinstance(result, dict) or not result.get("access_token"):
        return False
    returned_user = result.get("user") if isinstance(result.get("user"), dict) else {}
    returned_id = returned_user.get("id")
    if returned_id and str(returned_id).lower() != str(session.get("id", "")).lower():
        return False
    session["token"] = result["access_token"]
    if result.get("refresh_token"):
        session["refresh_token"] = result["refresh_token"]
    if result.get("expires_at"):
        session["expires_at"] = result["expires_at"]
    return True

def is_admin(email): return bool(email) and email.lower()==os.environ.get("ADMIN_EMAIL","").lower()

def user_id_from_response(res):
    """Return only the stable id Supabase issued for an authenticated user.

    An email typed into the sign-in form is not an authenticated identity.
    In particular, a sign-up response waiting for email confirmation must
    not be allowed to create an application session.
    """
    if isinstance(res, dict):
        user = res.get("user") if isinstance(res.get("user"), dict) else {}
        uid = user.get("id") or res.get("id")
        if uid:
            try:
                return str(UUID(str(uid)))
            except (ValueError, TypeError, AttributeError):
                return ""
    return ""

def authenticated_user_id(user, *, admin_ok=False):
    """Accept only an active Supabase session or the separately verified admin.

    Legacy ``local:email`` session ids are deliberately rejected because they
    were derived from unverified form input by an older fail-open login path.
    """
    if not isinstance(user, dict):
        return ""
    uid = user.get("id")
    if not isinstance(uid, str) or not uid.strip():
        return ""
    uid = uid.strip()
    if uid.startswith("admin:"):
        return uid if admin_ok else ""
    if not user.get("token"):
        return ""
    try:
        return str(UUID(uid))
    except (ValueError, TypeError, AttributeError):
        return ""
