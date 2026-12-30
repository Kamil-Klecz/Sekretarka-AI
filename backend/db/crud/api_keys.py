from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ApiKey
from ._validation import require_bytes, require_int, require_text
from .errors import RecordNotFoundError


@dataclass(frozen=True)
class ApiKeyMetadata:
    id: int
    provider: str
    name: str


def create_api_key(
    session: Session,
    *,
    provider: str,
    name: str,
    encrypted_key: bytes,
) -> ApiKey:
    require_text(provider, "provider")
    require_text(name, "name")
    require_bytes(encrypted_key, "encrypted_key")

    key = ApiKey(provider=provider, name=name, encrypted_key=encrypted_key)
    session.add(key)
    session.flush()
    return key


def get_api_key(session: Session, key_id: int) -> ApiKey | None:
    require_int(key_id, "key_id", minimum=1)
    return session.get(ApiKey, key_id)


def list_api_keys(session: Session) -> list[ApiKeyMetadata]:
    statement = select(ApiKey.id, ApiKey.provider, ApiKey.name).order_by(
        ApiKey.provider, ApiKey.name
    )
    return [
        ApiKeyMetadata(id=key_id, provider=provider, name=name)
        for key_id, provider, name in session.execute(statement)
    ]


def update_api_key(
    session: Session,
    key_id: int,
    *,
    name: str | None = None,
    encrypted_key: bytes | None = None,
) -> ApiKey:
    if name is None and encrypted_key is None:
        raise ValueError("Provide at least one field to update")
    if name is not None:
        require_text(name, "name")
    if encrypted_key is not None:
        require_bytes(encrypted_key, "encrypted_key")

    key = get_api_key(session, key_id)
    if key is None:
        raise RecordNotFoundError(f"API key {key_id} does not exist")
    if name is not None:
        key.name = name
    if encrypted_key is not None:
        key.encrypted_key = encrypted_key
    session.flush()
    return key


def delete_api_key(session: Session, key_id: int) -> bool:
    key = get_api_key(session, key_id)
    if key is None:
        return False
    session.delete(key)
    session.flush()
    return True
