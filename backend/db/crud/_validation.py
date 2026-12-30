def require_text(value: object, field: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-blank string")


def require_bytes(value: object, field: str) -> None:
    if not isinstance(value, bytes) or not value:
        raise ValueError(f"{field} must be non-empty bytes")


def require_int(value: object, field: str, minimum: int = 0) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise ValueError(f"{field} must be an integer greater than or equal to {minimum}")
