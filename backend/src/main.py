from os import getenv

from fastapi import FastAPI, Response
from pydantic import BaseModel

from .api.capture import router as capture_router
from .api.counter import router as counter_router
from .api.dependencies import database_lifespan
from .api.ready_room import register_ready_room
from .api.scan import router as scan_router


class Item(BaseModel):
    name: str
    price: float
    is_offer: bool | None = None


class VersionResponse(BaseModel):
    version: str


app = FastAPI(lifespan=database_lifespan)
app.include_router(counter_router)
register_ready_room(app)
app.include_router(scan_router)
app.include_router(capture_router)


@app.get("/")
async def root():
    return {"message": "Hello World"}


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "healthy"}


@app.get("/version")
async def version(response: Response) -> VersionResponse:
    response.headers["Cache-Control"] = "no-store"
    return VersionResponse(version=getenv("BUILD_SHA") or "local")


@app.get("/items/{item_id}")
def read_item(item_id: int, q: str | None = None):
    return {"item_id": item_id, "q": q}


@app.post("/items/")
def create_item(item: Item):
    return {"item_name": item.name, "item_price": item.price}
