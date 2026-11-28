"""aiogram adapter for the `ChatCleaner` port (SPEC §6)."""

from __future__ import annotations

from collections.abc import Sequence

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from infra.telegram.base import ChatCleanerError


class AiogramChatCleaner:
    """`ChatCleaner` implemented with the Bot API `deleteMessages` method."""

    def __init__(self, bot: Bot) -> None:
        self._bot = bot

    async def delete_messages(self, chat_id: int, message_ids: Sequence[int]) -> None:
        """Delete one batch of messages.

        Inputs: chat id and message ids (at most 100).
        Output: none.
        Failure: any `TelegramAPIError` is re-raised as `ChatCleanerError`.
        """
        try:
            await self._bot.delete_messages(chat_id=chat_id, message_ids=list(message_ids))
        except TelegramAPIError as exc:
            raise ChatCleanerError(str(exc)) from exc
