"""Free-text handler: any non-command text from the owner is answered by the default model.

Only aiogram and the `services` layer are used here (01-arch §1). The `dialogue` service
is injected through aiogram workflow data from `app/app.py`.
"""

from __future__ import annotations

import html

from aiogram import F, Router
from aiogram.types import Message

from constants import LLM_ERROR_TEXT
from services.dialog_service import DialogueError, DialogueService

router = Router(name="dialogue")


@router.message(F.text, ~F.text.startswith("/"))
async def on_text(message: Message, dialogue: DialogueService) -> None:
    """Answer a plain text message with the default model.

    Inputs: owner's text message that is not a command; injected `DialogueService`.
    Output: none; sends the model reply (HTML-escaped) or `LLM_ERROR_TEXT` on failure.
    Failure: `DialogueError` is turned into a user message; other errors propagate to aiogram
    and do not stop polling.
    """
    if message.chat is None:
        return
    await message.bot.send_chat_action(chat_id=message.chat.id, action="typing")  # type: ignore[union-attr]
    try:
        reply = await dialogue.reply(message.text or "")
    except DialogueError:
        await message.answer(LLM_ERROR_TEXT)
        return
    await message.answer(html.escape(reply))
