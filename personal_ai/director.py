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
Review the whole message for natural spoken pacing: add commas, full stops, question marks and, sparingly, a [short pause] only where a real speaker would naturally breathe or stop. Do not over-punctuate or over-tag; leave already-natural punctuation alone.
Add only a little natural hesitation, spread through longer messages at clause or paragraph boundaries: an occasional "um..." or "uh,", a brief repeated start such as "I-I", or "well...". Never cluster hesitations at the start, never in every sentence, and never inside names, numbers, quotations or code.
Preserve every original word and the meaning exactly: do not rewrite, shorten, expand or change wording; punctuation, pause placement and those few hesitations are the only additions.
Output ONLY the tagged text, no explanation."""

# Seconds the provider may take before local rule tags take over.
DEFAULT_TIMEOUT = 4.0

_TAG_RE = re.compile(r"\[([^\]]+)\]")
_SCOPED_RE = re.compile(r"</?[a-z]+>")

ANCHOR = "steady and natural, same voice identity throughout"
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
    if any(w in low for w in ("honest", "difficult", "tired",
                               "frustrat", "separate ways", "peace")):
        return "[calm and sincere]"
    if any(w in low for w in ("sorry", "sad", "lost", "miss", "hurt")):
        return "[quietly emotional]"
    if any(w in low for w in ("wow", "amazing", "great", "celebrat",
                               "congratulations", "love")):
        return "[warm and happy]"
    if "!" in plain:
        return "[warm and upbeat]"
    return "[warm and natural]"


_INTRO = r"(?:well|actually|honestly|listen|look|so|now|please)"
_QUESTION_START = re.compile(
    r"^(?:who|what|when|where|why|how|do|does|did|can|could|would|"
    r"will|are|is|was|were|have|has|should)\b", re.I)


def _clause_words(segment):
    return len(re.findall(r"[A-Za-z0-9'’]+", segment))


def _enhance_segment(segment, *, sentence_start):
    """Natural commas/stops in one spoken (non-tag) segment."""
    if not segment.strip():
        return segment
    text = segment
    if sentence_start:
        text = re.sub(rf"^(\s*{_INTRO})(?=\s+(?:I\b|[A-Z]))",
                      r"\1,", text, flags=re.I)
        # Introductory subordinate clause: "If you come I will..."
        text = re.sub(
            r"^(\s*(?:if|when|because|although|while)\b[^,.!?;]{8,}?)"
            r"\s+(?=(?:I|you|he|she|we|they|it)\b)",
            r"\1, ", text, flags=re.I)
    # ", however," / ", therefore," style parenthetical connectors.
    text = re.sub(r"(?<=[A-Za-z0-9])\s+(however|therefore|instead|"
                  r"meanwhile)\s+(?=[A-Za-z])", r", \1, ", text,
                  flags=re.I)
    # Comma before a real second clause. Length guards keep short
    # phrases ("fish and chips", "come and see") untouched.
    def conjunction(match):
        before, word, after = match.group(1), match.group(2), match.group(3)
        if _clause_words(before) >= 4 and _clause_words(after) >= 3:
            return f"{before}, {word} {after}"
        return match.group(0)
    text = re.sub(
        r"([A-Za-z0-9'’ ]+?)\s+(but|so|yet|because|although|though)\s+"
        r"([A-Za-z0-9'’ ]+?)(?=$|[.!?;])", conjunction, text, flags=re.I)
    text = re.sub(
        r"([A-Za-z0-9'’ ]+?)\s+(and|or)\s+"
        r"((?:I|you|he|she|we|they|it)\b[A-Za-z0-9'’ ]+?)"
        r"(?=$|[.!?;])", conjunction, text, flags=re.I)
    return text


def enhance_punctuation(text, breath_pause=True):
    """Add only natural commas, stops and rare pauses; words untouched.

    Existing tags keep their places. A [short pause] is added at most
    once per very long sentence, at its strongest clause boundary, and
    never when the user already placed a pause/break cue nearby.
    Idempotent.
    """
    if not text.strip():
        return text
    parts = re.split(r"(\[[^\]]+\])", text)
    spoken = "".join(p for p in parts if not p.startswith("["))
    sentence_start = True
    out = []
    for part in parts:
        if part.startswith("["):
            out.append(part)
            continue
        enhanced = _enhance_segment(part, sentence_start=sentence_start)
        out.append(enhanced)
        if enhanced.strip():
            sentence_start = bool(re.search(r"[.!?]\s*$", enhanced))
    result = "".join(out)
    # One breath pause in a very long sentence with no cue already.
    if (breath_pause and _clause_words(spoken) >= 34
            and not re.search(r"\[(?:short |long )?(?:pause|break)\]",
                              result, re.I)):
        result = re.sub(r",\s+(but|because|so)\s+",
                        r", [short pause] \1 ", result, count=1,
                        flags=re.I)
    # Terminal stop/question mark on the last spoken words (before any
    # trailing tag), only when the message has none.
    if not re.search(r"[.!?…][\"')\]]*\s*(?:\[[^\]]+\]\s*)*$", result):
        plain = _plain(result)
        mark = "?" if _QUESTION_START.match(plain) else "."
        result = re.sub(r"([A-Za-z0-9])(\s*(?:\[[^\]]+\]\s*)*)$",
                        rf"\1{mark}\2", result)
    return re.sub(r"[ \t]{2,}", " ", result).strip()


def distribute_tags(text):
    """Place a few wording-matched cues throughout, never clustered.

    Candidates sit at exact clause/sentence boundaries (before but /
    because / so, between sentences, at a sorry/funny clause). At
    most one inserted tag per ~18 spoken words, at least 10 words
    from any other tag, none in short messages.
    """
    plain = _plain(text)
    total = _clause_words(plain)
    if total < 14:
        return text
    existing = [m.start() for m in _TAG_RE.finditer(text)]
    candidates = []  # (priority, char_pos, tag)
    for m in re.finditer(r",\s+(?=(?:but|yet|however|because|so)\b)",
                         text, re.I):
        candidates.append((0, m.end(), "[short pause]"))
    for m in re.finditer(r"[.!?]\s+(?=[A-Z])", text):
        candidates.append((2, m.end(), "[pause]"))
    for words, tag in ((r"sorry|sad|miss|hurt|lost|tired|frustration|"
                        r"difficult|circles", "[soft sigh]"),
                       (r"funny|laugh|joke|hilarious", "[soft chuckle]"),
                       (r"wow|amazing|wonderful|great news|wish you well|"
                        r"happiness and peace",
                        "[warmly]")):
        for m in re.finditer(rf"\b(?:{words})\b", text, re.I):
            # Start of the clause containing the keyword.
            start = max(text.rfind(c, 0, m.start()) for c in ".!?,;")
            pos = start + 1
            while pos < len(text) and text[pos] == " ":
                pos += 1
            if pos > 0:
                candidates.append((1, pos, tag))
    limit = max(1, min(4, total // 18))
    chosen, chosen_words = [], []
    for _prio, pos, tag in sorted(candidates):
        if len(chosen) >= limit:
            break
        word_at = _clause_words(_plain(text[:pos]))
        if word_at < 5 or total - word_at < 4:
            continue
        if any(abs(word_at - w) < 10 for w in chosen_words):
            continue
        if any(abs(_clause_words(_plain(text[:e])) - word_at) < 8
               for e in existing):
            continue
        chosen.append((pos, tag)); chosen_words.append(word_at)
    for pos, tag in sorted(chosen, reverse=True):
        text = f"{text[:pos]}{tag} {text[pos:]}"
    return re.sub(r"[ \t]{2,}", " ", text).strip()


# --- A little natural stuttering (Musk, 2027-01-01) --------------------
# Elon-style hesitation, kept light: an occasional um/uh, a brief
# repeated start (I-I) or "well...", spread at clause/sentence/
# paragraph boundaries through longer messages. Never clustered at
# the start, never every sentence, never inside names, numbers,
# quotations or code, and every original word/meaning is preserved.
_HESITATION_RE = re.compile(
    r"\b(?:um+|uh+|erm)\b|\b([A-Za-z]+)-\1\b|\bwell\.\.\.|"
    r"(?:^|[.!?]\s+)well,", re.I)
_REPEATABLE = {"i", "we", "it", "you", "he", "she", "they", "this",
               "that", "there", "really", "actually"}
_PROTECTED_RE = re.compile(
    r"```.*?```|`[^`]*`|\"[^\"]*\"|“[^”]*”|(?<=\s)'[^']*'(?=[\s.,!?;:]|$)",
    re.S)


def _hesitation_limit(total_words):
    if total_words < 20:
        return 0
    if total_words < 40:
        return 1
    if total_words < 80:
        return 2
    if total_words < 120:
        return 3
    return 4


def add_hesitations(text):
    """Insert a few distributed hesitations; idempotent, words kept."""
    total = _clause_words(_plain(text))
    limit = _hesitation_limit(total)
    if not limit:
        return text
    existing = [_clause_words(_plain(text[:m.start()]))
                for m in _HESITATION_RE.finditer(_TAG_RE.sub(" ", text))]
    needed = limit - len(existing)
    if needed <= 0:
        return text
    protected = [(m.start(), m.end())
                 for m in _PROTECTED_RE.finditer(text)]
    tag_words = [_clause_words(_plain(text[:m.start()]))
                 for m in _TAG_RE.finditer(text)]
    candidates = []  # (char_pos, word_at, next_word, sentence_start)
    patterns = (
        (r"\n[ \t]*\n[ \t]*(?=[A-Za-z])", True),          # paragraph
        (r"[.!?][\"')\]]*[ \t]+(?=[A-Z])", True),        # sentence
        (r",?[ \t]+(?:but|because|so|however|although|yet)[ \t]+"
         r"(?=[A-Za-z])", False),                          # clause
        (r";[ \t]+(?=[A-Za-z])", False),
    )
    seen_pos = set()
    for pattern, sentence_start in patterns:
        for m in re.finditer(pattern, text):
            pos = m.end()
            if pos in seen_pos:
                continue
            seen_pos.add(pos)
            if any(start <= pos < end for start, end in protected):
                continue
            token = re.match(r"[A-Za-z]+(?:['’][A-Za-z]+)?", text[pos:])
            if not token:  # number, quote, code, punctuation: skip
                continue
            word_at = _clause_words(_plain(text[:pos]))
            if word_at < 10 or total - word_at < 6:
                continue
            if any(abs(word_at - w) < 5 for w in tag_words):
                continue
            candidates.append((pos, word_at, token.group(0),
                               sentence_start))
    chosen, chosen_words = [], list(existing)
    for index in range(needed):
        target = (index + 1) * total / (needed + 1)
        pool = []
        for spacing in (18, 14, 10):
            pool = [c for c in candidates
                    if all(abs(c[1] - w) >= spacing for w in chosen_words)
                    and c[0] not in {p for p, _ in chosen}]
            if pool:
                break
        if not pool:
            break
        pos, word_at, word, sentence_start = min(
            pool, key=lambda c: abs(c[1] - target))
        kind = ("um", "repeat", "well", "uh")[index % 4]
        if kind == "well" and word.lower() in ("but", "so", "and", "yet"):
            kind = "uh"
        if kind == "repeat" and word.lower() in _REPEATABLE:
            replacement = f"{word}-{word.lower() if word != 'I' else 'I'}"
            chosen.append((pos, (len(word), replacement)))
        elif kind == "well":
            chosen.append((pos, (0, "Well... " if sentence_start
                                 else "well... ")))
        elif kind == "uh":
            chosen.append((pos, (0, "Uh, " if sentence_start else "uh, ")))
        else:
            chosen.append((pos, (0, "Um... " if sentence_start
                                 else "um, ")))
        chosen_words.append(word_at)
    for pos, (skip, insertion) in sorted(chosen, reverse=True):
        text = text[:pos] + insertion + text[pos + skip:]
    return re.sub(r"[ \t]{2,}", " ", text).strip()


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


# --- Generation pace & tone (Musk, 2026-12-30) ---------------------------
# Replaces the old pitch/speed post-processing he disliked: pace steers
# how Fish GENERATES the note. Calm/gentle/slow = unhurried direction
# plus natural commas, stops, pauses and breath breaks distributed
# through the message. Fast/fluent = brisk smooth direction, existing
# pauses shortened/thinned. Voice identity/tuning never changes: no
# pitch shift, no tempo stretch, same person throughout.
PACE_DIRECTIONS = {
    -3.0: "very calm and gentle, speaking slowly and unhurried, with natural pauses, stops and breath breaks, same voice identity throughout",
    -2.0: "calm and gentle, speaking slowly, with natural pauses and breath breaks, same voice identity throughout",
    -1.0: "calm and gentle, speaking a little slowly, with natural pauses, same voice identity throughout",
    1.0: "fluent and smooth, speaking a little briskly with fewer pauses, same voice identity throughout",
    2.0: "fluent and lively, speaking briskly and smoothly with few pauses, same voice identity throughout",
    3.0: "very fluent and energetic, speaking fast and smoothly, flowing with minimal pauses, same voice identity throughout",
}

def _pace_direction(pace):
    if pace == 0:
        return None
    step = 1.0 if abs(pace) < 1.5 else 2.0 if abs(pace) < 2.5 else 3.0
    return PACE_DIRECTIONS[step if pace > 0 else -step]

def apply_pace(text, pace=0.0):
    """Steer generation pace/tone; every spoken word preserved."""
    try:
        pace = max(-3.0, min(3.0, round(float(pace) * 2) / 2))
    except (TypeError, ValueError):
        pace = 0.0
    if pace == 0 or not text.strip():
        return text
    result = enhance_punctuation(text.strip(), breath_pause=False)
    if pace > 0:
        # Fewer pauses: long breaks shorten; at high pace every
        # second pause cue is removed so speech flows fluently.
        seen = [0]
        def thin(match):
            cue = _norm(match.group(1))
            if cue not in ("pause", "short pause", "long pause", "break",
                           "short break", "long break", "deep breath"):
                return match.group(0)
            seen[0] += 1
            if pace >= 2 and seen[0] % 2 == 0:
                return ""
            return "[short pause]"
        result = _TAG_RE.sub(thin, result)
    else:
        # Calm/slow: distribute pauses/breaths at clause and sentence
        # boundaries. Stronger calm = closer together, longer breaks.
        spacing = {0.5: 30, 1.0: 24, 1.5: 19, 2.0: 15, 2.5: 12, 3.0: 10}[abs(pace)]
        total = _clause_words(_plain(result))
        if total >= 12:
            candidates = []
            for m in re.finditer(r",\s+(?=(?:but|yet|however|because|so|and|or)\b)", result, re.I):
                candidates.append(m.end())
            for m in re.finditer(r"[.!?]\s+(?=[A-Z])", result):
                candidates.append(m.end())
            for m in re.finditer(r",\s+(?=[A-Za-z])", result):
                candidates.append(m.end())
            for m in re.finditer(r"\s+(?=(?:but|because|so|and|yet|although)\b)", result, re.I):
                candidates.append(m.start())
            existing = [_clause_words(_plain(result[:m.start()]))
                        for m in _TAG_RE.finditer(result)]
            chosen, last = [], 0
            for pos in sorted(set(candidates)):
                word_at = _clause_words(_plain(result[:pos]))
                if word_at - last < spacing or total - word_at < 4:
                    continue
                if any(abs(word_at - e) < 6 for e in existing):
                    continue
                chosen.append(pos); last = word_at
            for i, pos in enumerate(sorted(chosen, reverse=True)):
                if abs(pace) >= 2.5:
                    tag = "[deep breath]" if i % 2 else "[long pause]"
                elif abs(pace) >= 1.5:
                    tag = "[pause]"
                else:
                    tag = "[short pause]"
                if result[pos:pos+1].isspace():
                    comma = "" if result[:pos].rstrip().endswith(",") else ","
                    result = f"{result[:pos]}{comma} {tag}{result[pos:]}"
                else:
                    result = f"{result[:pos]}{tag} {result[pos:]}"
    direction = _pace_direction(pace)
    first = _TAG_RE.match(result)
    if first and not _cue(first.group(1)):
        # Merge pace into the existing leading tone: one direction,
        # no competing second tag, tuning stays steady.
        merged = f"[{first.group(1).strip()}, {direction}]"
        result = merged + result[first.end():]
    else:
        result = f"[{direction}] {result}"
    return anchor_steady(re.sub(r"[ \t]{2,}", " ", result).strip())


def rule_tag(text, pace=0.0):
    """Instant local tags: tone matched to wording; user tags kept.

    Every tag the user placed stays exactly there — cues normalized
    soft, feelings/delivery qualified to the same steady voice. A
    wording-matched steady tone is added only when the text has no
    leading tone tag of its own.
    """
    plain = _plain(text.strip())
    if not plain:
        return text.strip()
    body = add_hesitations(distribute_tags(enhance_punctuation(
        re.sub(r"[ \t]+", " ",
               _SCOPED_RE.sub("", text.strip())).strip())))
    first = _TAG_RE.match(body)
    tagged = anchor_steady(body) if first and not _cue(first.group(1)) else anchor_steady(f"{_steady_tag(plain)} {body}")
    return apply_pace(tagged, pace)


def _normalize(tagged, original, pace=0.0):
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
    body = add_hesitations(distribute_tags(enhance_punctuation(
        re.sub(r"[ \t]+", " ", "".join(parts)).strip())))
    return apply_pace(anchor_steady(f"{tone or _steady_tag(plain)} {body}"), pace)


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


def direct(text, provider=None, timeout=None, pace=0.0):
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
            normalized = _normalize(tagged, text, pace)
            if normalized:
                return normalized
    return rule_tag(text, pace)
