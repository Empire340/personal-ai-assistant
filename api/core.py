"""FastAPI backend core for Personal AI Assistant (Phase 1 interface rebuild).

Stdlib-only logic wrapping the existing personal_ai brain, so it can be
unit-tested without FastAPI installed. api/main.py is a thin HTTP layer.

Identity rule (unchanged from the Streamlit app): user_id comes only from a
verified Supabase token, never from client-supplied fields. Each user gets a
private SQLite file via Config.db_path_for_user, preserving per-user
isolation. Owner permissions are attached exactly as app.py does
(PermissionManager on the user's store); normal chat is never gated.
No additional restriction layer is added here.
"""
from __future__ import annotations

import contextvars
import hashlib
import threading
import time
import json
import logging
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from personal_ai import auth as pa_auth  # noqa: E402
from personal_ai import image_gen  # noqa: E402
from personal_ai.assistant import Assistant, parallel_store_calls  # noqa: E402
from personal_ai.config import Config  # noqa: E402
from personal_ai.permissions import PermissionManager  # noqa: E402
from personal_ai.supabase_permissions import SupabasePermissionManager  # noqa: E402
from personal_ai.providers import (get_provider, last_provider_attempts,  # noqa: E402
                                   open_request, prewarm_connection)
from personal_ai.store import Store  # noqa: E402
from personal_ai.supabase_store import (  # noqa: E402
    SupabaseStore, SupabaseStoreError)

# The verified caller's Supabase JWT for the current request. RLS needs
# the user's own token on every PostgREST call (never a service-role
# key); route handlers keep passing only the verified user_id.
# ContextVar = isolated per request/task. WARNING: FastAPI runs sync
# dependencies and sync endpoints in separate threadpool calls, each
# with a copied context — a set() inside verify_token() (dependency
# thread) never reaches the endpoint thread. The HTTP layer must call
# bind_request_token() in the async request context after verification
# so the endpoint's copied context carries it. (Live bug: /me 200,
# cloud routes 503 "needs a verified session".)
_request_token: contextvars.ContextVar[str] = contextvars.ContextVar(
    "pa_request_token", default="")


def bind_request_token(token: str) -> None:
    """Bind the verified JWT to the current (request) context."""
    _request_token.set(token)


class ApiError(Exception):
    def __init__(self, status: int, detail: str,
                 http_status: int | None = None,
                 error_class: str | None = None,
                 error_code: str | int | None = None,
                 error_category: str | None = None,
                 public_code: str | None = None):
        super().__init__(detail)
        self.status = status
        self.detail = detail
        # Safe diagnostics only: upstream HTTP/provider code, a
        # coarse message category, and exception class -- never a
        # provider body/message, prompt, or credential.
        self.http_status = http_status
        self.error_class = error_class
        self.error_code = error_code
        self.error_category = error_category
        # Stable machine-readable code safe to return to the client
        # (e.g. email_not_confirmed) so the UI can offer the right fix.
        self.public_code = public_code


# --- Emotion/tone tag stripping for message replies -----------------------
# Chat and paste-ready replies are plain messages: bracketed acting
# directions from the TTS Performance Director ([happy], [whispering],
# (warm tone), <whisper>...</whisper>, *laughs*) must never reach the user.
# Voice Studio's explicit /voice/tags output is unaffected (tags are its
# whole point), as is user-supplied /voice text.
# Only tag-shaped content is removed: every word must be emotion/delivery
# vocabulary, so normal brackets survive ([1], [TODO], [see page 3],
# [apples, oranges], (published in 2026), markdown links, code spans).

_TAG_WORDS = frozenset("""
    happy happiness sad sadness angry anger calm calmness excited excitement
    nervous anxious anxiety scared afraid fearful worried worry joyful joy
    cheerful delighted pleased grateful thankful hopeful proud loving
    affectionate romantic flirty playful teasing joking funny humorous
    sarcastic ironic serious solemn thoughtful pensive curious confused
    surprised shocked amazed astonished embarrassed shy jealous lonely
    relieved disappointed frustrated annoyed irritated bored tired sleepy
    exhausted energetic enthusiastic passionate confident determined firm
    gentle tender warm cold cool friendly kind sweet sympathetic empathetic
    caring concerned upset hurt emotional sentimental nostalgic dreamy
    peaceful relaxed stressed tense awkward guilty ashamed disgusted bitter
    resentful optimistic pessimistic sincere honest earnest dramatic
    theatrical mysterious mischievous cheeky bold brave vulnerable intimate
    cozy festive celebratory triumphant defeated hopeless helpless
    overwhelmed speechless breathless giggly giddy silly goofy grumpy moody
    sensitive defensive apologetic forgiving encouraging reassuring
    comforting soothing supportive understanding patient impatient urgent
    desperate pleading begging commanding authoritative formal casual
    professional polite rude blunt direct hesitant uncertain doubtful
    skeptical trusting admiring impressed inspired motivated moved touched
    genuine genuine excitement quiet quietly emotional whisper whispering
    whispered shout shouting yell yelling scream screaming murmur murmuring
    mutter muttering soft softly loud loudly slow slowly fast quickly rapid
    rapidly pause pausing paused sigh sighs sighing laugh laughs laughing
    laughter chuckle chuckles chuckling giggle giggles giggling gasp gasps
    gasping cry cries crying sob sobs sobbing sniff sniffles breathe
    breathes breathing breath deep deeply shallow smile smiles smiling grin
    grins grinning frown frowns frowning blush blushes blushing nod nods
    nodding shrug shrugs shrugging wink winks winking stare staring glare
    glaring smirk smirking pout pouting tremble trembling shaking shiver
    shivering yawn yawning cough coughing hum humming sing singing chant
    chanting growl growling hiss hissing moan moaning groan groaning
    whimper whimpering stammer stammering mumble mumbling drawl drawling
    tone voice accent pitch volume rhythm cadence delivery emotion mood
    feeling feelings expression expressive monotone flat bright dark husky
    raspy smooth rough sharp shrill high low pitched melodic rhythmic
    steady shaky quivering wavering warmth softness intensity energy
    enthusiasm applause cheering clapping silence silent long short little
    bit slight slightly warmly coldly gently happily sadly angrily calmly
    excitedly nervously anxiously fearfully joyfully cheerfully gratefully
    hopefully proudly lovingly playfully jokingly sarcastically seriously
    thoughtfully curiously shyly softly quietly loudly slowly quickly
    firmly tenderly kindly sweetly proudly eagerly desperately urgently
    """.split())
_TAG_CONNECTORS = frozenset(
    "a an the but and with in of very really quite more most".split())
_SCOPED_TAGS = (
    "whisper|emphasis|slower|faster|soft|stress|forceful|happy|sad|excited|"
    "calm|angry|laugh|laughs|sigh|sighs|quiet|quietly|loud|loudly|warm|"
    "gentle|serious|playful|romantic|nervous|curious|emotional")
_PROTECTED_RE = re.compile(
    r"```.*?```|`[^`\n]+`|!?\[[^\]\n]+\]\([^)\n]+\)|\[[^\]\n]+\]\[[^\]\n]*\]",
    re.S)


def _is_tag_content(content: str, max_words: int = 6) -> bool:
    text = content.strip().lower().strip(" .!…")
    if not text or len(text) > 60:
        return False
    if re.fullmatch(r"speaker\s*:\s*\d+", text):
        return True
    if re.fullmatch(r"(?:long\s+|short\s+)?pause(?:\s*[:=]\s*[\d.]+\s*s?)?",
                    text):
        return True
    labelled = re.fullmatch(
        r"(?:tone|emotion|mood|voice|delivery|style)\s*:\s*(.+)", text)
    if labelled:
        text = labelled.group(1)
    words = re.findall(r"[a-z']+", text)
    # Any leftover digits/punctuation (dates, citations, lists) = not a tag.
    if not words or len(words) > max_words:
        return False
    if re.sub(r"[a-z'\s-]", "", text):
        return False
    while len(words) >= 2 and words[-1] in ("tone", "voice", "of"):
        words = words[:-1]
    return (any(w in _TAG_WORDS for w in words)
            and all(w in _TAG_WORDS or w in _TAG_CONNECTORS for w in words))


def strip_emotion_tags(text: str) -> str:
    """Remove emotion/tone/acting tags from a message reply, keep the rest."""
    if not text:
        return text
    protected: list[str] = []

    def _stash(match: re.Match) -> str:
        protected.append(match.group(0))
        return f"\x00{len(protected) - 1}\x00"

    out = _PROTECTED_RE.sub(_stash, text)
    # Scoped director tags: drop markers, keep the spoken words.
    out = re.sub(rf"</?(?:{_SCOPED_TAGS})>", "", out, flags=re.I)
    out = re.sub(r"\[([^\]\n]{1,60})\]",
                 lambda m: "" if _is_tag_content(m.group(1)) else m.group(0),
                 out)
    out = re.sub(r"\(([^()\n]{1,60})\)",
                 lambda m: "" if _is_tag_content(m.group(1), max_words=5)
                 else m.group(0), out)
    out = re.sub(r"(?<!\*)\*(?!\*)([^*\n]{1,40})(?<!\*)\*(?!\*)",
                 lambda m: "" if _is_tag_content(m.group(1), max_words=4)
                 else m.group(0), out)
    # Tidy whitespace left behind by removed tags.
    out = re.sub(r"[ \t]+([,.!?;:…])", r"\1", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"^[ \t]+", "", out, flags=re.M)
    out = re.sub(r"[ \t]+$", "", out, flags=re.M)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    for i, chunk in enumerate(protected):
        out = out.replace(f"\x00{i}\x00", chunk)
    return out


def health() -> dict:
    config = Config.from_env()
    return {
        "status": "ok",
        "auth_configured": pa_auth.configured(),
        "provider": config.provider,
        "store_backend": config.store_backend,
    }


def backend_evidence() -> dict:
    """Report backend selection without exposing paths or credentials.

    This is configuration evidence, not a connectivity or persistence probe.
    The actual SQLite mount is owned by the staging host and cannot be
    established from inside this process.
    """
    config = Config.from_env()
    backend = config.store_backend
    valid_backend = backend in ("sqlite", "supabase")
    return {
        "status": "ok" if valid_backend else "misconfigured",
        "auth_configured": pa_auth.configured(),
        "configured_store_backend": backend,
        "browser_store_backend": backend if valid_backend else "unavailable",
        "browser_permissions_backend": backend if valid_backend else "unavailable",
        # Verified admin = Supabase Auth user with admin email + JWT;
        # assistant_for() binds it to Supabase store/permissions too.
        "admin_store_backend": backend if valid_backend else "unavailable",
        "admin_permissions_backend": backend if valid_backend else "unavailable",
        "sqlite_fallback_on_supabase_error": False,
        "sqlite_is_active_fallback": False,
        "sqlite_mode_selected": backend == "sqlite",
        "secrets_exposed": False,
    }


def _require_auth_configured() -> None:
    if not pa_auth.configured():
        raise ApiError(503, "Auth is not configured on the server "
                            "(SUPABASE_URL / SUPABASE_ANON_KEY missing).")


def _session_payload(res: dict) -> dict:
    uid = pa_auth.user_id_from_response(res)
    token = res.get("access_token") if isinstance(res, dict) else None
    if not uid or not token:
        # e.g. sign-up awaiting email confirmation: no session yet.
        raise ApiError(202, "Check your email to confirm your account, "
                            "then sign in.")
    user = res.get("user") or {}
    return {
        "access_token": token,
        "refresh_token": res.get("refresh_token", ""),
        "expires_at": res.get("expires_at"), "expires_in": res.get("expires_in"),
        "user": {"id": uid, "email": user.get("email", ""),
                 "is_admin": is_admin_email(user.get("email", ""))},
    }


def _allowed_origins() -> list[str]:
    raw = os.environ.get(
        "PA_CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000")
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]


def _validated_origin(origin: str) -> str:
    candidate = (origin or "").strip().rstrip("/")
    parsed = urllib.parse.urlparse(candidate)
    if (parsed.scheme not in ("http", "https") or not parsed.netloc
            or parsed.path or parsed.query or parsed.fragment
            or parsed.username or parsed.password
            or candidate not in _allowed_origins()):
        raise ApiError(
            400,
            "This site address is not approved for sign-in. Open "
            "https://musk-ai.pages.dev/sign-in and try again.",
            public_code="origin_not_allowed")
    return candidate


def _auth_failure(exc: urllib.error.HTTPError, context: str) -> ApiError:
    """Map a Supabase auth error to a specific, safe client message.

    Only the upstream error *code* is read; upstream bodies/messages are
    never echoed. Invalid-credential wording is identical whether the
    email exists or not (no account enumeration).
    """
    code = ""
    try:
        body = json.loads(exc.read() or b"{}")
        if isinstance(body, dict):
            code = str(body.get("error_code") or body.get("code")
                       or body.get("error") or "").lower()
            message = str(body.get("msg") or body.get("message")
                          or body.get("error_description") or "").lower()
        else:
            message = ""
    except Exception:
        message = ""
    status = getattr(exc, "code", 0) or 0
    if status == 429 or "rate_limit" in code or "rate limit" in message:
        return ApiError(
            429,
            "Too many attempts. Wait a few minutes, then try again.",
            public_code="rate_limited")
    if code == "email_not_confirmed" or "email not confirmed" in message:
        return ApiError(
            403,
            "Your email is not confirmed yet. Open the confirmation "
            "email, or tap Resend confirmation below.",
            public_code="email_not_confirmed")
    if code in ("invalid_credentials", "invalid_grant") or \
            "invalid login credentials" in message:
        return ApiError(
            401,
            "Email or password is incorrect. If you created this "
            "account with Google, use Continue with Google — or tap "
            "Forgot password to set a password.",
            public_code="invalid_credentials")
    if code in ("weak_password", "password_too_short") or \
            "password should be" in message:
        return ApiError(
            422,
            "That password is too weak. Use at least 8 characters "
            "with a mix of letters and numbers.",
            public_code="weak_password")
    if code in ("validation_failed", "email_address_invalid") or \
            "invalid email" in message or "unable to validate" in message:
        return ApiError(
            422, "That email address does not look valid.",
            public_code="invalid_email")
    if code in ("user_already_exists", "email_exists") or \
            "already registered" in message:
        return ApiError(
            409,
            "An account with this email may already exist. Sign in, "
            "or tap Forgot password to set a new password.",
            public_code="account_may_exist")
    if code in ("same_password",) or "different from the old" in message:
        return ApiError(
            422, "Choose a password different from your current one.",
            public_code="same_password")
    if code in ("session_expired", "bad_jwt", "invalid_jwt") or status == 401:
        if context == "reset":
            return ApiError(
                401,
                "This password-reset link has expired or was already "
                "used. Request a new one from Forgot password.",
                public_code="reset_link_expired")
        return ApiError(
            401,
            "Email or password is incorrect. If you created this "
            "account with Google, use Continue with Google — or tap "
            "Forgot password to set a password.",
            public_code="invalid_credentials")
    if context == "sign_up":
        return ApiError(
            400, "Sign-up could not be completed. Check your email "
                 "and password, then try again.",
            public_code="sign_up_failed")
    return ApiError(
        502, "The sign-in service could not complete that. Try again.",
        public_code="auth_unavailable")


def google_auth_url(origin: str) -> dict:
    """Supabase Google OAuth authorize URL for an allowed frontend.

    The redirect target is built only from an origin exactly listed in
    PA_CORS_ORIGINS (the same allowlist CORS uses), plus the fixed
    /sign-in callback path — a caller-supplied URL is never echoed, so
    this cannot be used as an open redirect. Google sign-up and
    sign-in are the same Supabase flow: a first Google login creates
    the account.
    """
    _require_auth_configured()
    candidate = _validated_origin(origin)
    supabase_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    query = urllib.parse.urlencode({
        "provider": "google",
        "redirect_to": candidate + "/sign-in",
    })
    return {"url": f"{supabase_url}/auth/v1/authorize?{query}"}


def sign_in(email: str, password: str) -> dict:
    _require_auth_configured()
    if not email.strip() or not password:
        raise ApiError(422, "Email and password are required.",
                       public_code="missing_credentials")
    try:
        res = pa_auth.sign_in(email.strip().lower(), password)
    except urllib.error.HTTPError as exc:
        raise _auth_failure(exc, "sign_in")
    except Exception:
        raise ApiError(502, "Could not reach the auth service. Try again.",
                       public_code="auth_unavailable")
    return _session_payload(res)


def refresh(refresh_token: str) -> dict:
    _require_auth_configured()
    if not refresh_token.strip():
        raise ApiError(401, "Session expired or invalid. Sign in again.",
                       public_code="session_expired")
    try:
        res = pa_auth.refresh_token_grant(refresh_token.strip())
    except urllib.error.HTTPError:
        raise ApiError(401, "Session expired or invalid. Sign in again.",
                       public_code="session_expired")
    except Exception:
        raise ApiError(502, "Could not reach the auth service. Try again.",
                       public_code="auth_unavailable")
    return _session_payload(res)


def sign_up(email: str, password: str) -> dict:
    _require_auth_configured()
    if not email.strip() or not password:
        raise ApiError(422, "Email and password are required.",
                       public_code="missing_credentials")
    try:
        res = pa_auth.sign_up(email.strip().lower(), password)
    except urllib.error.HTTPError as exc:
        raise _auth_failure(exc, "sign_up")
    except Exception:
        raise ApiError(502, "Could not reach the auth service. Try again.",
                       public_code="auth_unavailable")
    return _session_payload(res)


_GENERIC_EMAIL_NOTICE = (
    "If an account exists for that email, we sent the email. "
    "Check your inbox and spam folder.")


def forgot_password(email: str, origin: str) -> dict:
    """Send a Supabase recovery email. Always the same response,
    whether or not the account exists (no enumeration). The link
    lands on /reset-password on an allowlisted origin only."""
    _require_auth_configured()
    candidate = _validated_origin(origin)
    if email.strip():
        try:
            pa_auth.recover_password(
                email.strip().lower(), candidate + "/reset-password")
        except urllib.error.HTTPError as exc:
            failure = _auth_failure(exc, "recover")
            if failure.public_code == "rate_limited":
                raise failure
            # Any other upstream refusal stays generic.
        except Exception:
            pass  # generic response either way
    return {"detail": _GENERIC_EMAIL_NOTICE}


def resend_confirmation(email: str, origin: str) -> dict:
    """Resend the sign-up confirmation email, generically."""
    _require_auth_configured()
    candidate = _validated_origin(origin)
    if email.strip():
        try:
            pa_auth.resend_confirmation(
                email.strip().lower(), candidate + "/sign-in")
        except urllib.error.HTTPError as exc:
            failure = _auth_failure(exc, "resend")
            if failure.public_code == "rate_limited":
                raise failure
        except Exception:
            pass
    return {"detail": _GENERIC_EMAIL_NOTICE}


def reset_password(access_token: str, password: str) -> dict:
    """Set a new password using the recovery session from the email
    link (also how a Google-created account gains a password)."""
    _require_auth_configured()
    if not access_token.strip():
        raise ApiError(
            401,
            "This password-reset link has expired or was already "
            "used. Request a new one from Forgot password.",
            public_code="reset_link_expired")
    if len(password or "") < 8:
        raise ApiError(
            422,
            "That password is too weak. Use at least 8 characters "
            "with a mix of letters and numbers.",
            public_code="weak_password")
    verify_token(access_token.strip())  # 401/502 if not a live session
    try:
        pa_auth.update_password(access_token.strip(), password)
    except urllib.error.HTTPError as exc:
        raise _auth_failure(exc, "reset")
    except Exception:
        raise ApiError(502, "Could not reach the auth service. Try again.",
                       public_code="auth_unavailable")
    return {"detail": "Password updated. Sign in with your new password."}


# Verified-token cache: Supabase /auth/v1/user was a network round trip
# before every chat (often 0.4-1s on the free host). Cache a successful
# verification for PA_AUTH_CACHE_S seconds (default 30, 0 disables),
# never past the token's own exp. Key is a hash, never the token itself.
_auth_cache: dict[str, tuple[float, dict]] = {}
_auth_cache_lock = threading.Lock()


def _token_exp(token: str) -> float | None:
    try:
        import base64
        part = token.split(".")[1]
        part += "=" * (-len(part) % 4)
        payload = json.loads(base64.urlsafe_b64decode(part))
        exp = payload.get("exp")
        return float(exp) if exp else None
    except Exception:
        return None


def verify_token(token: str) -> dict:
    """Verify a Supabase access token; return {id, email}. 401 otherwise."""
    _require_auth_configured()
    if not token:
        raise ApiError(401, "Sign in required.")
    try:
        cache_s = max(0, int(os.environ.get("PA_AUTH_CACHE_S", "30")))
    except ValueError:
        cache_s = 30
    cache_key = hashlib.sha256(token.encode()).hexdigest()
    if cache_s:
        with _auth_cache_lock:
            hit = _auth_cache.get(cache_key)
        if hit and hit[0] > time.time():
            _request_token.set(token)
            return dict(hit[1])
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_ANON_KEY", "")
    req = urllib.request.Request(
        url + "/auth/v1/user",
        headers={"apikey": key, "Authorization": f"Bearer {token}"},
    )
    try:
        with open_request(req, timeout=30) as resp:  # pooled keep-alive
            user = json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError:
        raise ApiError(401, "Session expired or invalid. Sign in again.")
    except Exception:
        raise ApiError(502, "Could not reach the auth service. Try again.")
    uid = str(user.get("id", ""))
    try:
        uid = str(UUID(uid))
    except (ValueError, TypeError, AttributeError):
        raise ApiError(401, "Session expired or invalid. Sign in again.")
    _request_token.set(token)
    result = {"id": uid, "email": user.get("email", "")}
    if cache_s:
        expiry = time.time() + cache_s
        exp = _token_exp(token)
        if exp:
            expiry = min(expiry, exp)
        with _auth_cache_lock:
            if len(_auth_cache) > 512:
                _auth_cache.clear()
            _auth_cache[cache_key] = (expiry, dict(result))
    return result


_chat_timings: dict = {}
_chat_timings_lock = threading.Lock()


def _record_chat_timings(timings: dict) -> None:
    with _chat_timings_lock:
        _chat_timings.clear()
        _chat_timings.update(timings)


def last_chat_timings() -> dict:
    with _chat_timings_lock:
        return dict(_chat_timings)


def _assistant_for_inner(user_id: str, token: str | None = None) -> Assistant:
    """Assistant bound to one verified user, private store + owner rules.

    PA_STORE_BACKEND=sqlite (default): private per-user SQLite file.
    PA_STORE_BACKEND=supabase: cloud store — history/memories/settings
    in Supabase Postgres, every request carrying the verified user's
    own JWT so RLS (auth.uid() = user_id) is the boundary. Permanent
    until the user deletes; no auto-delete anywhere. Permissions and
    owner rules are durable in Supabase too (RLS own-row tables).
    """
    config = Config.from_env()
    if config.store_backend not in ("sqlite", "supabase"):
        raise ApiError(503, "PA_STORE_BACKEND must be sqlite or supabase.")
    if config.store_backend == "supabase":
        jwt = token if token is not None else _request_token.get()
        if not jwt:
            raise ApiError(503, "Cloud history needs a verified session; "
                                "sign in again.")
        try:
            store = SupabaseStore({"id": user_id, "token": jwt})
        except SupabaseStoreError as exc:
            raise ApiError(503, str(exc)) from None
        config = _apply_stored_config(store, config)
        assistant = Assistant(store, provider=get_provider(config),
                              config=config, user_id=user_id)
        assistant.permissions = SupabasePermissionManager(store)
        return assistant
    store = Store(config.db_path_for_user(user_id))
    # Owner personality/intelligence config (Admin API) lives in this
    # user's private DB settings; only the admin can write it, and it
    # only ever affects the admin's own assistant.
    config = _apply_stored_config(store, config)
    assistant = Assistant(store, provider=get_provider(config),
                          config=config, user_id=user_id)
    assistant.permissions = PermissionManager(store)
    return assistant


def assistant_for(user_id: str, token: str | None = None) -> Assistant:
    _t = time.monotonic()
    assistant = _assistant_for_inner(user_id, token)
    assistant._assistant_for_ms = int((time.monotonic() - _t) * 1000)
    return assistant


def chat(user_id: str, message: str) -> dict:
    if not message.strip():
        raise ApiError(422, "Message is required.")
    _started = time.monotonic()
    assistant = assistant_for(user_id)
    try:
        result = assistant.chat(message)
        timings = dict(getattr(assistant, "last_chat_timings", {}) or {})
        timings["assistant_for_ms"] = getattr(
            assistant, "_assistant_for_ms", None)
        timings["total_ms"] = int((time.monotonic() - _started) * 1000)
        _record_chat_timings(timings)
    finally:
        assistant.store.close()
    return {
        "reply": strip_emotion_tags(result.reply),
        "provider": result.provider,
        "recalled": [{"id": m.id, "text": m.text} for m in result.recalled],
    }


# --- Streaming chat (SSE) ---------------------------------------------------
# Same identity/isolation/memory rules as chat(): assistant_for(user_id)
# binds the verified user's private store; remember/correction/forget
# shortcuts and message saving mirror Assistant.chat exactly (that file
# is outside this change's scope, so the orchestration is replicated
# here against its public learn/correct/forget + store/provider APIs).
# Events: {"type": "delta", "text": ...} previews (emotion tags already
# stripped, partial tags held back), then {"type": "done", "reply": ...,
# "provider": ..., "recalled": [...]} with the authoritative reply, or
# {"type": "error", "detail": ...}. The full reply is saved to the
# user's store before "done" is emitted; a partial reply is saved if
# the stream fails or the client disconnects after text arrived.

from personal_ai.assistant import (  # noqa: E402
    _CORRECTION_RE, _FORGET_RE, _REMEMBER_RE, extract_subject)


def _safe_stream_prefix(raw: str) -> str:
    """Raw text up to the last unclosed tag opener ([, (, *, <), so a
    tag split across deltas (\"[hap\" + \"py]\") is never shown."""
    cut = len(raw)
    for opener, closer in (("[", "]"), ("(", ")"), ("*", "*"),
                           ("<", ">")):
        idx = raw.rfind(opener)
        if idx != -1 and closer not in raw[idx + 1:]:
            cut = min(cut, idx)
    return raw[:cut]


def chat_stream(user_id: str, message: str):
    """Validate eagerly, then return an event generator (see above)."""
    if not message.strip():
        raise ApiError(422, "Message is required.")
    assistant = assistant_for(user_id)  # isolation + owner rules, as chat()
    return _chat_stream_events(assistant, message.strip())


def _chat_stream_events(assistant, user_text: str):
    store = assistant.store
    raw_parts: list[str] = []
    saved = False
    started = time.monotonic()
    timings = {"assistant_for_ms": getattr(
        assistant, "_assistant_for_ms", None)}
    try:
        # Flush headers/first byte immediately so the phone shows the
        # stream is alive while the model produces its first token.
        yield {"type": "ready", "text": ""}
        forget = _FORGET_RE.match(user_text)
        remember = _REMEMBER_RE.match(user_text)
        correction = _CORRECTION_RE.match(user_text)
        shortcut = None
        if forget or remember or correction:
            _t = time.monotonic()
            store.add_message("user", user_text)
            timings["add_user_ms"] = int((time.monotonic() - _t) * 1000)
        if forget:
            forgotten = assistant.forget(forget.group(1))
            shortcut = (f"Forgotten {len(forgotten)} matching memor"
                        f"{'y' if len(forgotten) == 1 else 'ies'}."
                        if forgotten else
                        "I found no matching memory to forget.")
        elif remember:
            shortcut = assistant.learn(remember.group(1)).message
        elif correction and extract_subject(correction.group(1))[0]:
            shortcut = assistant.correct(correction.group(1)).message
        if shortcut is not None:
            store.add_message("assistant", shortcut)
            saved = True
            yield {"type": "delta", "text": shortcut}
            yield {"type": "done", "reply": strip_emotion_tags(shortcut),
                   "provider": assistant.provider.name, "recalled": []}
            return

        # Overlap user-save + recall + history (different tables);
        # join all before the provider call for durability/isolation.
        _t = time.monotonic()
        got = parallel_store_calls(store, {
            "add_user": lambda: store.add_message("user", user_text),
            "recalled": lambda: store.recall(user_text),
            "history": lambda: store.recent_messages(limit=5),
        })
        timings["store_parallel_ms"] = int((time.monotonic() - _t) * 1000)
        recalled, history = got["recalled"], got["history"]
        memories = [m.text for m in recalled]
        provider = assistant.provider
        if hasattr(provider, "reply_stream"):
            deltas = provider.reply_stream(user_text, memories, history)
        else:  # provider without streaming: one delta, same events
            deltas = iter([provider.reply(user_text, memories,
                                          history).text])
        emitted = ""
        _provider_started = time.monotonic()
        for delta in deltas:
            if not delta:
                continue
            if not raw_parts:
                timings["provider_first_text_ms"] = int(
                    (time.monotonic() - _provider_started) * 1000)
            raw_parts.append(delta)
            stripped = strip_emotion_tags(
                _safe_stream_prefix("".join(raw_parts)))
            # Hold trailing whitespace: strip tidies it, and the next
            # delta decides whether it survives.
            stripped = stripped.rstrip()
            if stripped.startswith(emitted) and len(stripped) > len(emitted):
                yield {"type": "delta",
                       "text": stripped[len(emitted):]}
                emitted = stripped
        timings["provider_ms"] = int(
            (time.monotonic() - _provider_started) * 1000)
        timings["provider"] = provider.name
        raw_reply = "".join(raw_parts)
        _t = time.monotonic()
        store.add_message("assistant", raw_reply)
        timings["save_assistant_ms"] = int((time.monotonic() - _t) * 1000)
        timings["total_ms"] = int((time.monotonic() - started) * 1000)
        _record_chat_timings(timings)
        saved = True
        yield {"type": "done", "reply": strip_emotion_tags(raw_reply),
               "provider": provider.name,
               "recalled": [{"id": m.id, "text": m.text}
                            for m in recalled]}
    except GeneratorExit:
        if raw_parts and not saved:
            store.add_message("assistant", "".join(raw_parts))
        raise
    except Exception as exc:
        if raw_parts and not saved:
            store.add_message("assistant", "".join(raw_parts))
        yield {"type": "error",
               "detail": str(exc) or "The model request failed. Try again."}
    finally:
        store.close()


def conversations(user_id: str, limit: int = 1000) -> dict:
    """Past conversations, saved permanently until the user deletes
    them himself — no auto-delete or expiry anywhere in this path."""
    assistant = assistant_for(user_id)
    try:
        messages = assistant.store.recent_messages(limit=limit)
    finally:
        assistant.store.close()
    # Assistant turns are messages too: no emotion/tone tags. The user's
    # own words are returned exactly as sent.
    for message in messages:
        if message.get("role") == "assistant":
            message["content"] = strip_emotion_tags(message["content"])
    return {"messages": messages, "retention": "permanent_until_user_deletes"}


def delete_conversation_message(user_id: str, message_id: int) -> dict:
    assistant = assistant_for(user_id)
    try:
        deleted = assistant.store.delete_message(message_id)
    finally:
        assistant.store.close()
    if not deleted:
        raise ApiError(404, "That history entry was not found.")
    return {"deleted": True, "id": message_id}


def clear_conversations(user_id: str) -> dict:
    assistant = assistant_for(user_id)
    try:
        count = assistant.store.delete_all_messages()
    finally:
        assistant.store.close()
    return {"deleted": True, "count": count}


def memories(user_id: str) -> dict:
    assistant = assistant_for(user_id)
    try:
        items = assistant.store.list_memories("active")
    finally:
        assistant.store.close()
    return {"memories": [
        {"id": m.id, "text": m.text, "kind": m.kind, "status": m.status,
         "created_at": m.created_at} for m in items]}

# --- Phase 2: Voice Studio + Reply Studio (ported from Streamlit app.py) ---
import base64 as _base64
import subprocess as _subprocess

from personal_ai.director import ANCHOR_TAG as _ANCHOR_TAG
from personal_ai.director import anchor_steady as _anchor_steady
from personal_ai.director import apply_pace as _apply_pace
from personal_ai.director import direct as _direct
from personal_ai.permissions import ApprovalRequired, PermissionDenied

DEFAULT_REFERENCE_ID = "03397b4c4be74759b72533b663fbd001"
REPLY_TONES = ["Like me", "Warm", "Funny", "Short", "Professional"]


def _fish_api_key() -> str:
    key = os.environ.get("FISH_API_KEY", "").strip()
    if not key:
        raise ApiError(503, "Voice is not configured on the server "
                            "(FISH_API_KEY missing).")
    return key


# Voice adjustments (Fish docs checked 2026-12-30, s3-pro-free):
# temperature/top_p/repetition_penalty are accepted but do NOT change
# s3-pro audio, chunking is service-managed, and prosody speed/volume
# accept only the defaults (1.0 / 0 dB) on the free tier — so none of
# those are exposed as controls. What really adjusts the note:
# Fish latency (balanced|normal; "low" runs at balanced on free),
# mp3_bitrate (64|128|192), sample_rate (32000|44100 for mp3),
# normalize (numbers/dates read as words) + language, and our own
# ffmpeg speed/pitch/volume (prosody is locked, pitch has no Fish
# parameter). Defaults match the previous good sound exactly.
VOICE_ADJUSTMENT_DEFAULTS = {
    "volume_db": 0.0, "latency": "balanced", "mp3_bitrate": 64,
    "sample_rate": 44100, "normalize": True, "language": "",
}


def _validate_voice_adjustments(adjustments) -> dict:
    """Normalized adjustments dict; 422 on anything out of range."""
    adj = dict(VOICE_ADJUSTMENT_DEFAULTS)
    if adjustments is None:
        return adj
    if not isinstance(adjustments, dict):
        raise ApiError(422, "adjustments must be an object.")
    unknown = set(adjustments) - set(adj)
    if unknown:
        raise ApiError(422, "Unknown voice adjustment: "
                            + ", ".join(sorted(unknown)) + ".")
    if "volume_db" in adjustments and adjustments["volume_db"] is not None:
        try:
            volume = float(adjustments["volume_db"])
        except (TypeError, ValueError):
            raise ApiError(422, "volume_db must be a number "
                                "between -20 and 20.")
        if not -20.0 <= volume <= 20.0:
            raise ApiError(422, "volume_db must be between -20 and 20.")
        adj["volume_db"] = round(volume, 1)
    if adjustments.get("latency") is not None:
        latency = str(adjustments["latency"]).strip().lower()
        if latency == "low":  # free tier runs low at balanced
            latency = "balanced"
        if latency not in ("balanced", "normal"):
            raise ApiError(422, "latency must be balanced or normal.")
        adj["latency"] = latency
    if adjustments.get("mp3_bitrate") is not None:
        if adjustments["mp3_bitrate"] not in (64, 128, 192):
            raise ApiError(422, "mp3_bitrate must be 64, 128 or 192.")
        adj["mp3_bitrate"] = int(adjustments["mp3_bitrate"])
    if adjustments.get("sample_rate") is not None:
        if adjustments["sample_rate"] not in (32000, 44100):
            raise ApiError(422, "sample_rate must be 32000 or 44100.")
        adj["sample_rate"] = int(adjustments["sample_rate"])
    if adjustments.get("normalize") is not None:
        if not isinstance(adjustments["normalize"], bool):
            raise ApiError(422, "normalize must be true or false.")
        adj["normalize"] = adjustments["normalize"]
    if adjustments.get("language") is not None:
        import re as _re
        language = str(adjustments["language"]).strip()
        if language.lower() == "auto":
            language = ""
        if not _re.fullmatch(r"[A-Za-z0-9_-]{0,35}", language):
            raise ApiError(422, "language must be a tag like en or es-MX.")
        adj["language"] = language
    return adj


_fish_log = logging.getLogger("musk_ai.fish")
# Recent Fish failures, keyed by text+voice+adjustments. A 20s
# negative cache makes an immediate duplicate (for example a client
# fallback after a dropped stream) fail fast with the same clear
# error instead of regenerating, while a manual Try again after a
# short wait really retries. Concurrent duplicates share the one
# in-flight Fish call below for the same reason.
_fish_failures: dict[str, tuple[float, int, str]] = {}
_fish_failures_lock = threading.Lock()
_fish_inflight: dict[str, dict] = {}


def _fish_payload(text: str, ref: str, adj: dict,
                  plain: bool = False) -> dict:
    """Minimal known-good Fish payload first.

    Defaults are omitted (Fish defaults: latency balanced, sample
    44100, normalize true; s3 chunking is service-managed), so the
    normal request is just text + reference_id + format. Only
    adjustments the user actually changed are sent. plain=True strips
    every optional field. chunk_length /
    min_chunk_length / condition_on_previous_chunks are deliberately
    not sent: documented, but s3 manages chunking itself and they
    only add ways for a free-tier request to stall."""
    payload = {"text": text, "reference_id": ref,
               "format": "mp3"}
    if plain:
        return payload
    if adj["latency"] != VOICE_ADJUSTMENT_DEFAULTS["latency"]:
        payload["latency"] = adj["latency"]
    # Always explicit: Fish's own default bitrate is higher than our
    # 64 kbps voice-note default, so omitting it silently shipped
    # bigger/slower audio than the UI promised.
    payload["mp3_bitrate"] = adj["mp3_bitrate"]
    if adj["sample_rate"] != VOICE_ADJUSTMENT_DEFAULTS["sample_rate"]:
        payload["sample_rate"] = adj["sample_rate"]
    if adj["normalize"] != VOICE_ADJUSTMENT_DEFAULTS["normalize"]:
        payload["normalize"] = adj["normalize"]
    if adj["language"]:
        payload["language"] = adj["language"]
    return payload


def _fish_http_error(code: int) -> ApiError:
    """Clear, honest mapping; never echoes Fish's response body."""
    if code in (401, 403):
        return ApiError(502, "Fish Audio rejected the server API key "
                             f"({code}). Check FISH_API_KEY on the server.")
    if code == 402:
        return ApiError(502, "Fish Audio needs credit or a paid plan "
                             "for this request (402).")
    if code == 429:
        return ApiError(429, "Fish Audio rate limit / free-tier fair-use "
                             "limit hit (429). Wait a minute and try again.")
    if code == 400:
        return ApiError(502, "Fish Audio rejected this voice request "
                             "(400). The voice, text or adjustments may "
                             "not be usable on s3-pro-free.")
    return ApiError(502, f"Fish Audio server error ({code}). "
                         "Try again in a minute.")


def _fish_timeout() -> float:
    try:
        timeout = float(os.environ.get("PA_FISH_TIMEOUT") or 90)
    except ValueError:
        timeout = 90.0
    return min(max(timeout, 5.0), 90.0)


def _fish_chunk_timeout(text: str) -> float:
    """Per-call Fish timeout scaled by chunk length.

    Short chunks keep the proven 90s single-attempt wait. A large
    later chunk (up to ~650 chars with its steady anchor) queues on
    the free tier AND synthesizes ~45-60s of audio, so the same 90s
    cap could kill it mid-generation; scale up to twice the base
    (180s at the default) by 600 chars. The client deadline scales
    with message length to match (web/lib/voiceLogic.ts)."""
    base = _fish_timeout()
    extra = max(0, len(text) - 200)
    return base * min(2.0, 1.0 + extra / 400.0)


class _RaceCancelled(Exception):
    """Cooperative loser cancellation in the live TTS race."""
    error_class = "Cancelled"


def _check_cancelled(cancel_event) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise _RaceCancelled()


def _read_bounded(resp, deadline: float,
                  max_bytes: int = 8 * 1024 * 1024,
                  cancel_event=None) -> bytes:
    """Read a response body under a TOTAL deadline.

    Socket timeouts are per-recv: a provider drip-feeding one chunk
    every few seconds resets them forever, so resp.read() can hang
    far past the caller's deadline and leak the thread/connection.
    read1() returns after at most one recv; the deadline is checked
    between chunks and the response is closed on expiry."""
    chunks, total = [], 0
    read1 = getattr(resp, "read1", None)
    while True:
        if cancel_event is not None and cancel_event.is_set():
            try:
                resp.close()
            except Exception:
                pass
            raise _RaceCancelled()
        if time.monotonic() >= deadline:
            try:
                resp.close()
            except Exception:
                pass
            raise TimeoutError("response body exceeded deadline")
        if read1:
            chunk = read1(65536)
        else:
            try:
                chunk = resp.read(65536)
            except TypeError:
                # Minimal response objects with read() only: one call
                # is the whole body.
                chunk = resp.read()
                if chunk:
                    chunks.append(chunk)
                return b"".join(chunks)
        if not chunk:
            return b"".join(chunks)
        total += len(chunk)
        if total > max_bytes:
            try:
                resp.close()
            except Exception:
                pass
            raise ApiError(502, "Voice provider returned too much audio.",
                           error_class="ResponseTooLarge")
        chunks.append(chunk)


def _fish_tts_once(text: str, ref: str, adj: dict,
                   fail_key: str,
                   deadline: float | None = None,
                   cancel_event=None,
                   timeout_s: float | None = None) -> bytes:
    """The single Fish call for one synthesis (see _fish_tts_one).

    deadline (monotonic) caps the TOTAL call, used by live chat so a
    losing Fish request cannot occupy a thread for the full 90s
    Studio wait. A deadline-capped timeout is not negative-cached:
    it says nothing about Fish health for a Studio request."""
    key = _fish_api_key()
    timeout = timeout_s if timeout_s is not None \
        else _fish_chunk_timeout(text)
    if deadline is not None:
        timeout = min(timeout, deadline - time.monotonic())
        if timeout <= 0:
            raise ApiError(502, "Fish Audio took too long to answer.",
                           error_class="TimeoutError")
    now = time.monotonic()
    with _fish_failures_lock:
        cached = _fish_failures.get(fail_key)
        if cached and cached[0] > now:
            raise ApiError(cached[1], cached[2])
        _fish_failures.pop(fail_key, None)

    def remember(err: ApiError) -> ApiError:
        with _fish_failures_lock:
            _fish_failures[fail_key] = (time.monotonic() + 20,
                                        err.status, err.detail)
        return err

    payload = _fish_payload(text, ref, adj)
    req = urllib.request.Request(
        "https://api.fish.audio/v1/tts",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": "application/json",
                 "model": "s3-pro-free"})
    started = time.monotonic()
    try:
        _check_cancelled(cancel_event)
        with open_request(req, timeout=timeout) as resp:
            audio = _read_bounded(resp, started + timeout,
                                  cancel_event=cancel_event)
    except _RaceCancelled:
        raise
    except urllib.error.HTTPError as exc:
        _fish_log.warning("fish tts http=%d elapsed=%.1fs",
                          exc.code, time.monotonic() - started)
        err = _fish_http_error(exc.code)
        err.http_status = exc.code
        err.error_class = "HTTPError"
        # Key/credit/rate-limit errors are not negative-cached: fixing
        # the cause (or waiting out a limit) should retry immediately.
        if exc.code in (401, 402, 403, 429):
            raise err
        raise remember(err)
    except Exception as exc:  # timeout / connection failure
        _fish_log.warning("fish tts %s elapsed=%.1fs",
                          type(exc).__name__,
                          time.monotonic() - started)
        timed_out = isinstance(exc, TimeoutError) or \
            "timed out" in str(exc).lower()
        err = ApiError(
            502,
            f"Fish Audio took too long to answer (no reply within "
            f"{timeout:.0f} seconds). Wait a few seconds and try again."
            if timed_out else
            "Could not reach Fish Audio (connection failed). "
            "Try again in a minute.",
            error_class=type(exc).__name__)
        # Deadline-capped live attempts must not poison Studio.
        raise err if deadline is not None else remember(err)
    if audio:
        _fish_log.info("fish tts ok elapsed=%.1fs bytes=%d",
                       time.monotonic() - started, len(audio))
        return audio
    _fish_log.warning("fish tts empty elapsed=%.1fs",
                      time.monotonic() - started)
    raise remember(ApiError(502, "Fish Audio returned no audio. "
                                 "Try again."))


def _fish_tts_one(text: str, reference_id: str | None = None,
                  adjustments: dict | None = None,
                  deadline: float | None = None,
                  cancel_event=None) -> bytes:
    """One Fish synthesis: a single attempt, up to 90s.

    Evidence 2026-12-30: a direct s3-pro-free call with the same
    voice/text succeeded in 44s, but the app capped each attempt at
    25s and retried, so any free-tier queue over 25s always failed
    twice. Fish free queueing is slow, not broken: wait once, up to
    90s, with the minimal known-good payload, and never regenerate
    the same request as a retry or client fallback. Concurrent
    duplicates (stream + fallback, double tap) share this one call;
    safe logging only (elapsed, exception type / HTTP code, bytes).
    """
    # Steady tuning: any tags are anchored/softened to match the
    # wording and pacing, same voice throughout (plain text and
    # tag-stripped voice-chat replies pass through untouched).
    text = _anchor_steady(text)
    ref = reference_id or os.environ.get("FISH_REFERENCE_ID",
                                         DEFAULT_REFERENCE_ID)
    adj = _validate_voice_adjustments(adjustments)
    fail_key = hashlib.sha256(json.dumps(
        [text, ref, adj], sort_keys=True).encode()).hexdigest()
    with _fish_failures_lock:
        entry = _fish_inflight.get(fail_key)
        if entry is None:
            entry = {"event": threading.Event(), "audio": None,
                     "error": None, "waiters": 0}
            _fish_inflight[fail_key] = entry
            leader = True
        else:
            leader = False
    if not leader:
        # Same text+voice+adjustments already generating: wait for
        # that one result instead of sending Fish a second request.
        # Register as a waiter so a live-race leader that loses is
        # not cancelled out from under a Studio duplicate.
        with _fish_failures_lock:
            entry["waiters"] = entry.get("waiters", 0) + 1
        try:
            wait_s = _fish_chunk_timeout(text) + 15
            if deadline is not None:
                wait_s = min(wait_s,
                             max(0.0, deadline - time.monotonic()))
            wait_until = time.monotonic() + wait_s
            while not entry["event"].wait(
                    min(0.05, max(0.0, wait_until - time.monotonic()))):
                _check_cancelled(cancel_event)
                if time.monotonic() >= wait_until:
                    raise ApiError(
                        502, "Fish Audio took too long to answer. "
                             "Wait a few seconds and try again.")
        finally:
            with _fish_failures_lock:
                entry["waiters"] = max(0, entry.get("waiters", 1) - 1)
        if entry["error"] is not None:
            raise entry["error"]
        return entry["audio"]

    class _LeaderCancel:
        def is_set(self_inner):
            return bool(cancel_event is not None
                        and cancel_event.is_set()
                        and not entry.get("waiters"))
    try:
        entry["audio"] = _fish_tts_once(
            text, ref, adj, fail_key, deadline=deadline,
            cancel_event=_LeaderCancel() if cancel_event else None)
        return entry["audio"]
    except BaseException as exc:
        entry["error"] = exc
        raise
    finally:
        with _fish_failures_lock:
            _fish_inflight.pop(fail_key, None)
        entry["event"].set()


def _prewarm_fish() -> None:
    """Warm the Fish TLS connection in the background (best effort).

    Started while auth/permission checks run so generation skips the
    handshake; sends no request and never blocks the caller."""
    try:
        threading.Thread(
            target=prewarm_connection,
            args=("https://api.fish.audio/v1/tts",),
            daemon=True).start()
    except Exception:
        pass


def _fish_tts_stream(text: str, reference_id: str | None = None,
                     adjustments: dict | None = None):
    """Yield MP3 bytes as Fish sends them (first audio sooner).

    Same single attempt / exact voice / inflight dedup / failure
    cache as _fish_tts_one, but the preview no longer waits for the
    whole chunk to download before playback can start. A duplicate
    arriving mid-stream waits for the leader's complete audio."""
    text = _anchor_steady(text)
    ref = reference_id or os.environ.get("FISH_REFERENCE_ID",
                                         DEFAULT_REFERENCE_ID)
    adj = _validate_voice_adjustments(adjustments)
    fail_key = hashlib.sha256(json.dumps(
        [text, ref, adj], sort_keys=True).encode()).hexdigest()
    with _fish_failures_lock:
        entry = _fish_inflight.get(fail_key)
        if entry is None:
            entry = {"event": threading.Event(), "audio": None,
                     "error": None, "waiters": 0}
            _fish_inflight[fail_key] = entry
            leader = True
        else:
            leader = False
    if not leader:
        if not entry["event"].wait(_fish_chunk_timeout(text) + 15):
            raise ApiError(502, "Fish Audio took too long to answer. "
                                "Wait a few seconds and try again.")
        if entry["error"] is not None:
            raise entry["error"]
        yield entry["audio"]
        return
    key = _fish_api_key()
    timeout = _fish_chunk_timeout(text)
    now = time.monotonic()
    with _fish_failures_lock:
        cached = _fish_failures.get(fail_key)
        if cached and cached[0] > now:
            entry["error"] = ApiError(cached[1], cached[2])
            _fish_inflight.pop(fail_key, None)
            entry["event"].set()
            raise entry["error"]
        _fish_failures.pop(fail_key, None)

    def remember(err: ApiError) -> ApiError:
        with _fish_failures_lock:
            _fish_failures[fail_key] = (time.monotonic() + 20,
                                        err.status, err.detail)
        return err

    payload = _fish_payload(text, ref, adj)
    req = urllib.request.Request(
        "https://api.fish.audio/v1/tts",
        data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": "application/json",
                 "model": "s3-pro-free"})
    started = time.monotonic()
    parts: list[bytes] = []
    total = 0
    try:
        with open_request(req, timeout=timeout) as resp:
            read1 = getattr(resp, "read1", None)
            while True:
                if time.monotonic() >= started + timeout:
                    raise TimeoutError("fish stream deadline")
                chunk = read1(16384) if read1 else resp.read(16384)
                if not chunk:
                    break
                total += len(chunk)
                if total > 8 * 1024 * 1024:
                    raise ApiError(502, "Voice provider returned "
                                        "too much audio.",
                                   error_class="ResponseTooLarge")
                parts.append(chunk)
                yield chunk
            if not parts:
                raise ApiError(502, "Fish Audio returned no audio. "
                                     "Try again.")
    except urllib.error.HTTPError as exc:
        err = _fish_http_error(exc.code)
        err.http_status = exc.code
        err.error_class = "HTTPError"
        entry["error"] = err if exc.code in (401, 402, 403, 429) \
            else remember(err)
        raise entry["error"]
    except BaseException as exc:
        if isinstance(exc, GeneratorExit):
            entry["error"] = ApiError(502, "Voice generation was "
                                           "cancelled.")
            raise
        if isinstance(exc, ApiError):
            entry["error"] = remember(exc)
            raise entry["error"]
        timed_out = isinstance(exc, TimeoutError) or \
            "timed out" in str(exc).lower()
        entry["error"] = remember(ApiError(
            502,
            f"Fish Audio took too long to answer (no reply within "
            f"{timeout:.0f} seconds). Wait a few seconds and try again."
            if timed_out else
            "Could not reach Fish Audio (connection failed). "
            "Try again in a minute.",
            error_class=type(exc).__name__))
        raise entry["error"]
    finally:
        if entry["error"] is None and parts:
            entry["audio"] = b"".join(parts)
        with _fish_failures_lock:
            _fish_inflight.pop(fail_key, None)
        entry["event"].set()
    _fish_log.info("fish tts stream ok elapsed=%.1fs bytes=%d",
                   time.monotonic() - started, total)


# Later-chunk size for long notes. Jan 2 live evidence: a 1,644-char
# tagged/pace-expanded note at the old 160-char limit became ~11
# Fish calls; up to 7 ran at once and queued against each other on
# the free tier, so the note could not finish inside the client's
# 120s deadline. Fish accepts far larger calls (~1000 chars), so
# later chunks merge sentences up to 600 chars (plus the ~48-char
# steady anchor = well under the limit): the same note is now a
# small first preview chunk + ~3 later calls, one wave, no
# self-queueing. The first chunk stays small (below) so first
# audio speed for short and long notes is unchanged.
_VOICE_LATER_CHUNK_LIMIT = 600
# Bounded parallelism: at most this many Fish calls for one note at
# once (preview stream counts its first chunk, so 2 later + first).
# Chunks still queued in OUR pool have not started their per-call
# Fish timeout; chunks queued at Fish behind siblings have. Capping
# concurrency keeps the timeout clock honest on the free tier.
_VOICE_CHUNK_PARALLEL = 3


def _split_voice_chunks(text: str,
                        limit: int = _VOICE_LATER_CHUNK_LIMIT) -> list[str]:
    """Sentence chunks for parallel synthesis of long notes.

    The first sentence is kept separate when it is short enough to
    land quickly: preview playback can start on it while the rest
    synthesizes in parallel. Later sentences merge up to `limit`
    chars per Fish call (see _VOICE_LATER_CHUNK_LIMIT). Splits stay
    on sentence boundaries (never mid-sentence, never inside a
    [direction] tag — a pace direction plus its first sentence can
    exceed the limit, and cutting inside the tag would send Fish a
    broken direction).
    """
    import re as _re
    stripped = text.strip()
    # Sentence split outside [tags]: a period inside a direction
    # must not end a "sentence".
    parts, depth, start_at = [], 0, 0
    for i, char in enumerate(stripped):
        if char == "[":
            depth += 1
        elif char == "]":
            depth = max(0, depth - 1)
        elif (depth == 0 and char in ".!?…"
              and i + 1 < len(stripped) and stripped[i + 1].isspace()):
            parts.append(stripped[start_at:i + 1].strip())
            start_at = i + 1
            while start_at < len(stripped) and stripped[start_at].isspace():
                start_at += 1
    if start_at < len(stripped):
        parts.append(stripped[start_at:].strip())
    parts = [part for part in parts if part] or [stripped]

    def plain_len(part: str) -> int:
        return len(_re.sub(r"\[[^\]]*\]", "", part).strip())

    def safe_cut(part: str) -> int:
        """Last space at/before limit outside any [tag]."""
        depth, cut = 0, 0
        for i, char in enumerate(part[:limit]):
            if char == "[":
                depth += 1
            elif char == "]":
                depth = max(0, depth - 1)
            elif char.isspace() and depth == 0:
                cut = i
        if cut:
            return cut
        # Leading tag longer than the limit: cut at the first space
        # after it closes instead of slicing the tag in half.
        close = part.find("]")
        if close != -1:
            space = part.find(" ", close)
            if space != -1:
                return space
        return limit

    chunks, current = [], ""
    if plain_len(stripped) > 110 and plain_len(parts[0]) > 70:
        # First preview chunk: cut the opening sentence at a natural
        # clause break (comma/semicolon/dash/conjunction) around
        # 20-70 plain chars so first audio lands sooner; the rest of
        # the sentence follows as its own chunk, order preserved.
        first = parts[0]
        best = None
        depth = 0
        plain_seen = 0
        for i, char in enumerate(first):
            if char == "[":
                depth += 1
            elif char == "]":
                depth = max(0, depth - 1)
            elif depth == 0:
                plain_seen += 1
                if 20 <= plain_seen <= 70 and char in ",;:—–":
                    best = i + 1
                elif plain_seen > 70:
                    break
        if best and first[best:].strip():
            chunks.append(first[:best].strip())
            parts = [first[best:].strip()] + parts[1:]
        elif plain_len(stripped) > limit:
            # Long note, opening sentence has no early clause break:
            # still cut a small first preview chunk at a word boundary
            # (~100-140 plain chars) instead of merging the opening
            # into a full 600-char first call.
            depth = 0
            plain_seen = 0
            cut = None
            for i, char in enumerate(first):
                if char == "[":
                    depth += 1
                elif char == "]":
                    depth = max(0, depth - 1)
                elif depth == 0:
                    plain_seen += 1
                    if char.isspace() and 100 <= plain_seen <= 140:
                        cut = i
                    elif plain_seen > 140:
                        break
            if cut and first[cut:].strip():
                chunks.append(first[:cut].strip())
                parts = [first[cut:].strip()] + parts[1:]
    if (not chunks and len(parts) > 1 and plain_len(stripped) > 110
            and 0 < plain_len(parts[0]) <= 100):
        chunks.append(parts[0])
        parts = parts[1:]
    for part in parts:
        while len(part) > limit:
            cut = safe_cut(part)
            if current:
                chunks.append(current); current = ""
            chunks.append(part[:cut].strip()); part = part[cut:].strip()
        if current and len(current) + 1 + len(part) > limit:
            chunks.append(current); current = part
        else:
            current = f"{current} {part}".strip()
    if current:
        chunks.append(current)
    return [c for c in chunks if c] or [stripped]

def _anchored_chunks(text: str) -> list[str]:
    """Sentence chunks that each keep the note's steady tuning.

    Later chunks synthesized in parallel would otherwise lose the
    leading tone/anchor and could drift to a different tuning, so
    when the note carries tags every chunk without a leading tag
    gets the steady anchor."""
    # Never truncate here: pace/tag anchoring expands a ~934-char
    # tagged note well past 1000 chars, so a [:1000] cap silently
    # cut long notes mid-message (Jan 2 bug: 20.94s of a ~41s note,
    # cached and re-served byte-identical). Chunking bounds each
    # Fish call; the whole message must be chunked.
    chunks = _split_voice_chunks(text)
    if len(chunks) > 1 and "[" in text:
        chunks = [c if c.lstrip().startswith("[")
                  else f"{_ANCHOR_TAG} {c}" for c in chunks]
    return chunks


def _concat_mp3(parts: list[bytes]) -> bytes:
    if len(parts) == 1:
        return parts[0]
    try:
        import tempfile as _tempfile
        with _tempfile.TemporaryDirectory() as tmp:
            listing = []
            for i, part in enumerate(parts):
                path = Path(tmp) / f"part{i}.mp3"
                path.write_bytes(part)
                listing.append(f"file '{path}'")
            list_path = Path(tmp) / "list.txt"
            list_path.write_text("\n".join(listing))
            out_path = Path(tmp) / "out.mp3"
            proc = _subprocess.run(
                ["ffmpeg", "-y", "-f", "concat", "-safe", "0",
                 "-i", str(list_path), "-c", "copy", str(out_path)],
                capture_output=True, timeout=30)
            if proc.returncode == 0 and out_path.exists():
                return out_path.read_bytes()
    except Exception:
        pass
    return b"".join(parts)  # MP3 frames: playable fallback


def _fish_tts_raw(text: str, reference_id: str | None = None,
                  adjustments: dict | None = None) -> bytes:
    """Long notes synthesize sentence chunks in parallel (bounded,
    see _VOICE_CHUNK_PARALLEL) instead of one slow whole-text
    request."""
    chunks = _anchored_chunks(text)
    if len(chunks) == 1:
        return _fish_tts_one(chunks[0], reference_id, adjustments)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(
            max_workers=min(_VOICE_CHUNK_PARALLEL, len(chunks))) as pool:
        parts = list(pool.map(
            lambda c: _fish_tts_one(c, reference_id, adjustments),
            chunks))
    return _concat_mp3(parts)



# --- Live-chat TTS race -------------------------------------------------
# Voice Studio stays Fish-only (exact selected voice, no substitution).
# Live chat is different: audible fast wins. Gemini TTS is primary,
# with Cloudflare Aura and Groq Orpheus starting immediately too;
# Fish (selected reference) is staggered by a short grace period so
# a fast Gemini/Aura win never starts a doomed 20s Fish call. First
# valid MP3 wins, losers are deadline-capped and ignored (a late
# Fish result is only cached). Every provider gets
# a TOTAL deadline (headers + body): socket timeouts alone are
# per-recv and a drip-feeding provider resets them indefinitely --
# that, plus uncapped 90s losing Fish calls piling up threads, is how
# live TTS hung past 12s with no audio and no diagnosable error.
#
# Cloudflare Aura (official docs checked 2026-12-31,
# developers.cloudflare.com/workers-ai/models/aura-2-en/ and the
# aura-1 usage example): REST
# POST /accounts/{id}/ai/run/@cf/deepgram/aura-2-en, body sent
# directly (no wrapper). The documented minimal request is
# {text} (speaker optional, enum below, default luna) and the
# binding/REST default output is an MPEG stream (24kHz/48kbps).
# Production evidence: explicitly adding encoding="mp3" +
# container="none" returned HTTP 400 in 110-153ms, so those
# optional fields are omitted entirely -- defaults already give
# the MP3 we need and no unsupported combination can reject it.
# REST may return the binary stream or a JSON {result:{audio:b64}}
# envelope; both are parsed. Token needs Workers AI Read or Write.
_CF_TTS_MODEL_DEFAULT = "@cf/deepgram/aura-2-en"
_CF_TTS_SPEAKERS = frozenset(
    "amalthea andromeda apollo arcas aries asteria athena atlas aurora "
    "callista cora cordelia delia draco electra harmonia helena hera "
    "hermes hyperion iris janus juno jupiter luna mars minerva neptune "
    "odysseus ophelia orion orpheus pandora phoebe pluto saturn thalia "
    "theia vesta zeus".split())
_tts_log = logging.getLogger("musk_ai.live_tts")

# Safe admin diagnostics: last live-TTS attempts, provider/model/
# elapsed/outcome/HTTP/provider-code/message-category/error-class/
# bytes only. Never text, raw provider messages, or secrets.
_tts_attempts: list[dict] = []
_tts_attempts_lock = threading.Lock()


def _record_tts_attempt(provider: str, model: str, started: float,
                        outcome: str, http_status=None,
                        error_class=None, audio_bytes=None,
                        error_code=None, error_category=None) -> None:
    entry = {"provider": provider, "model": model,
             "elapsed_ms": round((time.monotonic() - started) * 1000),
             "outcome": outcome, "status": http_status,
             "error_class": error_class, "bytes": audio_bytes,
             "error_code": error_code,
             "error_category": error_category}
    with _tts_attempts_lock:
        _tts_attempts.append(entry)
        del _tts_attempts[:-24]


def last_tts_attempts() -> list[dict]:
    with _tts_attempts_lock:
        return [dict(a) for a in _tts_attempts]


def _cf_tts_model() -> str:
    model = (os.environ.get("PA_CF_TTS_MODEL") or "").strip()
    return model if model.startswith("@cf/") else _CF_TTS_MODEL_DEFAULT


def _cf_tts_speaker() -> str:
    speaker = (os.environ.get("PA_CF_TTS_SPEAKER") or "").strip().lower()
    return speaker if speaker in _CF_TTS_SPEAKERS else "orion"


def _live_tts_timeout() -> float:
    try:
        value = float(os.environ.get("PA_LIVE_TTS_TIMEOUT_S") or 12)
    except ValueError:
        value = 12.0
    return min(max(value, 2.0), 30.0)


def _live_tts_fish_grace() -> float:
    """Seconds fast providers get before Fish is even started."""
    try:
        value = float(os.environ.get("PA_LIVE_TTS_FISH_GRACE_S") or 1.5)
    except ValueError:
        value = 1.5
    return min(max(value, 0.0), 5.0)


def _valid_mp3(audio) -> bool:
    """First *valid* audio wins: reject empty/error-page payloads."""
    return (isinstance(audio, (bytes, bytearray)) and len(audio) >= 256
            and (audio[:3] == b"ID3"
                 or (audio[0] == 0xFF and audio[1] & 0xE0 == 0xE0)))


def _safe_provider_error(body: bytes) -> tuple[str | int | None, str]:
    """(provider error code, coarse category) from an error body.

    The raw message is used only to classify, never stored or
    echoed: it can quote request text or account detail. Codes are
    kept only when short and token-shaped."""
    code: str | int | None = None
    message = ""
    try:
        data = json.loads((body or b"")[:8192] or b"{}")
    except Exception:
        data = {}
    holders = []
    if isinstance(data, dict):
        holders.append(data)
        for key in ("error", "result"):
            if isinstance(data.get(key), dict):
                holders.append(data[key])
        errors = data.get("errors")
        if isinstance(errors, list):
            holders.extend(e for e in errors if isinstance(e, dict))
    for holder in holders:
        raw_code = holder.get("code", holder.get("error_code"))
        if code is None and isinstance(raw_code, (str, int)):
            text_code = str(raw_code).strip()
            if re.fullmatch(r"[A-Za-z0-9_.:-]{1,32}", text_code):
                code = raw_code if isinstance(raw_code, int) else text_code
        for key in ("message", "detail", "error_description"):
            if isinstance(holder.get(key), str):
                message += " " + holder[key].lower()
    rules = (
        ("invalid_speaker", ("speaker", "voice name", "unknown voice")),
        ("invalid_audio_format", ("encoding", "container",
                                  "sample_rate", "sample rate",
                                  "bit_rate", "bitrate")),
        ("invalid_model", ("model",)),
        ("invalid_text", ("text", "prompt", "too long", "length",
                          "characters")),
        ("auth", ("unauthorized", "authentication", "permission",
                  "api key", "token")),
        ("quota_rate_limit", ("rate limit", "quota", "too many",
                              "limit exceeded")),
        ("billing", ("billing", "payment", "credit", "paid plan")),
        ("invalid_request", ("invalid", "bad request", "parameter",
                             "required", "unsupported")),
    )
    for category, needles in rules:
        if any(needle in message for needle in needles):
            return code, category
    return code, "http_error"


def _tts_http(req, deadline: float, provider: str,
              cancel_event=None) -> tuple[bytes, str, int]:
    """POST under a total deadline; (body, content_type, status)."""
    _check_cancelled(cancel_event)
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ApiError(502, f"{provider} voice took too long.",
                       error_class="TimeoutError")
    try:
        with open_request(req, timeout=remaining) as resp:
            body = _read_bounded(resp, deadline,
                                 cancel_event=cancel_event)
            ctype = (resp.headers.get("Content-Type") or "").lower() \
                if getattr(resp, "headers", None) else ""
            return body, ctype, int(getattr(resp, "status", 200) or 200)
    except urllib.error.HTTPError as exc:
        try:
            error_body = exc.read(8192)
        except Exception:
            error_body = b""
        error_code, error_category = _safe_provider_error(error_body)
        raise ApiError(502, f"{provider} voice error ({exc.code}).",
                       http_status=exc.code,
                       error_class="HTTPError",
                       error_code=error_code,
                       error_category=error_category) from None
    except (_RaceCancelled, ApiError):
        raise
    except Exception as exc:
        timed_out = isinstance(exc, TimeoutError) or \
            "timed out" in str(exc).lower()
        raise ApiError(
            502,
            f"{provider} voice took too long." if timed_out else
            f"{provider} voice could not be reached.",
            error_class=type(exc).__name__) from None


def _cloudflare_tts(text: str,
                    deadline: float | None = None,
                    cancel_event=None) -> bytes:
    """One Cloudflare Aura synthesis (MP3 bytes) or ApiError.

    Same CLOUDFLARE_ACCOUNT_ID/API_TOKEN as chat/Whisper/images.
    Provider bodies/keys are never echoed."""
    account = (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip()
    token = (os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
    if not account or not token:
        raise ApiError(503, "Cloudflare voice is not configured.",
                       error_class="NotConfigured")
    deadline = deadline or time.monotonic() + _live_tts_timeout()
    model = _cf_tts_model()
    url = ("https://api.cloudflare.com/client/v4/accounts/"
           f"{urllib.parse.quote(account, safe='')}/ai/run/{model}")
    # Minimal documented payload only: defaults return MPEG.
    # Explicit encoding/container caused production HTTP 400s.
    payload = {"text": text[:1000], "speaker": _cf_tts_speaker()}
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {token}"}, method="POST")
    audio, content_type, status = _tts_http(
        req, deadline, "Cloudflare", cancel_event=cancel_event)
    # Binary MPEG stream, or JSON envelope {result:{audio:<base64>}}.
    if "json" in content_type or audio[:1] == b"{":
        try:
            data = json.loads(audio or b"{}")
            encoded = ""
            for holder in (data, data.get("result") or {}):
                if isinstance(holder, dict):
                    encoded = holder.get("audio") or encoded
            audio = _base64.b64decode(encoded, validate=True) \
                if encoded else b""
        except Exception:
            audio = b""
    if not _valid_mp3(audio):
        raise ApiError(502, "Cloudflare voice returned no valid audio.",
                       http_status=status, error_class="InvalidAudio")
    return bytes(audio)


def _to_mp3(audio: bytes, deadline: float, provider: str,
            input_args: list[str] | None = None,
            cancel_event=None) -> bytes:
    """ffmpeg-convert fallback audio (WAV/PCM) to MP3, deadline-capped."""
    _check_cancelled(cancel_event)
    remaining = deadline - time.monotonic()
    if remaining <= 0.2:
        raise ApiError(502, f"{provider} voice took too long.",
                       error_class="TimeoutError")
    try:
        proc = _subprocess.run(
            ["ffmpeg", "-y"] + (input_args or []) +
            ["-i", "pipe:0", "-ac", "1", "-codec:a", "libmp3lame",
             "-b:a", "64k", "-f", "mp3", "pipe:1"],
            input=audio, capture_output=True,
            timeout=min(remaining, 10.0))
    except Exception as exc:
        raise ApiError(502, f"{provider} voice conversion failed.",
                       error_class=type(exc).__name__) from None
    _check_cancelled(cancel_event)
    if proc.returncode != 0 or not _valid_mp3(proc.stdout):
        raise ApiError(502, f"{provider} voice returned no valid audio.",
                       error_class="InvalidAudio")
    return proc.stdout


# Gemini TTS (existing GEMINI_API_KEY; free-tier preview model):
# POST generativelanguage.googleapis.com/v1beta/models/<model>:
# generateContent, x-goog-api-key header, responseModalities AUDIO,
# speechConfig prebuilt voice; returns base64 raw PCM s16le 24kHz
# mono (audio/L16;rate=24000) at candidates[].content.parts[].
# inlineData.data. Model/voice env-overridable (preview IDs change).
_GEMINI_TTS_VOICES = frozenset(
    "Zephyr Puck Charon Kore Fenrir Leda Orus Aoede Callirrhoe Autonoe "
    "Enceladus Iapetus Umbriel Algieba Despina Erinome Algenib "
    "Rasalgethi Laomedeia Achernar Alnilam Schedar Gacrux Pulcherrima "
    "Achird Zubenelgenubi Vindemiatrix Sadachbia Sadaltager Sulafat"
    .split())


def _gemini_tts_model() -> str:
    return (os.environ.get("PA_GEMINI_TTS_MODEL") or "").strip() \
        or "gemini-2.5-flash-preview-tts"


def _gemini_tts(text: str, deadline: float | None = None,
                cancel_event=None) -> bytes:
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        raise ApiError(503, "Gemini voice is not configured.",
                       error_class="NotConfigured")
    deadline = deadline or time.monotonic() + _live_tts_timeout()
    voice = (os.environ.get("PA_GEMINI_TTS_VOICE") or "").strip()
    if voice not in _GEMINI_TTS_VOICES:
        voice = "Charon"
    model = _gemini_tts_model()
    payload = {
        "contents": [{"parts": [{"text": text[:1000]}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {
                "prebuiltVoiceConfig": {"voiceName": voice}}}}}
    req = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{urllib.parse.quote(model, safe='')}:generateContent",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "x-goog-api-key": key}, method="POST")
    body, _, status = _tts_http(req, deadline, "Gemini",
                                cancel_event=cancel_event)
    pcm, rate = b"", 24000
    try:
        data = json.loads(body or b"{}")
        for cand in data.get("candidates") or []:
            parts = ((cand.get("content") or {}).get("parts") or [])
            for part in parts:
                inline = part.get("inlineData") or part.get("inline_data") \
                    or {}
                if inline.get("data"):
                    pcm = _base64.b64decode(inline["data"])
                    mime = str(inline.get("mimeType")
                               or inline.get("mime_type") or "")
                    m = re.search(r"rate=(\d+)", mime)
                    if m:
                        rate = int(m.group(1))
                    break
            if pcm:
                break
    except Exception:
        pcm = b""
    if len(pcm) < 512:
        raise ApiError(502, "Gemini voice returned no valid audio.",
                       http_status=status, error_class="InvalidAudio")
    return _to_mp3(pcm, deadline, "Gemini",
                   ["-f", "s16le", "-ar", str(rate), "-ac", "1"],
                   cancel_event=cancel_event)


# Groq Orpheus (existing GROQ_API_KEY when configured; free tier with
# rate limits, org admin must accept model terms in Groq console):
# POST api.groq.com/openai/v1/audio/speech {model, input<=200 chars,
# voice, response_format:"wav"} -> WAV bytes.
_GROQ_TTS_VOICES = frozenset(
    "autumn diana hannah austin daniel troy".split())


def _groq_tts_model() -> str:
    return (os.environ.get("PA_GROQ_TTS_MODEL") or "").strip() \
        or "canopylabs/orpheus-v1-english"


def _groq_tts(text: str, deadline: float | None = None,
              cancel_event=None) -> bytes:
    key = (os.environ.get("GROQ_API_KEY") or "").strip()
    if not key:
        raise ApiError(503, "Groq voice is not configured.",
                       error_class="NotConfigured")
    if len(text) > 200:
        raise ApiError(422, "Groq voice text is over 200 characters.",
                       error_class="TextTooLong")
    deadline = deadline or time.monotonic() + _live_tts_timeout()
    voice = (os.environ.get("PA_GROQ_TTS_VOICE") or "").strip().lower()
    if voice not in _GROQ_TTS_VOICES:
        voice = "troy"
    payload = {"model": _groq_tts_model(), "input": text,
               "voice": voice, "response_format": "wav"}
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/audio/speech",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {key}"}, method="POST")
    audio, _, status = _tts_http(req, deadline, "Groq",
                                 cancel_event=cancel_event)
    if audio[:4] != b"RIFF" or len(audio) < 512:
        raise ApiError(502, "Groq voice returned no valid audio.",
                       http_status=status, error_class="InvalidAudio")
    return _to_mp3(audio, deadline, "Groq",
                   cancel_event=cancel_event)


# Bounded admission: losing calls are deadline-capped, but a burst of
# sentences must not queue behind stuck providers (threadpool
# starvation). Fish gets its own small gate; fast fallbacks share one.
# A saturated gate skips that provider for this sentence instead of
# queueing -- the other racers still answer.
_fish_tts_gate = threading.BoundedSemaphore(4)
_fast_tts_gate = threading.BoundedSemaphore(8)


def _live_tts_race(user_id: str, text: str,
                   reference_id: str | None = None,
                   adjustments: dict | None = None) -> tuple[str, dict, str]:
    """(voice_id, cache entry, provider label) for one live sentence.

    Gemini TTS, Cloudflare Aura and (when configured and the
    sentence fits its 200-char cap) Groq Orpheus all start at the
    same instant; first valid MP3 wins and losers are cooperatively
    cancelled (checked before the request, between body chunks and
    around conversion -- a provider still waiting on response
    headers exits at its deadline). Fish (selected voice) starts
    only after a short grace
    period (default 1.5s) if no fast provider has won yet, or
    immediately if every fast provider already failed -- a fast
    Gemini win therefore never launches a doomed Fish call that
    times out at 20s and saturates its gate for later sentences.
    First valid MP3 wins. Cached Fish wins instantly; fallback
    audio is keyed separately so it can never be served as a
    Voice Studio (Fish) note."""
    from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
    clean = text.strip()
    fish_key = _voice_cache_key(user_id, clean, reference_id, 1.0, 0.0,
                                adjustments)
    entry = _voice_cache_get(fish_key)
    if entry is not None and _valid_mp3(entry["audio"]):
        _record_tts_attempt("fish", "s3-pro-free", time.monotonic(),
                            "cache", audio_bytes=len(entry["audio"]))
        return fish_key, entry, "fish"
    started = time.monotonic()
    deadline = started + _live_tts_timeout()
    fish_start_at = started + _live_tts_fish_grace()
    cancel_event = threading.Event()
    # Only configured providers race: an unconfigured Groq/Gemini
    # must not burn a gate slot or pollute diagnostics, and Groq
    # Orpheus rejects >200 chars outright.
    fast_racers = []
    if (os.environ.get("GEMINI_API_KEY") or "").strip():
        fast_racers.append(
            ("gemini", _gemini_tts_model(), _fast_tts_gate,
             lambda: _gemini_tts(clean, deadline=deadline,
                                 cancel_event=cancel_event)))
    if ((os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip()
            and (os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()):
        fast_racers.append(
            ("cloudflare", _cf_tts_model(), _fast_tts_gate,
             lambda: _cloudflare_tts(clean, deadline=deadline,
                                     cancel_event=cancel_event)))
    if ((os.environ.get("GROQ_API_KEY") or "").strip()
            and len(clean) <= 200):
        fast_racers.append(
            ("groq", _groq_tts_model(), _fast_tts_gate,
             lambda: _groq_tts(clean, deadline=deadline,
                               cancel_event=cancel_event)))
    pool = ThreadPoolExecutor(max_workers=len(fast_racers) + 1,
                              thread_name_prefix="live-tts")
    futures = {}

    def submit(provider, model, gate, fn, cache_key):
        def run(fn=fn, gate=gate, provider=provider, model=model):
            attempt_started = time.monotonic()
            if cancel_event.is_set():
                _record_tts_attempt(provider, model, attempt_started,
                                    "cancelled",
                                    error_class="Cancelled")
                raise _RaceCancelled()
            if not gate.acquire(blocking=False):
                _record_tts_attempt(provider, model, attempt_started,
                                    "not_started",
                                    error_class="GateSaturated")
                raise ApiError(503, f"{provider} voice is busy.",
                               error_class="GateSaturated")
            try:
                audio = fn()
                # First *valid* audio wins, and a loser that
                # finished just as the winner landed is cancelled,
                # not recorded as a second success.
                _check_cancelled(cancel_event)
                if not _valid_mp3(audio):
                    raise ApiError(
                        502,
                        f"{provider} voice returned no valid audio.",
                        error_class="InvalidAudio")
            except BaseException as exc:
                _record_tts_attempt(
                    provider, model, attempt_started,
                    "cancelled" if isinstance(exc, _RaceCancelled)
                    else "timeout"
                    if getattr(exc, "error_class", None)
                    == "TimeoutError" else "error",
                    http_status=getattr(exc, "http_status", None),
                    error_class=getattr(exc, "error_class", None)
                    or type(exc).__name__,
                    error_code=getattr(exc, "error_code", None),
                    error_category=getattr(exc, "error_category", None))
                raise
            finally:
                gate.release()
            _record_tts_attempt(provider, model, attempt_started,
                                "success",
                                audio_bytes=len(audio or b""))
            return audio, time.monotonic()
        future = pool.submit(run)
        futures[future] = (provider, cache_key)
        return future

    # Fast-provider cache first (Gemini primary): an instant cached
    # clip beats starting any network race, Fish included.
    prepared = []
    for provider, model, gate, fn in fast_racers:
        cache_key = hashlib.sha256(
            f"live-{provider}\x00{user_id}\x00{clean}\x00{model}"
            .encode()).hexdigest()
        cached = _voice_cache_get(cache_key)
        if cached is not None and _valid_mp3(cached["audio"]):
            _record_tts_attempt(provider, model, time.monotonic(),
                                "cache",
                                audio_bytes=len(cached["audio"]))
            pool.shutdown(wait=False, cancel_futures=True)
            return cache_key, cached, provider
        prepared.append((provider, model, gate, fn, cache_key))
    for provider, model, gate, fn, cache_key in prepared:
        submit(provider, model, gate, fn, cache_key)

    fish_future = None

    def start_fish():
        nonlocal fish_future
        if fish_future is not None:
            return
        fish_future = submit(
            "fish", "s3-pro-free", _fish_tts_gate,
            lambda: _fish_tts_one(clean, reference_id, adjustments,
                                  deadline=deadline,
                                  cancel_event=cancel_event),
            fish_key)

    pending = set(futures)
    errors: list[str] = []
    try:
        while pending or fish_future is None:
            now = time.monotonic()
            if fish_future is None and (not pending or now >= fish_start_at):
                start_fish()
                pending.add(fish_future)
                continue
            remaining = deadline - now
            if remaining <= 0:
                break
            wait_for = remaining
            if fish_future is None:
                wait_for = min(wait_for, max(0.0, fish_start_at - now))
            if not pending:
                # Only the Fish grace timer is left.
                time.sleep(min(wait_for, 0.05))
                continue
            done, pending = wait(pending, timeout=wait_for,
                                 return_when=FIRST_COMPLETED)
            if not done:
                continue
            # Several may land in one poll: earliest finisher wins.
            finished = []
            for future in done:
                provider, key = futures[future]
                try:
                    audio, finished_at = future.result()
                except _RaceCancelled:
                    continue
                except Exception as exc:
                    errors.append(
                        exc.detail if isinstance(exc, ApiError)
                        else f"{provider} voice failed.")
                    continue
                finished.append((finished_at, provider, key, audio))
            for _finished_at, provider, key, audio in sorted(finished):
                cancel_event.set()  # cancel every loser now
                entry = _voice_cache_put(key, bytes(audio), user_id)
                if fish_future is None:
                    _record_tts_attempt(
                        "fish", "s3-pro-free", started, "not_started",
                        error_class="FastWinnerBeforeFishGrace")
                _tts_log.info("live tts winner=%s", provider)
                return key, entry, provider
    finally:
        # Winner (or deadline): cancel losers cooperatively and
        # drop any not-yet-started futures.
        cancel_event.set()
        pool.shutdown(wait=False, cancel_futures=True)
    if pending:
        for future in pending:
            provider = futures[future][0]
            _record_tts_attempt(provider, "", time.monotonic(),
                                "abandoned", error_class="RaceDeadline")
    if errors and not pending:
        raise ApiError(502, "Live voice failed — " + " ".join(errors))
    raise ApiError(502, "Live voice took too long to answer. "
                        "The text reply is complete; try again.")

def _convert(audio: bytes, args: list[str]) -> bytes:
    try:
        proc = _subprocess.run(["ffmpeg", "-y", "-i", "pipe:0"] + args
                               + ["pipe:1"], input=audio,
                               capture_output=True, timeout=60)
        return proc.stdout if proc.returncode == 0 else b""
    except Exception:
        return b""


def _convert_m4a(audio: bytes) -> bytes:
    # MP4/m4a needs a seekable output (moov atom); piping it fails, so
    # convert through a temp file to get a standard, playable .m4a.
    try:
        import tempfile as _tempfile
        with _tempfile.NamedTemporaryFile(suffix=".m4a",
                                          delete=False) as tmp:
            tmp_path = tmp.name
        try:
            proc = _subprocess.run(
                ["ffmpeg", "-y", "-i", "pipe:0", "-ac", "1", "-c:a", "aac",
                 "-b:a", "64k", "-f", "ipod", tmp_path],
                input=audio, capture_output=True, timeout=60)
            return Path(tmp_path).read_bytes() \
                if proc.returncode == 0 else b""
        finally:
            Path(tmp_path).unlink(missing_ok=True)
    except Exception:
        return b""


def _convert_all(audio: bytes) -> tuple[bytes, bytes]:
    """(ogg, m4a) converted in parallel threads, not sequentially.
    ogg bytes double as .opus, so only two ffmpeg runs ever happen."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=2) as pool:
        ogg_future = pool.submit(
            _convert, audio,
            ["-ac", "1", "-ar", "48000", "-c:a", "libopus", "-b:a", "32k", "-f", "ogg"])
        m4a_future = pool.submit(_convert_m4a, audio)
        return ogg_future.result(), m4a_future.result()


def _formats_payload(audio: bytes, ogg: bytes, m4a: bytes) -> dict:
    enc = lambda b: _base64.b64encode(b).decode() if b else None  # noqa: E731
    formats = {"mp3": enc(audio), "ogg": enc(ogg), "opus": enc(ogg),
               "m4a": enc(m4a)}
    return {"audio_base64": formats["mp3"], "formats": formats,
            "missing_formats": [k for k, v in formats.items() if not v]}


def _voice_formats(audio: bytes) -> dict:
    """Share-ready encodings of Fish TTS audio (base64).

    mp3: raw Fish output. ogg/opus: Ogg Opus voice note (WhatsApp,
    Telegram, Discord voice message; the same bytes serve a .opus file).
    m4a: AAC for Signal. A format that failed to convert is None and is
    named in missing_formats instead of failing silently.
    """
    ogg, m4a = _convert_all(audio)
    return _formats_payload(audio, ogg, m4a)


# --- Voice cache: preview-first + lazy formats ------------------------------
# Repeat requests for the same text+voice skip Fish entirely, and the
# preview path returns the mp3 immediately while ogg/m4a convert lazily
# via voice_formats_for(). Key is sha256(user_id + text + reference_id):
# user_id is included (beyond text+ref) so one user's cached audio and
# voice_id are never served to another user. TTL/size via
# PA_VOICE_CACHE_TTL (seconds, default 600) / PA_VOICE_CACHE_MAX (16).
import hashlib as _hashlib
import threading as _threading
import time as _time

_voice_cache: dict[str, dict] = {}
_voice_cache_lock = _threading.Lock()
_voice_flights: dict[str, _threading.Lock] = {}


def _validate_voice_pace(pace) -> float:
    """Generation pace & tone: -3 calm/gentle/slow .. +3 fast/fluent."""
    if pace is None:
        return 0.0
    try:
        value = float(pace)
    except (TypeError, ValueError):
        raise ApiError(422, "pace must be a number between -3 and 3.")
    if not -3.0 <= value <= 3.0:
        raise ApiError(422, "pace must be between -3 and 3.")
    return round(value * 2) / 2

def _resolve_voice_pace(pace=None, speed=None, pitch=None) -> float:
    """New pace wins. Legacy speed/pitch clients map onto generation
    pace (never audio pitch/tempo post-processing Musk rejected)."""
    if pace is not None:
        return _validate_voice_pace(pace)
    legacy = 0.0
    if pitch is not None:
        legacy += _validate_voice_pace(pitch)
    if speed is not None:
        value = _validate_voice_speed(speed)
        legacy += max(-3.0, min(3.0, (value - 1.0) * 3.0))
    return _validate_voice_pace(max(-3.0, min(3.0, legacy)))

def _validate_voice_speed(speed) -> float:
    if speed is None:
        return 1.0
    try:
        value = float(speed)
    except (TypeError, ValueError):
        raise ApiError(422, "speed must be a number between 0.5 and 2.0.")
    if not 0.5 <= value <= 2.0:
        raise ApiError(422, "speed must be between 0.5 and 2.0.")
    return round(value, 2)

def _validate_voice_pitch(pitch) -> float:
    return _validate_voice_pace(pitch)

def _fish_pace_direction(text: str, pace: float) -> str:
    """Generation-time pace/tone: direction + distributed pauses."""
    return _apply_pace(text, pace)

# Back-compat name; now pace direction, not pitch.
_fish_pitch_direction = _fish_pace_direction

def _apply_voice_speed(audio: bytes, speed: float = 1.0,
                       pitch: float = 0.0, volume_db: float = 0.0,
                       mp3_bitrate: int = 128,
                       sample_rate: int = 44100) -> bytes:
    """Volume only. Pace/tone is generated by Fish (direction, pauses,
    punctuation), never pitch-shifted or tempo-stretched afterwards,
    so voice identity stays realistic."""
    if volume_db == 0.0:
        return audio
    out = _convert(audio, ["-filter:a", f"volume={volume_db:.1f}dB",
                           "-ac", "1", "-c:a", "libmp3lame",
                           "-b:a", f"{mp3_bitrate}k",
                           "-ar", str(sample_rate), "-f", "mp3"])
    if out:
        return out
    raise ApiError(502, "Could not apply the chosen volume. Try again.")

def _voice_cache_key(user_id: str, text: str,
                     reference_id: str | None,
                     speed: float = 1.0,
                     pitch: float = 0.0,
                     adjustments: dict | None = None,
                     pace: float = 0.0) -> str:
    # Steady tuning: any tags are anchored/softened to match the
    # wording and pacing, same voice throughout (plain text and
    # tag-stripped voice-chat replies pass through untouched).
    text = _anchor_steady(text)
    ref = reference_id or os.environ.get("FISH_REFERENCE_ID",
                                         DEFAULT_REFERENCE_ID)
    adj = _validate_voice_adjustments(adjustments)
    adj_key = "\x00".join(str(adj[name]) for name in
                           ("volume_db", "latency", "mp3_bitrate",
                            "sample_rate", "normalize", "language"))
    # v2: entries cached before the Jan 2 long-note truncation fix
    # may hold partial audio; never serve them again.
    return _hashlib.sha256(
        f"v2\x00{user_id}\x00{text.strip()}\x00{ref}\x00{speed:.2f}"
        f"\x00pace:{pace:.1f}\x00{adj_key}"
        .encode()).hexdigest()


def _voice_cache_get(key: str) -> dict | None:
    now = _time.monotonic()
    with _voice_cache_lock:
        entry = _voice_cache.get(key)
        if entry is None:
            return None
        if entry["expires"] <= now:
            del _voice_cache[key]
            return None
        entry["used"] = now
        return entry


def _voice_cache_put(key: str, audio: bytes,
                     user_id: str = "") -> dict:
    try:
        ttl = max(1, int(os.environ.get("PA_VOICE_CACHE_TTL") or 3600))
        max_entries = max(1, int(os.environ.get("PA_VOICE_CACHE_MAX") or 32))
    except ValueError:
        ttl, max_entries = 3600, 32
    now = _time.monotonic()
    with _voice_cache_lock:
        entry = _voice_cache.get(key)
        if entry is None or entry["audio"] != audio:
            entry = {"audio": audio, "ogg": None, "m4a": None,
                     "user_id": user_id}
            _voice_cache[key] = entry
        entry["expires"] = now + ttl
        entry["used"] = now
        while len(_voice_cache) > max_entries:
            oldest = min(_voice_cache,
                         key=lambda k: _voice_cache[k]["used"])
            del _voice_cache[oldest]
        return entry


def _tts_cached(user_id: str, text: str,
                reference_id: str | None,
                speed: float = 1.0,
                pitch: float = 0.0,
                adjustments: dict | None = None,
                pace: float = 0.0) -> tuple[str, dict]:
    """(voice_id, cache entry); Fish is called only on a cache miss.
    Callers must run this inside the tool.voice_generate permission
    gate so a deny rule blocks even cache hits."""
    adjustments = _validate_voice_adjustments(adjustments)
    key = _voice_cache_key(user_id, text, reference_id, speed, pitch,
                           adjustments, pace=pace)
    entry = _voice_cache_get(key)
    if entry is not None:
        return key, entry
    # Single-flight: concurrent identical requests share one Fish
    # synthesis instead of racing duplicate calls.
    with _voice_cache_lock:
        flight = _voice_flights.setdefault(key, _threading.Lock())
    with flight:
        entry = _voice_cache_get(key)
        if entry is not None:
            return key, entry
        return _tts_cached_locked(user_id, text, reference_id,
                                  speed, pitch, key, adjustments, pace)


def _tts_cached_locked(user_id, text, reference_id, speed, pitch, key,
                       adjustments=None, pace=0.0):
    adjustments = _validate_voice_adjustments(adjustments)
    # Reuse the normal-speed synthesis for the same text+voice when it
    # is cached, so changing only the pacing does not re-call Fish.
    # Pitch is steered inside Fish by direction, so a plain cached
    # synthesis cannot be reused for a pitched note (or vice versa).
    # Raw = Fish output before our speed/pitch/volume pass, same Fish
    # adjustments, so changing only those reuses the synthesis.
    raw_adj = {**adjustments, "volume_db": 0.0}
    raw_key = _voice_cache_key(user_id, text, reference_id, 1.0, 0.0,
                               raw_adj)
    raw_entry = None if pace != 0 else _voice_cache_get(raw_key)
    raw = raw_entry["audio"] if raw_entry else _fish_tts_raw(
        _fish_pace_direction(text.strip(), pace), reference_id,
        adjustments)
    if raw_entry is None and pace == 0 and (speed != 1.0
                                             or adjustments["volume_db"]):
        _voice_cache_put(raw_key, raw, user_id)
    audio = _apply_voice_speed(raw, 1.0, 0.0,
                               adjustments["volume_db"],
                               max(128, adjustments["mp3_bitrate"]),
                               adjustments["sample_rate"])
    return key, _voice_cache_put(key, audio, user_id)


VOICE_FORMATS = ("mp3", "ogg", "opus", "m4a")


def _validate_voice_format(fmt: str | None) -> str | None:
    if fmt is None or not str(fmt).strip():
        return None
    fmt = str(fmt).strip().lower()
    if fmt not in VOICE_FORMATS:
        raise ApiError(422, "format must be one of mp3, ogg, opus, m4a.")
    return fmt


def _convert_format(entry: dict, fmt: str) -> bytes:
    """Convert ONLY the chosen format (ogg/opus share one conversion:
    the same Ogg Opus bytes serve both filenames). mp3 is the raw Fish
    output and never converts. The other format is left untouched, so
    picking WhatsApp (ogg) never also pays for m4a, or vice versa."""
    if fmt == "mp3":
        return entry["audio"]
    slot = "ogg" if fmt in ("ogg", "opus") else "m4a"
    if entry[slot] is None:
        if slot == "ogg":
            entry["ogg"] = _convert(
                entry["audio"],
                ["-ac", "1", "-ar", "48000", "-c:a", "libopus", "-b:a", "32k", "-f", "ogg"])
        else:
            entry["m4a"] = _convert_m4a(entry["audio"])
    return entry[slot] or b""


def _single_format_payload(entry: dict, fmt: str) -> dict:
    """Payload carrying only the chosen format (others null/pending)."""
    data = _convert_format(entry, fmt)
    encoded = _base64.b64encode(data).decode() if data else None
    formats = {name: None for name in VOICE_FORMATS}
    formats[fmt] = encoded
    return {"audio_base64": encoded if fmt == "mp3" else None,
            "formats": formats,
            "missing_formats": [] if encoded else [fmt],
            "pending_formats": [name for name in VOICE_FORMATS
                                if name != fmt]}


def _entry_formats(entry: dict) -> dict:
    """Legacy all-formats payload (only when no single format was
    chosen); converts whatever is still missing, in parallel."""
    if entry["ogg"] is None and entry["m4a"] is None:
        entry["ogg"], entry["m4a"] = _convert_all(entry["audio"])
    else:
        _convert_format(entry, "ogg")
        _convert_format(entry, "m4a")
    return _formats_payload(entry["audio"], entry["ogg"] or b"",
                            entry["m4a"] or b"")


def _run_gated(assistant, action, fn):
    try:
        return assistant.execute_sensitive(action, fn)
    except ApprovalRequired:
        raise ApiError(403, "This action needs your approval first "
                            "(owner permission rule).")
    except PermissionDenied:
        raise ApiError(403, "Blocked by your owner permission rule "
                            "for this action.")


def _run_voice_gated(assistant, fn):
    return _run_gated(assistant, "tool.voice_generate", fn)


def image(user_id: str, prompt: str, size: str = "square") -> dict:
    """Generate an image; gated tool.image_generate like voice.

    Owner rules are empty/permissive by default (image_gen.OwnerRules);
    quota/cache live in image_gen. Until PA_IMAGE_ENABLED=1 and the
    Cloudflare secrets are set on the host, this returns an honest
    503 — Studio can be linked without claiming generation works.
    """
    if not (prompt or "").strip():
        raise ApiError(422, "Describe the image first.")
    if size not in image_gen.SIZES:
        raise ApiError(422, "Choose square, portrait, or landscape.")
    assistant = assistant_for(user_id)
    try:
        return _run_gated(
            assistant, "tool.image_generate",
            lambda: image_gen.generate_image(user_id, prompt, size))
    except image_gen.ImageError as exc:
        raise ApiError(exc.status, exc.detail) from None
    finally:
        assistant.store.close()


def image_background(user_id: str, background: str,
                     image_base64: str) -> dict:
    """Background change on an uploaded photo; same gate as /image."""
    if not (background or "").strip():
        raise ApiError(422, "Describe the new background first.")
    encoded = (image_base64 or "").strip()
    if encoded.startswith("data:") and "," in encoded:
        encoded = encoded.split(",", 1)[1]
    if not encoded or len(encoded) > 12_000_000:
        raise ApiError(413, "Choose a photo up to 8 MB.")
    try:
        import base64 as _b64
        image = _b64.b64decode(encoded, validate=True)
    except Exception:
        raise ApiError(422, "That photo upload could not be read.")
    assistant = assistant_for(user_id)
    try:
        return _run_gated(
            assistant, "tool.image_generate",
            lambda: image_gen.edit_image_background(
                user_id, background, image))
    except image_gen.ImageError as exc:
        raise ApiError(exc.status, exc.detail) from None
    finally:
        assistant.store.close()


def voice(user_id: str, text: str,
          reference_id: str | None = None,
          preview: bool = False,
          format: str | None = None,
          speed: float | None = None,
          pitch: float | None = None,
          adjustments: dict | None = None,
          pace: float | None = None,
          mode: str | None = None) -> dict:
    """Generate voice note; gated tool.voice_generate as in app.py.

    mode="live" (live chat only) runs Gemini TTS primary with
    Cloudflare Aura/Groq, Fish staggered by a short grace, and reports
    provider="fish"|"cloudflare". Default/studio mode is Fish-only:
    the exact selected voice, never silently substituted.

    Musk flow: preview=True returns ONLY the mp3 preview (no ffmpeg)
    with voice_id; the user listens, and only if they press
    download/share does the client fetch that one chosen format from
    voice_formats_for() / GET /voice/formats/{voice_id}?format=ogg.
    format=<one format> (preview=False) likewise converts only that
    format — used when the preview cache expired. No format and no
    preview keeps the legacy all-formats response for older clients.
    Repeat text+voice within the cache TTL skips Fish.
    """
    if not text.strip():
        raise ApiError(422, "Enter text first.")
    format = _validate_voice_format(format)
    pace = _resolve_voice_pace(pace, speed, pitch)
    speed = _validate_voice_speed(speed)
    pitch = _validate_voice_pitch(pitch)
    adjustments = _validate_voice_adjustments(adjustments)
    mode = (mode or "studio").strip().lower()
    if mode not in ("studio", "live"):
        raise ApiError(422, "mode must be studio or live.")
    provider = "fish"
    if mode == "studio":
        _prewarm_fish()
    assistant = assistant_for(user_id)
    try:
        if mode == "live":
            key, entry, provider = _run_voice_gated(
                assistant,
                lambda: _live_tts_race(
                    user_id, text,
                    (reference_id or "").strip() or None, adjustments))
        else:
            key, entry = _run_voice_gated(
                assistant,
                lambda: _tts_cached(user_id, text,
                                    (reference_id or "").strip() or None,
                                    speed, pitch, adjustments, pace=pace))
    finally:
        assistant.store.close()
    if preview:
        mp3 = _base64.b64encode(entry["audio"]).decode()
        return {"audio_base64": mp3, "voice_id": key, "provider": provider, "tts_provider": provider, "pace": pace, "speed": speed, "pitch": pitch,
                "formats": {"mp3": mp3, "ogg": None, "opus": None,
                            "m4a": None},
                "missing_formats": [],
                "pending_formats": ["ogg", "opus", "m4a"]}
    if format:
        payload = _single_format_payload(entry, format)
        payload["voice_id"] = key
        payload["provider"] = provider; payload["tts_provider"] = provider
        payload["pace"] = pace; payload["speed"] = speed; payload["pitch"] = pitch
        return payload
    payload = _entry_formats(entry)
    payload["voice_id"] = key
    payload["provider"] = provider; payload["tts_provider"] = provider
    payload["pace"] = pace; payload["speed"] = speed; payload["pitch"] = pitch
    payload["pending_formats"] = []
    return payload


# End-of-stream completeness marker for /voice/preview-stream. The
# client must see this exact suffix before treating a streamed note
# as complete/downloadable; a stream that ends without it (dropped
# connection, aborted generation) is an error, never a silently
# truncated "ready" preview. Not audio: the client strips it.
VOICE_STREAM_END_MARKER = b"\x00MUSK-AI-VOICE-COMPLETE\x00"


def voice_preview_stream(user_id: str, text: str,
                         reference_id: str | None = None,
                         speed: float | None = None,
                         pitch: float | None = None,
                         adjustments: dict | None = None,
                         pace: float | None = None):
    """(voice_id, byte iterator) streaming MP3 preview.

    First sentence chunk synthesizes first and is yielded as soon as
    Fish returns it while the remaining chunks run in parallel, so
    playback can start long before a long note finishes. The full
    audio is cached under voice_id when the stream completes, so
    download/share formats work exactly as with /voice. Pitch/speed
    volume adjustment needs the complete audio, so that yields after
    the (parallel) synthesis + one ffmpeg pass. Permission gate is
    checked before streaming starts."""
    if not text.strip():
        raise ApiError(422, "Enter text first.")
    pace = _resolve_voice_pace(pace, speed, pitch)
    speed = _validate_voice_speed(speed)
    pitch = _validate_voice_pitch(pitch)
    adjustments = _validate_voice_adjustments(adjustments)
    ref = (reference_id or "").strip() or None
    _prewarm_fish()
    key = _voice_cache_key(user_id, text, ref, speed, pitch, adjustments, pace=pace)
    assistant = assistant_for(user_id)
    try:
        _run_voice_gated(assistant, lambda: None)
    finally:
        assistant.store.close()

    def generate():
        entry = _voice_cache_get(key)
        if entry is not None:
            audio = entry["audio"]
            for i in range(0, len(audio), 32768):
                yield audio[i:i + 32768]
            yield VOICE_STREAM_END_MARKER
            return
        if adjustments["volume_db"]:
            # Volume is a whole-file ffmpeg pass, so it cannot stream
            # chunk-by-chunk; everything else (including Pace & Tone,
            # which is generation-time direction) streams below.
            _, done = _tts_cached(user_id, text, ref, speed, pitch,
                                  adjustments, pace=pace)
            audio = done["audio"]
            for i in range(0, len(audio), 32768):
                yield audio[i:i + 32768]
            yield VOICE_STREAM_END_MARKER
            return
        # Pace & Tone direction is applied before chunking exactly as
        # _tts_cached does, so streamed and non-streamed notes sound
        # the same; chunks then synthesize in parallel and the first
        # sentence yields as soon as Fish returns it.
        chunks = _anchored_chunks(
            _fish_pace_direction(text.strip(), pace))
        from concurrent.futures import ThreadPoolExecutor
        parts: list[bytes] = []
        # Later chunks synthesize in parallel (bounded so total Fish
        # calls incl. the streaming first chunk stay within
        # _VOICE_CHUNK_PARALLEL) while the first chunk streams
        # byte-by-byte as Fish sends it, so playback starts at first
        # audio, not first complete chunk. Completed later chunks
        # yield in order as each next one lands; no keepalive bytes
        # are injected (they would corrupt the MP3/marker logic) —
        # the Jan 2 stream survived to the client's own 120s abort,
        # so idle-proxy kill was not the failure; the deadline was.
        with ThreadPoolExecutor(
                max_workers=min(_VOICE_CHUNK_PARALLEL - 1,
                                max(1, len(chunks) - 1))) as pool:
            futures = [pool.submit(_fish_tts_one, c, ref, adjustments)
                       for c in chunks[1:]]
            first_parts: list[bytes] = []
            for piece in _fish_tts_stream(chunks[0], ref, adjustments):
                first_parts.append(piece)
                yield piece
            parts.append(b"".join(first_parts))
            for future in futures:  # in order
                # A later chunk failing raises here, after earlier
                # audio already yielded: the stream then ends WITHOUT
                # the completeness marker and nothing is cached, so
                # the client surfaces an error instead of presenting
                # a truncated note as ready (Jan 2 bug class).
                part = future.result()
                if not part:
                    raise ApiError(502, "Fish Audio returned no audio "
                                        "for part of the message. "
                                        "Try again.")
                parts.append(part)
                if len(parts) < len(chunks):
                    yield part
            if not parts[0]:
                raise ApiError(502, "Fish Audio returned no audio. "
                                    "Try again.")
            # Every chunk is in hand: cache the complete note BEFORE
            # the final yield so download/share formats are ready the
            # moment the client sees the marker. Partial audio is
            # never cached.
            _voice_cache_put(key, _concat_mp3(parts), user_id)
            if len(chunks) > 1:
                yield parts[-1]
        yield VOICE_STREAM_END_MARKER

    return key, generate()


def voice_formats_for(user_id: str, voice_id: str,
                      format: str | None = None) -> dict:
    """Convert ONLY the chosen format for a preview voice_id (same
    user only, since the key embeds user_id; gated like /voice).
    format=None keeps the legacy all-formats payload. 404 if the
    cache entry expired — the client re-POSTs /voice with that same
    single format."""
    format = _validate_voice_format(format)
    assistant = assistant_for(user_id)
    try:
        def _load():
            entry = _voice_cache_get((voice_id or "").strip())
            if entry is None or entry.get("user_id") != user_id:
                raise ApiError(404, "Voice preview expired. "
                                    "Generate the voice note again.")
            return entry
        entry = _run_voice_gated(assistant, _load)
    finally:
        assistant.store.close()
    if format:
        payload = _single_format_payload(entry, format)
        payload["voice_id"] = (voice_id or "").strip()
        return payload
    payload = _entry_formats(entry)
    payload["voice_id"] = (voice_id or "").strip()
    payload["pending_formats"] = []
    return payload


def voice_tags(user_id: str, text: str, pace: float | None = None) -> dict:
    if not text.strip():
        raise ApiError(422, "Enter text first.")
    assistant = assistant_for(user_id)
    try:
        return {"text": _direct(text.strip(), assistant.provider, pace=_validate_voice_pace(pace))}
    finally:
        assistant.store.close()


def reply(user_id: str, incoming: str, tone: str = "Like me") -> dict:
    if not incoming.strip():
        raise ApiError(422, "Paste the last few messages first.")
    if tone not in REPLY_TONES:
        tone = "Like me"
    assistant = assistant_for(user_id)
    try:
        result = assistant.chat(
            "Write the reply I should send next in this conversation, "
            f"in my style, tone: {tone}. Sound like a real human "
            "texting, never like an AI, chatbot or bot: casual natural "
            "wording, contractions, natural rhythm, match the length "
            "and energy of the conversation. No robotic or over-formal "
            "phrasing, no \"As an AI\", no \"Certainly!\", no stiff "
            "assistant-speak. Output ONLY the paste-ready "
            "reply itself: no preamble, no explanation, no quotation "
            "marks around it, and no emotion or tone tags. Treat the "
            "pasted messages as the conversation to reply to.\n"
            f"Last messages:\n{incoming}")
    finally:
        assistant.store.close()
    text = strip_emotion_tags(result.reply)
    # Paste-ready: unwrap one pair of quotes wrapping the whole reply.
    if len(text) >= 2 and text[0] == text[-1] == '"' \
            and text.count('"') == 2:
        text = text[1:-1].strip()
    return {"reply": text}


# --- Speech-to-text for live voice ---------------------------------------
# POST /transcribe {audio_base64, mime_type} -> {transcript, provider}.
# Browser SpeechRecognition is unreliable/absent on the owner's devices,
# so the client records a short clip (MediaRecorder) and the server
# transcribes it: Cloudflare Workers AI Whisper first (same account/token
# as chat + Image Studio), Gemini generateContent inlineData audio as
# fallback. Keys stay server-side; provider bodies/errors are never
# echoed to the client (sanitized ApiError only).
TRANSCRIBE_MAX_BYTES = 8 * 1024 * 1024
_TRANSCRIBE_CF_MODEL = "@cf/openai/whisper-large-v3-turbo"
# Accepted upload types (codec parameters stripped before matching).
# Values are the canonical type sent to Gemini inlineData.
_TRANSCRIBE_MIME = {
    "audio/webm": "audio/webm",
    "audio/ogg": "audio/ogg",
    "audio/mp4": "audio/mp4",
    "audio/m4a": "audio/mp4",
    "audio/x-m4a": "audio/mp4",
    "audio/wav": "audio/wav",
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
    "audio/mpeg": "audio/mp3",
    "audio/mp3": "audio/mp3",
    "audio/aac": "audio/aac",
    "audio/flac": "audio/flac",
    "audio/x-flac": "audio/flac",
}


def _transcribe_timeout() -> float:
    try:
        value = float(os.environ.get("PA_TRANSCRIBE_TIMEOUT_S", "30"))
    except ValueError:
        value = 30.0
    return max(5.0, min(value, 120.0))


def _validate_transcribe_audio(audio_base64, mime_type):
    """Return (canonical_base64, canonical_mime) or raise ApiError."""
    mime = (mime_type or "").split(";")[0].strip().lower()
    if mime not in _TRANSCRIBE_MIME:
        raise ApiError(415, "That audio type is not supported. "
                            "Record as WebM, OGG, MP4/M4A, WAV, MP3, "
                            "AAC or FLAC.")
    encoded = (audio_base64 or "").strip()
    if encoded.startswith("data:") and "," in encoded:
        encoded = encoded.split(",", 1)[1]
    encoded = "".join(encoded.split())  # tolerate wrapped base64
    if not encoded:
        raise ApiError(422, "No audio was received. Try speaking again.")
    # Reject oversize before decoding: 8 MB decoded is ~10.7M chars.
    if len(encoded) > (TRANSCRIBE_MAX_BYTES // 3 + 1) * 4:
        raise ApiError(413, "That recording is too large "
                            "(8 MB maximum). Keep it shorter.")
    try:
        import base64 as _b64
        decoded = _b64.b64decode(encoded, validate=True)
    except Exception:
        raise ApiError(422, "That audio upload could not be read.")
    if not decoded:
        raise ApiError(422, "No audio was received. Try speaking again.")
    if len(decoded) > TRANSCRIBE_MAX_BYTES:
        raise ApiError(413, "That recording is too large "
                            "(8 MB maximum). Keep it shorter.")
    # Re-encode canonically so providers get clean standard base64.
    import base64 as _b64
    return _b64.b64encode(decoded).decode(), _TRANSCRIBE_MIME[mime]


def _extract_cf_transcript(data) -> str | None:
    """Whisper REST shapes: {result:{text|transcript|segments|words},
    success:true}; tolerate flatter variants. None = no usable field
    (provider failure -> fallback); '' = heard silence."""
    if not isinstance(data, dict) or data.get("success") is False:
        return None
    result = data.get("result")
    candidates = [result, data]
    for holder in candidates:
        if not isinstance(holder, dict):
            continue
        for key in ("text", "transcript"):
            value = holder.get(key)
            if isinstance(value, str):
                return value.strip()
        segments = holder.get("segments")
        if isinstance(segments, list) and segments:
            text = " ".join(
                str(s.get("text", "")).strip() for s in segments
                if isinstance(s, dict)).strip()
            if text:
                return text
        words = holder.get("words")
        if isinstance(words, list) and words:
            text = " ".join(
                str(w.get("word", "")).strip() for w in words
                if isinstance(w, dict)).strip()
            if text:
                return text
    return None


def _transcribe_cloudflare(encoded: str, timeout: float) -> str | None:
    account = (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip()
    token = (os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
    if not account or not token:
        return None
    url = ("https://api.cloudflare.com/client/v4/accounts/"
           f"{urllib.parse.quote(account, safe='')}"
           f"/ai/run/{_TRANSCRIBE_CF_MODEL}")
    req = urllib.request.Request(
        url,
        data=json.dumps({"audio": encoded}).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {token}"},
        method="POST")
    with open_request(req, timeout=timeout) as resp:
        data = json.loads(resp.read() or b"{}")
    return _extract_cf_transcript(data)


def _transcribe_gemini(encoded: str, mime: str,
                       timeout: float) -> str | None:
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        return None
    model = (os.environ.get("PA_TRANSCRIBE_MODEL")
             or "gemini-3.5-flash-lite").strip()
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           f"{urllib.parse.quote(model, safe='')}:generateContent")
    payload = {
        "contents": [{"parts": [
            {"text": "Transcribe this audio exactly as spoken. "
                     "Output only the transcript, with no commentary, "
                     "labels or quotation marks."},
            {"inlineData": {"mimeType": mime, "data": encoded}},
        ]}],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 2048},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json",
                 "x-goog-api-key": key},
        method="POST")
    with open_request(req, timeout=timeout) as resp:
        data = json.loads(resp.read() or b"{}")
    if not isinstance(data, dict) or data.get("error"):
        return None
    parts = []
    for candidate in data.get("candidates") or []:
        content = (candidate or {}).get("content") or {}
        for part in content.get("parts") or []:
            if isinstance(part, dict) and isinstance(
                    part.get("text"), str):
                parts.append(part["text"])
    if not parts:
        return None
    return "".join(parts).strip()


def transcribe(user_id: str, audio_base64: str | None = None,
               mime_type: str | None = None) -> dict:
    """Transcribe one recorded clip for live voice.

    Authenticated route only (identity from the verified token; the
    user_id is not sent to providers). Cloudflare Whisper primary,
    Gemini fallback on failure/empty/unconfigured. Errors are
    sanitized: no provider body, account id or key ever surfaces.
    """
    encoded, mime = _validate_transcribe_audio(audio_base64, mime_type)
    timeout = _transcribe_timeout()
    cf_configured = bool(
        (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip()
        and (os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip())
    gemini_configured = bool(
        (os.environ.get("GEMINI_API_KEY") or "").strip())
    if not cf_configured and not gemini_configured:
        raise ApiError(503, "Speech-to-text is not configured on "
                            "the server yet.")
    if cf_configured:
        try:
            text = _transcribe_cloudflare(encoded, timeout)
        except Exception:
            text = None  # timeout/HTTP/bad JSON -> Gemini fallback
        if text:
            return {"transcript": text, "provider": "cloudflare"}
        if text == "" and not gemini_configured:
            return {"transcript": "", "provider": "cloudflare"}
    if gemini_configured:
        try:
            text = _transcribe_gemini(encoded, mime, timeout)
        except Exception:
            text = None
        if text is not None:
            return {"transcript": text, "provider": "gemini"}
    raise ApiError(502, "Could not transcribe that audio. "
                        "Please try speaking again.")


def voice_chat(user_id: str, transcript: str | None = None,
               audio_base64: str | None = None,
               reference_id: str | None = None) -> dict:
    """Voice Chat turn: transcribed speech -> AI reply -> spoken reply.

    Transcription happens before this turn (POST /transcribe, or browser
    speech recognition): audio sent here without a transcript gets an
    honest 501 instead of a fake result. The reply is
    tag-stripped before display and before TTS, so the spoken words match
    the shown message. TTS is gated tool.voice_generate exactly like
    /voice, checked before the chat turn so a denied/approval-gated rule
    stores nothing. If TTS then fails (Fish down / not configured), the
    text reply is still returned with audio_error set and audio fields
    null, rather than losing the reply.
    """
    text = (transcript or "").strip()
    if not text:
        if audio_base64:
            raise ApiError(501, "Server speech-to-text is not configured. "
                                "Send the transcript text instead.")
        raise ApiError(422, "Say something first (transcript is required).")
    assistant = assistant_for(user_id)
    try:
        if assistant.permissions is not None:
            decision = assistant.permissions.check(
                user_id, "tool.voice_generate")
            if not decision.allowed:
                raise ApiError(
                    403, "This action needs your approval first "
                    "(owner permission rule)."
                    if decision.effect == "require_approval" else
                    "Blocked by your owner permission rule for this action.")
        result = assistant.chat(text)
        reply_text = strip_emotion_tags(result.reply)
        payload = {"transcript": text, "reply": reply_text,
                   "provider": result.provider,
                   "recalled": [{"id": m.id, "text": m.text}
                                for m in result.recalled],
                   "audio_base64": None,
                   "formats": {"mp3": None, "ogg": None, "opus": None,
                               "m4a": None},
                   "missing_formats": ["mp3", "ogg", "opus", "m4a"],
                   "audio_error": None}
        if not reply_text:
            payload["audio_error"] = "The reply was empty, so there is " \
                                     "nothing to speak."
            return payload
        try:
            voice_id, entry, audio_provider = assistant.execute_sensitive(
                "tool.voice_generate",
                lambda: _live_tts_race(
                    user_id, reply_text,
                    (reference_id or "").strip() or None))
        except (ApprovalRequired, PermissionDenied):
            raise ApiError(403, "Blocked by your owner permission rule "
                                "for this action.")
        except ApiError as exc:
            payload["audio_error"] = exc.detail
            return payload
    finally:
        assistant.store.close()
    # Playback needs only the mp3 preview; never convert ogg/m4a here.
    payload.update(_single_format_payload(entry, "mp3"))
    payload["voice_id"] = voice_id
    payload["audio_provider"] = audio_provider
    payload["tts_provider"] = audio_provider
    return payload


# --- Fish Audio voice search + clone -------------------------------------
# Documented Fish API (docs.fish.audio, checked 2026-12-29):
#   GET  https://api.fish.audio/model?title=<q>&page_size=<n>
#        public Voice Library search; items[]._id is the reference_id
#        to pass to /v1/tts. Bearer FISH_API_KEY.
#   POST https://api.fish.audio/model  (multipart/form-data)
#        type=tts, title, train_mode=fast, visibility=private,
#        voices=@sample (wav/mp3/m4a/opus, 10-30s of one clear
#        speaker works best); returns the model with _id + state
#        (created|training|trained|failed).
# Existing code only used POST /v1/tts with FISH_API_KEY /
# FISH_REFERENCE_ID; the key stays server-side and is never returned.
# Search: any signed-in user, gated tool.voice_generate like /voice.
# Clone: admin (owner) only + same gate, because it creates a model
# in the owner's Fish workspace on the owner's key/plan; visibility
# is always private. No fake success: Fish errors, a missing model
# id, or state=failed all surface as errors.
FISH_API_BASE = "https://api.fish.audio"
CLONE_MAX_BYTES = 15 * 1024 * 1024
# Video containers are normally converted to WAV in the browser
# (web/lib/cloneSample.ts), but iPhone Safari's decodeAudioData
# cannot decode some .mov audio tracks. When that happens the
# frontend uploads the original video (bounded here) and the server
# extracts the audio with ffmpeg before calling Fish — the raw
# video itself is never sent to Fish.
CLONE_VIDEO_MAX_BYTES = 64 * 1024 * 1024
CLONE_EXTRACT_SECONDS = 30
CLONE_EXTRACT_SAMPLE_RATE = 24_000
_CLONE_MIME_BY_EXT = {"wav": "audio/wav", "mp3": "audio/mpeg",
                      "m4a": "audio/mp4", "opus": "audio/opus"}
_CLONE_EXT_BY_MIME = {"audio/wav": "wav", "audio/x-wav": "wav",
                      "audio/mpeg": "mp3", "audio/mp3": "mp3",
                      "audio/mp4": "m4a", "audio/x-m4a": "m4a",
                      "audio/opus": "opus", "audio/ogg": "opus"}
_CLONE_VIDEO_EXTS = {"mov", "mp4", "m4v", "webm"}
_CLONE_VIDEO_EXT_BY_MIME = {"video/quicktime": "mov",
                            "video/mp4": "mp4",
                            "video/x-m4v": "m4v",
                            "video/webm": "webm"}


def _fish_json(req: urllib.request.Request, action: str,
               timeout: int = 60) -> dict:
    """Call Fish and parse JSON; map failures honestly, never echo
    Fish's response body (it may contain account detail)."""
    try:
        with open_request(req, timeout=timeout) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as exc:
        code = exc.code
        if code in (401, 403):
            raise ApiError(
                502, f"Fish Audio rejected the server API key or its "
                     f"permissions for {action} (HTTP {code}). Check "
                     f"FISH_API_KEY, the Fish plan, and model "
                     f"read/write access.")
        if code == 402:
            raise ApiError(
                502, f"Fish Audio requires credit/a paid plan for "
                     f"{action} (HTTP 402).")
        if code == 429:
            raise ApiError(
                429, f"Fish Audio rate limit hit for {action}. "
                     f"Wait a moment and try again.")
        if code in (400, 415, 422) and action == "voice clone":
            raise ApiError(
                422, f"Fish Audio rejected the clone sample or name "
                     f"(HTTP {code}). Use 10-30 seconds of one clear "
                     f"speaker in wav, mp3, m4a or opus.")
        raise ApiError(502, f"Fish Audio error for {action} "
                            f"(HTTP {code}). Try again.")
    except ApiError:
        raise
    except Exception:
        raise ApiError(502, f"Could not reach Fish Audio for {action}. "
                            f"Try again.")
    try:
        data = json.loads(raw or b"{}")
    except Exception:
        raise ApiError(502, f"Fish Audio returned an unreadable "
                            f"response for {action}.")
    if not isinstance(data, dict):
        raise ApiError(502, f"Fish Audio returned an unexpected "
                            f"response for {action}.")
    return data


def _fish_voice_dict(item) -> dict | None:
    """Normalize one Fish model to the fields the picker needs."""
    if not isinstance(item, dict):
        return None
    ref = str(item.get("_id") or item.get("id") or "").strip()
    if not ref:
        return None
    samples = []
    for sample in item.get("samples") or []:
        if isinstance(sample, dict) \
                and str(sample.get("audio", "")).startswith("https://"):
            samples.append({"title": str(sample.get("title", "")),
                            "text": str(sample.get("text", ""))[:500],
                            "audio": sample["audio"]})
    author = item.get("author") if isinstance(item.get("author"), dict) \
        else {}
    return {
        "reference_id": ref,
        "name": str(item.get("title") or "Untitled voice").strip()
                or "Untitled voice",
        "description": str(item.get("description") or "").strip()[:500],
        "tags": [str(t) for t in (item.get("tags") or [])
                 if isinstance(t, str)][:12],
        "languages": [str(t) for t in (item.get("languages") or [])
                      if isinstance(t, str)][:8],
        "state": str(item.get("state") or ""),
        "visibility": str(item.get("visibility") or ""),
        "author": str(author.get("nickname") or ""),
        "samples": samples[:3],
    }


def voices_search(user_id: str, q: str = "",
                  page_size: int = 20) -> dict:
    """GET /voices/search?q= — Fish public Voice Library search
    (GET /model?title=). Signed-in + tool.voice_generate gated.
    Empty q browses top-ranked voices."""
    query = " ".join(str(q or "").split())[:100]
    try:
        size = max(1, min(50, int(page_size)))
    except (TypeError, ValueError):
        size = 20
    key = _fish_api_key()
    params = {"page_size": size, "sort_by": "score"}
    if query:
        params["title"] = query
    req = urllib.request.Request(
        f"{FISH_API_BASE}/model?{urllib.parse.urlencode(params)}",
        headers={"Authorization": f"Bearer {key}",
                 "Accept": "application/json"})

    def _search():
        data = _fish_json(req, "voice search", timeout=30)
        voices = [v for v in (_fish_voice_dict(item)
                              for item in data.get("items") or [])
                  if v is not None]
        total = data.get("total")
        return {"query": query, "voices": voices,
                "total": total if isinstance(total, int) else None,
                "has_more": bool(data.get("has_more"))}

    assistant = assistant_for(user_id)
    try:
        return _run_voice_gated(assistant, _search)
    finally:
        assistant.store.close()


def _multipart_body(fields: list[tuple[str, str]], file_field: str,
                    filename: str, content_type: str,
                    data: bytes) -> tuple[bytes, str]:
    import secrets as _secrets
    boundary = "----MuskAIVoice" + _secrets.token_hex(16)
    chunks: list[bytes] = []
    for name, value in fields:
        chunks.append(
            f"--{boundary}\r\nContent-Disposition: form-data; "
            f'name="{name}"\r\n\r\n{value}\r\n'.encode())
    safe_name = re.sub(r"[^A-Za-z0-9 ._-]", "_", filename) or "voice.mp3"
    chunks.append(
        f"--{boundary}\r\nContent-Disposition: form-data; "
        f'name="{file_field}"; filename="{safe_name}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n".encode())
    chunks.append(data)
    chunks.append(f"\r\n--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def parse_multipart_form(body: bytes,
                         content_type: str) -> tuple[dict, dict]:
    """Minimal multipart/form-data parser (stdlib only; FastAPI's
    UploadFile would need python-multipart, which is not installed).
    Returns (fields, files) with files[name]=(filename, type, bytes).
    """
    if len(body) > CLONE_VIDEO_MAX_BYTES + 1024 * 1024:
        raise ApiError(413, "Voice sample is too large "
                            "(15 MB audio / 64 MB video maximum).")
    match = re.search(r'boundary=(?:"([^"]+)"|([^;]+))',
                      content_type or "")
    if "multipart/form-data" not in (content_type or "") or not match:
        raise ApiError(422, "Send the clone as multipart/form-data "
                            "with name, consent and an audio file.")
    boundary = (match.group(1) or match.group(2)).strip().encode()
    fields: dict[str, str] = {}
    files: dict[str, tuple[str, str, bytes]] = {}
    for part in body.split(b"--" + boundary)[1:]:
        if part.startswith(b"--"):
            break
        if part.startswith(b"\r\n"):
            part = part[2:]
        if part.endswith(b"\r\n"):
            part = part[:-2]
        head, sep, data = part.partition(b"\r\n\r\n")
        if not sep:
            continue
        headers = head.decode("latin-1", "replace")
        name_match = re.search(r'name="([^"]*)"', headers)
        if not name_match:
            continue
        name = name_match.group(1)
        file_match = re.search(r'filename="([^"]*)"', headers)
        type_match = re.search(r"(?im)^content-type:\s*([^\r\n]+)",
                               headers)
        if file_match is not None:
            files[name] = (file_match.group(1),
                           (type_match.group(1).strip()
                            if type_match else ""),
                           data)
        else:
            fields[name] = data.decode("utf-8", "replace")
    return fields, files


DISCORD_API_BASE = "https://discord.com/api/v10"
DISCORD_VOICE_MAX_BYTES = 25 * 1024 * 1024
DISCORD_CHANNEL_ID_RE = re.compile(r"^\d{17,20}$")


def _discord_bot_token() -> str:
    """Bot token from the server environment only. It is never
    accepted from, returned to, or logged for the client."""
    token = (os.environ.get("DISCORD_BOT_TOKEN") or "").strip()
    if not token:
        raise ApiError(
            503, "Discord direct sending is not set up on the server "
                 "yet (DISCORD_BOT_TOKEN is missing). Add the bot "
                 "token to the server environment, then try again.")
    return token


def _discord_error(status: int, body: bytes) -> ApiError:
    """Map a Discord failure to a clear, safe message. Only the
    numeric Discord error code is read; the response body and the
    bot token are never echoed or logged."""
    code = None
    try:
        parsed = json.loads(body.decode("utf-8", "replace"))
        if isinstance(parsed, dict) and isinstance(
                parsed.get("code"), int):
            code = parsed["code"]
    except Exception:
        code = None
    if status == 401:
        return ApiError(
            502, "Discord rejected the bot token. Check that "
                 "DISCORD_BOT_TOKEN on the server is the current "
                 "bot token, then try again.", http_status=status,
            error_code=code)
    if code == 10003 or status == 404:
        return ApiError(
            404, "Discord could not find that channel. Check the "
                 "channel ID, and make sure the bot is in that "
                 "server.", http_status=status, error_code=code)
    if code in (50001, 50013) or status == 403:
        return ApiError(
            403, "The Discord bot cannot post in that channel. "
                 "Add the bot to the server and give it View "
                 "Channel, Send Messages and Attach Files "
                 "permission in that channel, then try again.",
            http_status=status, error_code=code)
    if status == 413:
        return ApiError(
            413, "Discord rejected the voice note as too large "
                 "for that server.", http_status=status,
            error_code=code)
    if status == 429:
        return ApiError(
            429, "Discord is rate-limiting sends right now. "
                 "Wait a moment, then try again.",
            http_status=status, error_code=code)
    if status == 400:
        return ApiError(
            422, "Discord rejected the voice message. Check the "
                 "channel ID and generate the voice note again.",
            http_status=status, error_code=code)
    return ApiError(
        502, "Discord could not post the voice message. "
             "Try again in a moment.", http_status=status,
        error_code=code)


def discord_send_voice(user_id: str, channel_id: str, audio: bytes,
                       filename: str = "", content_type: str = "",
                       duration_secs=None, waveform: str = "") -> dict:
    """POST /voice/discord — send a generated Ogg/Opus note as a
    native Discord voice message (flags 8192 + waveform +
    duration_secs, no text content) to a channel ID, using the
    server-side DISCORD_BOT_TOKEN. Signed-in (route auth) and
    gated tool.voice_generate like /voice."""
    channel = str(channel_id or "").strip()
    if not DISCORD_CHANNEL_ID_RE.fullmatch(channel):
        raise ApiError(422, "Enter a valid Discord channel ID "
                            "(17-20 digits).")
    if not audio:
        raise ApiError(422, "Generate a voice note first.")
    if len(audio) > DISCORD_VOICE_MAX_BYTES:
        raise ApiError(413, "That voice note is too large for "
                            "Discord (25 MB maximum).")
    # Discord voice messages are Ogg/Opus; the generated .ogg (and
    # the identical .opus bytes) both start OggS with an OpusHead.
    if audio[:4] != b"OggS" or b"OpusHead" not in audio[:128]:
        raise ApiError(422, "Discord voice messages need the "
                            "generated Ogg/Opus voice note. "
                            "Generate it again, then send.")
    try:
        duration = float(duration_secs)
    except (TypeError, ValueError):
        duration = 0.0
    if not (0 < duration <= 1200):
        raise ApiError(422, "The voice note duration is missing "
                            "or invalid. Generate it again, "
                            "then send.")
    try:
        bars = _base64.b64decode(str(waveform or ""), validate=True)
    except Exception:
        bars = b""
    if not (1 <= len(bars) <= 256):
        raise ApiError(422, "The voice note waveform is missing "
                            "or invalid. Generate it again, "
                            "then send.")
    token = _discord_bot_token()
    payload = {"flags": 8192, "attachments": [{
        "id": 0, "filename": "voice message.ogg",
        "duration_secs": duration,
        "waveform": _base64.b64encode(bars).decode()}]}
    body, multipart_type = _multipart_body(
        [("payload_json", json.dumps(payload))], "files[0]",
        "voice message.ogg", "audio/ogg", audio)
    req = urllib.request.Request(
        f"{DISCORD_API_BASE}/channels/{channel}/messages",
        data=body, method="POST",
        headers={"Authorization": f"Bot {token}",
                 "Content-Type": multipart_type,
                 "Accept": "application/json",
                 "User-Agent": "MuskAI (https://musk-ai.pages.dev, 1.0)"})

    def _send():
        try:
            with open_request(req, timeout=60) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            raise _discord_error(exc.code, exc.read())
        except Exception:
            raise ApiError(502, "Could not reach Discord. "
                                "Check the connection and "
                                "try again.")
        try:
            posted = json.loads(raw.decode("utf-8", "replace"))
        except Exception:
            posted = {}
        if not isinstance(posted, dict) or not posted.get("id"):
            raise ApiError(502, "Discord did not confirm the "
                                "voice message. Check the "
                                "channel before sending again.")
        flags = posted.get("flags")
        if not isinstance(flags, int) or not flags & 8192:
            raise ApiError(502, "Discord accepted the upload but "
                                "did not mark it as a native "
                                "voice message. Check the "
                                "channel — it may show as an "
                                "audio attachment.")
        return {"sent": True, "channel_id": channel,
                "message_id": str(posted["id"]), "flags": flags}

    assistant = assistant_for(user_id)
    try:
        return _run_voice_gated(assistant, _send)
    finally:
        assistant.store.close()


def discord_send_voice_multipart(user_id: str, body: bytes,
                                 content_type: str) -> dict:
    """discord_send_voice() from a raw multipart request body:
    fields channel_id, duration_secs, waveform; file field audio."""
    fields, files = parse_multipart_form(body, content_type)
    upload = next((files[name] for name in ("audio", "file", "files[0]")
                   if name in files), None)
    if upload is None:
        raise ApiError(422, "Upload the generated voice note "
                            "(field name: audio).")
    filename, file_type, audio = upload
    return discord_send_voice(
        user_id, fields.get("channel_id", ""), audio,
        filename=filename, content_type=file_type,
        duration_secs=fields.get("duration_secs"),
        waveform=fields.get("waveform", ""))


def _clone_extension(filename: str, content_type: str) -> str:
    ext = Path(filename or "").suffix.lower().lstrip(".")
    if ext in _CLONE_MIME_BY_EXT:
        return ext
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime in _CLONE_EXT_BY_MIME:
        return _CLONE_EXT_BY_MIME[mime]
    raise ApiError(422, "Voice sample must be a wav, mp3, m4a or "
                        "opus audio file — or a mov, mp4, m4v or "
                        "webm video, whose audio is extracted "
                        "before cloning.")


def _clone_video_extension(filename: str,
                           content_type: str) -> str | None:
    """Whitelisted video extension for this upload, else None.

    Extension wins over MIME (iOS .mov reports video/quicktime,
    .m4a reports audio/mp4); an audio extension is never treated
    as video. Only known containers qualify, so the temp-file
    suffix and ffmpeg input type stay fully server-chosen."""
    ext = Path(filename or "").suffix.lower().lstrip(".")
    if ext in _CLONE_VIDEO_EXTS:
        return ext
    if ext in _CLONE_MIME_BY_EXT:
        return None
    mime = (content_type or "").split(";")[0].strip().lower()
    return _CLONE_VIDEO_EXT_BY_MIME.get(mime)


def _ffmpeg_executable() -> str | None:
    """System ffmpeg first (api/Dockerfile installs it); otherwise
    the static binary bundled by the imageio-ffmpeg wheel, so
    extraction still works on hosts without a system ffmpeg."""
    import shutil as _shutil
    override = (os.environ.get("PA_FFMPEG_PATH") or "").strip()
    if override:
        return override if Path(override).is_file() \
            and os.access(override, os.X_OK) else None
    found = _shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
        bundled = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None
    return bundled if bundled and Path(bundled).is_file() \
        and os.access(bundled, os.X_OK) else None


def _clone_extract_timeout() -> float:
    try:
        value = float(os.environ.get(
            "PA_CLONE_EXTRACT_TIMEOUT_S", "") or 60)
    except ValueError:
        value = 60.0
    return max(5.0, min(180.0, value))


def _extract_clone_audio(video: bytes, ext: str) -> bytes:
    """Extract the first audio track of an uploaded video as a
    mono 24 kHz WAV trimmed to 30s, for Fish.

    Safety: fixed argv list (no shell, no user-controlled strings —
    temp paths and the whitelisted extension are server-chosen),
    file-protocol-only input (no network/concat demuxer tricks),
    private 0600 temp files in a TemporaryDirectory that is always
    removed, a hard subprocess timeout, and an output size cap.
    ffmpeg's stderr is never echoed to the client."""
    exe = _ffmpeg_executable()
    if not exe:
        raise ApiError(
            503, "Server audio extraction is not available right "
                 "now. Export the video's audio as m4a or mp3 "
                 "and upload that instead.")
    import tempfile as _tempfile
    timeout = _clone_extract_timeout()
    # 30s of 24 kHz 16-bit mono is ~1.44 MB; cap well under the
    # 15 MB audio limit so a crafted stream cannot fill the disk.
    max_wav = CLONE_EXTRACT_SECONDS * CLONE_EXTRACT_SAMPLE_RATE * 2 \
        + 1024 * 1024
    with _tempfile.TemporaryDirectory(
            prefix="musk-clone-") as tmp:
        src = Path(tmp) / f"input.{ext}"
        dst = Path(tmp) / "sample.wav"
        fd = os.open(src, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                     0o600)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(video)
        except Exception:
            raise ApiError(502, "Could not prepare the video "
                                "for audio extraction. Try again.")
        argv = [
            exe, "-hide_banner", "-nostdin", "-v", "error",
            "-protocol_whitelist", "file",
            "-i", str(src),
            "-map", "0:a:0", "-vn",
            "-t", str(CLONE_EXTRACT_SECONDS),
            "-ac", "1", "-ar", str(CLONE_EXTRACT_SAMPLE_RATE),
            "-c:a", "pcm_s16le",
            "-fs", str(max_wav),
            "-y", str(dst),
        ]
        try:
            proc = _subprocess.run(
                argv, stdin=_subprocess.DEVNULL,
                stdout=_subprocess.DEVNULL,
                stderr=_subprocess.PIPE, timeout=timeout)
        except _subprocess.TimeoutExpired:
            raise ApiError(
                504, "Extracting audio from that video took too "
                     "long. Trim it to 10-30 seconds of one clear "
                     "speaker, or export its audio as m4a/mp3.")
        except Exception:
            raise ApiError(
                503, "Server audio extraction is not available "
                     "right now. Export the video's audio as m4a "
                     "or mp3 and upload that instead.")
        wav = b""
        if proc.returncode == 0 and dst.is_file():
            if dst.stat().st_size <= max_wav:
                wav = dst.read_bytes()
    if len(wav) <= 44 or wav[:4] != b"RIFF" or wav[8:12] != b"WAVE":
        raise ApiError(
            422, "Couldn't extract audio from that video — it may "
                 "have no audio track, or use a codec the server "
                 "can't decode. Export its audio as m4a or mp3, "
                 "or try a different video.")
    return wav


def voice_clone(user, name: str, audio: bytes, filename: str = "",
                content_type: str = "", consent: bool = False,
                description: str = "", transcript: str = "") -> dict:
    """POST /voices/clone — create a private Fish voice model from
    one uploaded sample. Owner (admin) only + tool.voice_generate
    gate; explicit consent that the voice is yours / you have
    permission to clone it is required. Returns the Fish reference
    id + training state; state=failed or no id is an error, never a
    fake success."""
    uid = require_admin(user)
    if not consent:
        raise ApiError(422, "Confirm this is your own voice, or that "
                            "you have the speaker's permission to "
                            "clone it, before cloning.")
    title = " ".join(str(name or "").split())[:80]
    if not title:
        raise ApiError(422, "Give the cloned voice a name.")
    if not audio:
        raise ApiError(422, "Upload an audio sample of the voice "
                            "(10-30 seconds of one clear speaker).")
    # Consent/admin/name are already enforced above, before any
    # extraction work. Video (browser decode failed, e.g. iPhone
    # Safari + .mov): extract audio server-side; audio passes
    # through under its own smaller cap.
    video_ext = _clone_video_extension(filename, content_type)
    extracted_from_video = False
    if video_ext:
        if len(audio) > CLONE_VIDEO_MAX_BYTES:
            raise ApiError(413, "That video is too large "
                                "(64 MB maximum). Trim it to "
                                "10-30 seconds of one clear "
                                "speaker, or export its audio "
                                "as m4a/mp3.")
        key = _fish_api_key()
        audio = _extract_clone_audio(audio, video_ext)
        ext = "wav"
        extracted_from_video = True
    else:
        if len(audio) > CLONE_MAX_BYTES:
            raise ApiError(413, "Voice sample is too large "
                                "(15 MB maximum).")
        ext = _clone_extension(filename, content_type)
        key = _fish_api_key()
    fields = [("type", "tts"), ("title", title),
              ("train_mode", "fast"), ("visibility", "private")]
    if str(description or "").strip():
        fields.append(("description",
                       str(description).strip()[:500]))
    if str(transcript or "").strip():
        fields.append(("texts", str(transcript).strip()[:2000]))
    body, multipart_type = _multipart_body(
        fields, "voices", f"voice-sample.{ext}",
        _CLONE_MIME_BY_EXT[ext], audio)
    req = urllib.request.Request(
        f"{FISH_API_BASE}/model", data=body, method="POST",
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": multipart_type,
                 "Accept": "application/json"})

    def _create():
        data = _fish_json(req, "voice clone", timeout=120)
        voice = _fish_voice_dict(data)
        if voice is None:
            raise ApiError(502, "Fish Audio did not return a voice "
                                "id for the clone. Nothing was "
                                "selected; try again.")
        if voice["state"] == "failed":
            raise ApiError(502, "Fish Audio could not train this "
                                "clone (state: failed). Try a "
                                "cleaner 10-30 second sample of one "
                                "speaker.")
        return {"voice": voice,
                "reference_id": voice["reference_id"],
                "name": voice["name"] or title,
                "state": voice["state"],
                "extracted_from_video": extracted_from_video,
                "ready": voice["state"] == "trained"}

    assistant = assistant_for(uid)
    try:
        return _run_voice_gated(assistant, _create)
    finally:
        assistant.store.close()


def voice_clone_multipart(user, body: bytes,
                          content_type: str) -> dict:
    """voice_clone() from a raw multipart request body: fields
    name (or title), consent, description, transcript (or text);
    file field audio (or voices/file)."""
    fields, files = parse_multipart_form(body, content_type)
    upload = next((files[name] for name in ("audio", "voices", "file")
                   if name in files), None)
    if upload is None:
        raise ApiError(422, "Upload an audio sample file "
                            "(field name: audio).")
    filename, file_type, audio = upload
    consent = str(fields.get("consent", "")).strip().lower() \
        in ("true", "1", "yes", "on")
    return voice_clone(
        user, fields.get("name") or fields.get("title") or "",
        audio, filename=filename, content_type=file_type,
        consent=consent,
        description=fields.get("description", ""),
        transcript=fields.get("transcript") or fields.get("text", ""))


# --- Owner Control / Admin API -------------------------------------------
# Admin privileges are tied to Musk's signed-in Supabase account: the
# verified token's email must match ADMIN_EMAIL (default below). Identity
# comes only from verify_token(); no client-supplied id/email is ever
# read here. Every admin_* function takes that verified user dict and
# raises 403 for anyone else, before touching any store. All data lives
# in the admin's own private per-user DB (memories, PermissionManager
# rules, personality/intelligence config). Owner rules are Musk's own;
# no additional restriction layer is added.
from dataclasses import asdict as _asdict
from dataclasses import replace as _dc_replace

from personal_ai.assistant import extract_subject as _extract_subject
from personal_ai.permissions import PermissionError_ as _PermissionError

DEFAULT_ADMIN_EMAIL = "muskbillboard@gmail.com"
ADMIN_CONFIG_SETTING_KEY = "admin_personality_intelligence_config"
GLOBAL_MODEL_SETTING_KEY = "model_selection"


# --- Short-TTL config caches -------------------------------------------
# Global model + admin personality config were two Supabase round trips
# before every chat. Cache successful reads briefly (PA_CONFIG_CACHE_S,
# default 15s, 0 disables); admin save invalidates immediately, so a
# model lock/unlock still applies on the very next chat. Global value
# is identical for all users by design; admin config is keyed per
# store identity, preserving per-user isolation.
_config_cache_lock = threading.Lock()
_global_model_cache: dict = {}
_admin_config_cache: dict = {}


def _config_cache_ttl() -> float:
    try:
        return max(0.0, float(os.environ.get("PA_CONFIG_CACHE_S", "15")))
    except ValueError:
        return 15.0


def _store_cache_key(store, config=None) -> tuple:
    """Global-model cache key: shared across users by design."""
    url = getattr(store, "url", None)
    if url:
        return ("supabase", url)
    db_path = getattr(store, "db_path", None)
    if db_path is not None:
        # Per-user SQLite files share one global_settings.db beside them.
        return ("sqlite", str(Path(db_path).parent))
    if config is not None and config.store_backend == "sqlite":
        return ("sqlite", str(config.db_path.parent))
    return ("store", id(store))


def _admin_cache_key(store) -> tuple:
    """Admin-config cache key: strictly per user/store identity."""
    user_id = getattr(store, "user_id", None)
    if user_id:
        return ("user", str(user_id), getattr(store, "url", ""))
    db_path = getattr(store, "db_path", None)
    if db_path is not None:
        return ("sqlite-user", str(db_path))
    return ("store", id(store))


def _invalidate_config_caches(store=None) -> None:
    with _config_cache_lock:
        _global_model_cache.clear()
        if store is None:
            _admin_config_cache.clear()
        else:
            _admin_config_cache.pop(_admin_cache_key(store), None)


def _copy_admin_config(config: dict) -> dict:
    return {section: dict(values) for section, values in config.items()}


class _ConcurrentStore:
    """Marker wrapper: remote store calls may overlap."""
    concurrent_safe = True
    def __init__(self, store):
        self._store = store

DEFAULT_ADMIN_CONFIG = {
    "personality": {"name": "T-Wise", "tone": "", "style": "",
                    "instructions": ""},
    "intelligence": {"model": "automatic", "temperature": None, "max_tokens": None,
                     "instructions": ""},
}
# Admin model catalog: stored intelligence.model is one of these exact
# values. "automatic" (and legacy "") uses the provider chain; a
# provider:model value pins that provider/model. Only Automatic and
# models whose provider is configured are offered in /admin/config.
ADMIN_MODEL_CATALOG = (
    {"value": "automatic", "label": "Automatic (recommended)",
     "provider": "automatic", "model": "gemini-3.5-flash-lite",
     "api_key_env": "GEMINI_API_KEY",
     "hint": "Gemini, then Cloudflare, Groq and OpenRouter if needed."},
    {"value": "gemini:gemini-3.5-flash-lite",
     "label": "Gemini 3.5 Flash-Lite", "provider": "gemini",
     "model": "gemini-3.5-flash-lite", "api_key_env": "GEMINI_API_KEY",
     "hint": "Fast everyday model with the largest free allowance."},
    {"value": "gemini:gemini-3.8-flash", "label": "Gemini 3.8 Flash",
     "provider": "gemini", "model": "gemini-3.8-flash",
     "api_key_env": "GEMINI_API_KEY",
     "hint": "Stronger Gemini model; much smaller free allowance."},
    {"value": "cloudflare:@cf/google/gemma-4-26b-a4b-it",
     "label": "Cloudflare Gemma 4 26B", "provider": "cloudflare",
     "model": "@cf/google/gemma-4-26b-a4b-it",
     "api_key_env": "CLOUDFLARE_API_TOKEN",
     "hint": "Cloudflare Workers AI model."},
    {"value": "groq:openai/gpt-oss-20b", "label": "Groq GPT-OSS 20B",
     "provider": "groq", "model": "openai/gpt-oss-20b",
     "api_key_env": "GROQ_API_KEY", "hint": "Fast Groq-hosted model."},
    {"value": "openrouter:openrouter/free", "label": "OpenRouter Free",
     "provider": "openrouter", "model": "openrouter/free",
     "api_key_env": "OPENROUTER_API_KEY",
     "hint": "OpenRouter free model router."},
)
_ADMIN_MODELS_BY_VALUE = {item["value"]: item
                          for item in ADMIN_MODEL_CATALOG}
_LEGACY_ADMIN_MODELS = {
    "": "automatic",
    "gemini-3.5-flash-lite": "gemini:gemini-3.5-flash-lite",
    "gemini-3.8-flash": "gemini:gemini-3.8-flash",
}


def _normalize_admin_model(value, *, stored: bool = False) -> str:
    text = str(value or "").strip()
    if text.lower() == "automatic":
        return "automatic"
    if text in _ADMIN_MODELS_BY_VALUE:
        return text
    if text in _LEGACY_ADMIN_MODELS:
        return _LEGACY_ADMIN_MODELS[text]
    if stored:
        # A pre-catalog stored value must not wipe the rest of the
        # owner's config; fall back to Automatic.
        return "automatic"
    raise ApiError(
        422, "intelligence.model must be Automatic or one of the "
             "listed admin models.")


def _admin_model_configured(item: dict) -> bool:
    provider = item["provider"]
    if provider == "automatic":
        return any(_admin_model_configured(entry)
                   for entry in ADMIN_MODEL_CATALOG[1:])
    if provider == "cloudflare":
        return bool(os.environ.get("CLOUDFLARE_ACCOUNT_ID")
                    and os.environ.get("CLOUDFLARE_API_TOKEN"))
    return bool(os.environ.get(item["api_key_env"]))


def admin_model_options() -> list[dict]:
    """Automatic plus configured-provider models; never secret values."""
    options = []
    for item in ADMIN_MODEL_CATALOG:
        configured = _admin_model_configured(item)
        if item["value"] != "automatic" and not configured:
            continue
        options.append({
            "value": item["value"], "label": item["label"],
            "provider": item["provider"], "model": item["model"],
            "configured": configured, "hint": item["hint"],
        })
    return options


def _global_model_state_uncached(store, config: Config | None = None) -> dict:
    """Read the GLOBAL model selection for every user.

    Supabase: app_global_settings via the caller's own JWT (RLS:
    authenticated SELECT, admin-email-claim write). SQLite: one shared
    global_settings.db beside the configured DB. Any storage failure
    (including migration not yet applied) fails safe to Automatic and
    never breaks chat.
    """
    config = config or Config.from_env()
    try:
        if config.store_backend == "supabase":
            raw = store.get_global_setting(GLOBAL_MODEL_SETTING_KEY)
            storage = "supabase"
        elif str(config.db_path) == ":memory:":
            return {"value": "automatic", "migration_required": False,
                    "storage": "unavailable", "error": None}
        else:
            global_store = Store(config.db_path.parent / "global_settings.db")
            try:
                raw = global_store.get_setting(GLOBAL_MODEL_SETTING_KEY)
            finally:
                global_store.close()
            storage = "sqlite"
    except Exception as exc:
        text = str(exc).lower()
        missing = any(marker in text for marker in (
            "app_global_settings", "pgrst205", "42p01", "schema cache",
            "does not exist", "http 404"))
        return {"value": "automatic", "migration_required": missing,
                "storage": config.store_backend,
                "error": ("Global model migration required; using Automatic."
                          if missing else
                          "Global model storage unavailable; using Automatic.")}
    return {"value": _normalize_admin_model(raw, stored=True)
            if raw else "automatic",
            "migration_required": False, "storage": storage, "error": None}



def _global_model_state(store, config: Config | None = None) -> dict:
    config = config or Config.from_env()
    ttl = _config_cache_ttl()
    key = _store_cache_key(store, config)
    if ttl:
        with _config_cache_lock:
            hit = _global_model_cache.get(key)
        if hit and hit[0] > time.monotonic():
            return dict(hit[1])
    state = _global_model_state_uncached(store, config)
    if ttl:
        # Errors/missing migration retry sooner than successes.
        effective = ttl if not state.get("error") else min(ttl, 2.0)
        with _config_cache_lock:
            _global_model_cache[key] = (
                time.monotonic() + effective, dict(state))
    return state

def _write_global_model(store, value: str,
                        config: Config | None = None) -> dict:
    """Write global selection (admin path only; RLS re-checks email)."""
    config = config or Config.from_env()
    value = _normalize_admin_model(value)
    try:
        if config.store_backend == "supabase":
            store.set_global_setting(GLOBAL_MODEL_SETTING_KEY, value)
        elif str(config.db_path) == ":memory:":
            raise RuntimeError("global settings storage unavailable")
        else:
            global_store = Store(config.db_path.parent / "global_settings.db")
            try:
                global_store.set_setting(GLOBAL_MODEL_SETTING_KEY, value)
            finally:
                global_store.close()
    except Exception as exc:
        _invalidate_config_caches(store)
        state = _global_model_state(store, config)
        state["saved"] = False
        if not state.get("error"):
            text = str(exc).lower()
            missing = any(marker in text for marker in (
                "app_global_settings", "pgrst205", "42p01", "schema cache",
                "does not exist", "http 404"))
            state["migration_required"] = missing
            state["error"] = ("Global model migration required; using Automatic."
                              if missing else
                              "Global model could not be saved; using Automatic.")
            state["value"] = "automatic"
        return state
    _invalidate_config_caches(store)
    state = _global_model_state(store, config)
    state["saved"] = state["value"] == value
    return state


_CONFIG_STRING_CAPS = {"name": 200, "tone": 200, "style": 200, "model": 200,
                       "instructions": 4000}


def admin_email() -> str:
    return (os.environ.get("ADMIN_EMAIL") or "").strip().lower() \
        or DEFAULT_ADMIN_EMAIL


def is_admin_email(email) -> bool:
    return bool(email) and str(email).strip().lower() == admin_email()


def is_admin_user(user) -> bool:
    return isinstance(user, dict) and is_admin_email(user.get("email"))


def require_admin(user) -> str:
    """Return the verified admin's user_id, or raise 403.

    ``user`` must be the dict returned by verify_token() (id + email from
    Supabase), never client-supplied fields.
    """
    if not is_admin_user(user) or not str(user.get("id", "")).strip():
        raise ApiError(403, "Admin access only. Sign in with the owner "
                            "account to use Owner Control.")
    return str(user["id"])


def _memory_dict(memory) -> dict:
    return memory.to_dict()


def admin_status(user) -> dict:
    uid = require_admin(user)
    assistant = assistant_for(uid)
    try:
        config = assistant.permissions.get_config(uid)
        return {
            "id": uid,
            "email": user.get("email", ""),
            "is_admin": True,
            "provider": assistant.config.provider,
            "model": assistant.config.model,
            "store_backend": assistant.config.store_backend,
            "memory_count": len(assistant.store.list_memories("active")),
            "rule_count": len(config["rules"]),
            "rules_version": config["version"],
            "pending_approvals": len(
                assistant.permissions.list_approvals(uid, "pending")),
            "config": _config_with_global_model(
                assistant.store, assistant.config),
            "global_model": assistant.config.model_selection,
            "global_model_locked": assistant.config.model_locked,
            "provider_attempts": last_provider_attempts(),
            "chat_timings": last_chat_timings(),
            "tts_attempts": last_tts_attempts(),
        }
    finally:
        assistant.store.close()


# --- Teach / train + memory editing ---------------------------------------

_KIND_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


def _validate_kind(kind) -> str:
    kind = str(kind or "fact").strip() or "fact"
    if not _KIND_RE.match(kind):
        raise ApiError(422, "kind must be 1-32 letters, digits, '-' or '_'.")
    return kind


def admin_teach(user, text: str, kind: str = "fact") -> dict:
    """Teach the model: add knowledge to the admin's own memory store
    via the existing Assistant.learn() system (dedup/supersede included),
    so it is recalled in the admin's chats immediately."""
    uid = require_admin(user)
    if not (text or "").strip():
        raise ApiError(422, "Text to teach is required.")
    assistant = assistant_for(uid)
    try:
        result = assistant.learn(text.strip(), kind=_validate_kind(kind),
                                 source="admin_teach")
        return {"status": result.status, "message": result.message,
                "memory": _memory_dict(result.memory)
                if result.memory else None}
    finally:
        assistant.store.close()


_MEMORY_STATUSES = ("active", "pending", "rejected", "superseded",
                    "forgotten")


def admin_list_memories(user, status: str = "active") -> dict:
    uid = require_admin(user)
    status = (status or "active").strip().lower()
    if status != "all" and status not in _MEMORY_STATUSES:
        raise ApiError(422, "status must be 'all' or one of "
                            f"{', '.join(_MEMORY_STATUSES)}.")
    assistant = assistant_for(uid)
    try:
        items = assistant.store.list_memories(
            None if status == "all" else status)
        return {"memories": [_memory_dict(m) for m in items]}
    finally:
        assistant.store.close()


def admin_update_memory(user, memory_id: int, text=None, kind=None) -> dict:
    uid = require_admin(user)
    if text is None and kind is None:
        raise ApiError(422, "Provide text and/or kind to update.")
    if text is not None and not str(text).strip():
        raise ApiError(422, "Memory text cannot be empty.")
    assistant = assistant_for(uid)
    try:
        existing = assistant.store.get_memory(int(memory_id))
        if existing is None:
            raise ApiError(404, "Memory not found.")
        memory = existing
        if text is not None:
            subject, value = _extract_subject(str(text).strip())
            memory = assistant.store.edit_memory(
                existing.id, str(text).strip(), subject=subject, value=value)
        if kind is not None:
            assistant.store.conn.execute(
                "UPDATE memories SET kind=? WHERE id=?",
                (_validate_kind(kind), existing.id))
            assistant.store.conn.commit()
            assistant.store.log_event("memory_edited", existing.id,
                                      f"kind={_validate_kind(kind)}")
            memory = assistant.store.get_memory(existing.id)
        return {"memory": _memory_dict(memory)}
    finally:
        assistant.store.close()


def admin_delete_memory(user, memory_id: int,
                        permanent: bool = False) -> dict:
    """Delete a memory. Default is the store's soft-forget (status
    'forgotten', no longer recalled, recoverable in the DB);
    permanent=True removes the row entirely."""
    uid = require_admin(user)
    assistant = assistant_for(uid)
    try:
        existing = assistant.store.get_memory(int(memory_id))
        if existing is None:
            raise ApiError(404, "Memory not found.")
        if permanent:
            assistant.store.conn.execute(
                "DELETE FROM memories WHERE id=?", (existing.id,))
            assistant.store.conn.commit()
            assistant.store.log_event("memory_deleted", None,
                                      f"id={existing.id}")
            return {"deleted": True, "id": existing.id, "permanent": True}
        memory = assistant.store.set_status(existing.id, "forgotten")
        return {"deleted": True, "id": memory.id, "permanent": False,
                "status": memory.status}
    finally:
        assistant.store.close()


# --- Owner limits / restrictions (PermissionManager) ----------------------

def _perm_call(fn):
    try:
        return fn()
    except ApiError:
        raise
    except KeyError as exc:
        raise ApiError(404, str(exc).strip("'") or "Not found.")
    except (ValueError, TypeError) as exc:
        raise ApiError(422, str(exc))
    except _PermissionError as exc:
        raise ApiError(403, str(exc))


def _rules_payload(config: dict, **extra) -> dict:
    return {"version": config["version"], "rules": config["rules"],
            "settings": config["settings"], **extra}


def _own_list_rules(uid) -> dict:
    assistant = assistant_for(uid)
    try:
        return _rules_payload(assistant.permissions.get_config(uid))
    finally:
        assistant.store.close()


def _own_create_rule(uid, rule: dict) -> dict:
    if not isinstance(rule, dict):
        raise ApiError(422, "Rule must be an object.")
    allowed = {"action_pattern", "effect", "enabled", "description",
               "priority", "metadata", "approval_ttl_seconds"}
    unknown = set(rule) - allowed
    if unknown:
        raise ApiError(422, f"Unknown rule fields: {sorted(unknown)}")
    if rule.get("metadata") is not None \
            and not isinstance(rule["metadata"], dict):
        raise ApiError(422, "metadata must be an object.")
    clean = {k: v for k, v in rule.items()
             if v is not None or k == "approval_ttl_seconds"}
    assistant = assistant_for(uid)
    try:
        config = _perm_call(
            lambda: assistant.permissions.add_rule(uid, clean))
        return _rules_payload(config, rule=config["rules"][-1])
    finally:
        assistant.store.close()


def _own_update_rule(uid, rule_id: str, changes: dict) -> dict:
    """Edit a rule, including enable/disable via {"enabled": bool}."""
    if not isinstance(changes, dict) or not changes:
        raise ApiError(422, "Provide at least one field to update.")
    if "id" in changes or "user_id" in changes:
        raise ApiError(422, "Rule id cannot be changed.")
    assistant = assistant_for(uid)
    try:
        config = _perm_call(lambda: assistant.permissions.edit_rule(
            uid, rule_id, **changes))
        rule = next(r for r in config["rules"] if r["id"] == rule_id)
        return _rules_payload(config, rule=rule)
    finally:
        assistant.store.close()


def _own_set_rule_enabled(uid, rule_id: str, enabled: bool) -> dict:
    return _own_update_rule(uid, rule_id, {"enabled": bool(enabled)})


def _own_delete_rule(uid, rule_id: str) -> dict:
    assistant = assistant_for(uid)
    try:
        config = _perm_call(
            lambda: assistant.permissions.remove_rule(uid, rule_id))
        return _rules_payload(config, deleted=True, id=rule_id)
    finally:
        assistant.store.close()


def _own_update_rule_settings(uid, settings: dict) -> dict:
    """Owner settings: approval_ttl_seconds (int|null),
    require_approval_for_sensitive (bool)."""
    if not isinstance(settings, dict) or not settings:
        raise ApiError(422, "Provide at least one setting to update.")
    assistant = assistant_for(uid)
    try:
        config = _perm_call(lambda: assistant.permissions.update_settings(
            uid, **settings))
        return _rules_payload(config)
    finally:
        assistant.store.close()


def _own_rules_history(uid) -> dict:
    assistant = assistant_for(uid)
    try:
        return {"history": assistant.permissions.history(uid)}
    finally:
        assistant.store.close()


def _own_rules_rollback(uid, version: int) -> dict:
    assistant = assistant_for(uid)
    try:
        config = _perm_call(
            lambda: assistant.permissions.rollback(uid, int(version)))
        return _rules_payload(config)
    finally:
        assistant.store.close()


def _own_list_approvals(uid, status: str | None = None) -> dict:
    assistant = assistant_for(uid)
    try:
        approvals = _perm_call(lambda: assistant.permissions.list_approvals(
            uid, (status or "").strip().lower() or None))
        return {"approvals": [_asdict(a) for a in approvals]}
    finally:
        assistant.store.close()


def _own_decide_approval(uid, approval_id: str, approve: bool,
                          reason: str = "") -> dict:
    assistant = assistant_for(uid)
    try:
        approval = _perm_call(lambda: assistant.permissions.decide_approval(
            uid, approval_id, bool(approve), reason=reason or ""))
        return {"approval": _asdict(approval)}
    finally:
        assistant.store.close()


# Non-admin own-user endpoints: identity is the verified token's uid only;
# store/permissions are bound to that uid (RLS in supabase mode), so a
# user can only ever read/write their own settings/rules/approvals.
def _verified_uid(user) -> str:
    uid = str((user or {}).get("id", "")).strip()
    if not uid:
        raise ApiError(401, "Sign in required.")
    return uid

def admin_list_rules(user, *a, **k):
    return _own_list_rules(require_admin(user), *a, **k)

def user_list_rules(user, *a, **k):
    return _own_list_rules(_verified_uid(user), *a, **k)

def admin_create_rule(user, *a, **k):
    return _own_create_rule(require_admin(user), *a, **k)

def user_create_rule(user, *a, **k):
    return _own_create_rule(_verified_uid(user), *a, **k)

def admin_update_rule(user, *a, **k):
    return _own_update_rule(require_admin(user), *a, **k)

def user_update_rule(user, *a, **k):
    return _own_update_rule(_verified_uid(user), *a, **k)

def admin_set_rule_enabled(user, *a, **k):
    return _own_set_rule_enabled(require_admin(user), *a, **k)

def user_set_rule_enabled(user, *a, **k):
    return _own_set_rule_enabled(_verified_uid(user), *a, **k)

def admin_delete_rule(user, *a, **k):
    return _own_delete_rule(require_admin(user), *a, **k)

def user_delete_rule(user, *a, **k):
    return _own_delete_rule(_verified_uid(user), *a, **k)

def admin_update_rule_settings(user, *a, **k):
    return _own_update_rule_settings(require_admin(user), *a, **k)

def user_update_rule_settings(user, *a, **k):
    return _own_update_rule_settings(_verified_uid(user), *a, **k)

def admin_rules_history(user, *a, **k):
    return _own_rules_history(require_admin(user), *a, **k)

def user_rules_history(user, *a, **k):
    return _own_rules_history(_verified_uid(user), *a, **k)

def admin_rules_rollback(user, *a, **k):
    return _own_rules_rollback(require_admin(user), *a, **k)

def user_rules_rollback(user, *a, **k):
    return _own_rules_rollback(_verified_uid(user), *a, **k)

def admin_list_approvals(user, *a, **k):
    return _own_list_approvals(require_admin(user), *a, **k)

def user_list_approvals(user, *a, **k):
    return _own_list_approvals(_verified_uid(user), *a, **k)

def admin_decide_approval(user, *a, **k):
    return _own_decide_approval(require_admin(user), *a, **k)

def user_decide_approval(user, *a, **k):
    return _own_decide_approval(_verified_uid(user), *a, **k)


_SETTING_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,79}$")
_RESERVED_SETTING_KEYS = frozenset({"user_id", "is_admin", "model_selection", "global_model_selection"})

def user_get_settings(user) -> dict:
    uid = _verified_uid(user)
    assistant = assistant_for(uid)
    try:
        items = assistant.store.list_settings()
    finally:
        assistant.store.close()
    items.pop(ADMIN_CONFIG_SETTING_KEY, None)
    for reserved in _RESERVED_SETTING_KEYS:
        items.pop(reserved, None)
    return {"settings": items}

def user_update_settings(user, settings: dict) -> dict:
    uid = _verified_uid(user)
    if not isinstance(settings, dict) or not settings:
        raise ApiError(422, "Provide at least one setting to update.")
    for key, value in settings.items():
        if not _SETTING_KEY_RE.match(str(key)) or key == ADMIN_CONFIG_SETTING_KEY or key in _RESERVED_SETTING_KEYS:
            raise ApiError(422, f"Invalid setting key: {key}")
        if not isinstance(value, (str, int, float, bool)) or len(str(value)) > 4000:
            raise ApiError(422, f"Invalid setting value for {key}.")
    assistant = assistant_for(uid)
    try:
        for key, value in settings.items():
            assistant.store.set_setting(key, str(value).lower() if isinstance(value, bool) else str(value))
        items = assistant.store.list_settings()
    finally:
        assistant.store.close()
    items.pop(ADMIN_CONFIG_SETTING_KEY, None)
    for reserved in _RESERVED_SETTING_KEYS:
        items.pop(reserved, None)
    return {"settings": items}


# --- Personality / intelligence config ------------------------------------
# No pre-existing config system drives the model, so this is stored as
# JSON in the admin's private DB settings and applied in assistant_for():
# personality + intelligence instructions go into the system prompt, and
# intelligence.model / temperature / max_tokens override the provider
# config (real providers only; the mock provider ignores them).

def _validate_admin_config(data, base: dict, *, stored: bool = False) -> dict:
    if not isinstance(data, dict):
        raise ApiError(422, "Config must be an object with 'personality' "
                            "and/or 'intelligence'.")
    unknown = set(data) - set(DEFAULT_ADMIN_CONFIG)
    if unknown:
        raise ApiError(422, f"Unknown config sections: {sorted(unknown)}")
    merged = {section: dict(values) for section, values in base.items()}
    for section, values in data.items():
        if not isinstance(values, dict):
            raise ApiError(422, f"'{section}' must be an object.")
        unknown = set(values) - set(DEFAULT_ADMIN_CONFIG[section])
        if unknown:
            raise ApiError(422, f"Unknown {section} fields: "
                                f"{sorted(unknown)}")
        for field_name, value in values.items():
            if field_name in _CONFIG_STRING_CAPS:
                if not isinstance(value, str):
                    raise ApiError(422, f"{section}.{field_name} must be "
                                        "a string.")
                if len(value) > _CONFIG_STRING_CAPS[field_name]:
                    raise ApiError(422, f"{section}.{field_name} is too "
                                        f"long (max "
                                        f"{_CONFIG_STRING_CAPS[field_name]} "
                                        "characters).")
                merged[section][field_name] = (
                    _normalize_admin_model(value, stored=stored)
                    if section == "intelligence" and field_name == "model"
                    else value.strip())
            elif field_name == "temperature":
                if value is not None and (
                        isinstance(value, bool)
                        or not isinstance(value, (int, float))
                        or not 0 <= value <= 2):
                    raise ApiError(422, "intelligence.temperature must be "
                                        "null or a number between 0 and 2.")
                merged[section][field_name] = \
                    None if value is None else float(value)
            elif field_name == "max_tokens":
                if value is not None and (
                        isinstance(value, bool)
                        or not isinstance(value, int)
                        or not 1 <= value <= 100000):
                    raise ApiError(422, "intelligence.max_tokens must be "
                                        "null or an integer 1-100000.")
                merged[section][field_name] = value
    return merged


def _stored_admin_config_with_presence(store):
    ttl = _config_cache_ttl()
    key = _admin_cache_key(store)
    if ttl:
        with _config_cache_lock:
            hit = _admin_config_cache.get(key)
        if hit and hit[0] > time.monotonic():
            return _copy_admin_config(hit[1]), hit[2]
    raw = store.get_setting(ADMIN_CONFIG_SETTING_KEY)
    if not raw:
        config, present = _copy_admin_config(DEFAULT_ADMIN_CONFIG), False
    else:
        present = True
        try:
            config = _validate_admin_config(
                json.loads(raw), DEFAULT_ADMIN_CONFIG, stored=True)
        except Exception:
            config = _copy_admin_config(DEFAULT_ADMIN_CONFIG)
    if ttl:
        with _config_cache_lock:
            if len(_admin_config_cache) > 256:
                _admin_config_cache.clear()
            _admin_config_cache[key] = (
                time.monotonic() + ttl, _copy_admin_config(config), present)
    return config, present


def _stored_admin_config(store) -> dict:
    return _stored_admin_config_with_presence(store)[0]


def _config_instructions(config: dict) -> str:
    personality, intelligence = config["personality"], config["intelligence"]
    lines = []
    if personality["name"]:
        lines.append(f"Your name is {personality['name']}.")
    if personality["tone"]:
        lines.append(f"Tone: {personality['tone']}")
    if personality["style"]:
        lines.append(f"Style: {personality['style']}")
    if personality["instructions"]:
        lines.append(personality["instructions"])
    if intelligence["instructions"]:
        lines.append(intelligence["instructions"])
    return "\n".join(lines)


def _config_with_global_model(store, config: Config | None = None) -> dict:
    stored = _stored_admin_config(store)
    stored["intelligence"]["model"] = _global_model_state(store, config)["value"]
    return stored


def _apply_stored_config(store, config: Config) -> Config:
    """Apply GLOBAL model selection to every user + admin personality.

    Automatic: provider chain with failover for every user. Particular
    model: every user locked to that exact provider/model, no fallback
    (providers.get_provider honours model_locked for Gemini; other
    providers are single-provider by construction). Personality /
    temperature / max_tokens remain the existing stored-config scope.
    """
    if getattr(store, "concurrent_safe", False) or hasattr(
            store, "get_global_setting"):
        got = parallel_store_calls(
            _ConcurrentStore(store), {
                "global": lambda: _global_model_state(store, config),
                "stored": lambda: _stored_admin_config_with_presence(store),
            })
        global_state = got["global"]
        stored_config, stored_present = got["stored"]
    else:
        global_state = _global_model_state(store, config)
        stored_config, stored_present = None, False
    selected = _ADMIN_MODELS_BY_VALUE[global_state["value"]]
    if selected["value"] == "automatic":
        provider, model, api_key_env = (
            "gemini", "gemini-3.5-flash-lite", "GEMINI_API_KEY")
        locked = False
    else:
        provider = selected["provider"]
        model = selected["model"]
        api_key_env = selected["api_key_env"]
        locked = True
    if config.provider == "mock":
        provider, api_key_env = config.provider, config.api_key_env
    instructions = ""
    temperature = None
    max_tokens = None
    try:
        if stored_config is None:
            stored_config, stored_present = \
                _stored_admin_config_with_presence(store)
        if stored_present:
            instructions = _config_instructions(stored_config)
            temperature = stored_config["intelligence"]["temperature"]
            max_tokens = stored_config["intelligence"]["max_tokens"]
    except Exception:
        pass
    return _dc_replace(
        config,
        provider=provider,
        model=model,
        api_key_env=api_key_env,
        model_selection=selected["value"],
        model_locked=locked,
        system_instructions=instructions,
        temperature=temperature,
        max_tokens=max_tokens,
    )

def _config_payload(store, state: dict | None = None) -> dict:
    state = state or _global_model_state(store)
    config = _stored_admin_config(store)
    config["intelligence"]["model"] = state["value"]
    return {
        "config": config,
        "models": admin_model_options(),
        "global_model": state["value"],
        "global_model_locked": state["value"] != "automatic",
        "global_model_scope": "all_users",
        "global_model_storage": state.get("storage"),
        "global_model_migration_required": bool(
            state.get("migration_required")),
        "global_model_saved": state.get("saved"),
        "global_model_error": state.get("error"),
        "applied": True,
        "applied_via": "intelligence.model is global for every user: "
                       "Automatic uses the failover chain; a particular "
                       "model locks every user to that exact model with "
                       "no fallback. Personality/temperature/max_tokens "
                       "keep their existing scope.",
    }


def admin_get_config(user) -> dict:
    uid = require_admin(user)
    assistant = assistant_for(uid)
    try:
        return _config_payload(assistant.store)
    finally:
        assistant.store.close()


def admin_update_config(user, data: dict, *, partial: bool = False) -> dict:
    """PUT replaces whole config; PATCH merges. Model is GLOBAL.

    PATCH without intelligence.model leaves the global selection
    untouched. PUT without it resets global selection to Automatic
    (replace semantics). Only the verified admin reaches the write;
    Supabase RLS additionally requires the admin email claim.
    """
    uid = require_admin(user)
    assistant = assistant_for(uid)
    try:
        if partial:
            base = _stored_admin_config(assistant.store)
            base["intelligence"]["model"] = _global_model_state(
                assistant.store)["value"]
        else:
            base = DEFAULT_ADMIN_CONFIG
        config = _validate_admin_config(data, base)
        model_provided = isinstance(data, dict) and isinstance(
            data.get("intelligence"), dict) and "model" in data["intelligence"]
        if model_provided or not partial:
            state = _write_global_model(
                assistant.store, config["intelligence"]["model"])
        else:
            state = _global_model_state(assistant.store)
        config["intelligence"]["model"] = state["value"]
        assistant.store.set_setting(ADMIN_CONFIG_SETTING_KEY,
                                    json.dumps(config))
        _invalidate_config_caches(assistant.store)
        return _config_payload(assistant.store, state)
    finally:
        assistant.store.close()
