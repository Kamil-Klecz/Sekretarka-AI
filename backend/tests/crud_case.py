from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from backend.db.database import create_db_engine
from backend.db.init_db import init_db


class CrudTestCase(TestCase):
    def setUp(self) -> None:
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "data.db"
        init_db(self.path)
        self.engine = create_db_engine(self.path)
        self.addCleanup(self.engine.dispose)
