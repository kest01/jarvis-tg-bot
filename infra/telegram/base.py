"""Telegram chat port: the only chat-management surface `services` may depend on (SPEC §6)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol


class ChatCleanerError(Exception):
    """Raised by a Telegram adapter when a batch of messages cannot be deleted."""


class ChatCleaner(Protocol):
    """Port for deleting messages in a chat.

    Inputs: chat id and a batch of message ids (at most 100 per call, Bot API limit).
    Outputs: none.
    Failures: `ChatCleanerError` when the provider rejects the call, including unknown ids.
    """

    async def delete_messages(self, chat_id: int, message_ids: Sequence[int]) -> None:
        """Delete the given messages. Raises `ChatCleanerError` on failure."""
        ...
