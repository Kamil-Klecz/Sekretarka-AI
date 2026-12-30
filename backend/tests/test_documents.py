import sqlite3
from hashlib import sha256

from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from backend.db.crud.documents import (
    create_document,
    delete_document,
    get_document,
    get_document_by_sha256,
    list_documents,
    update_document,
)
from backend.db.crud.errors import DuplicateDocumentError, RecordNotFoundError
from backend.db.models import Chunk, Document
from backend.tests.crud_case import CrudTestCase


PDF_BYTES = b"%PDF-1.7\n"
DOCUMENT_METADATA = {
    "filename": "test.pdf",
    "file_path": "files/test.pdf",
    "sha256": sha256(PDF_BYTES).hexdigest(),
    "page_count": 2,
}
OTHER_SHA256 = sha256(b"another PDF").hexdigest()


class DocumentTests(CrudTestCase):
    def test_db02_creates_finds_and_rejects_duplicate_document(self):
        digest = DOCUMENT_METADATA["sha256"]
        with Session(self.engine) as session, session.begin():
            self.assertEqual(list_documents(session), [])
            uppercase_metadata = DOCUMENT_METADATA | {"sha256": digest.upper()}
            document = create_document(session, **uppercase_metadata)
            document_id = document.id
            self.assertGreater(document_id, 0)
            self.assertRegex(document.created_at, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
            self.assertEqual(document.sha256, digest)

        with Session(self.engine) as session:
            found = get_document_by_sha256(session, digest.upper())
            self.assertIsNotNone(found)
            self.assertEqual(found.id, document_id)

        duplicate = DOCUMENT_METADATA | {
            "filename": "duplicate.pdf",
            "file_path": "elsewhere/duplicate.pdf",
            "sha256": digest.upper(),
            "page_count": 3,
        }
        with self.assertRaises(DuplicateDocumentError) as raised:
            with Session(self.engine) as session, session.begin():
                create_document(session, **duplicate)
        cause = raised.exception.__cause__
        self.assertIsInstance(cause, IntegrityError)
        self.assertEqual(cause.orig.sqlite_errorcode, sqlite3.SQLITE_CONSTRAINT_UNIQUE)

        with Session(self.engine) as session:
            (stored,) = list_documents(session)
            self.assertEqual(stored.id, document_id)
            for field, value in DOCUMENT_METADATA.items():
                self.assertEqual(getattr(stored, field), value)

    def test_two_sessions_can_both_miss_digest_before_unique_constraint_resolves_race(self):
        digest = DOCUMENT_METADATA["sha256"]
        with Session(self.engine) as first, Session(self.engine) as second:
            with first.begin():
                self.assertIsNone(get_document_by_sha256(first, digest))
                with second.begin():
                    self.assertIsNone(get_document_by_sha256(second, digest))
                original_id = create_document(first, **DOCUMENT_METADATA).id

            with self.assertRaises(DuplicateDocumentError):
                create_document(second, **DOCUMENT_METADATA)
            second.rollback()

            with second.begin():
                new_id = create_document(
                    second, **(DOCUMENT_METADATA | {"sha256": OTHER_SHA256})
                ).id
                self.assertGreater(new_id, original_id)

        with Session(self.engine) as session:
            self.assertEqual(
                [document.id for document in list_documents(session)], [new_id, original_id]
            )

    def test_unique_violation_for_other_column_stays_integrity_error(self):
        with self.engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE UNIQUE INDEX unique_filename ON documents (filename)"
            )
        with Session(self.engine) as session, session.begin():
            create_document(session, **DOCUMENT_METADATA)

        with self.assertRaisesRegex(
            IntegrityError, r"UNIQUE constraint failed: documents\.filename"
        ):
            with Session(self.engine) as session, session.begin():
                create_document(session, **(DOCUMENT_METADATA | {"sha256": OTHER_SHA256}))

    def test_pending_duplicate_is_reported_as_its_own_integrity_error(self):
        with Session(self.engine) as session, session.begin():
            create_document(session, **DOCUMENT_METADATA)

        with self.assertRaisesRegex(
            IntegrityError, r"UNIQUE constraint failed: documents\.sha256"
        ):
            with Session(self.engine) as session, session.begin():
                session.add(Document(**DOCUMENT_METADATA))
                create_document(session, **(DOCUMENT_METADATA | {"sha256": OTHER_SHA256}))

        with Session(self.engine) as session:
            self.assertIsNone(get_document_by_sha256(session, OTHER_SHA256))

    def test_same_message_from_trigger_stays_integrity_error(self):
        with self.engine.begin() as connection:
            connection.exec_driver_sql("""
                CREATE TRIGGER reject_document BEFORE INSERT ON documents
                BEGIN
                    SELECT RAISE(ABORT, 'UNIQUE constraint failed: documents.sha256');
                END
            """)

        with self.assertRaises(IntegrityError) as raised:
            with Session(self.engine) as session, session.begin():
                create_document(session, **DOCUMENT_METADATA)
        self.assertEqual(raised.exception.orig.sqlite_errorcode, sqlite3.SQLITE_CONSTRAINT_TRIGGER)

    def test_database_lock_stays_operational_error(self):
        with self.engine.connect() as writer, Session(self.engine) as session:
            writer.exec_driver_sql("BEGIN IMMEDIATE")
            session.connection().exec_driver_sql("PRAGMA busy_timeout = 0")
            with self.assertRaises(OperationalError) as raised:
                create_document(session, **DOCUMENT_METADATA)
            self.assertEqual(raised.exception.orig.sqlite_errorcode, sqlite3.SQLITE_BUSY)

    def test_update_changes_metadata_and_preserves_identity_and_contents(self):
        with Session(self.engine) as session, session.begin():
            document = create_document(session, **DOCUMENT_METADATA)
            document_id, created_at = document.id, document.created_at
            self.assertIs(update_document(session, document_id, filename="renamed.pdf"), document)
            self.assertEqual(document.file_path, DOCUMENT_METADATA["file_path"])
            self.assertIs(
                update_document(session, document_id, file_path="new/renamed.pdf"), document
            )

        with Session(self.engine) as session:
            stored = get_document(session, document_id)
            self.assertEqual(stored.filename, "renamed.pdf")
            self.assertEqual(stored.file_path, "new/renamed.pdf")
            self.assertEqual(stored.id, document_id)
            self.assertEqual(stored.created_at, created_at)
            self.assertEqual(stored.sha256, DOCUMENT_METADATA["sha256"])
            self.assertEqual(stored.page_count, DOCUMENT_METADATA["page_count"])

    def test_missing_document_results(self):
        with Session(self.engine) as session, session.begin():
            self.assertIsNone(get_document(session, 1))
            self.assertIsNone(get_document_by_sha256(session, OTHER_SHA256))
            self.assertFalse(delete_document(session, 1))
            with self.assertRaises(RecordNotFoundError):
                update_document(session, 1, filename="absent.pdf")

    def test_invalid_inputs(self):
        with Session(self.engine) as session, session.begin():
            document = create_document(session, **DOCUMENT_METADATA)
            invalid_metadata = (
                ("filename", " \t"),
                ("file_path", 5),
                ("sha256", "a" * 63),
                ("sha256", "a" * 64 + "\n"),
                ("sha256", "Ａ" * 64),
                ("sha256", "g" * 64),
                ("sha256", b"a" * 64),
                ("page_count", True),
                ("page_count", 1.0),
                ("page_count", 0),
            )
            for field, invalid in invalid_metadata:
                with self.subTest(field=field, invalid=invalid):
                    with self.assertRaises(ValueError):
                        create_document(session, **(DOCUMENT_METADATA | {field: invalid}))
                    if field == "sha256":
                        with self.assertRaises(ValueError):
                            get_document_by_sha256(session, invalid)

            for invalid_id in (0, -1, True, 1.0, "1"):
                with self.subTest(invalid_id=invalid_id):
                    with self.assertRaises(ValueError):
                        get_document(session, invalid_id)
                    with self.assertRaises(ValueError):
                        update_document(session, invalid_id, filename="renamed.pdf")
                    with self.assertRaises(ValueError):
                        delete_document(session, invalid_id)

            with self.assertRaises(ValueError):
                update_document(session, document.id)
            with self.assertRaises(ValueError):
                update_document(session, document.id, filename="renamed.pdf", file_path=" ")
            self.assertEqual(document.filename, DOCUMENT_METADATA["filename"])

    def test_delete_removes_only_selected_document_and_chunks_and_rolls_back(self):
        pdf_path = self.path.with_name("test.pdf")
        pdf_path.write_bytes(PDF_BYTES)
        with Session(self.engine) as session, session.begin():
            document = create_document(
                session, **(DOCUMENT_METADATA | {"file_path": str(pdf_path)})
            )
            other_document = create_document(
                session, **(DOCUMENT_METADATA | {"sha256": OTHER_SHA256})
            )
            document_id, other_document_id = document.id, other_document.id
            chunk_locations = [(document_id, 0), (document_id, 1), (other_document_id, 0)]
            session.add_all(
                [
                    Chunk(
                        document_id=owner_id,
                        page_number=1,
                        chunk_index=chunk_index,
                        text="text",
                        embedding=b"\x00\x01",
                    )
                    for owner_id, chunk_index in chunk_locations
                ]
            )

        with Session(self.engine) as session:
            document = get_document(session, document_id)
            chunks = session.scalars(select(Chunk).where(Chunk.document_id == document_id)).all()
            self.assertTrue(delete_document(session, document_id))
            self.assertTrue(inspect(document).deleted)
            self.assertTrue(all(inspect(chunk).deleted for chunk in chunks))
            self.assertIsNone(get_document(session, document_id))
            session.rollback()

        with Session(self.engine) as session, session.begin():
            self.assertIsNotNone(get_document(session, document_id))
            embeddings = session.scalars(
                select(Chunk.embedding).where(Chunk.document_id == document_id)
            ).all()
            self.assertEqual(embeddings, [b"\x00\x01", b"\x00\x01"])
            self.assertTrue(delete_document(session, document_id))

        with Session(self.engine) as session:
            self.assertEqual(
                [document.id for document in list_documents(session)], [other_document_id]
            )
            self.assertEqual(session.scalars(select(Chunk.document_id)).all(), [other_document_id])
        self.assertEqual(pdf_path.read_bytes(), PDF_BYTES)
