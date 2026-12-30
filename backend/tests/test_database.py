import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from threading import Barrier

from sqlalchemy.exc import IntegrityError

from backend.db.database import create_db_engine
from backend.db.init_db import init_db


DOCUMENT = """
    INSERT INTO documents (filename, file_path, sha256, page_count)
    VALUES ('test.pdf', 'files/test.pdf', 'test-hash', 2)
"""
CHUNK = """
    INSERT INTO chunks (document_id, page_number, chunk_index, text, embedding)
    VALUES (?, 1, 0, 'test chunk', X'0102')
"""
CONVERSATION = "INSERT INTO conversations DEFAULT VALUES"
MESSAGE = """
    INSERT INTO messages (conversation_id, position, role, content)
    VALUES (?, 0, 'user', 'test message')
"""
API_KEY = """
    INSERT INTO api_keys (provider, name, encrypted_key)
    VALUES ('provider', 'primary', X'0304')
"""

TABLE_COLUMNS = {
    "documents": {
        "filename": "TEXT", "file_path": "TEXT", "sha256": "TEXT",
        "created_at": "TEXT", "page_count": "INTEGER",
    },
    "chunks": {
        "document_id": "INTEGER", "page_number": "INTEGER", "chunk_index": "INTEGER",
        "text": "TEXT", "embedding": "BLOB",
    },
    "conversations": {"title": "TEXT", "created_at": "TEXT"},
    "messages": {
        "conversation_id": "INTEGER", "position": "INTEGER", "role": "TEXT", "content": "TEXT",
    },
    "api_keys": {"provider": "TEXT", "name": "TEXT", "encrypted_key": "BLOB"},
}
UNIQUE_COLUMNS = {
    "documents": {("sha256",)},
    "chunks": {("document_id", "chunk_index")},
    "conversations": set(),
    "messages": {("conversation_id", "position")},
    "api_keys": {("provider", "name")},
}


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "nested" / "data.db"
        init_db(self.path)
        self.engine = create_db_engine(self.path)
        self.addCleanup(self.engine.dispose)

    def test_creates_expected_schema(self):
        self.assertTrue(self.path.is_file())
        with self.engine.connect() as connection:
            tables = set(connection.exec_driver_sql("""
                SELECT name FROM sqlite_master
                WHERE type = 'table' AND name <> 'sqlite_sequence'
            """).scalars())
            self.assertEqual(tables, set(TABLE_COLUMNS))

            for table, columns in TABLE_COLUMNS.items():
                with self.subTest(table=table):
                    schema = connection.exec_driver_sql(f"PRAGMA table_info({table})").mappings().all()
                    primary_key = [row for row in schema if row["pk"]]
                    self.assertEqual(
                        [(row["name"], row["type"], row["pk"]) for row in primary_key],
                        [("id", "INTEGER", 1)],
                    )
                    non_primary = {row["name"]: row["type"] for row in schema if not row["pk"]}
                    self.assertEqual(non_primary, columns)
                    nullable = {row["name"] for row in schema if not row["pk"] and not row["notnull"]}
                    self.assertEqual(nullable, {"title"} if table == "conversations" else set())

                    indexes = connection.exec_driver_sql(
                        f"PRAGMA index_list({table})"
                    ).mappings().all()
                    unique_columns = {
                        tuple(connection.exec_driver_sql(
                            "SELECT name FROM pragma_index_info(?) ORDER BY seqno", (index["name"],)
                        ).scalars())
                        for index in indexes if index["unique"]
                    }
                    self.assertEqual(unique_columns, UNIQUE_COLUMNS[table])

            for table, source, target in [
                ("chunks", "document_id", "documents"),
                ("messages", "conversation_id", "conversations"),
            ]:
                with self.subTest(table=table):
                    foreign_keys = connection.exec_driver_sql(
                        f"PRAGMA foreign_key_list({table})"
                    ).mappings().all()
                    self.assertEqual(
                        [(row["from"], row["table"], row["to"]) for row in foreign_keys],
                        [(source, target, "id")],
                    )

    def test_ids_are_not_reused_after_delete(self):
        with self.engine.begin() as connection:
            parent_ids = {}
            for table, insert, parent in [
                ("documents", DOCUMENT, None),
                ("conversations", CONVERSATION, None),
                ("chunks", CHUNK, "documents"),
                ("messages", MESSAGE, "conversations"),
                ("api_keys", API_KEY, None),
            ]:
                with self.subTest(table=table):
                    parameters = (parent_ids[parent],) if parent else ()
                    first = connection.exec_driver_sql(insert, parameters).lastrowid
                    connection.exec_driver_sql(f"DELETE FROM {table} WHERE id = ?", (first,))
                    second = connection.exec_driver_sql(insert, parameters).lastrowid
                    self.assertGreater(second, first)
                    parent_ids[table] = second

    def test_unique_and_not_null_constraints(self):
        with self.engine.begin() as connection:
            document_id = connection.exec_driver_sql(DOCUMENT).lastrowid
            conversation_id = connection.exec_driver_sql(CONVERSATION).lastrowid
            connection.exec_driver_sql(CHUNK, (document_id,))
            connection.exec_driver_sql(MESSAGE, (conversation_id,))
            connection.exec_driver_sql(API_KEY)

            for statement, parameters in [
                (DOCUMENT, ()), (CHUNK, (document_id,)),
                (MESSAGE, (conversation_id,)), (API_KEY, ()),
            ]:
                with self.assertRaisesRegex(IntegrityError, "UNIQUE constraint failed"):
                    connection.exec_driver_sql(statement, parameters)

            for table, columns in TABLE_COLUMNS.items():
                column = "created_at" if table == "conversations" else next(iter(columns))
                with self.subTest(table=table):
                    with self.assertRaisesRegex(IntegrityError, "NOT NULL constraint failed"):
                        connection.exec_driver_sql(f"UPDATE {table} SET {column} = NULL")

    def test_enforces_foreign_keys_on_each_connection(self):
        with self.engine.connect() as first, self.engine.connect() as second:
            for connection in [first, second]:
                self.assertEqual(connection.exec_driver_sql("PRAGMA foreign_keys").scalar_one(), 1)

            with self.assertRaisesRegex(IntegrityError, "FOREIGN KEY constraint failed"):
                first.exec_driver_sql(CHUNK, (1,))
            first.rollback()
            with self.assertRaisesRegex(IntegrityError, "FOREIGN KEY constraint failed"):
                second.exec_driver_sql(MESSAGE, (1,))

    def test_timestamps_default_to_utc_and_accept_explicit_values(self):
        explicit = "1999-12-31T23:59:58Z"
        with self.engine.begin() as connection:
            before = datetime.now(timezone.utc).replace(microsecond=0)
            document_id = connection.exec_driver_sql(DOCUMENT).lastrowid
            conversation_id = connection.exec_driver_sql(CONVERSATION).lastrowid
            after = datetime.now(timezone.utc).replace(microsecond=0)

            for table, row_id in [("documents", document_id), ("conversations", conversation_id)]:
                with self.subTest(table=table):
                    actual = connection.exec_driver_sql(
                        f"SELECT created_at FROM {table} WHERE id = ?", (row_id,)
                    ).scalar_one()
                    self.assertRegex(actual, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
                    timestamp = datetime.fromisoformat(actual.replace("Z", "+00:00"))
                    self.assertLessEqual(before, timestamp)
                    self.assertLessEqual(timestamp, after)

            connection.exec_driver_sql("""
                INSERT INTO documents (filename, file_path, sha256, created_at, page_count)
                VALUES ('other.pdf', 'files/other.pdf', 'other-hash', ?, 1)
            """, (explicit,))
            explicit_conversation_id = connection.exec_driver_sql(
                "INSERT INTO conversations (created_at) VALUES (?)", (explicit,)
            ).lastrowid
            self.assertEqual(connection.exec_driver_sql(
                "SELECT created_at FROM documents WHERE sha256 = 'other-hash'"
            ).scalar_one(), explicit)
            self.assertEqual(connection.exec_driver_sql(
                "SELECT created_at FROM conversations WHERE id = ?", (explicit_conversation_id,)
            ).scalar_one(), explicit)

    def test_reinitializing_preserves_data_and_restores_missing_table(self):
        with self.engine.begin() as connection:
            document_id = connection.exec_driver_sql(DOCUMENT).lastrowid
            connection.exec_driver_sql(CHUNK, (document_id,))
            untitled_id = connection.exec_driver_sql(CONVERSATION).lastrowid
            titled_id = connection.exec_driver_sql(
                "INSERT INTO conversations (title) VALUES (?)", ("Planning",)
            ).lastrowid
            connection.exec_driver_sql("DROP TABLE api_keys")

        init_db(self.path)
        init_db(self.path)

        with self.engine.connect() as connection:
            self.assertEqual(connection.exec_driver_sql("SELECT sha256 FROM documents").scalar_one(), "test-hash")
            self.assertEqual(connection.exec_driver_sql("SELECT text FROM chunks").scalar_one(), "test chunk")
            self.assertEqual(
                connection.exec_driver_sql("SELECT id, title FROM conversations ORDER BY id").all(),
                [(untitled_id, None), (titled_id, "Planning")],
            )
            self.assertEqual(connection.exec_driver_sql("SELECT COUNT(*) FROM api_keys").scalar_one(), 0)

    def test_simultaneous_initialization_creates_schema(self):
        path = self.path.parent / "concurrent" / "data.db"
        worker_count = 4
        start = Barrier(worker_count, timeout=10)

        def initialize():
            start.wait()
            init_db(path)

        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = [executor.submit(initialize) for _ in range(worker_count)]
            for future in futures:
                future.result()

        with closing(sqlite3.connect(path)) as connection:
            tables = connection.execute("""
                SELECT name FROM sqlite_master
                WHERE type = 'table' AND name <> 'sqlite_sequence'
            """)
            self.assertEqual({name for (name,) in tables}, set(TABLE_COLUMNS))

    def test_initializing_does_not_migrate_existing_tables(self):
        legacy_path = self.path.with_name("legacy.db")
        with closing(sqlite3.connect(legacy_path, isolation_level=None)) as legacy:
            legacy.execute("CREATE TABLE documents (id INTEGER PRIMARY KEY, title TEXT)")
            legacy.execute("INSERT INTO documents (title) VALUES ('legacy')")

            init_db(legacy_path)

            self.assertEqual(
                [column[1] for column in legacy.execute("PRAGMA table_info(documents)")],
                ["id", "title"],
            )
            self.assertEqual(legacy.execute("SELECT id, title FROM documents").fetchone(), (1, "legacy"))
            self.assertEqual(legacy.execute("SELECT COUNT(*) FROM chunks").fetchone(), (0,))
