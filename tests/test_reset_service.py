"""Offline tests for `ResetService` using the `FakeChatRepository` fake."""

from __future__ import annotations

import asyncio
import unittest

from infra.db.base import ChatRecord
from services.reset_service import ResetError, ResetService
from tests.fakes import FakeChatRepository


def _service(repository: FakeChatRepository) -> ResetService:
    return ResetService(
        repository=repository,
        user_id=234436619,
        default_model_code="default/model",
    )


class ResetServiceTest(unittest.TestCase):
    def test_starts_a_new_session_row_for_the_chat(self) -> None:
        repository = FakeChatRepository()
        previous = asyncio.run(repository.get_or_create_chat(42, 234436619, "chosen/model"))

        asyncio.run(_service(repository).reset(chat_id=42))

        self.assertEqual(len(repository.sessions), 2)
        current = repository.chats[42]
        self.assertNotEqual(current.id, previous.id)
        self.assertNotEqual(current.session_id, previous.session_id)
        self.assertEqual(current.model_code, "chosen/model")
        self.assertEqual(current.max_context_messages, previous.max_context_messages)
        self.assertEqual(repository.sessions[-1], current)

    def test_reset_only_starts_a_session_and_touches_nothing_else(self) -> None:
        repository = FakeChatRepository()
        service = _service(repository)

        asyncio.run(service.reset(chat_id=7))

        self.assertEqual(repository.calls, ["start_new_session"])
        self.assertEqual(len(repository.sessions), 1)

    def test_first_session_uses_the_default_model_code(self) -> None:
        repository = FakeChatRepository()

        asyncio.run(_service(repository).reset(chat_id=7))

        self.assertEqual(repository.chats[7].model_code, "default/model")

    def test_messages_written_after_reset_belong_to_the_new_session(self) -> None:
        repository = FakeChatRepository()
        service = _service(repository)
        old_chat = asyncio.run(repository.get_or_create_chat(42, 234436619, "m"))
        asyncio.run(repository.add_message(old_chat.id, "user", [{"type": "text", "text": "old"}]))

        asyncio.run(service.reset(chat_id=42))
        current = asyncio.run(repository.get_or_create_chat(42, 234436619, "m"))
        asyncio.run(repository.add_message(current.id, "user", [{"type": "text", "text": "new"}]))

        self.assertEqual(current.id, repository.chats[42].id)
        new_session_history = asyncio.run(repository.list_messages(current.id, limit=30))
        self.assertEqual(
            [m.content for m in new_session_history], [[{"type": "text", "text": "new"}]]
        )
        old_session_history = asyncio.run(repository.list_messages(old_chat.id, limit=30))
        self.assertEqual(
            [m.content for m in old_session_history], [[{"type": "text", "text": "old"}]]
        )

    def test_session_write_failure_raises_reset_error(self) -> None:
        repository = FakeChatRepository(fail_sessions=True)

        with self.assertRaises(ResetError):
            asyncio.run(_service(repository).reset(chat_id=42))

        self.assertEqual(repository.sessions, [])

    def test_new_session_keeps_model_code_of_edited_chat(self) -> None:
        repository = FakeChatRepository()
        repository.chats[42] = ChatRecord(
            id=1,
            tg_chat_id=42,
            session_id="session-1",
            model_code="switched/model",
            max_context_messages=12,
        )

        asyncio.run(_service(repository).reset(chat_id=42))

        current = repository.chats[42]
        self.assertEqual(current.model_code, "switched/model")
        self.assertEqual(current.max_context_messages, 12)


if __name__ == "__main__":
    unittest.main()
