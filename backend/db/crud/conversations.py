from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..models import Conversation, Message
from ._validation import require_int, require_text
from .errors import RecordNotFoundError


def create_conversation(session: Session, *, title: str | None = None) -> Conversation:
    if title is not None:
        require_text(title, "title")
    conversation = Conversation(title=title)
    session.add(conversation)
    session.flush()
    return conversation


def get_conversation(session: Session, conversation_id: int) -> Conversation | None:
    require_int(conversation_id, "conversation_id", minimum=1)
    return session.get(Conversation, conversation_id)


def list_conversations(session: Session) -> list[Conversation]:
    statement = select(Conversation).order_by(Conversation.id.desc())
    return list(session.scalars(statement))


def update_conversation(
    session: Session, conversation_id: int, *, title: str | None
) -> Conversation:
    if title is not None:
        require_text(title, "title")
    conversation = get_conversation(session, conversation_id)
    if conversation is None:
        raise RecordNotFoundError(f"Conversation {conversation_id} does not exist")
    conversation.title = title
    session.flush()
    return conversation


def delete_conversation(session: Session, conversation_id: int) -> bool:
    conversation = get_conversation(session, conversation_id)
    if conversation is None:
        return False
    session.execute(delete(Message).where(Message.conversation_id == conversation_id))
    session.delete(conversation)
    session.flush()
    return True
