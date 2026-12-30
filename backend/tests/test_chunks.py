from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.crud import (
    RecordNotFoundError,
    create_chunk,
    create_document,
    delete_chunk,
    get_chunk,
    get_document_by_sha256,
    list_chunks,
    list_documents,
    update_chunk,
)
from backend.db.models import Chunk
from backend.tests.crud_case import CrudTestCase


DOCUMENT = {
    "filename": "report.pdf",
    "file_path": "files/report.pdf",
    "sha256": "a" * 64,
    "page_count": 2,
}
FIRST_CHUNK = {
    "page_number": 1,
    "chunk_index": 0,
    "text": "  First\nparagraph\n",
    "embedding": b"\x00\x01",
}
SECOND_CHUNK = {
    "page_number": 2,
    "chunk_index": 1,
    "text": "Second paragraph",
    "embedding": b"\x02\x03",
}


class ChunkTests(CrudTestCase):
    def test_create_list_update_and_delete_chunks(self):
        with Session(self.engine) as session, session.begin():
            document = create_document(session, **DOCUMENT)
            other_document = create_document(
                session, **{**DOCUMENT, "sha256": "b" * 64}
            )
            second = create_chunk(session, document_id=document.id, **SECOND_CHUNK)
            first = create_chunk(session, document_id=document.id, **FIRST_CHUNK)
            unrelated = create_chunk(
                session, document_id=other_document.id, **FIRST_CHUNK
            )
            document_id = document.id
            first_id = first.id
            second_id = second.id
            unrelated_id = unrelated.id

        with Session(self.engine) as session, session.begin():
            self.assertEqual(
                [chunk.id for chunk in list_chunks(session, document_id)],
                [first_id, second_id],
            )
            first = get_chunk(session, first_id)
            self.assertEqual(first.text, FIRST_CHUNK["text"])
            self.assertEqual(first.embedding, FIRST_CHUNK["embedding"])

            updated = update_chunk(session, first_id, page_number=2)
            self.assertIs(updated, first)
            self.assertEqual(updated.text, FIRST_CHUNK["text"])
            self.assertEqual(updated.embedding, FIRST_CHUNK["embedding"])
            updated = update_chunk(session, first_id, text="  Revised\n", embedding=b"\x10")
            self.assertEqual(updated.text, "  Revised\n")
            self.assertEqual(updated.embedding, b"\x10")
            update_chunk(session, first_id, embedding=b"\x20")

            self.assertTrue(delete_chunk(session, second_id))
            self.assertFalse(delete_chunk(session, second_id))
            self.assertIsNone(get_chunk(session, second_id))
            with self.assertRaises(RecordNotFoundError):
                update_chunk(session, second_id, page_number=1)

        with Session(self.engine) as session:
            self.assertEqual([chunk.id for chunk in list_chunks(session, document_id)], [first_id])
            self.assertEqual(list_chunks(session, 100), [])
            first = get_chunk(session, first_id)
            self.assertEqual(
                (first.document_id, first.chunk_index, first.page_number, first.text, first.embedding),
                (document_id, 0, 2, "  Revised\n", b"\x20"),
            )
            self.assertIsNotNone(get_chunk(session, unrelated_id))

    def test_validates_chunks_before_mutating_them(self):
        with Session(self.engine) as session, session.begin():
            document = create_document(session, **DOCUMENT)
            valid = {"document_id": document.id, **FIRST_CHUNK}
            for invalid in (
                {"document_id": True},
                {"page_number": 0},
                {"page_number": 1.5},
                {"chunk_index": -1},
                {"text": " \t\n"},
                {"embedding": b""},
                {"embedding": bytearray(b"\x01")},
            ):
                with self.subTest(create=invalid), self.assertRaises(ValueError):
                    create_chunk(session, **{**valid, **invalid})
            self.assertEqual(list_chunks(session, document.id), [])

            chunk = create_chunk(session, **valid)
            for invalid in (
                {},
                {"text": "Replacement needs a vector"},
                {"text": " ", "embedding": b"\x01"},
                {"text": "Replacement with invalid vector", "embedding": b""},
                {"page_number": 0},
            ):
                with self.subTest(update=invalid), self.assertRaises(ValueError):
                    update_chunk(session, chunk.id, **invalid)
            self.assertEqual(chunk.text, FIRST_CHUNK["text"])
            self.assertEqual(chunk.embedding, FIRST_CHUNK["embedding"])
            self.assertEqual(chunk.page_number, FIRST_CHUNK["page_number"])

    def test_requires_an_existing_document(self):
        with (
            self.assertRaisesRegex(IntegrityError, "FOREIGN KEY constraint failed"),
            Session(self.engine) as session,
            session.begin(),
        ):
            create_chunk(session, document_id=1, **FIRST_CHUNK)

    def test_import_rolls_back_after_duplicate_chunk_and_can_be_retried(self):
        with (
            self.assertRaisesRegex(IntegrityError, "UNIQUE constraint failed"),
            Session(self.engine) as session,
            session.begin(),
        ):
            document = create_document(session, **DOCUMENT)
            create_chunk(session, document_id=document.id, **FIRST_CHUNK)
            duplicate = {**SECOND_CHUNK, "chunk_index": FIRST_CHUNK["chunk_index"]}
            create_chunk(session, document_id=document.id, **duplicate)

        with Session(self.engine) as session:
            self.assertEqual(list_documents(session), [])
            self.assertEqual(list(session.scalars(select(Chunk))), [])

        with Session(self.engine) as session, session.begin():
            document = create_document(session, **DOCUMENT)
            create_chunk(session, document_id=document.id, **FIRST_CHUNK)
            create_chunk(session, document_id=document.id, **SECOND_CHUNK)

        with Session(self.engine) as session:
            document = get_document_by_sha256(session, DOCUMENT["sha256"])
            self.assertIsNotNone(document)
            self.assertEqual(list_documents(session), [document])
            self.assertEqual(
                [
                    (chunk.chunk_index, chunk.page_number, chunk.text, chunk.embedding)
                    for chunk in list_chunks(session, document.id)
                ],
                [
                    (data["chunk_index"], data["page_number"], data["text"], data["embedding"])
                    for data in (FIRST_CHUNK, SECOND_CHUNK)
                ],
            )
