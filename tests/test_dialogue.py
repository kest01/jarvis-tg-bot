"""Offline tests for `DialogueService` using the `FakeLLMClient` port fake."""

from __future__ import annotations

import asyncio
import unittest
from collections.abc import Mapping, Sequence
from typing import Any

from infra.llm.base import LLMError, LLMReply
from services.dialog_service import DialogueError, DialogueService
from tests.fakes import FakeLLMClient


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


class DialogueServiceTest(unittest.TestCase):
    def test_sends_user_text_to_default_model_and_returns_reply(self) -> None:
        llm = FakeLLMClient(replies=[_reply("  Hello there  ")])
        service = DialogueService(llm=llm, model="test/model", max_tokens=321)

        answer = asyncio.run(service.reply("Hi"))

        self.assertEqual(answer, "Hello there")
        self.assertEqual(len(llm.calls), 1)
        call = llm.calls[0]
        self.assertEqual(call["model"], "test/model")
        self.assertEqual(call["messages"], [{"role": "user", "content": "Hi"}])
        self.assertIsNone(call["tools"])
        self.assertEqual(call["max_tokens"], 321)

    def test_provider_error_raises_dialogue_error(self) -> None:
        service = DialogueService(llm=_FailingLLMClient(), model="m", max_tokens=10)

        with self.assertRaises(DialogueError):
            asyncio.run(service.reply("Hi"))

    def test_empty_reply_raises_dialogue_error(self) -> None:
        llm = FakeLLMClient(replies=[_reply(None), _reply("   ")])
        service = DialogueService(llm=llm, model="m", max_tokens=10)

        with self.assertRaises(DialogueError):
            asyncio.run(service.reply("Hi"))
        with self.assertRaises(DialogueError):
            asyncio.run(service.reply("Hi again"))


if __name__ == "__main__":
    unittest.main()
