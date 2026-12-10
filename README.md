# Ready Room (STR)

## Database and local development

The backend uses SQLite with synchronous SQLAlchemy sessions. The application and Alembic share the `DATABASE_URL` setting. Outside Docker, leaving it unset uses `data/str.db` in the repository, regardless of the current working directory. Create the parent directory for a custom SQLite URL and set `DATABASE_URL` before running both Alembic and Uvicorn.

From the repository root in PowerShell, install the dependencies, apply migrations, and start the standalone API on port `8000`. These commands assume `backend/.venv` already exists.

```powershell
New-Item -ItemType Directory -Force data | Out-Null
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\backend\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\backend\.venv\Scripts\python.exe -m uvicorn backend.src.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir backend/src
```

For example, set `$env:DATABASE_URL = 'sqlite:///data/str-dev.db'` from the repository root to use a separate SQLite file. See [Quality checks](#quality-checks) for the backend test command.

Docker defaults to `DATABASE_URL=sqlite:////data/str.db`. The container applies `alembic upgrade head` as UID/GID `10001` before starting Uvicorn. The `/data` mount must allow that user to write the database and its WAL sidecar files. Mount persistent storage there to retain the database across container replacements.

## Ready Room domain API

On first startup with an empty domain database, Ready Room initializes a fictional administrative workload for Maverick. It includes recurring briefs, reports and paperwork, linked source notes, fixed appointments, and historical completions. A database marker keeps startup from reseeding. An existing workload is preserved. Demonstration dates are relative to the first initialization in the user's timezone.

| Resource | Endpoints |
| --- | --- |
| Commitments | `GET` and `POST /api/commitments`, `GET` and `PATCH /api/commitments/{id}`, `PATCH /api/commitments/{id}/progress`, `POST /api/commitments/{id}/complete`, `POST /api/commitments/{id}/cancel`, `POST /api/commitments/{id}/obe` |
| Recurrences | `GET` and `POST /api/recurrences`, `GET` and `PATCH /api/recurrences/{id}`, `POST /api/recurrences/{id}/generate` |
| Captures | `POST /api/captures`, `GET /api/captures/{id}` |
| Preferences | `GET` and `PATCH /api/preferences` |

Docker exposes the OpenAPI UI at `/api/docs`. In standalone FastAPI development, omit `/api` from the endpoints above. Commitment lists accept `status`, `commitment_type`, `search`, `from_at`, and `to_at`. Date filters include overlapping fixed intervals and flexible deadlines within the bounds. Undated work appears in unbounded lists. Results sort by start or deadline, with undated work last and ID breaking ties.

Fixed commitments require a start and end. Flexible commitments require an effort estimate and may be undated. Progress changes only on explicit updates, and remaining effort is calculated from progress. Completion, cancellation, and OBE (Overcome by Events) retain records and are terminal for progress. Marking an open or in-progress commitment OBE preserves its progress, deadline, and capture link without setting a completion timestamp. Use `status=OBE` to find these records. Captures retain the original source text and may link to more than one commitment.

API timestamps require a UTC offset and are returned in UTC. SQLite stores UTC instants without an offset. Preferences and recurrence times use local wall time in the configured IANA timezone. Defaults are `America/Denver`, Monday–Friday (weekday values `0`–`4`), 08:00–17:00, and a 20% capacity reserve. These are demonstration settings. For daylight saving transitions, recurrence times use the first occurrence of a repeated local time and move forward across a skipped local time.

Daily, weekly, monthly, and quarterly recurrences generate from their anchor within the next 30 local calendar dates, including today. Monthly and quarterly patterns clamp to the last day of shorter months, then return to the anchor day when possible. A fixed occurrence starts at `local_time` and has the configured duration in elapsed minutes. A flexible occurrence is due at `local_time`. Set `active` through `PATCH` to pause or resume generation. Edits, reactivation, and timezone changes apply to newly generated dates. Existing occurrences and their histories are retained, and days outside the rolling window are not backfilled.

## Capacity-aware Scan

`GET /api/scan` returns a fresh assessment at the server's current time. It generates relevant recurring occurrences first. The response includes the evaluation time and timezone, the inclusive 30-local-day horizon, daily working and occupied minutes, capacity reserved and allocated, workload totals, counts by classification, and commitment summaries. Each summary includes a classification and explanation, relevant times, and attention or recovery dates and effort figures where applicable. A flag distinguishes a fixed interval in progress from a future one. The response also identifies high-importance overdue commitments while retaining the entire list.

Scan subtracts elapsed time and merged fixed intervals from working periods, then applies the configured reserve. Completed fixed appointments still occupy their scheduled time. Cancelled and OBE appointments release it. Dated flexible work uses confirmed progress, gets capacity in deadline order, and allocates backward up to the exact deadline. Equal deadlines favor higher importance, then lower ID. The earliest allocated local date is the attention date.

Overdue work gets an illustrative allocation from capacity left after future deadlines, with higher importance and then older deadlines first. Undated work is tracked separately and gets a `REVIEW` classification seven local calendar days after its last meaningful update or creation. Work outside the window gets `OUTSIDE_HORIZON` and is excluded from the shortfall estimate. Calculations assume divisible work and estimate feasibility under the current allocation heuristic.

In the seeded example evaluated Monday, December 7 at 08:00 Denver time, the 240-minute Friday report can start Thursday. Adding a fixed Thursday 10:00–17:00 appointment moves its attention date to Wednesday. An additional large item due Thursday leaves 48 minutes for the Friday report and a 192-minute shortfall. Confirming 50% progress reduces the shortfall to 72 minutes. Marking the obsolete Thursday item OBE restores enough capacity for the remaining report work to start Thursday.

Migration `0004_attention_disposition` preserves existing commitments and tracks meaningful user updates. Downgrading to `0003` is blocked while OBE records exist because the earlier schema cannot retain that disposition.

## Angular development

With the standalone FastAPI server running on port `8000`, run these commands from the repository root in a second terminal.

```powershell
cd frontend
npm ci
npm start
```

Open `http://localhost:4200`. The Angular development server loads `frontend/proxy.conf.json` automatically. It forwards `/api/**` to `http://localhost:8000` and strips `/api` because the standalone FastAPI app serves its routes directly. The browser sends requests to the Angular origin. Docker serves the Angular build and FastAPI's `/api` mount from the same origin, so the development proxy is unnecessary there.

Keep feature code in `frontend/src/app/features/`. Standalone components render the UI and hold view state in signals. Inject services that return typed `HttpClient` observables for API calls. Use relative `/api/` URLs in application code. The shared HTTP interceptor distinguishes network failures from HTTP responses and keeps the original error available. Components choose what to show and when to offer a retry.

From `frontend/`, run `npm run build` for the production build. See [Quality checks](#quality-checks) for the Angular lint and coverage commands.

## Run the complete application in Docker

From the repository root, build the image and run it with a named data volume.

```powershell
docker build -t str-demo .
docker run --rm -p 127.0.0.1:8000:8080 -v str-data:/data str-demo
```

Open `http://localhost:8000`. Reuse `str-data` on later runs to keep the counter.

## Persistent demo counter

`GET /api/counter` returns the current value. `POST /api/counter/increment` atomically adds one and returns the committed value. Both return HTTP 200 with a JSON object containing one integer field, for example `{"value":1}`.

```powershell
curl.exe http://localhost:8000/api/counter
curl.exe -X POST http://localhost:8000/api/counter/increment
```

The migration seeds the counter at zero once. To keep its value across container replacements or Render deployments, reuse the same persistent `/data` mount and database URL. When running the standalone FastAPI app from the local development section, use `/counter` and `/counter/increment` without the `/api` prefix.

The verification page shows backend health and the value returned by the API. If an increment fails, select **Refresh counter** to check whether the server saved it. The page only retries reads when you ask it to.

## API health check

The Docker image exposes `GET /api/health`. The endpoint requires no authentication and returns HTTP 200 with `Content-Type: application/json` and the following body.

```json
{"status":"healthy"}
```

If the container is published on local port `8000`, use `http://localhost:8000/api/health`. The GitHub Actions smoke test checks this endpoint.

Set the Render service’s Health Check Path to `/api/health`. [Render health check documentation](https://render.com/docs/health-checks)

## Build version

`GET /api/version` returns `{"version":"<full Git SHA>"}` with `Cache-Control: no-store`. GitHub Actions passes its full commit SHA as the Docker build argument `BUILD_SHA`. A manual `docker build` defaults to `local`. The verification page shows the first seven characters of the SHA in its footer, with the full version available in the API and the footer tooltip.

## Quality checks

Use Python 3.14 for backend checks to match the production image, and Node.js 26 for Angular checks to match the frontend build stage. From the repository root in PowerShell, run the backend checks with `backend/.venv` activated.

```powershell
python -m pip install -r backend/requirements-dev.txt
python -m ruff check --config backend/ruff.toml backend .github/scripts
python -m ruff format --check --config backend/ruff.toml backend .github/scripts
python -m pytest backend/tests --cov=backend/src --cov-config=backend/.coveragerc --cov-report=term-missing --cov-report=html:coverage/backend
```

From `frontend/`, run ESLint and the Angular test runner with Vitest coverage.

```powershell
npm ci
npm run lint
npm run test:ci
```

HTML reports are written to `coverage/backend/` and `frontend/coverage/` respectively. GitHub Actions uploads them as `backend-coverage` and `frontend-coverage`. Coverage is reported without a minimum threshold. Backend database tests use temporary SQLite files.

## CI/CD and Render deployment

The workflow runs on pushes to `main` and manual dispatch. Backend and frontend quality jobs run in parallel with pip and npm dependency caches. When both pass, GitHub Actions builds one image and starts it with a disposable `/data` volume. The smoke check verifies health, the exact build version, Angular, and a counter increment. It also checks UID/GID `10001` and that Alembic reached the migration head.

The workflow publishes the tested image to the private `ghcr.io/heraldofkaren/str` package with the full Git SHA and `latest` tags. The Render hook receives the full-SHA image tag. After the hook accepts the request, the workflow waits up to five minutes for `/api/health` and the matching `/api/version`, then checks the frontend and reads the public counter.

Configure these values under the repository’s **Settings → Secrets and variables → Actions**.

| Setting | Value |
| --- | --- |
| Secret `RENDER_DEPLOY_HOOK` | Deploy hook URL for the existing image-backed Render service |
| Repository variable `RENDER_BASE_URL` | Public HTTPS base URL of the STR application |

GitHub Actions publishes using its built-in `GITHUB_TOKEN`. The existing Render service must retain pull access to the private package and its persistent `/data` mount. [Render deploy hook documentation](https://render.com/docs/deploy-hooks)

If a quality job fails, rerun the same commands locally and inspect the coverage artifact when available. If the container smoke test fails, check the workflow’s container logs for migration and startup errors. If Render rejects the hook, check the workflow’s HTTP status and the service’s configured registry and hook. If verification times out, compare the expected and last observed SHA in the job log, then inspect the corresponding deploy and startup logs in Render.
