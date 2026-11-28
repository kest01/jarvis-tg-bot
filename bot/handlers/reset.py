"""`/reset` handler: clears the chat through `ResetService`. Non-owners never reach it.

Only aiogram and the `services` layer are used here (01-arch §1).
"""

from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from services.reset_service import ResetService

router = Router(name="reset")


@router.message(Command("reset"))
async def on_reset(message: Message, reset: ResetService) -> None:
    """Clear the chat for the owner.

    Inputs: owner's `/reset` message; injected `ResetService`.
    Output: none; the chat is cleared, the `/reset` message itself is deleted as well.
    Failure: per-batch Telegram errors are handled inside the service; other errors propagate
    to aiogram and do not stop polling.
    """
    if message.chat is None:
        return
    await reset.reset(chat_id=message.chat.id, command_message_id=message.message_id)
