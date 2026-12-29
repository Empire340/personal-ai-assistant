# Personal AI web

## Run locally

1. Copy `.env.example` to `.env.local` and set `NEXT_PUBLIC_API_URL` to the API origin (default `http://localhost:8000`).
2. Run `npm install`.
3. Run `npm run dev` and open `http://localhost:3000`.

The app stores the access token and email in browser local storage. The API is responsible for authentication and user isolation. Start the FastAPI service separately before using sign-in or dashboard data.

## Production container

Build with `docker build -t personal-ai-web .`, then run with `PORT` set by the platform. `NEXT_PUBLIC_API_URL` is baked into the client bundle at build time, so set it during the build environment when producing a deployment image.

## Reply overlay, Picture-in-Picture, and sharing

The dashboard reply overlay is enabled by default and can be turned off in the header or in Settings → Overlay / Picture-in-Picture. It accepts pasted or shared text and generates replies through the existing authenticated `/reply` API. The Pop out control uses Document Picture-in-Picture only in browsers that expose that API; otherwise the in-app floating panel remains available. Clipboard paste and copy depend on browser permission and secure-context support, so the panel reports access errors and supports manual paste/copy.

The web manifest includes a GET share target for `/dashboard`. Its shared title, text, and URL are placed into the reply overlay when the app is opened from a share action. The share target only works after installing the site as a PWA. Some browsers require a service worker for installability; this change does not add one, so installation support depends on the browser and existing deployment setup.

For a true overlay on top of other apps, use the Expo scaffold in `../mobile` and build a native app or development client; Expo Go cannot provide that capability. Android needs the `SYSTEM_ALERT_WINDOW` permission. iOS does not allow drawing over other apps; Picture-in-Picture and a share extension are the available native routes.
