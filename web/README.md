# web

TransitIQ's Next.js app (Phase 9, D-034). Server components fetch from the TransitIQ API with a
server-side key; the browser never sees the key. Saved commutes live in Postgres (`app.commutes`)
and are only ever read for their owner.

| Path | What it is |
|---|---|
| `src/app/plan`, `src/app/commutes` | Leave-By Planner; saved commutes (server actions, export, delete all) |
| `src/app/lines`, `src/app/stations`, `src/app/map` | Reliability by time of day, station pages with live predictions, live map |
| `src/app/accessibility`, `src/app/ghost-trips` | Accessibility Watch, Ghost Trip leaderboard |
| `src/app/api/live` | Browser to API proxy for the two live reads the pages poll |
| `src/lib/auth.ts` | NextAuth: GitHub OAuth and an optional demo account, JWT sessions |
| `src/lib/commutes.ts`, `src/lib/db.ts` | Commute validation (zod) and storage |

```bash
npm ci
npm run typecheck && npm test && npm run build
```

Environment: `TRANSITIQ_API_URL`, `TRANSITIQ_API_KEY`, `TRANSITIQ_WEB_DATABASE_URL`,
`NEXTAUTH_URL`, `NEXTAUTH_SECRET`, `GITHUB_ID` / `GITHUB_SECRET`, `DEMO_LOGIN_PASSWORD`.
