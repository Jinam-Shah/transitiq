# api

TransitIQ's FastAPI backend (Phase 8, D-032). Code in `api/src/transitiq_api`:

| File | What it does |
|---|---|
| `main.py` | App factory, request logging (`api.request_log`), CORS |
| `deps.py` | API key / anonymous identification and rate limiting for every `/v1` route |
| `routers/reliability.py` | Routes, stations, ghost trips, bunching, accessibility outages (gold tables) |
| `routers/planner.py`, `planner.py` | The Leave-By Planner on the exported Phase 7 models |
| `routers/live.py`, `mbta.py`, `cache.py` | Cached MBTA V3 proxy (predictions, vehicles, alerts) |
| `weather.py` | Open-Meteo hourly forecast for the planner (cached 30 min) |
| `security.py`, `ratelimit.py` | Hashed API keys; sliding-window limits |
| `routers/ask.py`, `ask/` | Ask TransitIQ (D-040): schema prompt, SQL check, Gemini client, read-only role, agent, limits, evaluation |
| `cli.py` | `transitiq-api serve / create-key / revoke-key / list-keys / stats / vapid-keys / ask-role / ask / ask-eval` |

Runs locally as the `api` Docker Compose service; `api/Dockerfile` installs only
`requirements-api.txt`, so the image stays small enough for a free host (Phase 12).

Configuration (environment): `TRANSITIQ_API_DATABASE_URL` (gold + the `api` schema),
`TRANSITIQ_MODEL_DIR` (a `transitiq-ml export` folder), `MBTA_API_KEY`,
`TRANSITIQ_API_ANON_RPM`, `TRANSITIQ_API_KEY_RPM`, `TRANSITIQ_API_CORS_ORIGINS`; for Ask
TransitIQ `GEMINI_API_KEY`, `TRANSITIQ_ASK_DATABASE_URL` (the read-only role), and optionally
`TRANSITIQ_ASK_MODEL`, `TRANSITIQ_ASK_PER_MINUTE`, `TRANSITIQ_ASK_PER_DAY`,
`TRANSITIQ_ASK_DAILY_BUDGET`.
