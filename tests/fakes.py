"""In-memory fakes implementing the port Protocols from `infra/*/base.py`.

Fakes are added together with their ports, one port per task.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from infra.db.base import ChatRecord, MessageRecord, RepositoryError
from infra.llm.base import LLMReply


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
    """`ChatRepository` fake keeping session rows and messages in memory.

    `chats` maps a Telegram chat id to its current session, `sessions` holds every row in
    insertion order, and messages are kept flat with their owning `chat_id`.
    """

    def __init__(
        self,
        fail_chats: bool = False,
        fail_messages: bool = False,
        fail_sessions: bool = False,
    ) -> None:
        self._fail_chats = fail_chats
        self._fail_messages = fail_messages
        self._fail_sessions = fail_sessions
        self.chats: dict[int, ChatRecord] = {}
        self.sessions: list[ChatRecord] = []
        self.messages: list[dict[str, Any]] = []
        self.calls: list[str] = []

    def _insert_session(
        self, tg_chat_id: int, user_id: int, model_code: str, max_context_messages: int
    ) -> ChatRecord:
        """Append a new session row and make it current for its Telegram chat."""
        row_id = len(self.sessions) + 1
        session = ChatRecord(
            id=row_id,
            tg_chat_id=tg_chat_id,
            session_id=f"session-{row_id}",
            model_code=model_code,
            max_context_messages=max_context_messages,
        )
        self.sessions.append(session)
        self.chats[tg_chat_id] = session
        return session

    def _chat(self, tg_chat_id: int, user_id: int, model_code: str) -> ChatRecord:
        self.calls.append("get_or_create_chat")
        if self._fail_chats:
            raise RepositoryError("chat write failed")
        chat = self.chats.get(tg_chat_id)
        if chat is None:
            chat = self._insert_session(tg_chat_id, user_id, model_code, 30)
        return chat

    async def get_or_create_chat(
        self, tg_chat_id: int, user_id: int, model_code: str
    ) -> ChatRecord:
        """Return the current in-memory session for `tg_chat_id`, creating one when absent."""
        return self._chat(tg_chat_id, user_id, model_code)

    async def start_new_session(
        self,
        tg_chat_id: int,
        user_id: int,
        default_model_code: str,
        model_code: str | None = None,
    ) -> ChatRecord:
        """Append a new session row, honoring an explicit model code when one is given."""
        self.calls.append("start_new_session")
        if self._fail_sessions:
            raise RepositoryError("session write failed")
        previous = self.chats.get(tg_chat_id)
        inherited_model = previous.model_code if previous is not None else default_model_code
        max_context = previous.max_context_messages if previous is not None else 30
        return self._insert_session(
            tg_chat_id,
            user_id,
            model_code if model_code is not None else inherited_model,
            max_context,
        )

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
