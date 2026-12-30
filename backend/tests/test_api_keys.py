from dataclasses import FrozenInstanceError, asdict

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.db.crud import (
    RecordNotFoundError,
    create_api_key,
    delete_api_key,
    get_api_key,
    list_api_keys,
    update_api_key,
)
from backend.tests.crud_case import CrudTestCase


class ApiKeyTests(CrudTestCase):
    def test_list_exposes_sorted_metadata_and_get_returns_encrypted_bytes(self):
        with Session(self.engine) as session, session.begin():
            self.assertEqual(list_api_keys(session), [])
            backup = create_api_key(
                session, provider="second", name="backup", encrypted_key=b"\x01\x00"
            )
            primary = create_api_key(
                session, provider="second", name="active", encrypted_key=b"\xff\x02"
            )
            other = create_api_key(
                session, provider="first", name="backup", encrypted_key=b"\x03"
            )
            backup_id = backup.id
            primary_id = primary.id
            other_id = other.id

        with Session(self.engine) as session:
            metadata = list_api_keys(session)
            self.assertEqual(
                [asdict(key) for key in metadata],
                [
                    {"id": other_id, "provider": "first", "name": "backup"},
                    {"id": primary_id, "provider": "second", "name": "active"},
                    {"id": backup_id, "provider": "second", "name": "backup"},
                ],
            )
            with self.assertRaises(FrozenInstanceError):
                metadata[0].name = "changed"
            for key_id, encrypted in (
                (backup_id, b"\x01\x00"),
                (primary_id, b"\xff\x02"),
                (other_id, b"\x03"),
            ):
                with self.subTest(key_id=key_id):
                    self.assertEqual(get_api_key(session, key_id).encrypted_key, encrypted)

    def test_updates_allowed_fields_and_deletes_requested_key(self):
        with Session(self.engine) as session, session.begin():
            first = create_api_key(
                session, provider="provider", name="first", encrypted_key=b"\x01"
            )
            second = create_api_key(
                session, provider="provider", name="second", encrypted_key=b"\x02"
            )
            first_id = first.id
            second_id = second.id

            updated = update_api_key(session, first_id, name="renamed")
            self.assertIs(updated, first)
            self.assertEqual(first.encrypted_key, b"\x01")
            update_api_key(session, first_id, encrypted_key=b"\x03")
            self.assertTrue(delete_api_key(session, second_id))
            self.assertFalse(delete_api_key(session, second_id))
            with self.assertRaises(RecordNotFoundError):
                update_api_key(session, second_id, name="missing")

        with Session(self.engine) as session:
            first = get_api_key(session, first_id)
            self.assertEqual(
                (first.id, first.provider, first.name, first.encrypted_key),
                (first_id, "provider", "renamed", b"\x03"),
            )
            self.assertIsNone(get_api_key(session, second_id))

    def test_rejects_invalid_values_without_mutating_the_key(self):
        with Session(self.engine) as session, session.begin():
            valid = {"provider": "provider", "name": "primary", "encrypted_key": b"\x01"}
            for invalid in (
                {"provider": " \t"},
                {"name": ""},
                {"encrypted_key": b""},
                {"encrypted_key": "text"},
            ):
                with self.subTest(create=invalid), self.assertRaises(ValueError):
                    create_api_key(session, **{**valid, **invalid})
            self.assertEqual(list_api_keys(session), [])

            key = create_api_key(session, **valid)
            for invalid in ({}, {"name": " "}, {"name": "renamed", "encrypted_key": b""}):
                with self.subTest(update=invalid), self.assertRaises(ValueError):
                    update_api_key(session, key.id, **invalid)
            self.assertEqual((key.name, key.encrypted_key), ("primary", b"\x01"))

    def test_rejects_duplicate_provider_and_name_on_create_and_update(self):
        with Session(self.engine) as session, session.begin():
            create_api_key(
                session, provider="provider", name="primary", encrypted_key=b"\x01"
            )
            backup = create_api_key(
                session, provider="provider", name="backup", encrypted_key=b"\x02"
            )
            backup_id = backup.id

        with (
            self.assertRaisesRegex(IntegrityError, "UNIQUE constraint failed"),
            Session(self.engine) as session,
            session.begin(),
        ):
            create_api_key(
                session, provider="provider", name="primary", encrypted_key=b"\x03"
            )

        with (
            self.assertRaisesRegex(IntegrityError, "UNIQUE constraint failed"),
            Session(self.engine) as session,
            session.begin(),
        ):
            update_api_key(session, backup_id, name="primary")

        with Session(self.engine) as session:
            self.assertEqual([key.name for key in list_api_keys(session)], ["backup", "primary"])
            self.assertEqual(get_api_key(session, backup_id).encrypted_key, b"\x02")
