"""Offline tests for `DialogueService` using the `FakeLLMClient` and `FakeChatRepository` fakes."""

from __future__ import annotations

import asyncio
import unittest
from collections.abc import Mapping, Sequence
from typing import Any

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
        self.assertEqual(repository.calls, ["get_or_create_chat", "add_message", "add_message"])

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


if __name__ == "__main__":
    unittest.main()
