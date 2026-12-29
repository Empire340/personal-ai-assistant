"""TTS Performance Director: one steady natural tone, never a long wait.

Musk's rule (2026-12-28/29): a voice note is one steady natural tone,
same person start to finish — no mid-text emotion-tag switches. And
"Add Emotion Tags" must not hang for minutes on the free OpenRouter
queue: the provider gets a few seconds at most, then instant local
rule tags take over.
"""
import os
import re
import threading

SPEC = """Transform text into a natural human voice performance for Fish Audio.
Use exactly ONE square-bracket acting direction at the very start, e.g. [warm and natural], [calm and steady], [quietly emotional].
One steady natural tone, same person start to finish: NO mid-text tag switches, no vocal cues like [sighs] or [laughs], no scoped tags.
Preserve original message exactly: do not rewrite, shorten, expand or change meaning. Only add the single leading tag.
Avoid overacting; restraint. Output ONLY the tagged text, no explanation."""

# Seconds the provider may take before local rule tags take over.
DEFAULT_TIMEOUT = 4.0

_TAG_RE = re.compile(r"\[[^\]]+\]")
_SCOPED_RE = re.compile(r"</?[a-z]+>")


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
    low = plain.lower()
    if any(w in low for w in ("sorry", "sad", "lost", "miss", "hurt")):
        return "[quietly emotional]"
    if any(w in low for w in ("wow", "amazing", "great", "celebrat",
                               "congratulations", "love")):
        return "[warm and happy]"
    if "!" in plain:
        return "[warm and upbeat]"
    return "[warm and natural]"


def rule_tag(text):
    """Instant local tags: one steady tone for the whole note."""
    plain = _plain(text.strip())
    if not plain:
        return text.strip()
    return f"{_steady_tag(plain)} {plain}"


def _normalize(tagged, original):
    """Force provider output to one leading tag; None if unusable."""
    tagged = tagged.strip()
    if not tagged or not preserves(original, tagged):
        return None
    tags = _TAG_RE.findall(tagged)
    plain = _plain(tagged)
    if not plain:
        return None
    tag = tags[0] if tags else _steady_tag(plain)
    # A cue like [sighs] is not a tone; fall back to the steady tag.
    if tag.lower() in ("[sighs]", "[laughs]", "[chuckles]", "[gasps]",
                       "[breathes deeply]", "[long pause]"):
        tag = _steady_tag(plain)
    return f"{tag} {plain}"


def _provider_tag(text, provider, timeout):
    """Provider reply within `timeout` seconds, else None.

    Runs in a daemon thread so a queued free-tier request can never
    hold the caller hostage; the late reply is simply discarded.
    """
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
