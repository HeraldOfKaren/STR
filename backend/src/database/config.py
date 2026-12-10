import os
from pathlib import Path

from sqlalchemy.engine import URL, make_url


def get_database_url() -> URL:
    configured_url = os.environ.get("DATABASE_URL")
    if configured_url is not None:
        return make_url(configured_url)

    database_file = Path(__file__).resolve().parents[3] / "data" / "str.db"
    return URL.create("sqlite", database=database_file.as_posix())
