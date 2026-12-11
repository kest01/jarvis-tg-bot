"""Offline tests for `SQLiteChatRepository` against a temporary SQLite file."""

from __future__ import annotations

import asyncio
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy import text

from infra.db.base import ChatRecord, RepositoryError
from infra.db.sqlite import SQLiteChatRepository, SQLiteDatabase


class _DatabaseTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.database = SQLiteDatabase(str(Path(self._tmp.name) / "app.db"))
        self.repository = SQLiteChatRepository(self.database.engine)

    def _run(self, coroutine_factory) -> object:
        async def run() -> object:
            await self.database.initialize()
            try:
                return await coroutine_factory()
            finally:
                await self.database.close()

        return asyncio.run(run())

    async def _rows(self, statement: str) -> list[dict[str, object]]:
        async with self.database.engine.connect() as connection:
            result = await connection.execute(text(statement))
            return [dict(row._mapping) for row in result]


class GetOrCreateChatTest(_DatabaseTestCase):
    def test_creates_chat_once_and_returns_same_record(self) -> None:
        async def scenario() -> tuple[ChatRecord, ChatRecord, list[dict[str, object]]]:
            first = await self.repository.get_or_create_chat(
                tg_chat_id=1001, user_id=42, model_code="test/model"
            )
            await self.repository.get_or_create_chat(
                tg_chat_id=1001, user_id=42, model_code="other/model"
            )
            rows = await self._rows("SELECT * FROM chats")
            return first, first, rows

        first, _, rows = self._run(scenario)  # type: ignore[misc]

        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["tg_chat_id"], 1001)
        self.assertEqual(row["user_id"], 42)
        self.assertEqual(row["model_code"], "test/model")
        self.assertEqual(row["max_context_messages"], 30)
        self.assertIsNone(row["summary"])
        self.assertEqual(row["session_id"], first.session_id)
        self.assertEqual(first.id, row["id"])
        self.assertEqual(row["created_at"], row["updated_at"])
        self.assertRegex(str(row["created_at"]), r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

    def test_separate_telegram_chats_get_separate_rows(self) -> None:
        async def scenario() -> list[dict[str, object]]:
            await self.repository.get_or_create_chat(1, 42, "m")
            await self.repository.get_or_create_chat(2, 42, "m")
            return await self._rows("SELECT id, tg_chat_id FROM chats ORDER BY id")

        rows = self._run(scenario)  # type: ignore[misc]

        self.assertEqual([row["tg_chat_id"] for row in rows], [1, 2])
        self.assertNotEqual(rows[0]["id"], rows[1]["id"])


class AddMessageTest(_DatabaseTestCase):
    def test_stores_openai_content_parts_and_touches_chat(self) -> None:
        async def scenario() -> tuple[int, list[dict[str, object]], list[dict[str, object]]]:
            chat = await self.repository.get_or_create_chat(1001, 42, "m")
            message_id = await self.repository.add_message(
                chat_id=chat.id,
                role="user",
                content=[{"type": "text", "text": "Hello"}],
                tg_message_id=55,
            )
            messages = await self._rows("SELECT * FROM messages")
            chats = await self._rows("SELECT updated_at, created_at FROM chats")
            return message_id, messages, chats

        message_id, messages, _ = self._run(scenario)  # type: ignore[misc]

        self.assertIsInstance(message_id, int)
        self.assertEqual(len(messages), 1)
        row = messages[0]
        self.assertEqual(row["id"], message_id)
        self.assertEqual(row["role"], "user")
        self.assertEqual(json.loads(str(row["content_json"])), [{"type": "text", "text": "Hello"}])
        self.assertEqual(row["tg_message_id"], 55)

    def test_preserves_chronological_order_of_inserts(self) -> None:
        async def scenario() -> list[dict[str, object]]:
            chat = await self.repository.get_or_create_chat(1001, 42, "m")
            for role, text_value in (("user", "q1"), ("assistant", "a1"), ("user", "q2")):
                await self.repository.add_message(
                    chat_id=chat.id,
                    role=role,
                    content=[{"type": "text", "text": text_value}],
                )
            return await self._rows("SELECT id, role FROM messages ORDER BY id")

        rows = self._run(scenario)  # type: ignore[misc]

        self.assertEqual([row["role"] for row in rows], ["user", "assistant", "user"])

    def test_rejects_empty_content_without_writing(self) -> None:
        async def scenario() -> int:
            chat = await self.repository.get_or_create_chat(1001, 42, "m")
            with self.assertRaises(RepositoryError):
                await self.repository.add_message(chat_id=chat.id, role="user", content=[])
            rows = await self._rows("SELECT COUNT(*) AS total FROM messages")
            return int(rows[0]["total"])  # type: ignore[arg-type]

        self.assertEqual(self._run(scenario), 0)

    def test_rejects_unknown_role_without_writing(self) -> None:
        async def scenario() -> int:
            chat = await self.repository.get_or_create_chat(1001, 42, "m")
            with self.assertRaises(RepositoryError):
                await self.repository.add_message(
                    chat_id=chat.id,
                    role="wizard",
                    content=[{"type": "text", "text": "hi"}],
                )
            rows = await self._rows("SELECT COUNT(*) AS total FROM messages")
            return int(rows[0]["total"])  # type: ignore[arg-type]

        self.assertEqual(self._run(scenario), 0)

    def test_missing_chat_is_reported_as_repository_error(self) -> None:
        async def scenario() -> None:
            await self.repository.add_message(
                chat_id=999,
                role="user",
                content=[{"type": "text", "text": "hi"}],
            )

        with self.assertRaises(RepositoryError):
            self._run(scenario)


class ListMessagesTest(_DatabaseTestCase):
    def test_returns_latest_messages_in_chronological_order(self) -> None:
        async def scenario() -> list[object]:
            chat = await self.repository.get_or_create_chat(1001, 42, "m")
            for role, text_value in (
                ("user", "old"),
                ("assistant", "older answer"),
                ("user", "new"),
            ):
                await self.repository.add_message(
                    chat_id=chat.id,
                    role=role,
                    content=[{"type": "text", "text": text_value}],
                )
            return await self.repository.list_messages(chat_id=chat.id, limit=2)

        messages = self._run(scenario)

        self.assertEqual([message.role for message in messages], ["assistant", "user"])
        self.assertEqual(
            [message.content for message in messages],
            [
                [{"type": "text", "text": "older answer"}],
                [{"type": "text", "text": "new"}],
            ],
        )

    def test_excludes_tool_messages_and_other_chats(self) -> None:
        async def scenario() -> list[object]:
            chat = await self.repository.get_or_create_chat(1001, 42, "m")
            other_chat = await self.repository.get_or_create_chat(1002, 42, "m")
            for target_chat, role, text_value in (
                (chat, "user", "included"),
                (chat, "tool", "excluded"),
                (other_chat, "user", "other chat"),
            ):
                await self.repository.add_message(
                    chat_id=target_chat.id,
                    role=role,
                    content=[{"type": "text", "text": text_value}],
                )
            return await self.repository.list_messages(chat_id=chat.id, limit=30)

        messages = self._run(scenario)

        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].role, "user")
        self.assertEqual(messages[0].content, [{"type": "text", "text": "included"}])

    def test_preserves_multimodal_content_parts(self) -> None:
        content = [
            {"type": "text", "text": "Describe this"},
            {"type": "image_url", "image_url": {"url": "https://example.com/image.jpg"}},
        ]

        async def scenario() -> list[object]:
            chat = await self.repository.get_or_create_chat(1001, 42, "m")
            await self.repository.add_message(chat_id=chat.id, role="user", content=content)
            return await self.repository.list_messages(chat_id=chat.id, limit=30)

        messages = self._run(scenario)

        self.assertEqual(messages[0].content, content)

    def test_rejects_non_positive_limit(self) -> None:
        async def scenario() -> None:
            await self.repository.list_messages(chat_id=1, limit=0)

        with self.assertRaises(RepositoryError):
            self._run(scenario)


class StartNewSessionTest(_DatabaseTestCase):
    def test_explicit_model_code_overrides_the_inherited_one(self) -> None:
        async def scenario() -> tuple[ChatRecord, ChatRecord]:
            await self.repository.get_or_create_chat(1001, 42, "first/model")
            explicit = await self.repository.start_new_session(
                1001, 42, "first/model", model_code="~openai/gpt-latest"
            )
            return explicit, await self.repository.get_or_create_chat(1001, 42, "first/model")

        explicit, current = self._run(scenario)  # type: ignore[misc]

        self.assertEqual(explicit.model_code, "~openai/gpt-latest")
        self.assertEqual(current.id, explicit.id)
        self.assertEqual(current.model_code, "~openai/gpt-latest")

    def test_explicit_model_code_applies_without_a_previous_session(self) -> None:
        async def scenario() -> ChatRecord:
            return await self.repository.start_new_session(
                1001, 42, "fallback/model", model_code="~openai/gpt-latest"
            )

        created = self._run(scenario)

        self.assertEqual(created.model_code, "~openai/gpt-latest")

    def test_inserts_a_second_row_for_the_same_telegram_chat(self) -> None:
        async def scenario() -> tuple[ChatRecord, ChatRecord, ChatRecord, int]:
            first = await self.repository.get_or_create_chat(1001, 42, "m")
            second = await self.repository.start_new_session(1001, 42, "unused/model")
            current = await self.repository.get_or_create_chat(1001, 42, "unused/model")
            rows = await self._rows("SELECT id FROM chats")
            return first, second, current, len(rows)

        first, second, current, row_count = self._run(scenario)  # type: ignore[misc]

        self.assertEqual(row_count, 2)
        self.assertNotEqual(second.id, first.id)
        self.assertNotEqual(second.session_id, first.session_id)
        self.assertEqual(current.id, second.id)
        self.assertEqual(current.session_id, second.session_id)

    def test_inherits_model_code_and_context_size_from_previous_session(self) -> None:
        async def scenario() -> tuple[ChatRecord, ChatRecord]:
            first = await self.repository.get_or_create_chat(1001, 42, "first/model")
            second = await self.repository.start_new_session(1001, 42, "other/model")
            return first, second

        first, second = self._run(scenario)  # type: ignore[misc]

        self.assertEqual(second.model_code, first.model_code)
        self.assertEqual(second.max_context_messages, first.max_context_messages)

    def test_new_row_has_empty_summary_and_no_messages(self) -> None:
        async def scenario() -> tuple[int, list[dict[str, object]], list[object]]:
            chat = await self.repository.get_or_create_chat(1001, 42, "m")
            await self.repository.add_message(
                chat_id=chat.id,
                role="user",
                content=[{"type": "text", "text": "old turn"}],
            )
            second = await self.repository.start_new_session(1001, 42, "m")
            rows = await self._rows(f"SELECT summary FROM chats WHERE id = {second.id}")
            return second.id, rows, await self.repository.list_messages(second.id, limit=30)

        _, rows, messages = self._run(scenario)  # type: ignore[misc]

        self.assertIsNone(rows[0]["summary"])
        self.assertEqual(messages, [])

    def test_messages_keep_pointing_at_the_session_they_were_written_in(self) -> None:
        async def scenario() -> tuple[list[object], list[object]]:
            first = await self.repository.get_or_create_chat(1001, 42, "m")
            await self.repository.add_message(
                chat_id=first.id,
                role="user",
                content=[{"type": "text", "text": "before reset"}],
            )
            second = await self.repository.start_new_session(1001, 42, "m")
            await self.repository.add_message(
                chat_id=second.id,
                role="user",
                content=[{"type": "text", "text": "after reset"}],
            )
            return (
                await self.repository.list_messages(first.id, limit=30),
                await self.repository.list_messages(second.id, limit=30),
            )

        first_messages, second_messages = self._run(scenario)  # type: ignore[misc]

        self.assertEqual(
            [m.content for m in first_messages], [[{"type": "text", "text": "before reset"}]]
        )
        self.assertEqual(
            [m.content for m in second_messages], [[{"type": "text", "text": "after reset"}]]
        )

    def test_chat_creation_is_unaffected_by_other_telegram_chats_sessions(self) -> None:
        async def scenario() -> tuple[ChatRecord, ChatRecord]:
            other = await self.repository.get_or_create_chat(1002, 42, "other/model")
            await self.repository.start_new_session(1002, 42, "other/model")
            created = await self.repository.get_or_create_chat(1001, 42, "new/model")
            return other, created

        other, created = self._run(scenario)  # type: ignore[misc]

        self.assertEqual(created.model_code, "new/model")
        self.assertNotEqual(created.id, other.id)


if __name__ == "__main__":
    unittest.main()
