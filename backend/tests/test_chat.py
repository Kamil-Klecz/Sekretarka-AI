from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.crud import (
    RecordNotFoundError,
    create_conversation,
    create_message,
    delete_conversation,
    delete_message,
    get_conversation,
    get_message,
    list_conversations,
    list_messages,
    update_conversation,
    update_message,
)
from backend.tests.crud_case import CrudTestCase


class ChatTests(CrudTestCase):
    def test_conversation_crud_preserves_identity_and_creation_time(self):
        with Session(self.engine) as session, session.begin():
            self.assertEqual(list_conversations(session), [])
            conversation = create_conversation(session)
            conversation_id = conversation.id
            created_at = conversation.created_at
            self.assertIsNone(conversation.title)
            self.assertTrue(created_at)
            self.assertIs(get_conversation(session, conversation_id), conversation)
            newer = create_conversation(session, title="Newer conversation")
            self.assertEqual(list_conversations(session), [newer, conversation])

            for title in ["First title", "Updated title", None]:
                updated = update_conversation(session, conversation_id, title=title)
                self.assertIs(updated, conversation)
                self.assertEqual((updated.id, updated.created_at, updated.title), (
                    conversation_id, created_at, title
                ))

        with Session(self.engine) as session, session.begin():
            self.assertIsNone(get_conversation(session, conversation_id).title)
            self.assertTrue(delete_conversation(session, conversation_id))
            self.assertFalse(delete_conversation(session, conversation_id))
            self.assertIsNone(get_conversation(session, conversation_id))
            with self.assertRaises(RecordNotFoundError):
                update_conversation(session, conversation_id, title="Missing")

    def test_message_crud_orders_by_position_within_a_conversation(self):
        with Session(self.engine) as session, session.begin():
            conversation_id = create_conversation(session).id
            other_id = create_conversation(session).id
            self.assertEqual(list_messages(session, conversation_id), [])
            later = create_message(
                session, conversation_id=conversation_id, position=5,
                role="assistant", content="Later answer",
            )
            first = create_message(
                session, conversation_id=conversation_id, position=0,
                role="user", content="  First\nmessage  ",
            )
            other = create_message(
                session, conversation_id=other_id, position=0, role="user", content="Other",
            )
            self.assertEqual(list_messages(session, other_id), [other])
            self.assertEqual(list_messages(session, conversation_id), [first, later])
            self.assertIs(get_message(session, first.id), first)
            self.assertEqual(first.content, "  First\nmessage  ")

            updated = update_message(session, first.id, content="  Updated\nmessage  ")
            self.assertIs(updated, first)
            self.assertEqual(
                (updated.conversation_id, updated.position, updated.role, updated.content),
                (conversation_id, 0, "user", "  Updated\nmessage  "),
            )
            for field, value in [("position", 9), ("role", "assistant"), ("conversation_id", other_id)]:
                with self.subTest(field=field), self.assertRaises(TypeError):
                    update_message(session, first.id, content="New", **{field: value})

            first_id = first.id
            self.assertTrue(delete_message(session, first_id))
            self.assertFalse(delete_message(session, first_id))
            self.assertIsNone(get_message(session, first_id))
            self.assertEqual([message.position for message in list_messages(session, conversation_id)], [5])
            with self.assertRaises(RecordNotFoundError):
                update_message(session, first_id, content="Missing")

    def test_invalid_chat_inputs(self):
        with Session(self.engine) as session, session.begin():
            conversation_id = create_conversation(session).id
            fields = dict(conversation_id=conversation_id, position=0, role="user", content="Text")
            message_id = create_message(session, **fields).id

            with self.assertRaises(ValueError):
                create_conversation(session, title="  ")
            with self.assertRaises(ValueError):
                update_conversation(session, conversation_id, title="\t")
            with self.assertRaises(ValueError):
                get_conversation(session, True)
            with self.assertRaises(ValueError):
                list_messages(session, 0)
            with self.assertRaises(ValueError):
                update_message(session, message_id, content="\n ")

            for name, value in [
                ("conversation_id", 0), ("position", -1), ("position", True),
                ("role", "\t"), ("content", "  "),
            ]:
                with self.subTest(field=name, value=value), self.assertRaises(ValueError):
                    create_message(session, **{**fields, name: value})

    def test_message_constraint_errors_rollback_the_transaction(self):
        with Session(self.engine) as session:
            with self.assertRaisesRegex(IntegrityError, "UNIQUE constraint failed"), session.begin():
                conversation_id = create_conversation(session).id
                create_message(
                    session, conversation_id=conversation_id, position=0, role="user", content="One",
                )
                create_message(
                    session, conversation_id=conversation_id, position=0, role="user", content="Two",
                )

            with self.assertRaisesRegex(IntegrityError, "FOREIGN KEY constraint failed"), session.begin():
                create_message(session, conversation_id=999, position=0, role="user", content="Orphan")

        with Session(self.engine) as session, session.begin():
            self.assertEqual(list_conversations(session), [])
            self.assertEqual(list_messages(session, conversation_id), [])
            conversation = create_conversation(session)
            message = create_message(
                session, conversation_id=conversation.id, position=0, role="user", content="Retry",
            )
            message_id = message.id

        with Session(self.engine) as session:
            self.assertEqual(get_message(session, message_id).content, "Retry")

    def test_deleting_a_conversation_is_atomic_and_leaves_other_conversations_intact(self):
        with Session(self.engine) as session, session.begin():
            target_id = create_conversation(session, title="Target").id
            other_id = create_conversation(session, title="Other").id
            for conversation_id, position in [(target_id, 0), (target_id, 2), (other_id, 0)]:
                create_message(
                    session, conversation_id=conversation_id, position=position,
                    role="user", content=f"Message {position}",
                )

        with Session(self.engine) as session:
            loaded_messages = list_messages(session, target_id)
            self.assertTrue(delete_conversation(session, target_id))
            self.assertTrue(all(inspect(message).deleted for message in loaded_messages))
            self.assertIsNone(get_conversation(session, target_id))
            self.assertEqual(list_messages(session, target_id), [])
            session.rollback()

        with Session(self.engine) as session, session.begin():
            self.assertEqual(get_conversation(session, target_id).title, "Target")
            self.assertEqual(
                [(message.position, message.content) for message in list_messages(session, target_id)],
                [(0, "Message 0"), (2, "Message 2")],
            )
            self.assertTrue(delete_conversation(session, target_id))

        with Session(self.engine) as session:
            self.assertIsNone(get_conversation(session, target_id))
            self.assertEqual(list_messages(session, target_id), [])
            self.assertEqual([item.id for item in list_conversations(session)], [other_id])
            self.assertEqual([item.content for item in list_messages(session, other_id)], ["Message 0"])
