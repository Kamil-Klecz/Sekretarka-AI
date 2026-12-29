from pathlib import Path

from . import models  # Register the tables with Base.metadata.
from .database import DEFAULT_DB_PATH, Base, create_db_engine


def init_db(path: Path = DEFAULT_DB_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_db_engine(path)
    try:
        with engine.begin() as connection:
            # Lock before checking for tables so concurrent initializers wait.
            connection.exec_driver_sql("BEGIN IMMEDIATE") # Rozpoczęcie transakcji i zablokowanie bazy danych dla innych procesów
            Base.metadata.create_all(connection)
    finally:
        engine.dispose()


if __name__ == "__main__":
    init_db()
