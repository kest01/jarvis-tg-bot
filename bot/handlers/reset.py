"""`/reset` handler: starts a new logical dialogue session. Non-owners never reach it.

Only aiogram and the `services` layer are used here (01-arch §1).
"""

from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from constants import RESET_ERROR_TEXT
from services.reset_service import ResetError, ResetService

router = Router(name="reset")


@router.message(Command("reset", "r"))
async def on_reset(message: Message, reset: ResetService) -> None:
    """Start a new dialogue session for the owner.

    Inputs: owner's `/reset` message; injected `ResetService`.
    Output: none; all later messages are stored under the new session and no earlier context
    is sent to the model. Telegram messages are left untouched (SPEC §4).
    Failure: `ResetError` is turned into `RESET_ERROR_TEXT`; other errors propagate to aiogram
    and do not stop polling.
    """
    if message.chat is None:
        return
    try:
        await reset.reset(chat_id=message.chat.id)
    except ResetError:
        await message.answer(RESET_ERROR_TEXT)
