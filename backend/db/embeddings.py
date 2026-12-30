import numpy as np


# Each value is a four-byte floating-point number in little-endian order.
EMBEDDING_DTYPE = np.dtype("<f4")


def _validate_embedding(
    embedding: np.ndarray, *, expected_dimension: int | None = None
) -> None:
    if not isinstance(embedding, np.ndarray):
        raise ValueError("Embedding must be a NumPy array")
    if np.ma.isMaskedArray(embedding):
        raise ValueError("Embedding must be an unmasked NumPy array")
    if embedding.ndim != 1 or embedding.size == 0:
        raise ValueError("Embedding must be a non-empty one-dimensional array")
    if not np.issubdtype(embedding.dtype, np.floating):
        raise ValueError("Embedding must contain floating-point values")
    if not np.isfinite(embedding).all():
        raise ValueError("Embedding must contain only finite values")

    if expected_dimension is None:
        return
    if (
        not isinstance(expected_dimension, int)
        or isinstance(expected_dimension, bool)
        or expected_dimension < 1
    ):
        raise ValueError("expected_dimension must be a positive integer")
    if embedding.size != expected_dimension:
        raise ValueError(
            f"Expected embedding dimension {expected_dimension}, got {embedding.size}"
        )


def serialize_embedding(
    embedding: np.ndarray, *, expected_dimension: int | None = None
) -> bytes:
    """Encode a floating-point vector as raw little-endian float32 bytes."""
    _validate_embedding(embedding, expected_dimension=expected_dimension)
    with np.errstate(over="ignore", under="ignore"):
        encoded = embedding.astype(EMBEDDING_DTYPE, copy=False)
    if not np.isfinite(encoded).all():
        raise ValueError("Embedding values must remain finite after conversion to float32")
    return encoded.tobytes()


def deserialize_embedding(
    data: bytes, *, expected_dimension: int | None = None
) -> np.ndarray:
    """Decode raw little-endian float32 bytes as a read-only vector."""
    if not isinstance(data, bytes) or not data or len(data) % EMBEDDING_DTYPE.itemsize:
        raise ValueError("Embedding data must be non-empty bytes with full float32 values")
    embedding = np.frombuffer(data, dtype=EMBEDDING_DTYPE)
    _validate_embedding(embedding, expected_dimension=expected_dimension)
    return embedding
