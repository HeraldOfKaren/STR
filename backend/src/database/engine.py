from sqlite3 import Connection as SQLiteConnection

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, URL, make_url
from sqlalchemy.pool import ConnectionPoolEntry, StaticPool

from .config import get_database_url


def create_database_engine(database_url: str | URL | None = None) -> Engine:
    url = get_database_url() if database_url is None else make_url(database_url)
    if url.get_backend_name() != "sqlite":
        return create_engine(url)

    in_memory = (
        url.database in (None, "", ":memory:", "file::memory:")
        or url.query.get("mode") == "memory"
    )
    pool_options = {"poolclass": StaticPool} if in_memory else {}
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False, "autocommit": False},
        **pool_options,
    )

    @event.listens_for(engine, "connect")
    def configure_sqlite(
        connection: SQLiteConnection, _connection_record: ConnectionPoolEntry
    ) -> None:
        # These PRAGMAs must run outside the transaction opened by sqlite3.
        connection.autocommit = True
        try:
            connection.execute("PRAGMA busy_timeout = 5000").close()
            connection.execute("PRAGMA foreign_keys = ON").close()
            if not in_memory:
                connection.execute("PRAGMA journal_mode = WAL").close()
        finally:
            connection.autocommit = False

    return engine
