# Personal AI web

## Run locally

1. Copy `.env.example` to `.env.local` and set `NEXT_PUBLIC_API_URL` to the API origin (default `http://localhost:8000`).
2. Run `npm install`.
3. Run `npm run dev` and open `http://localhost:3000`.

The app stores the access token and email in browser local storage. The API is responsible for authentication and user isolation. Start the FastAPI service separately before using sign-in or dashboard data.

## Production container

Build with `docker build -t personal-ai-web .`, then run with `PORT` set by the platform. `NEXT_PUBLIC_API_URL` is baked into the client bundle at build time, so set it during the build environment when producing a deployment image.
