"""TTS Performance Director: Musk's exact spec, applied automatically."""
import re
SPEC = """Transform text into natural expressive human voice performance for Fish Audio.
Use square-bracket acting directions before dialogue: [calm but firm], [quietly emotional], [with genuine excitement].
Insert vocal cues where appropriate: [sighs], [laughs], [chuckles], [gasps], [breathes deeply], [long pause]. Avoid unnecessary effects.
Scoped paired tags: <whisper>text</whisper>, <emphasis>text</emphasis>, <slower>text</slower>, <faster>text</faster>, <soft>text</soft>, <stress>text</stress>, <forceful>text</forceful>.
Multiple speakers only for conversations: [speaker: 0], [speaker: 1], consistent identities.
Director's Notes only when needed: Direction: [instruction] / Line: [dialogue].
Emotional continuity/layering sentence to sentence; breathing, pauses, rhythm, emphasis, transitions, conversational imperfections.
Preserve original message exactly: do not rewrite, shorten, expand or change meaning. Only add directions/tags/cues.
Avoid overacting; restraint. Output ONLY the tagged text, no explanation."""
def _words(s):
    s=re.sub(r'\[[^\]]+\]',' ',s); s=re.sub(r'</?[a-z]+>',' ',s)
    return re.findall(r"[a-z0-9']+",s.lower())
def preserves(original, tagged):
    ow,tw=_words(original),_words(tagged)
    if not ow: return False
    # original words must appear in order in tagged
    it=iter(tw)
    return all(any(w==x for x in it) for w in ow)
def rule_tag(text):
    sentences=re.split(r'(?<=[.!?])\s+',text.strip()); out=[]
    for sent in sentences:
        if not sent: continue
        low=sent.lower(); tag="[calm]"
        if any(w in low for w in ("wow","amazing","great","win","celebrat","love")): tag="[with genuine excitement]"
        elif any(w in low for w in ("sorry","sad","lost","miss")): tag="[quietly emotional] [sighs]"
        elif any(w in low for w in ("secret","quiet")): tag="[whispering]"
        elif "?" in sent: tag="[curious]"
        elif "!" in sent: tag="[happy]"
        out.append(sent if sent.startswith("[") else f"{tag} {sent}")
    return " ".join(out)
def direct(text, provider=None):
    text=text.strip()
    if provider is not None and getattr(provider,"name","mock")!="mock":
        try:
            reply=provider.reply(f"{SPEC}\n\nTEXT:\n{text}",[],[])
            tagged=reply.text.strip()
            if tagged and "[" in tagged and preserves(text,tagged):
                return tagged
        except Exception:
            pass
    return rule_tag(text)
