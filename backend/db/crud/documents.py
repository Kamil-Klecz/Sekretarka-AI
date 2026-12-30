import re
import sqlite3

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import Chunk, Document
from ._validation import require_int, require_text
from .errors import DuplicateDocumentError, RecordNotFoundError


def _normalize_sha256(sha256: str) -> str:
    if not isinstance(sha256, str) or re.fullmatch(r"[0-9a-fA-F]{64}", sha256) is None:
        raise ValueError("sha256 must contain exactly 64 ASCII hexadecimal characters")
    return sha256.lower()


def create_document(
    session: Session, *, filename: str, file_path: str, sha256: str, page_count: int
) -> Document:
    require_text(filename, "filename")
    require_text(file_path, "file_path")
    sha256 = _normalize_sha256(sha256)
    require_int(page_count, "page_count", minimum=1)

    # Flush pending changes before attributing a constraint error to this insert.
    session.flush()
    document = Document(
        filename=filename, file_path=file_path, sha256=sha256, page_count=page_count
    )
    session.add(document)
    try:
        session.flush()
    except IntegrityError as error:
        # We raise our own exception if sha-256 is already in use
        original = error.orig
        if (
            isinstance(original, sqlite3.IntegrityError)
            and getattr(original, "sqlite_errorcode", None) == sqlite3.SQLITE_CONSTRAINT_UNIQUE
            and str(original) == "UNIQUE constraint failed: documents.sha256"
        ):
            raise DuplicateDocumentError(
                f"Document with SHA-256 {sha256} already exists"
            ) from error
        raise
    return document


def get_document(session: Session, document_id: int) -> Document | None:
    require_int(document_id, "document_id", minimum=1)
    return session.get(Document, document_id)


def get_document_by_sha256(session: Session, sha256: str) -> Document | None:
    sha256 = _normalize_sha256(sha256)
    return session.execute(
        select(Document).where(Document.sha256 == sha256)
    ).scalar_one_or_none()


def list_documents(session: Session) -> list[Document]:
    return list(session.scalars(select(Document).order_by(Document.id.desc())))


def update_document(
    session: Session,
    document_id: int,
    *,
    filename: str | None = None,
    file_path: str | None = None,
) -> Document:
    if filename is None and file_path is None:
        raise ValueError("filename or file_path is required")
    if filename is not None:
        require_text(filename, "filename")
    if file_path is not None:
        require_text(file_path, "file_path")

    document = get_document(session, document_id)
    if document is None:
        raise RecordNotFoundError(f"Document {document_id} does not exist")
    if filename is not None:
        document.filename = filename
    if file_path is not None:
        document.file_path = file_path
    session.flush()
    return document


def delete_document(session: Session, document_id: int) -> bool:
    document = get_document(session, document_id)
    if document is None:
        return False
    session.execute(
        delete(Chunk)
        .where(Chunk.document_id == document_id)
        .execution_options(synchronize_session="fetch")
    )
    session.delete(document)
    session.flush()
    return True
