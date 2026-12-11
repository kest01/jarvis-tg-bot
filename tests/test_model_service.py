"""Offline tests for `ModelService` using the `FakeChatRepository` fake (FR-1.2)."""

from __future__ import annotations

import asyncio
import unittest

from constants import MODEL_ALIASES
from infra.db.base import ChatRecord
from services.model_service import ModelService, ModelSwitchError, UnknownModelError
from tests.fakes import FakeChatRepository


def _service(repository: FakeChatRepository) -> ModelService:
    return ModelService(
        repository=repository,
        user_id=234436619,
        default_model_code="default/model",
    )


class ModelServiceTest(unittest.TestCase):
    def test_alias_argument_starts_a_new_session_with_the_alias_model(self) -> None:
        repository = FakeChatRepository()
        previous = asyncio.run(repository.get_or_create_chat(42, 234436619, "old/model"))

        alias = asyncio.run(_service(repository).switch(chat_id=42, alias="pro"))

        self.assertEqual(alias, "pro")
        self.assertEqual(len(repository.sessions), 2)
        current = repository.chats[42]
        self.assertNotEqual(current.id, previous.id)
        self.assertNotEqual(current.session_id, previous.session_id)
        self.assertEqual(current.model_code, MODEL_ALIASES["pro"])
        self.assertEqual(current.max_context_messages, previous.max_context_messages)
        self.assertEqual(repository.sessions[-1], current)

    def test_missing_alias_defaults_to_flash(self) -> None:
        repository = FakeChatRepository()

        alias = asyncio.run(_service(repository).switch(chat_id=7, alias=None))

        self.assertEqual(alias, "flash")
        self.assertEqual(repository.chats[7].model_code, MODEL_ALIASES["flash"])

    def test_empty_alias_defaults_to_flash(self) -> None:
        repository = FakeChatRepository()

        asyncio.run(_service(repository).switch(chat_id=7, alias="   "))

        self.assertEqual(repository.chats[7].model_code, MODEL_ALIASES["flash"])

    def test_alias_is_case_insensitive(self) -> None:
        repository = FakeChatRepository()

        alias = asyncio.run(_service(repository).switch(chat_id=7, alias="GPT"))

        self.assertEqual(alias, "gpt")
        self.assertEqual(repository.chats[7].model_code, MODEL_ALIASES["gpt"])

    def test_every_alias_maps_to_its_model(self) -> None:
        for expected_alias, model_code in MODEL_ALIASES.items():
            with self.subTest(alias=expected_alias):
                repository = FakeChatRepository()
                asyncio.run(_service(repository).switch(chat_id=7, alias=expected_alias))
                self.assertEqual(repository.chats[7].model_code, model_code)

    def test_unknown_alias_changes_nothing(self) -> None:
        repository = FakeChatRepository()
        previous = asyncio.run(repository.get_or_create_chat(42, 234436619, "old/model"))

        with self.assertRaises(UnknownModelError):
            asyncio.run(_service(repository).switch(chat_id=42, alias="huge"))

        self.assertEqual(repository.calls, ["get_or_create_chat"])
        self.assertEqual(repository.chats[42], previous)
        self.assertEqual(len(repository.sessions), 1)

    def test_session_write_failure_raises_model_switch_error(self) -> None:
        repository = FakeChatRepository(fail_sessions=True)

        with self.assertRaises(ModelSwitchError):
            asyncio.run(_service(repository).switch(chat_id=42, alias="pro"))

        self.assertEqual(repository.sessions, [])

    def test_switch_does_not_touch_messages(self) -> None:
        repository = FakeChatRepository()
        chat = asyncio.run(repository.get_or_create_chat(42, 234436619, "old/model"))
        asyncio.run(repository.add_message(chat.id, "user", [{"type": "text", "text": "old"}]))

        asyncio.run(_service(repository).switch(chat_id=42, alias="gpt"))

        self.assertEqual(len(repository.messages), 1)
        self.assertEqual(repository.messages[0]["chat_id"], chat.id)
        self.assertEqual(
            repository.calls,
            ["get_or_create_chat", "add_message", "start_new_session"],
        )

    def test_explicit_alias_overrides_the_inherited_model_of_a_live_session(self) -> None:
        repository = FakeChatRepository()
        repository.chats[42] = ChatRecord(
            id=1,
            tg_chat_id=42,
            session_id="session-1",
            model_code="switched/model",
            max_context_messages=12,
        )

        asyncio.run(_service(repository).switch(chat_id=42, alias="flash"))

        current = repository.chats[42]
        self.assertEqual(current.model_code, MODEL_ALIASES["flash"])
        self.assertEqual(current.max_context_messages, 12)


if __name__ == "__main__":
    unittest.main()
