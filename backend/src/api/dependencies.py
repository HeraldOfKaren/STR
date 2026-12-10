from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from sqlalchemy.orm import Session

from ..database.engine import create_database_engine
from ..database.session import create_session_factory, session_scope
from ..services.ready_room import ReadyRoomService


@asynccontextmanager
async def database_lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = create_database_engine()
    app.state.session_factory = create_session_factory(engine)
    try:
        with session_scope(app.state.session_factory) as session:
            ReadyRoomService(session).initialize()
        yield
    finally:
        engine.dispose()


def get_db_session(request: Request) -> Iterator[Session]:
    with session_scope(request.app.state.session_factory) as session:
        yield session
