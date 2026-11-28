"""`/start` handler: greets the owner. Non-owners never reach it (see `AccessMiddleware`)."""

from __future__ import annotations

from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from constants import GREETING_TEXT

router = Router(name="start")


@router.message(CommandStart())
async def on_start(message: Message) -> None:
    """Send the owner greeting.

    Inputs: incoming `/start` message from the owner.
    Output: none; sends `GREETING_TEXT` to the chat.
    Failure: Telegram API errors propagate to aiogram's error handling and do not stop polling.
    """
    await message.answer(GREETING_TEXT)
