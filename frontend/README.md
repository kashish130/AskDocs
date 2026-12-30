# AskDocs frontend

The web app for AskDocs: an immersive landing page and the workspace where people
upload documents, ask questions and follow every answer back to its source passage.

Stack: Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4,
three.js with React Three Fiber (the landing scene), GSAP + Lenis (scroll), Motion (UI).

## Run it (Windows PowerShell)

The backend must be running first (see the root README), on http://localhost:8000.

```powershell
cd frontend
npm install
npm run dev
```

Open http://localhost:3000.

The browser only ever talks to this Next.js server. Requests to `/api/...` are forwarded
to the backend (see `next.config.ts`), so the backend needs no CORS settings.
To point at a backend somewhere else, set `ASKDOCS_API_URL` before starting:

```powershell
$env:ASKDOCS_API_URL = "http://localhost:8000"
npm run dev
```

## Checks

```powershell
npx tsc --noEmit
npm run lint
npm run build
```

## Where things are

| Path | What it is |
| --- | --- |
| `src/app/page.tsx` | Landing page |
| `src/app/workspace/` | Sign-in, organisation picker, and the per-organisation pages |
| `src/components/landing/` | Landing sections, the WebGL paper scene and its SVG fallback |
| `src/components/workspace/` | Ask, Documents, Members and Usage views, auth screen, app shell |
| `src/components/answer/AnswerText.tsx` | Turns `[n]` in answers into clickable citation chips |
| `src/lib/api.ts` | Every backend call, typed, with friendly error messages |
| `src/lib/auth.tsx` | Sign-in state (the token is kept in `localStorage`) |
| `src/lib/types.ts` | Response shapes from the backend |

## Accessibility and fallbacks

- `prefers-reduced-motion`: smooth scrolling and scene motion are switched off, and the scene
  redraws only when you scroll.
- No WebGL, or the scene crashes: a static SVG poster is shown instead.
- Touch devices get fewer paper sheets in the scene.
