# Personal AI Assistant

A direct, local-first browser interface for chat, personal memory, and backups.
The interface runs on the owner's computer. It does not depend on a Muse VM.

## Open the interface

From this project directory, install the UI dependency and start the app:

```bash
python3 -m pip install -r requirements.txt
streamlit run app.py
```

Open **http://localhost:8501** in a browser. The app creates its local SQLite
database at `data/personal_ai.db`.

The default provider is **mock**. It works offline, and its replies are clearly
labeled in the Connection panel as demo replies. It is not the owner's AI.
Chat, memory, and backup screens can be opened without an API key or API usage.

## V8: connect a real model

The OpenAI provider is implemented and selected through environment variables.
When ready, set the owner's chosen model and API key in the same shell used to
launch Streamlit:

```bash
export PA_PROVIDER=openai
export PA_MODEL=your-model-name
export OPENAI_API_KEY=your-api-key
streamlit run app.py
```

The key is read from the environment, not displayed in the interface. If the
provider is selected but the model or key is missing, the app shows the missing
configuration instead of failing during startup. No model call is made until a
chat message is submitted.

## CLI

The command-line interface works with Python's standard library:

```bash
python3 -m personal_ai.cli chat "remember that my name is Musk"
python3 -m personal_ai.cli memories
python3 -m personal_ai.cli chat "what is my name?"
python3 -m personal_ai.cli backup
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `PA_DB_PATH` | `data/personal_ai.db` | SQLite database location |
| `PA_PROVIDER` | `mock` | `mock` or `openai` |
| `PA_MODEL` | — | Model name for the OpenAI provider |
| `OPENAI_API_KEY` | — | API key read from the environment |

## Owner direction 2026-12-26
Integrate into Musk's apps/social media, learn how he chats there, eventually reply/act in his style in those areas. Phone interface first.
