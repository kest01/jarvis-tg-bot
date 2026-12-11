"""Database ports: lifecycle, chat/message persistence (SPEC §5)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol


class RepositoryError(Exception):
    """Raised by a repository adapter when a read or write cannot be completed."""


@dataclass(frozen=True, slots=True)
class ChatRecord:
    """Persisted chat identity, current session epoch, model, and context size."""

    id: int
    tg_chat_id: int
    session_id: str
    model_code: str
    max_context_messages: int


@dataclass(frozen=True, slots=True)
class MessageRecord:
    """One persisted OpenAI-format message."""

    id: int
    role: str
    content: list[dict[str, Any]]


class Database(Protocol):
    """Port for initializing and cleanly shutting down the persistent database."""

    async def initialize(self) -> None:
        """Initialize connection settings and create the declared schema."""
        ...

    async def checkpoint(self) -> None:
        """Checkpoint the SQLite WAL before process shutdown."""
        ...

    async def close(self) -> None:
        """Dispose the database engine and its pooled connections."""
        ...


class ChatRepository(Protocol):
    """Port for persisting dialogues and their OpenAI-format messages (SPEC §5).

    One `ChatRecord` is one dialogue session; a Telegram chat has a current session whose row
    has the highest id, and `/reset` starts another one. Messages carry content parts, never
    binary data; timestamps are ISO-8601 UTC strings.
    """

    async def get_or_create_chat(
        self,
        tg_chat_id: int,
        user_id: int,
        model_code: str,
    ) -> ChatRecord:
        """Return the current session row for `tg_chat_id`, creating one on first sight.

        Inputs: Telegram chat id, owner user id, default model code for a new session.
        Output: `ChatRecord` of the newest session for the chat, or of the row just created.
        Failure: raises `RepositoryError` when the row cannot be read or written.
        """
        ...

    async def start_new_session(
        self,
        tg_chat_id: int,
        user_id: int,
        default_model_code: str,
        model_code: str | None = None,
    ) -> ChatRecord:
        """Start a new dialogue session for `tg_chat_id` by inserting a new chat row (FR-1.6).

        Inputs: Telegram chat id, owner user id, model code used only when no session exists,
        and an optional explicit `model_code` that overrides the inherited one (`/model`, FR-1.2).
        Output: `ChatRecord` of the inserted session: a fresh `session_id`, an empty `summary`
        and no messages of its own. `model_code` is the explicit override when given, otherwise
        it is inherited from the previous session; `max_context_messages` is always inherited.
        Failure: raises `RepositoryError` when the new session cannot be written.
        """
        ...

    async def add_message(
        self,
        chat_id: int,
        role: str,
        content: Sequence[Mapping[str, Any]],
        tg_message_id: int | None = None,
    ) -> int:
        """Append one message and return its id.

        Inputs: internal chat id, OpenAI role, content parts, optional Telegram message id.
        Output: id of the inserted `messages` row.
        Failure: raises `RepositoryError` when the role is unsupported or the write fails.
        """
        ...

    async def list_messages(self, chat_id: int, limit: int) -> list[MessageRecord]:
        """Return the latest model-eligible chat messages in chronological order.

        Inputs: internal chat id and a positive maximum number of rows to read. Tool-role
        messages are excluded from model context as required by SPEC §8.
        Output: at most `limit` messages, oldest first.
        Failure: raises `RepositoryError` when the rows cannot be read or decoded.
        """
        ...
