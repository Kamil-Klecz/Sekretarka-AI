from pathlib import Path
from sqlite3 import Connection

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine, URL
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import ConnectionPoolEntry


DEFAULT_DB_PATH = Path(__file__).resolve().parents[2] / "data" / "sekretarka.sqlite3"


class Base(DeclarativeBase):
    pass

# Tworzenie silnika
def create_db_engine(path: Path) -> Engine:
    engine = create_engine(URL.create("sqlite", database=str(path)))

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection: Connection, _connection_record: ConnectionPoolEntry) -> None:
        cursor = connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys = ON") # Włączmy sprawdzanie kluczy obcych
        finally:
            cursor.close()

    return engine
