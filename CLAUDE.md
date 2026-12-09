# STR repository guide

## Project layout

- `backend/src/main.py` defines the FastAPI app, its starter endpoints, and the Pydantic request model.
- `frontend/` is the Angular application. Application code lives in `frontend/src/app/`, routes are defined in `app.routes.ts`, and global styles live in `frontend/src/styles.css`.
- `documents/Decision_Log.docx` contains project decisions. Check it when a change depends on a prior decision.

## Local development

Run the backend from the repository root in PowerShell using the existing backend virtual environment.

```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn src.main:app --app-dir backend --reload --reload-dir backend/src
```

FastAPI's interactive API documentation is available at `http://127.0.0.1:8000/docs` while the server is running. Install backend dependencies from `backend/requirements.txt` when setting up a new virtual environment.

Run frontend commands from `frontend/`.

```powershell
npm ci
npm start
```

Angular serves the app at `http://localhost:4200/`. Use `npm run build` for a production build and `npm test` for unit tests.

## Docker

Build and run the image from the repository root.

```powershell
docker build -t str-demo .
docker run --rm -p 127.0.0.1:8000:8080 str-demo
```

The local mapping binds to loopback on host port `8000` and forwards to Uvicorn on container port `8080`. Angular is at `http://127.0.0.1:8000/`, Swagger UI is at `http://127.0.0.1:8000/api/docs`, and the OpenAPI schema is at `http://127.0.0.1:8000/api/openapi.json`. Use same-origin `/api/` URLs for Angular requests to FastAPI.

To publish on the Docker host's network interfaces, run:

```powershell
docker run --rm -p 8080:8080 str-demo
```

If a hosting platform injects a `PORT` environment variable, Uvicorn listens on that port. When publishing ports with Docker directly, match the right side of `-p` to the container's `PORT`.

```powershell
docker run --rm -e PORT=9000 -p 9000:9000 str-demo
```

From another machine, use the Docker host's reachable hostname or IP address and the published host port.

The image sets `DATABASE_URL=sqlite:////data/str.db` and makes `/data` writable by the application user. When SQLite support is implemented, mount a persistent volume at `/data` to retain database files across container replacements. A mounted directory must be writable by UID/GID `10001`.
