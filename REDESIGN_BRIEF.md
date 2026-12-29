# Personal AI Redesign — Codex Implementation Brief (from Musk, 2026-12-29)

You (Codex) are the primary implementation agent. Muse coordinates only.
Implement a complete redesign. Do not ask repeated questions when reasonable
decisions can be made from the existing app + screenshots.

## Screenshots
10 attached images are different portions of the SAME existing landing page
(top to bottom). Use as reference for what exists — branding, navigation,
hero, AI assistant illustration, feature cards, recommended features, example
prompts, audience sections, FAQ, mobile layout problems — NOT a design to
copy exactly.

## Objective
Transform Personal AI into a polished, premium AI platform. Four areas:
1. Public landing page
2. Authenticated customer dashboard
3. Settings and personalisation experience
4. Dedicated Studio hub for current/future AI tools

Existing identity: black, gold, cream, pink. Musk likes it — refine, do not
discard. Feel like a complete professional AI product, not basic Streamlit.

## Landing page
Premium landing with: professional branding + responsive navigation; powerful
hero; clear Get Started and Explore Features actions; beautiful AI-themed
illustrations; product/dashboard preview; Intelligence, Personality and
Memory sections; AI Chat and Voice Studio features; Reply Studio
introduction; dedicated Studio introduction; How it works; Who it's for;
interactive example prompts; FAQ; professional footer.
Suggested hero headline: "YOUR PERSONAL AI. YOUR WAY."
Sub: An AI that learns how you think, remembers what matters and understands
how you communicate.
Preserve: landing first, sign-in/sign-up only after Get started; branding
"Personal AI by TYWISE"; main heading identity; looping animation if present.

## Customer dashboard
Polished personal workspace: Home, AI Assistant, Conversations, Memory,
Projects, Studio, Settings. Useful quick actions, recent conversations,
available tools. Preserve working chat, Reply-for-me, Voice Studio, admin.

## Studio
Dedicated Studio hub, expandable feature-card architecture: Writing Studio,
Image Studio, Video Studio, Reply Studio, Voice Studio, Research Studio,
Planning/productivity tools. Only show features as operational when they
actually work. Mark unfinished capabilities "Coming Soon". No fake
connected/working states.

## Settings
Organised: Personal Profile, Assistant Personality, Communication
Preferences, Memory, Appearance, Privacy and Security, Permissions,
Notifications, Account. Preserve existing working controls.

## Design quality
Black, warm gold, champagne, cream, subtle pink. Elegant headings, readable
typography, sophisticated cards, controlled gradients, quality
illustrations, subtle animations. Mobile responsiveness critical: excellent
on phones, tablets, desktop.

## Protect existing project (NOT backend replacement)
Preserve: authentication, user isolation, memory system, conversations,
database/storage, permissions, AI providers, existing integrations, working
functionality. Do not weaken security or replace working backend to simplify
redesign. Keep app.py and streamlit_app.py identical if both exist.

## Git / deployment restrictions
Production main untouched (main f8ec80a). Candidate branch:
codex/security-isolation (GitHub tip 6b1d132). This working copy
~/workspace/phase-b-work is full tree + branch overlay; verify state before
starting. Do NOT: modify main, merge, deploy, run production migrations,
change production configuration, expose secrets, discard existing changes.
No deployment without Musk's separate approval. Local commit only if git repo
present and safe; otherwise report files changed.

## Deliverables in final report
Completed landing page; redesigned dashboard; redesigned settings; working
Studio hub; mobile and desktop screenshots (save under redesign-screenshots/
if you can render; otherwise state limitation honestly); testing results
(run existing test suite, report exact pass/fail); files changed; remaining
issues; current branch and commit hash / state.
