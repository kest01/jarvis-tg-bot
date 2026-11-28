"""In-memory fakes implementing the port Protocols from `infra/*/base.py`.

Fakes are added together with their ports, one port per task.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from infra.llm.base import LLMReply
from infra.telegram.base import ChatCleanerError


class FakeLLMClient:
    """`LLMClient` fake returning scripted replies and recording every call."""

    def __init__(self, replies: Sequence[LLMReply] = (), models: Sequence[str] = ()) -> None:
        self._replies = list(replies)
        self._models = list(models)
        self.calls: list[dict[str, Any]] = []

    async def complete(
        self,
        model: str,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]] | None,
        max_tokens: int,
        temperature: float,
    ) -> LLMReply:
        """Return the next scripted reply. Raises `AssertionError` when none are left."""
        self.calls.append(
            {
                "model": model,
                "messages": list(messages),
                "tools": list(tools) if tools is not None else None,
                "max_tokens": max_tokens,
                "temperature": temperature,
            }
        )
        if not self._replies:
            raise AssertionError("FakeLLMClient has no scripted reply left")
        return self._replies.pop(0)

    async def list_models(self) -> list[str]:
        """Return the scripted model list."""
        return list(self._models)


class FakeChatCleaner:
    """`ChatCleaner` fake recording every batch. A batch containing any id from `fail_ids`
    raises `ChatCleanerError`, mimicking Telegram rejecting unknown message ids."""

    def __init__(self, fail_ids: Sequence[int] = ()) -> None:
        self._fail_ids = set(fail_ids)
        self.calls: list[dict[str, Any]] = []

    async def delete_messages(self, chat_id: int, message_ids: Sequence[int]) -> None:
        """Record the batch; raise `ChatCleanerError` if it contains a failing id."""
        self.calls.append({"chat_id": chat_id, "message_ids": list(message_ids)})
        if self._fail_ids.intersection(message_ids):
            raise ChatCleanerError("message to delete not found")


class FakeChatCleaner:
    """`ChatCleaner` fake recording every batch. A batch containing any id from `fail_ids`
    raises `ChatCleanerError`, mimicking Telegram rejecting unknown message ids."""

    def __init__(self, fail_ids: Sequence[int] = ()) -> None:
        self._fail_ids = set(fail_ids)
        self.calls: list[dict[str, Any]] = []

    async def delete_messages(self, chat_id: int, message_ids: Sequence[int]) -> None:
        """Record the batch; raise `ChatCleanerError` if it contains a failing id."""
        self.calls.append({"chat_id": chat_id, "message_ids": list(message_ids)})
        if self._fail_ids.intersection(message_ids):
            raise ChatCleanerError("message to delete not found")

