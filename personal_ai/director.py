"""TTS Performance Director: steady natural voice, tags that match it.

Musk's rules (2026-12-28/29, extended 2026-12-30): a voice note is one
very steady, realistic tone, same person and same tuning start to
finish. Every tag — feeling, delivery, pause, sigh, laugh, chuckle or
any other sign — must match the wording, pacing and tone of the
conversation and never destabilize the voice: cues are softened to
the tuning, mid-text tags carry a same-steady-voice qualifier, and
the voice returns to the same tuning right after a cue. "Add Emotion
Tags" must not hang on the free OpenRouter queue: the provider gets a
few seconds at most, then instant local rule tags take over.
"""
import os
import re
import threading

SPEC = """Transform text into a natural human voice performance for Fish Audio.
Use exactly ONE square-bracket tone direction at the very start, chosen to match the wording, pacing and tone of this conversation, e.g. [warm and natural, steady, same voice and tuning throughout].
One very steady realistic tone, same person and same tuning start to finish: NO mid-text emotion/tone switches, no overacting.
Keep every tag already in the text (pause, long pause, break, long break, sigh, laugh, chuckle, feelings, delivery) exactly where it is, softened so it matches the wording, pacing and steady tuning (e.g. [short pause], [long pause], [soft sigh], [soft chuckle]); do not add new tags.
Preserve original message exactly: do not rewrite, shorten, expand or change meaning.
Output ONLY the tagged text, no explanation."""

# Seconds the provider may take before local rule tags take over.
DEFAULT_TIMEOUT = 4.0

_TAG_RE = re.compile(r"\[([^\]]+)\]")
_SCOPED_RE = re.compile(r"</?[a-z]+>")

ANCHOR = "steady and natural, same voice and tuning throughout"
ANCHOR_TAG = f"[{ANCHOR}]"
RETURN_TAG = "[same steady natural voice]"

# Cue spellings -> one soft canonical Fish cue matching the steady
# tuning instead of jolting it. Only the cue word is normalized; its
# position and every spoken word are preserved.
_CUES = {
    "pause": "pause", "pausing": "short pause",
    "short pause": "short pause", "quick pause": "short pause",
    "brief pause": "short pause", "small pause": "short pause",
    "long pause": "long pause", "longer pause": "long pause",
    "break": "pause", "short break": "short pause",
    "quick break": "short pause", "long break": "long pause",
    "sigh": "soft sigh", "sighs": "soft sigh", "sighing": "soft sigh",
    "laugh": "soft laugh", "laughs": "soft laugh",
    "laughing": "soft laugh", "laughter": "soft laugh",
    "chuckle": "soft chuckle", "chuckles": "soft chuckle",
    "chuckling": "soft chuckle",
    "giggle": "soft giggle", "giggles": "soft giggle",
    "giggling": "soft giggle",
    "gasp": "soft gasp", "gasps": "soft gasp", "gasping": "soft gasp",
    "deep breath": "deep breath", "breathes deeply": "deep breath",
    "breathing deeply": "deep breath", "exhale": "soft exhale",
    "exhales": "soft exhale", "exhaling": "soft exhale",
    "cough": "soft cough", "coughs": "soft cough",
    "coughing": "soft cough", "clearing throat": "clearing throat",
    "humming": "soft humming", "hum": "soft humming",
    "crying": "soft crying", "sobbing": "soft sobbing",
    "sniffling": "soft sniffling", "yawning": "soft yawn",
    "yawn": "soft yawn", "groaning": "soft groan",
    "hesitating": "hesitating", "trailing off": "trailing off",
}
_CUES.update({v: v for v in list(_CUES.values())})

# Delivery tags that would jump the tuning/pacing, softened to a
# version that matches the conversation's steady pace.
_SOFTEN = {
    "shouting": "firmly", "yelling": "firmly",
    "screaming": "firmly", "loudly": "a little more firmly",
    "whispering": "softly", "singing": "warmly, spoken",
    "rapping": "rhythmically, spoken", "dramatic": "gently expressive",
    "intense": "gently intense", "energetic": "warmly upbeat",
    "quickly": "a little quicker", "slowly": "a little slower",
    "breathless": "softly breathless", "seductive": "warm and soft",
    "commanding": "calmly firm", "announcer voice": "clear and natural",
}


def _norm(content):
    return re.sub(r"\s+", " ", content.strip().lower())


def _cue(content):
    """Canonical soft cue for a tag's content, or None if not a cue."""
    return _CUES.get(_norm(content))


def _words(s):
    s = _TAG_RE.sub(" ", s)
    s = _SCOPED_RE.sub(" ", s)
    return re.findall(r"[a-z0-9']+", s.lower())


def preserves(original, tagged):
    ow, tw = _words(original), _words(tagged)
    if not ow:
        return False
    it = iter(tw)
    return all(any(w == x for x in it) for w in ow)


def _plain(text):
    """Spoken words only: drop any existing tags/cues, tidy spacing."""
    plain = _SCOPED_RE.sub("", _TAG_RE.sub(" ", text))
    return re.sub(r"\s+", " ", plain).strip()


def _steady_tag(plain):
    """Tone matched to the wording of the conversation."""
    low = plain.lower()
    if any(w in low for w in ("sorry", "sad", "lost", "miss", "hurt")):
        return "[quietly emotional]"
    if any(w in low for w in ("wow", "amazing", "great", "celebrat",
                               "congratulations", "love")):
        return "[warm and happy]"
    if "!" in plain:
        return "[warm and upbeat]"
    return "[warm and natural]"


def anchor_steady(text):
    """Anchor tagged text to one steady tuning; plain text untouched.

    - Cue tags (pause/break/sigh/laugh/chuckle/...) normalize to
      their soft canonical form, stay exactly where the user put
      them, and get a gentle return-to-tuning direction when speech
      continues after them.
    - Every other mid-text tag is preserved but softened/qualified
      ("[excited, in the same steady natural voice]") so it matches
      the wording and pacing without switching person or tuning.
    - The leading tone tag gains the steady anchor merged in; with
      no leading tone tag the anchor tag is prepended.
    - Every spoken word is preserved. Idempotent.
    """
    if not _TAG_RE.search(text):
        return text
    out, pos = [], 0
    for match in _TAG_RE.finditer(text):
        out.append(text[pos:match.start()])
        content = match.group(1).strip()
        cue = _cue(content)
        leading = not _plain(text[:match.start()]) and not out_has_tag(out)
        if cue:
            out.append(f"[{cue}]")
            rest = text[match.end():]
            if (_plain(rest) and not rest.lstrip().startswith("[")
                    and not rest.lstrip().lower().startswith(
                        RETURN_TAG.lower())):
                out.append(f" {RETURN_TAG}")
        elif leading:
            out.append(match.group(0))  # anchor merged below
        elif "steady" in content.lower():
            out.append(match.group(0))
        else:
            softened = _SOFTEN.get(_norm(content), content)
            out.append(f"[{softened}, in the same steady natural voice]")
        pos = match.end()
    out.append(text[pos:])
    anchored = re.sub(r"[ \t]{2,}", " ", "".join(out)).strip()

    first = _TAG_RE.match(anchored)
    if first and not _cue(first.group(1)):
        if "steady" not in first.group(1).lower():
            merged = (f"[{first.group(1).strip()}, steady and natural, "
                      f"same voice and tuning throughout]")
            anchored = merged + anchored[first.end():]
    elif not anchored.lower().startswith(ANCHOR_TAG.lower()):
        anchored = f"{ANCHOR_TAG} {anchored}"
    return anchored


def out_has_tag(parts):
    return any("[" in p for p in parts)


def rule_tag(text):
    """Instant local tags: tone matched to wording; user tags kept.

    Every tag the user placed stays exactly there — cues normalized
    soft, feelings/delivery qualified to the same steady voice. A
    wording-matched steady tone is added only when the text has no
    leading tone tag of its own.
    """
    plain = _plain(text.strip())
    if not plain:
        return text.strip()
    body = re.sub(r"\s+", " ", _SCOPED_RE.sub("", text.strip())).strip()
    first = _TAG_RE.match(body)
    if first and not _cue(first.group(1)):
        return anchor_steady(body)
    return anchor_steady(f"{_steady_tag(plain)} {body}")


def _normalize(tagged, original):
    """Provider output -> one steady tone + kept tags; None if unusable.

    First non-cue tag becomes the tone; later tone switches drop so
    tuning never jumps, while cues stay where they were placed.
    """
    tagged = tagged.strip()
    if not tagged or not preserves(original, tagged):
        return None
    plain = _plain(tagged)
    if not plain:
        return None
    tone, parts, pos = None, [], 0
    for match in _TAG_RE.finditer(tagged):
        parts.append(tagged[pos:match.start()])
        cue = _cue(match.group(1))
        if cue:
            parts.append(f"[{cue}]")
        elif tone is None and not _plain(tagged[:match.start()]):
            tone = match.group(0)
        pos = match.end()
    parts.append(tagged[pos:])
    body = re.sub(r"\s+", " ", "".join(parts)).strip()
    return anchor_steady(f"{tone or _steady_tag(plain)} {body}")


def _provider_tag(text, provider, timeout):
    """Provider reply within `timeout` seconds, else None (daemon
    thread: a queued free-tier request can never hold the caller)."""
    result = {}

    def run():
        try:
            result["text"] = provider.reply(
                f"{SPEC}\n\nTEXT:\n{text}", [], []).text
        except Exception:
            result["text"] = None

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(timeout)
    if worker.is_alive():
        return None
    return result.get("text")


def direct(text, provider=None, timeout=None):
    text = text.strip()
    if not text:
        return text
    if timeout is None:
        try:
            timeout = float(os.environ.get("PA_TAGS_TIMEOUT_S",
                                           DEFAULT_TIMEOUT))
        except ValueError:
            timeout = DEFAULT_TIMEOUT
    timeout = max(0.1, min(timeout, 15.0))
    if provider is not None and getattr(provider, "name", "mock") != "mock":
        tagged = _provider_tag(text, provider, timeout)
        if tagged:
            normalized = _normalize(tagged, text)
            if normalized:
                return normalized
    return rule_tag(text)
