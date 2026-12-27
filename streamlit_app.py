"""Direct browser interface for the Personal AI Assistant.

Run with ``streamlit run app.py``. The default mock provider stays offline and
is labeled as a demo; V8 uses the configured OpenAI provider.
"""

from __future__ import annotations

import json
import os

import streamlit as st

from personal_ai.assistant import Assistant
from personal_ai.providers import ProviderNotConfigured

st.set_page_config(page_title="Empire's Personal AI", page_icon="🧠")

# Streamlit Cloud secrets -> environment for the provider config.
for _key in ("PA_PROVIDER", "PA_MODEL", "OPENROUTER_API_KEY", "OPENAI_API_KEY", "FISH_API_KEY", "FISH_REFERENCE_ID"):
    try:
        if _key in st.secrets and not os.environ.get(_key):
            os.environ[_key] = str(st.secrets[_key])
    except Exception:
        pass

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;800&family=Space+Grotesk:wght@500;700&display=swap');
html,body,[class*="css"]{font-family:'Inter',sans-serif}
h1,h2,h3{font-family:'Space Grotesk',sans-serif}
.hero{padding:2rem;border-radius:24px;background:linear-gradient(135deg,#111827,#312e81,#0ea5e9);color:white;margin-bottom:1rem}
.hero h1{font-size:2.6rem;margin:0}
.hero p{opacity:.9;font-size:1.05rem}
.badge{display:inline-block;padding:.35rem .8rem;border-radius:999px;background:rgba(255,255,255,.18);margin-right:.4rem}
</style>
<div class="hero"><span class="badge">✓ Verified Creator: Musk</span><span class="badge">Personal AI</span>
<h1>Empire's Personal AI</h1><p>Created, developed and owned by Musk. Chat, memory, and your developer instructions in one beautiful dashboard.</p></div>
""", unsafe_allow_html=True)


try:
    if "assistant" not in st.session_state:
        st.session_state.assistant = Assistant.from_env()
except ProviderNotConfigured as exc:
    st.error("The selected provider is not configured yet.")
    st.write(str(exc))
    st.markdown("Set these values in the shell where you start the app:")
    st.code(
        "export PA_PROVIDER=openrouter\n"
        "export PA_MODEL=openrouter/free\n"
        "export OPENROUTER_API_KEY=your-api-key\n"
        "streamlit run app.py",
        language="bash",
    )
    st.caption("The key is read from the environment and is never shown in this page.")
    st.stop()

assistant: Assistant = st.session_state.assistant
store = assistant.store

with st.sidebar:
    st.header("Connection")
    if assistant.provider.name == "mock":
        st.warning("Mock mode: offline demo replies. This is not your AI.")
        st.caption("No model is connected. The app and memory stay local.")
        st.code(
            "PA_PROVIDER=openrouter\nPA_MODEL=openrouter/free\n"
            "OPENROUTER_API_KEY=your-api-key",
            language="text",
        )
        st.caption("Set these in the shell before launching the app to use V8.")
    else:
        st.success(f"Provider: {assistant.provider.name}")
        if assistant.config.model:
            st.caption(f"Model: {assistant.config.model}")

_c1,_c2,_c3 = st.columns(3)
_c1.metric("Memories", len(store.list_memories()))
_c2.metric("Messages", len(store.recent_messages(limit=500)))
_c3.metric("Provider", assistant.provider.name)

def fish_tts(text, reference_id=None):
    import os, urllib.request, json
    key=os.environ.get("FISH_API_KEY","")
    if not key:
        return None
    ref=reference_id or os.environ.get("FISH_REFERENCE_ID","03397b4c4be74759b72533b663fbd001")
    req=urllib.request.Request("https://api.fish.audio/v1/tts",data=json.dumps({"text":text[:1000],"reference_id":ref}).encode(),headers={"Authorization":f"Bearer {key}","Content-Type":"application/json","model":"s3-pro-free"})
    with urllib.request.urlopen(req,timeout=60) as r:
        return r.read()

chat_tab, voice_tab, memory_tab, backup_tab = st.tabs(["Chat", "🎙️ Voice Studio", "Memory", "Backup"])
with chat_tab:
    if st.button("🔊 Speak latest reply"):
        _msgs=[m for m in store.recent_messages(limit=50) if m["role"]=="assistant"]
        if _msgs:
            _audio=fish_tts(_msgs[0]["content"])
            if _audio: st.audio(_audio, format="audio/mp3")
            else: st.info("Add FISH_API_KEY in Streamlit Secrets first.")

with chat_tab:
    for message in store.recent_messages(limit=50):
        with st.chat_message(message["role"]):
            st.write(message["content"])
    prompt = st.chat_input("Ask, or say 'remember that ...'")
    if prompt:
        result = assistant.chat(prompt)
        with st.chat_message("user"):
            st.write(prompt)
        with st.chat_message("assistant"):
            st.write(result.reply)
        st.rerun()

with voice_tab:
    st.markdown("### 🎙️ Empire Voice Studio")
    st.caption("Paste sentence → Add Emotion Tags → Generate Voice. Realistic, natural Fish Audio voice.")
    if "tts_text" not in st.session_state:
        st.session_state.tts_text = "Hello Musk, I am Empire's Personal AI."
    _tts_text = st.text_area("Paste your sentence", key="tts_text", height=140)
    _a,_b = st.columns(2)
    if _a.button("✨ Add Emotion Tags", type="primary"):
        import re as _re
        _sentences=_re.split(r'(?<=[.!?])\s+', st.session_state.tts_text.strip())
        _tagged=[]
        for _sent in _sentences:
            if not _sent: continue
            _low=_sent.lower(); _tag="calm"
            if any(w in _low for w in ("wow","amazing","great","yes","win","celebrat","love")): _tag="excited"
            elif any(w in _low for w in ("sorry","sad","lost","miss")): _tag="sad"
            elif any(w in _low for w in ("secret","quiet","listen closely")): _tag="whispering"
            elif "?" in _sent: _tag="curious"
            elif "!" in _sent: _tag="happy"
            _tagged.append(_sent if _sent.startswith("[") else f"[{_tag}] {_sent}")
        st.session_state.tts_text=" ".join(_tagged); st.rerun()
    if _b.button("🧹 Remove emotion tags"):
        import re as _re
        st.session_state.tts_text=_re.sub(r'\[[^\]]+\]\s*','',st.session_state.tts_text); st.rerun()
    st.write("**Manual emotion**")
    _emotions=["happy","excited","calm","sad","angry","whispering","laughing","serious","surprised","confident","curious","sighing"]
    _cols=st.columns(4)
    for _i,_e in enumerate(_emotions):
        if _cols[_i%4].button(f"[{_e}]", key=f"emo_{_e}"):
            st.session_state.tts_text=f"[{_e}] "+st.session_state.tts_text.lstrip(); st.rerun()
    st.caption("Tagged preview:"); st.code(st.session_state.tts_text)
    _voice_id = st.text_input("Voice / Reference ID", value="03397b4c4be74759b72533b663fbd001")
    _c1,_c2=st.columns(2); _c1.metric("Characters",len(st.session_state.tts_text)); _c2.metric("Model","s3-pro-free")
    if st.button("🎧 Generate Voice", type="primary"):
        if not st.session_state.tts_text.strip(): st.warning("Enter text first.")
        else:
            try:
                with st.spinner("Generating voice..."):
                    _audio=fish_tts(st.session_state.tts_text.strip(), _voice_id.strip())
                if _audio:
                    st.success("Voice ready"); st.audio(_audio,format="audio/mp3")
                    st.download_button("⬇️ Download MP3",_audio,file_name="empire-voice.mp3",mime="audio/mpeg")
                else: st.info('Add FISH_API_KEY = "your key" in Streamlit Secrets, then reboot.')
            except Exception as e: st.error(f"Fish Audio error: {e}")

with memory_tab:
    memories = store.list_memories()
    if not memories:
        st.info("No memories yet.")
    for memory in memories:
        st.write(f"**#{memory.id}** [{memory.status}] {memory.text}")
    query = st.text_input("Forget memories matching")
    if st.button("Forget matching") and query:
        forgotten = assistant.forget(query)
        st.success(f"Forgotten {len(forgotten)} matching memories.")
        st.rerun()

with backup_tab:
    if st.button("Back up database"):
        st.success(f"Backup written: {store.backup_db('data/backups')}")
    st.download_button(
        "Download JSON export",
        data=json.dumps(store.export_dict(), indent=2),
        file_name="personal_ai_export.json",
        mime="application/json",
    )
