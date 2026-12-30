from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Chunk
from ._validation import require_bytes, require_int, require_text
from .errors import RecordNotFoundError


def create_chunk(
    session: Session,
    *,
    document_id: int,
    page_number: int,
    chunk_index: int,
    text: str,
    embedding: bytes,
) -> Chunk:
    require_int(document_id, "document_id", minimum=1)
    require_int(page_number, "page_number", minimum=1)
    require_int(chunk_index, "chunk_index")
    require_text(text, "text")
    require_bytes(embedding, "embedding")

    chunk = Chunk(
        document_id=document_id,
        page_number=page_number,
        chunk_index=chunk_index,
        text=text,
        embedding=embedding,
    )
    session.add(chunk)
    session.flush()
    return chunk


def get_chunk(session: Session, chunk_id: int) -> Chunk | None:
    require_int(chunk_id, "chunk_id", minimum=1)
    return session.get(Chunk, chunk_id)


def list_chunks(session: Session, document_id: int) -> list[Chunk]:
    require_int(document_id, "document_id", minimum=1)
    statement = (
        select(Chunk)
        .where(Chunk.document_id == document_id)
        .order_by(Chunk.chunk_index)
    )
    return list(session.scalars(statement))


def update_chunk(
    session: Session,
    chunk_id: int,
    *,
    text: str | None = None,
    embedding: bytes | None = None,
    page_number: int | None = None,
) -> Chunk:
    if text is None and embedding is None and page_number is None:
        raise ValueError("Provide at least one field to update")
    if text is not None:
        require_text(text, "text")
        if embedding is None:
            raise ValueError("Updating text requires an embedding")
    if embedding is not None:
        require_bytes(embedding, "embedding")
    if page_number is not None:
        require_int(page_number, "page_number", minimum=1)

    chunk = get_chunk(session, chunk_id)
    if chunk is None:
        raise RecordNotFoundError(f"Chunk {chunk_id} does not exist")
    if text is not None:
        chunk.text = text
    if embedding is not None:
        chunk.embedding = embedding
    if page_number is not None:
        chunk.page_number = page_number
    session.flush()
    return chunk


def delete_chunk(session: Session, chunk_id: int) -> bool:
    chunk = get_chunk(session, chunk_id)
    if chunk is None:
        return False
    session.delete(chunk)
    session.flush()
    return True
