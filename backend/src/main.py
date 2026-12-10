from fastapi import FastAPI
from pydantic import BaseModel

from .api.counter import router as counter_router
from .api.dependencies import database_lifespan

class Item(BaseModel):
    name: str
    price: float
    is_offer: bool | None = None

app = FastAPI(lifespan=database_lifespan)
app.include_router(counter_router)

@app.get("/")
async def root():
    return {"message": "Hello World"}

@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "healthy"}

@app.get("/items/{item_id}")
def read_item(item_id: int, q: str | None = None):
    return {"item_id": item_id, "q": q}

@app.post("/items/")
def create_item(item: Item):
    return {"item_name": item.name, "item_price": item.price}
