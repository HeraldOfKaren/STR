from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException

from .main import app as api


class AngularFiles(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as exc:
            accept = Headers(scope=scope).get("accept", "")
            if exc.status_code != 404 or "text/html" not in accept:
                raise
            return await super().get_response("index.html", scope)


frontend = Path(__file__).resolve().parents[2] / "frontend/dist/frontend/browser"

app = FastAPI(openapi_url=None)
app.mount("/api", api)
app.mount("/", AngularFiles(directory=frontend, html=True), name="frontend")
