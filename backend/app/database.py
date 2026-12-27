from pathlib import Path

from sqlalchemy import Engine, create_engine, make_url
from sqlalchemy.pool import StaticPool

from .config import PROJECT_ROOT, Settings


def build_engine(settings: Settings) -> Engine:
    url = make_url(settings.database_url)
    if url.get_backend_name() == "sqlite":
        if url.database in (None, "", ":memory:"):
            return create_engine(
                url, poolclass=StaticPool,
                connect_args={"autocommit": False, "check_same_thread": False},
            )
        if url.query.get("uri") != "true":
            url = url.set(database=str(PROJECT_ROOT / Path(url.database)))
        return create_engine(url, connect_args={"autocommit": False})
    return create_engine(url)
