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

st.set_page_config(page_title="Personal AI Assistant", page_icon="🧠")

# Streamlit Cloud secrets -> environment for the provider config.
for _key in ("PA_PROVIDER", "PA_MODEL", "OPENROUTER_API_KEY", "OPENAI_API_KEY"):
    try:
        if _key in st.secrets and not os.environ.get(_key):
            os.environ[_key] = str(st.secrets[_key])
    except Exception:
        pass
st.title("Personal AI Assistant")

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

chat_tab, memory_tab, backup_tab = st.tabs(["Chat", "Memory", "Backup"])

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
