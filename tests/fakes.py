"""In-memory fakes implementing the port Protocols from `infra/*/base.py`.

Fakes are added together with their ports, one port per task.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from infra.db.base import ChatRecord, MessageRecord, RepositoryError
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


class FakeDatabase:
    """Database lifecycle fake recording initialization, checkpoint, and close calls."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def initialize(self) -> None:
        self.calls.append("initialize")

    async def checkpoint(self) -> None:
        self.calls.append("checkpoint")

    async def close(self) -> None:
        self.calls.append("close")


class FakeChatRepository:
    """`ChatRepository` fake keeping chats and messages in memory."""

    def __init__(self, fail_chats: bool = False, fail_messages: bool = False) -> None:
        self._fail_chats = fail_chats
        self._fail_messages = fail_messages
        self.chats: dict[int, ChatRecord] = {}
        self.messages: list[dict[str, Any]] = []
        self.calls: list[str] = []

    def _chat(self, tg_chat_id: int, user_id: int, model_code: str) -> ChatRecord:
        self.calls.append("get_or_create_chat")
        if self._fail_chats:
            raise RepositoryError("chat write failed")
        chat = self.chats.get(tg_chat_id)
        if chat is None:
            chat = ChatRecord(
                id=len(self.chats) + 1,
                tg_chat_id=tg_chat_id,
                session_id=f"session-{len(self.chats) + 1}",
                model_code=model_code,
                max_context_messages=30,
            )
            self.chats[tg_chat_id] = chat
        return chat

    async def get_or_create_chat(
        self, tg_chat_id: int, user_id: int, model_code: str
    ) -> ChatRecord:
        """Return the in-memory chat row for `tg_chat_id`, creating it when absent."""
        return self._chat(tg_chat_id, user_id, model_code)

    async def add_message(
        self,
        chat_id: int,
        role: str,
        content: Sequence[Mapping[str, Any]],
        tg_message_id: int | None = None,
    ) -> int:
        """Record one message in memory and return its sequential id."""
        self.calls.append("add_message")
        if self._fail_messages:
            raise RepositoryError("message write failed")
        message_id = len(self.messages) + 1
        self.messages.append(
            {
                "id": message_id,
                "chat_id": chat_id,
                "role": role,
                "content": list(content),
                "tg_message_id": tg_message_id,
            }
        )
        return message_id

    async def list_messages(self, chat_id: int, limit: int) -> list[MessageRecord]:
        """Return the latest in-memory non-tool messages in chronological order."""
        self.calls.append("list_messages")
        if limit < 1:
            raise RepositoryError("message history limit must be positive")
        eligible = [
            message
            for message in self.messages
            if message["chat_id"] == chat_id and message["role"] != "tool"
        ]
        return [
            MessageRecord(
                id=message["id"],
                role=message["role"],
                content=[dict(part) for part in message["content"]],
            )
            for message in eligible[-limit:]
        ]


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
