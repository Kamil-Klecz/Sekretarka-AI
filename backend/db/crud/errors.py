class DuplicateDocumentError(Exception):
    """A document with this SHA-256 already exists."""


class RecordNotFoundError(Exception):
    """The record to update does not exist."""
