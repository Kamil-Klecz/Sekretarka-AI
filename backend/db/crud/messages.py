from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Message
from ._validation import require_int, require_text
from .errors import RecordNotFoundError


def create_message(
    session: Session, *, conversation_id: int, position: int, role: str, content: str
) -> Message:
    require_int(conversation_id, "conversation_id", minimum=1)
    require_int(position, "position")
    require_text(role, "role")
    require_text(content, "content")
    message = Message(
        conversation_id=conversation_id, position=position, role=role, content=content
    )
    session.add(message)
    session.flush()
    return message


def get_message(session: Session, message_id: int) -> Message | None:
    require_int(message_id, "message_id", minimum=1)
    return session.get(Message, message_id)


def list_messages(session: Session, conversation_id: int) -> list[Message]:
    require_int(conversation_id, "conversation_id", minimum=1)
    statement = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.position)
    )
    return list(session.scalars(statement))


def update_message(session: Session, message_id: int, *, content: str) -> Message:
    require_text(content, "content")
    message = get_message(session, message_id)
    if message is None:
        raise RecordNotFoundError(f"Message {message_id} does not exist")
    message.content = content
    session.flush()
    return message


def delete_message(session: Session, message_id: int) -> bool:
    message = get_message(session, message_id)
    if message is None:
        return False
    session.delete(message)
    session.flush()
    return True
