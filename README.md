# STR

## Database and local development

The backend uses synchronous SQLAlchemy sessions. The application and Alembic share the `DATABASE_URL` setting. Outside Docker, leaving it unset uses `data/str.db` in the repository, regardless of the current working directory. To use a different database, set `DATABASE_URL` before running both Alembic and Uvicorn. For a custom SQLite URL, create the parent directory first. A non-SQLite URL requires a compatible synchronous driver.

From the repository root in PowerShell, install the dependencies, apply migrations, and start the standalone API on port `8000`. These commands assume `backend/.venv` already exists.

```powershell
New-Item -ItemType Directory -Force data | Out-Null
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\backend\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\backend\.venv\Scripts\python.exe -m uvicorn backend.src.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir backend/src
```

For example, set `$env:DATABASE_URL = 'sqlite:///data/str-dev.db'` from the repository root to use a separate SQLite file. Run the backend test suite with `.\backend\.venv\Scripts\python.exe -B -m unittest discover -s backend/tests -v`.

Docker defaults to `DATABASE_URL=sqlite:////data/str.db`. The container applies `alembic upgrade head` as UID/GID `10001` before starting Uvicorn. The `/data` mount must allow that user to write the database and its WAL sidecar files. Mount persistent storage there to retain the database across container replacements. The initial revision records the migration version and creates no application tables.

## Angular development

With the standalone FastAPI server running on port `8000`, run these commands from the repository root in a second terminal.

```powershell
cd frontend
npm ci
npm start
```

Open `http://localhost:4200`. The Angular development server loads `frontend/proxy.conf.json` automatically. It forwards `/api/**` to `http://localhost:8000` and strips `/api` because the standalone FastAPI app serves its routes directly. The browser sends requests to the Angular origin. Docker serves the Angular build and FastAPI's `/api` mount from the same origin, so the development proxy is unnecessary there.

Keep feature code in `frontend/src/app/features/`. Standalone components render the UI and hold view state in signals. Inject services that return typed `HttpClient` observables for API calls. Use relative `/api/` URLs in application code. The shared HTTP interceptor distinguishes network failures from HTTP responses and keeps the original error available. Components choose what to show and when to offer a retry.

From `frontend/`, run `npm test -- --watch=false` for the Angular tests and `npm run build` for the production build.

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
