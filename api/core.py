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

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from personal_ai import auth as pa_auth  # noqa: E402
from personal_ai.assistant import Assistant  # noqa: E402
from personal_ai.config import Config  # noqa: E402
from personal_ai.permissions import PermissionManager  # noqa: E402
from personal_ai.providers import get_provider  # noqa: E402
from personal_ai.store import Store  # noqa: E402


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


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
        "user": {"id": uid, "email": user.get("email", ""),
                 "is_admin": is_admin_email(user.get("email", ""))},
    }


def sign_in(email: str, password: str) -> dict:
    _require_auth_configured()
    if not email.strip() or not password:
        raise ApiError(422, "Email and password are required.")
    try:
        res = pa_auth.sign_in(email.strip(), password)
    except urllib.error.HTTPError:
        raise ApiError(401, "Sign-in failed. Check your email and password.")
    except Exception:
        raise ApiError(502, "Could not reach the auth service. Try again.")
    return _session_payload(res)


def sign_up(email: str, password: str) -> dict:
    _require_auth_configured()
    if not email.strip() or not password:
        raise ApiError(422, "Email and password are required.")
    try:
        res = pa_auth.sign_up(email.strip(), password)
    except urllib.error.HTTPError as exc:
        detail = "Sign-up failed."
        try:
            body = json.loads(exc.read() or b"{}")
            detail = body.get("msg") or body.get("message") or detail
        except Exception:
            pass
        raise ApiError(400, detail)
    except Exception:
        raise ApiError(502, "Could not reach the auth service. Try again.")
    return _session_payload(res)


def verify_token(token: str) -> dict:
    """Verify a Supabase access token; return {id, email}. 401 otherwise."""
    _require_auth_configured()
    if not token:
        raise ApiError(401, "Sign in required.")
    url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_ANON_KEY", "")
    req = urllib.request.Request(
        url + "/auth/v1/user",
        headers={"apikey": key, "Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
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
    return {"id": uid, "email": user.get("email", "")}


def assistant_for(user_id: str) -> Assistant:
    """Assistant bound to one verified user, private store + owner rules."""
    config = Config.from_env()
    if config.store_backend == "supabase":
        # Phase 1 keeps SQLite default; Supabase store needs the session for
        # RLS and is Phase C. Fail clearly instead of silently mixing.
        raise ApiError(503, "PA_STORE_BACKEND=supabase is not wired in the "
                            "API yet (Phase C). Use sqlite.")
    store = Store(config.db_path_for_user(user_id))
    # Owner personality/intelligence config (Admin API) lives in this
    # user's private DB settings; only the admin can write it, and it
    # only ever affects the admin's own assistant.
    config = _apply_stored_config(store, config)
    assistant = Assistant(store, provider=get_provider(config),
                          config=config, user_id=user_id)
    assistant.permissions = PermissionManager(store)
    return assistant


def chat(user_id: str, message: str) -> dict:
    if not message.strip():
        raise ApiError(422, "Message is required.")
    assistant = assistant_for(user_id)
    try:
        result = assistant.chat(message)
    finally:
        assistant.store.close()
    return {
        "reply": strip_emotion_tags(result.reply),
        "provider": result.provider,
        "recalled": [{"id": m.id, "text": m.text} for m in result.recalled],
    }


def conversations(user_id: str, limit: int = 100) -> dict:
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
    return {"messages": messages}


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

from personal_ai.director import direct as _direct
from personal_ai.permissions import ApprovalRequired, PermissionDenied

DEFAULT_REFERENCE_ID = "03397b4c4be74759b72533b663fbd001"
REPLY_TONES = ["Like me", "Warm", "Funny", "Short", "Professional"]


def _fish_tts_raw(text: str, reference_id: str | None = None) -> bytes:
    key = os.environ.get("FISH_API_KEY", "")
    if not key:
        raise ApiError(503, "Voice is not configured on the server "
                            "(FISH_API_KEY missing).")
    ref = reference_id or os.environ.get("FISH_REFERENCE_ID",
                                         DEFAULT_REFERENCE_ID)
    req = urllib.request.Request(
        "https://api.fish.audio/v1/tts",
        data=json.dumps({"text": text[:1000], "reference_id": ref}).encode(),
        headers={"Authorization": f"Bearer {key}",
                 "Content-Type": "application/json",
                 "model": "s3-pro-free"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        raise ApiError(502, f"Fish Audio error ({exc.code}). Try again.")
    except Exception:
        raise ApiError(502, "Could not reach Fish Audio. Try again.")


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


def _voice_formats(audio: bytes) -> dict:
    """Share-ready encodings of Fish TTS audio (base64).

    mp3: raw Fish output. ogg/opus: Ogg Opus voice note (WhatsApp,
    Telegram, Discord voice-note.ogg; the same bytes serve a .opus file).
    m4a: AAC for Signal. A format that failed to convert is None and is
    named in missing_formats instead of failing silently.
    """
    ogg = _convert(audio, ["-ac", "1", "-c:a", "libopus", "-b:a", "32k",
                           "-f", "ogg"])
    m4a = _convert_m4a(audio)
    enc = lambda b: _base64.b64encode(b).decode() if b else None  # noqa: E731
    formats = {"mp3": enc(audio), "ogg": enc(ogg), "opus": enc(ogg),
               "m4a": enc(m4a)}
    return {"audio_base64": formats["mp3"], "formats": formats,
            "missing_formats": [k for k, v in formats.items() if not v]}


def voice(user_id: str, text: str,
          reference_id: str | None = None) -> dict:
    """Generate voice note; gated tool.voice_generate as in app.py."""
    if not text.strip():
        raise ApiError(422, "Enter text first.")
    assistant = assistant_for(user_id)
    try:
        try:
            audio = assistant.execute_sensitive(
                "tool.voice_generate",
                lambda: _fish_tts_raw(text.strip(),
                                      (reference_id or "").strip() or None))
        except ApprovalRequired:
            raise ApiError(403, "This action needs your approval first "
                                "(owner permission rule).")
        except PermissionDenied:
            raise ApiError(403, "Blocked by your owner permission rule "
                                "for this action.")
    finally:
        assistant.store.close()
    return _voice_formats(audio)


def voice_tags(user_id: str, text: str) -> dict:
    if not text.strip():
        raise ApiError(422, "Enter text first.")
    assistant = assistant_for(user_id)
    try:
        return {"text": _direct(text.strip(), assistant.provider)}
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


def voice_chat(user_id: str, transcript: str | None = None,
               audio_base64: str | None = None,
               reference_id: str | None = None) -> dict:
    """Voice Chat turn: transcribed speech -> AI reply -> spoken reply.

    Transcription happens on the client (e.g. browser speech recognition):
    the server stack has no speech-to-text service, so audio sent without
    a transcript gets an honest 501 instead of a fake result. The reply is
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
            audio = assistant.execute_sensitive(
                "tool.voice_generate",
                lambda: _fish_tts_raw(
                    reply_text, (reference_id or "").strip() or None))
        except (ApprovalRequired, PermissionDenied):
            raise ApiError(403, "Blocked by your owner permission rule "
                                "for this action.")
        except ApiError as exc:
            payload["audio_error"] = exc.detail
            return payload
    finally:
        assistant.store.close()
    payload.update(_voice_formats(audio))
    return payload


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

DEFAULT_ADMIN_CONFIG = {
    "personality": {"name": "T-Wise", "tone": "", "style": "",
                    "instructions": ""},
    "intelligence": {"model": "", "temperature": None, "max_tokens": None,
                     "instructions": ""},
}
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
            "config": _stored_admin_config(assistant.store),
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


def admin_list_rules(user) -> dict:
    uid = require_admin(user)
    assistant = assistant_for(uid)
    try:
        return _rules_payload(assistant.permissions.get_config(uid))
    finally:
        assistant.store.close()


def admin_create_rule(user, rule: dict) -> dict:
    uid = require_admin(user)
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


def admin_update_rule(user, rule_id: str, changes: dict) -> dict:
    """Edit a rule, including enable/disable via {"enabled": bool}."""
    uid = require_admin(user)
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


def admin_set_rule_enabled(user, rule_id: str, enabled: bool) -> dict:
    return admin_update_rule(user, rule_id, {"enabled": bool(enabled)})


def admin_delete_rule(user, rule_id: str) -> dict:
    uid = require_admin(user)
    assistant = assistant_for(uid)
    try:
        config = _perm_call(
            lambda: assistant.permissions.remove_rule(uid, rule_id))
        return _rules_payload(config, deleted=True, id=rule_id)
    finally:
        assistant.store.close()


def admin_update_rule_settings(user, settings: dict) -> dict:
    """Owner settings: approval_ttl_seconds (int|null),
    require_approval_for_sensitive (bool)."""
    uid = require_admin(user)
    if not isinstance(settings, dict) or not settings:
        raise ApiError(422, "Provide at least one setting to update.")
    assistant = assistant_for(uid)
    try:
        config = _perm_call(lambda: assistant.permissions.update_settings(
            uid, **settings))
        return _rules_payload(config)
    finally:
        assistant.store.close()


def admin_rules_history(user) -> dict:
    uid = require_admin(user)
    assistant = assistant_for(uid)
    try:
        return {"history": assistant.permissions.history(uid)}
    finally:
        assistant.store.close()


def admin_rules_rollback(user, version: int) -> dict:
    uid = require_admin(user)
    assistant = assistant_for(uid)
    try:
        config = _perm_call(
            lambda: assistant.permissions.rollback(uid, int(version)))
        return _rules_payload(config)
    finally:
        assistant.store.close()


def admin_list_approvals(user, status: str | None = None) -> dict:
    uid = require_admin(user)
    assistant = assistant_for(uid)
    try:
        approvals = _perm_call(lambda: assistant.permissions.list_approvals(
            uid, (status or "").strip().lower() or None))
        return {"approvals": [_asdict(a) for a in approvals]}
    finally:
        assistant.store.close()


def admin_decide_approval(user, approval_id: str, approve: bool,
                          reason: str = "") -> dict:
    uid = require_admin(user)
    assistant = assistant_for(uid)
    try:
        approval = _perm_call(lambda: assistant.permissions.decide_approval(
            uid, approval_id, bool(approve), reason=reason or ""))
        return {"approval": _asdict(approval)}
    finally:
        assistant.store.close()


# --- Personality / intelligence config ------------------------------------
# No pre-existing config system drives the model, so this is stored as
# JSON in the admin's private DB settings and applied in assistant_for():
# personality + intelligence instructions go into the system prompt, and
# intelligence.model / temperature / max_tokens override the provider
# config (real providers only; the mock provider ignores them).

def _validate_admin_config(data, base: dict) -> dict:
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
                merged[section][field_name] = value.strip()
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


def _stored_admin_config(store) -> dict:
    raw = store.get_setting(ADMIN_CONFIG_SETTING_KEY)
    if not raw:
        return {s: dict(v) for s, v in DEFAULT_ADMIN_CONFIG.items()}
    try:
        return _validate_admin_config(json.loads(raw), DEFAULT_ADMIN_CONFIG)
    except Exception:
        return {s: dict(v) for s, v in DEFAULT_ADMIN_CONFIG.items()}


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


def _apply_stored_config(store, config: Config) -> Config:
    """Apply the owner's stored config to a provider Config (chat path).

    No stored config = config untouched, so other users (and the admin
    before first save) keep exactly the previous behaviour.
    """
    try:
        if not store.get_setting(ADMIN_CONFIG_SETTING_KEY):
            return config
        stored = _stored_admin_config(store)
    except Exception:
        return config
    intelligence = stored["intelligence"]
    return _dc_replace(
        config,
        model=intelligence["model"] or config.model,
        system_instructions=_config_instructions(stored),
        temperature=intelligence["temperature"],
        max_tokens=intelligence["max_tokens"],
    )


def _config_payload(store) -> dict:
    return {
        "config": _stored_admin_config(store),
        "applied": True,
        "applied_via": "Personality/intelligence instructions are added "
                       "to the system prompt for the admin's chats; "
                       "intelligence.model/temperature/max_tokens "
                       "override the provider settings (mock provider "
                       "ignores model/temperature/max_tokens).",
    }


def admin_get_config(user) -> dict:
    uid = require_admin(user)
    assistant = assistant_for(uid)
    try:
        return _config_payload(assistant.store)
    finally:
        assistant.store.close()


def admin_update_config(user, data: dict, *, partial: bool = False) -> dict:
    """PUT (partial=False) replaces the whole config, filling omitted
    fields with defaults. PATCH (partial=True) merges into the stored
    config."""
    uid = require_admin(user)
    assistant = assistant_for(uid)
    try:
        base = _stored_admin_config(assistant.store) if partial \
            else DEFAULT_ADMIN_CONFIG
        config = _validate_admin_config(data, base)
        assistant.store.set_setting(ADMIN_CONFIG_SETTING_KEY,
                                    json.dumps(config))
        return _config_payload(assistant.store)
    finally:
        assistant.store.close()
