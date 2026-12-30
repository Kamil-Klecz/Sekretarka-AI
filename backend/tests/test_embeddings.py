from unittest import TestCase

import numpy as np
from sqlalchemy.orm import Session

from backend.db.crud import create_chunk, create_document, list_chunks
from backend.db.embeddings import deserialize_embedding, serialize_embedding
from backend.tests.crud_case import CrudTestCase


class EmbeddingTests(TestCase):
    def test_uses_headerless_little_endian_float32(self):
        embedding = np.array([1.0, -2.5], dtype=">f4")
        known_bytes = bytes.fromhex("00 00 80 3f 00 00 20 c0")

        data = serialize_embedding(embedding, expected_dimension=2)
        self.assertIsInstance(data, bytes)
        self.assertEqual(data, known_bytes)

        result = deserialize_embedding(known_bytes, expected_dimension=2)
        self.assertEqual(result.dtype, np.dtype("<f4"))
        np.testing.assert_array_equal(result, embedding)
        self.assertFalse(result.flags.writeable)

    def test_round_trips_different_lengths_and_converts_precision(self):
        for embedding in (
            np.array([0.75], dtype=np.float32),
            np.array([np.pi, -1.0 / 3.0, 0.1, 42.0], dtype=np.float64),
        ):
            with self.subTest(dimension=embedding.size):
                result = deserialize_embedding(serialize_embedding(embedding))
                np.testing.assert_array_equal(result, embedding.astype(np.float32))

    def test_rejects_invalid_embeddings(self):
        for embedding in (
            [],
            np.array([], dtype=np.float32),
            np.array(1.0),
            np.array([[1.0, 2.0]]),
            np.array([1, 2]),
            np.array([1.0 + 2.0j]),
            np.ma.array([1.0, np.inf], mask=[False, True]),
            np.array([np.nan]),
            np.array([np.inf]),
            np.array([-np.inf]),
            np.array([np.finfo(np.float64).max]),
        ):
            with self.subTest(embedding=embedding), self.assertRaises(ValueError):
                serialize_embedding(embedding)

    def test_rejects_invalid_blobs(self):
        for data in (
            b"",
            b"\x00" * 5,
            bytearray(b"\x00" * 4),
            bytes.fromhex("00 00 c0 7f"),  # NaN
            bytes.fromhex("00 00 80 7f"),  # Positive infinity
            bytes.fromhex("00 00 80 ff"),  # Negative infinity
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                deserialize_embedding(data)

    def test_rejects_invalid_dimensions_in_both_directions(self):
        embedding = np.array([1.0], dtype=np.float32)
        data = serialize_embedding(embedding)
        for dimension in (0, -1, 1.0, True, 2):
            with self.subTest(dimension=dimension):
                with self.assertRaises(ValueError):
                    serialize_embedding(embedding, expected_dimension=dimension)
                with self.assertRaises(ValueError):
                    deserialize_embedding(data, expected_dimension=dimension)

    def test_detects_truncation_by_a_whole_element_when_dimension_is_provided(self):
        embedding = np.array([1.0, 2.0], dtype=np.float32)
        truncated = serialize_embedding(embedding)[:-4]

        np.testing.assert_array_equal(deserialize_embedding(truncated), embedding[:1])
        with self.assertRaises(ValueError):
            deserialize_embedding(truncated, expected_dimension=2)


class ChunkEmbeddingTests(CrudTestCase):
    def test_restores_embeddings_from_committed_chunks_in_index_order(self):
        records = (
            (2, "Excerpt from page two", np.array([0.25, -2.5], dtype=np.float32)),
            (3, "Excerpt from page three", np.array([np.pi, 0.1], dtype=np.float64)),
            (1, "Excerpt from page one", np.array([-9.5, 0.75], dtype=np.float32)),
        )
        dimension = 2
        with Session(self.engine) as session, session.begin():
            document = create_document(
                session,
                filename="report.pdf",
                file_path="files/report.pdf",
                sha256="a" * 64,
                page_count=len(records),
            )
            document_id = document.id
            for index in (2, 0, 1):
                page_number, text, embedding = records[index]
                create_chunk(
                    session,
                    document_id=document_id,
                    chunk_index=index,
                    page_number=page_number,
                    text=text,
                    embedding=serialize_embedding(
                        embedding, expected_dimension=dimension
                    ),
                )

        self.engine.dispose()
        with Session(self.engine) as session:
            chunks = list_chunks(session, document_id)
            self.assertEqual([chunk.chunk_index for chunk in chunks], [0, 1, 2])
            for chunk, (page_number, text, embedding) in zip(chunks, records):
                with self.subTest(chunk_index=chunk.chunk_index):
                    self.assertEqual(chunk.document_id, document_id)
                    self.assertEqual(chunk.page_number, page_number)
                    self.assertEqual(chunk.text, text)
                    np.testing.assert_array_equal(
                        deserialize_embedding(
                            chunk.embedding, expected_dimension=dimension
                        ),
                        embedding.astype(np.float32),
                    )
