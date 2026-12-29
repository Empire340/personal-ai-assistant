# Frontend interaction audit

Scope: requested `web/` routes and shared navigation, checked against the current route and UI implementation.

| Surface | Interactive elements checked | Status |
| --- | --- | --- |
| Landing (`/`) | Brand/home link; Features, How it works, Studio, FAQ anchors; sign-in links; Ask anything form sends `prompt` to `/sign-in?prompt=...`; prompt examples; feature links; Voice and Reply links; FAQ disclosures; footer links | Pass. Navigation points to implemented anchors or `/sign-in`; prompt is persisted on sign-in. |
| Sign in (`/sign-in`) | Back home; email/password form; sign-in and account creation submit; mode switch | Pass. Form calls the existing auth API and routes successful sessions to dashboard. |
| Dashboard shell | Sidebar and horizontally scrollable mobile navigation: Home, AI, Voice Chat, Conversations, Studio, Voice Studio, Settings, and confirmed-admin-only Admin; header links for Voice Chat and Voice Studio; overlay toggle; brand home link; sign out | Pass. Voice Chat and Voice Studio are separate expandable sidebar categories with distinct captions and active states. Studio hub is not active on Voice Studio. Admin starts hidden and appears only after `/me` (top-level or `user.is_admin`) confirms admin, with `/admin/me` used only when `/me` returns 404. |
| Dashboard home (`/dashboard`) | Chat, Voice, Reply card row; primary chat card; Studio and Settings cards; recent conversation links; view all; empty state; thought starter | Pass. Links route to implemented pages. |
| AI Assistant (`/dashboard/ai`) | Suggested prompt buttons; composer submit/Enter; send button | Pass. Buttons submit to existing `/chat` API; send is disabled for empty input or while busy. |
| Conversations (`/dashboard/conversations`) | New conversation; empty-state CTA | Pass. Both route to AI Assistant. Conversation rows are informational records. |
| Studio (`/dashboard/studio`) | Voice and Reply tool links | Pass. Both route to implemented Studio pages. Writing, Image, Video, Research, and Planning are non-clickable and labeled Coming soon. |
| Voice Chat (`/dashboard/voice-chat`) | Distinct Voice Chat sidebar category, header link, and mobile link | Pass. Category caption describes talking to the AI; route remains separate from Voice Studio. |
| Voice Studio (`/dashboard/studio/voice`) | Distinct Voice Studio sidebar category, header link, and mobile link; Studio back link; text and reference inputs; emotion tag controls; generate; audio playback; format downloads; Discord webhook send; caption copy | Pass. Studio hub card remains linked. Actions use the existing `/voice` and `/voice/tags` endpoints or browser audio/clipboard/download features. |
| Reply Studio (`/dashboard/studio/reply`) | Studio back link; message and tone inputs; generate; copy reply | Pass. Generation calls existing `/reply`; copy uses the browser clipboard. |
| Settings (`/dashboard/settings`) | In-page section links including Overlay / PiP; profile and account status; memory display; synchronized overlay switch | Pass. Index links target real sections. Built status and memory count remain visible; unbuilt controls are labeled Coming soon and are not presented as buttons. |
| Overlay / PiP | Dashboard floating button and panel, clipboard paste/copy, `/reply` generation, tone selection, tag cleanup, synchronized header/settings switches, Document PiP where available, PWA share target | Implemented. Browser-specific PiP, clipboard permissions, PWA installation, and API responses need runtime verification. PiP falls back honestly to the in-app panel. |
| Owner Control (`/dashboard/admin`) | `/me` then `/admin/me` admin check; `/admin/status`; `/admin/teach`; filtered `/admin/memories` with PATCH and soft-forget DELETE; glob owner rules with enable/disable endpoints; pending approvals; nested config PATCH | Rewired to the known contract. Status, memories, rules, approvals, and config load independently with section retry/error states. Runtime responses still need verification against a live backend. |

Visual pass: white and red (#e10600) letter-heading layout with Fraunces headings and Manrope body styling across landing and dashboard surfaces. Brand orbs and AI message avatars use only `/musk-ai-logo.webp`; unused `public/logo-1.svg`, `public/logo-2.svg`, and `public/logo-3.svg` were removed. Decorative listening/thinking and hover motion is static; loading and typing feedback remain.

No disabled Studio tools or unbuilt Settings controls are clickable. No dead `href="#"` links were found in the audited surfaces.
