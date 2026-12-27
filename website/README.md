# Empire's Personal AI

A responsive, GitHub-ready frontend prototype for the personal AI assistant concept: chat that can adapt to a user's style, editable memory, and a Voice Studio for expressive notes.

Product owner and administrator: Musk. Public product branding is Empire's Personal AI.

## Open the prototype

Open `index.html` in a browser. No build step or package installation is required.

The landing page's **Get started** and **Log in** actions open a demo account dialog. Submit an email address to enter the dashboard. From there, use the sidebar or the dashboard cards to move between Chat, Voice Studio, and Memory.

## What works in this prototype

- Responsive public landing page and private dashboard layout
- Clickable navigation between Chat, Voice Studio, and Memory
- Sample local chat interaction and prompt starters
- Voice note editor with browser speech preview where supported
- Text download for a drafted voice note
- Demo memory review screen and sample controls
- Signup/sign-in flow that leads to the demo workspace

## Requested production wiring (not connected in this static prototype)

The keys and accounts below were not provided, and this workspace is not the Empire GitHub repository. Do not put secret values in this static website or in source control.

- AI: OpenRouter `openrouter/free`; `OPENROUTER_API_KEY` belongs in Streamlit Secrets and must be called server-side.
- Voice: Fish Audio, reference `03397b4c4be74759b72533b663fbd001`; `FISH_API_KEY` belongs in Streamlit Secrets. The requested Performance Director and emotion tags need server integration.
- Auth/database: Supabase Auth plus the schema in [`supabase-schema.sql`](supabase-schema.sql). Enable RLS and provision Musk's admin role from a trusted owner account. Admin user creation and role assignment must use a trusted server, never the public anon key.
- Voice-note exports: WhatsApp `.opus`; Telegram and Discord `.ogg` Opus; Signal, iMessage, and Messenger `.m4a`. Instagram, Facebook, and X do not accept external voice-note import in this product flow; offer download/share-sheet routes and label platform API requirements honestly.
- Social publishing: not connected. Do not display posting as successful unless a supported API and the user's connected account confirm success.
- Admin: the current prototype has no `?admin=1` sign-in or separate admin dashboard. The requested users, view-as-customer, storage/usage, and provider/model controls need authenticated admin APIs and audit logging.
- Mobile: no Expo app exists in this workspace. Build it only after the shared backend is connected; start with free device testing.

The current browser preview uses `SpeechSynthesis`, not Fish Audio, and does not produce production emotional audio. The email form and chat replies are demo behavior. There is no real signup, sign-in, persistence, AI call, voice generation, social publish, or authorization in this static prototype.

## Publish with GitHub Pages

1. Add `index.html`, `styles.css`, `state.css`, `app.js`, `README.md`, and `supabase-schema.sql` to the appropriate repository paths.
2. In the repository, open **Settings → Pages**.
3. Under **Build and deployment**, select **Deploy from a branch**, choose the branch containing these files and the `/ (root)` folder, then save.
4. GitHub Pages will show the published site URL in the Pages settings.

The prototype loads Google Fonts from Google Fonts when online and falls back to system fonts if they are unavailable.
