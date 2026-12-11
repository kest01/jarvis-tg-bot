"""Offline tests for `DialogueService` using the `FakeLLMClient` and `FakeChatRepository` fakes."""

from __future__ import annotations

import asyncio
import unittest
from collections.abc import Mapping, Sequence
from typing import Any

from constants import SYSTEM_PROMPT
from infra.db.base import RepositoryError
from infra.llm.base import LLMError, LLMReply
from services.dialog_service import DialogueError, DialogueService
from tests.fakes import FakeChatRepository, FakeLLMClient


def _reply(content: str | None) -> LLMReply:
    return LLMReply(content=content, tool_calls=(), tokens_in=None, tokens_out=None, raw={})


class _FailingLLMClient(FakeLLMClient):
    async def complete(
        self,
        model: str,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]] | None,
        max_tokens: int,
        temperature: float,
    ) -> LLMReply:
        raise LLMError("chat completion failed: APITimeoutError")


def _answer(service: DialogueService, text: str = "Hi") -> str:
    return asyncio.run(service.reply(user_text=text, tg_chat_id=555, user_id=234436619))


class _HistoryFailingChatRepository(FakeChatRepository):
    async def list_messages(self, chat_id: int, limit: int) -> list[Any]:
        raise RepositoryError("history read failed")


class DialogueServiceTest(unittest.TestCase):
    def test_sends_user_text_to_default_model_and_returns_reply(self) -> None:
        llm = FakeLLMClient(replies=[_reply("  Hello there  ")])
        service = DialogueService(
            llm=llm, repository=FakeChatRepository(), model="test/model", max_tokens=321
        )

        answer = _answer(service)

        self.assertEqual(answer, "Hello there")
        self.assertEqual(len(llm.calls), 1)
        call = llm.calls[0]
        self.assertEqual(call["model"], "test/model")
        self.assertIsNone(call["tools"])
        self.assertEqual(call["max_tokens"], 321)
        self.assertEqual(
            call["messages"][-1],
            {"role": "user", "content": "Hi"},
        )

    def test_persists_user_and_assistant_messages_in_order(self) -> None:
        repository = FakeChatRepository()
        service = DialogueService(
            llm=FakeLLMClient(replies=[_reply("Hello")]),
            repository=repository,
            model="test/model",
            max_tokens=10,
        )

        asyncio.run(service.reply(user_text="Hi", tg_chat_id=555, user_id=1, tg_message_id=77))

        self.assertEqual([m["role"] for m in repository.messages], ["user", "assistant"])
        self.assertEqual(repository.messages[0]["content"], [{"type": "text", "text": "Hi"}])
        self.assertEqual(repository.messages[0]["tg_message_id"], 77)
        self.assertEqual(repository.messages[1]["content"], [{"type": "text", "text": "Hello"}])
        self.assertIsNone(repository.messages[1]["tg_message_id"])
        self.assertEqual(
            repository.calls,
            ["get_or_create_chat", "add_message", "list_messages", "add_message"],
        )

    def test_sends_persisted_history_after_system_prompt_in_chronological_order(self) -> None:
        repository = FakeChatRepository()
        llm = FakeLLMClient(replies=[_reply("First answer"), _reply("Second answer")])
        service = DialogueService(llm=llm, repository=repository, model="m", max_tokens=10)

        _answer(service, "First question")
        _answer(service, "Second question")

        self.assertEqual(
            llm.calls[1]["messages"],
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": "First question"},
                {"role": "assistant", "content": "First answer"},
                {"role": "user", "content": "Second question"},
            ],
        )

    def test_new_service_reads_history_saved_by_previous_service(self) -> None:
        repository = FakeChatRepository()
        first_service = DialogueService(
            llm=FakeLLMClient(replies=[_reply("Saved answer")]),
            repository=repository,
            model="m",
            max_tokens=10,
        )
        _answer(first_service, "Saved question")

        llm = FakeLLMClient(replies=[_reply("New answer")])
        new_service = DialogueService(llm=llm, repository=repository, model="m", max_tokens=10)
        _answer(new_service, "Question after restart")

        self.assertEqual(
            llm.calls[0]["messages"][1:-1],
            [
                {"role": "user", "content": "Saved question"},
                {"role": "assistant", "content": "Saved answer"},
            ],
        )
        self.assertEqual(
            llm.calls[0]["messages"][-1],
            {"role": "user", "content": "Question after restart"},
        )

    def test_history_read_failure_still_sends_current_message_once(self) -> None:
        llm = FakeLLMClient(replies=[_reply("Hello")])
        service = DialogueService(
            llm=llm,
            repository=_HistoryFailingChatRepository(),
            model="m",
            max_tokens=10,
        )

        self.assertEqual(_answer(service), "Hello")
        self.assertEqual(
            llm.calls[0]["messages"],
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": "Hi"},
            ],
        )

    def test_chat_is_created_once_for_repeated_messages(self) -> None:
        repository = FakeChatRepository()
        service = DialogueService(
            llm=FakeLLMClient(replies=[_reply("One"), _reply("Two")]),
            repository=repository,
            model="test/model",
            max_tokens=10,
        )

        _answer(service, "first")
        _answer(service, "second")

        self.assertEqual(len(repository.chats), 1)
        self.assertEqual({m["chat_id"] for m in repository.messages}, {1})

    def test_provider_error_raises_dialogue_error(self) -> None:
        service = DialogueService(
            llm=_FailingLLMClient(),
            repository=FakeChatRepository(),
            model="m",
            max_tokens=10,
        )

        with self.assertRaises(DialogueError):
            _answer(service)

    def test_empty_reply_raises_dialogue_error_and_stores_only_user_message(self) -> None:
        repository = FakeChatRepository()
        llm = FakeLLMClient(replies=[_reply(None), _reply("   ")])
        service = DialogueService(llm=llm, repository=repository, model="m", max_tokens=10)

        with self.assertRaises(DialogueError):
            _answer(service)
        with self.assertRaises(DialogueError):
            _answer(service, "Hi again")

        self.assertEqual([m["role"] for m in repository.messages], ["user", "user"])

    def test_chat_write_failure_raises_dialogue_error(self) -> None:
        service = DialogueService(
            llm=FakeLLMClient(replies=[_reply("Hello")]),
            repository=FakeChatRepository(fail_chats=True),
            model="m",
            max_tokens=10,
        )

        with self.assertRaises(DialogueError):
            _answer(service)

    def test_message_write_failure_still_returns_reply(self) -> None:
        llm = FakeLLMClient(replies=[_reply("Hello")])
        service = DialogueService(
            llm=llm,
            repository=FakeChatRepository(fail_messages=True),
            model="m",
            max_tokens=10,
        )

        self.assertEqual(_answer(service), "Hello")
        self.assertEqual(len(llm.calls), 1)


class DialogueModelSwitchTest(unittest.TestCase):
    def test_reply_uses_the_model_stored_in_the_current_session(self) -> None:
        repository = FakeChatRepository()
        llm = FakeLLMClient(replies=[_reply("Old answer"), _reply("New answer")])
        service = DialogueService(
            llm=llm, repository=repository, model="start/model", max_tokens=10
        )

        _answer(service, "Old question")
        asyncio.run(repository.start_new_session(555, 234436619, "start/model", "switched/model"))
        _answer(service, "New question")

        self.assertEqual([call["model"] for call in llm.calls], ["start/model", "switched/model"])
        self.assertEqual(
            llm.calls[1]["messages"],
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": "New question"},
            ],
        )

    def test_first_message_of_a_new_chat_uses_the_default_model_of_the_service(self) -> None:
        llm = FakeLLMClient(replies=[_reply("Hello")])
        service = DialogueService(
            llm=llm, repository=FakeChatRepository(), model="default/model", max_tokens=10
        )

        _answer(service)

        self.assertEqual(llm.calls[0]["model"], "default/model")


class DialogueAfterResetTest(unittest.TestCase):
    def test_reply_after_reset_does_not_include_previous_session_messages(self) -> None:
        repository = FakeChatRepository()
        llm = FakeLLMClient(replies=[_reply("Old answer"), _reply("New answer")])
        service = DialogueService(llm=llm, repository=repository, model="m", max_tokens=10)

        _answer(service, "Old question")
        asyncio.run(repository.start_new_session(555, 234436619, "m"))
        _answer(service, "New question")

        self.assertEqual(
            llm.calls[1]["messages"],
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": "New question"},
            ],
        )
        self.assertEqual(
            [(m["role"], m["chat_id"]) for m in repository.messages],
            [("user", 1), ("assistant", 1), ("user", 2), ("assistant", 2)],
        )


if __name__ == "__main__":
    unittest.main()
