# STR

## API health check

The Docker image exposes `GET /api/health`. The endpoint requires no authentication and returns HTTP 200 with `Content-Type: application/json` and the following body.

```json
{"status":"healthy"}
```

If the container is published on local port `8000`, use `http://localhost:8000/api/health`. The GitHub Actions smoke test checks this endpoint.

Set the Render service’s Health Check Path to `/api/health`. [Render health check documentation](https://render.com/docs/health-checks)
