"""Free-text handler: any non-command text from the owner is answered by the default model.

Only aiogram and the `services` layer are used here (01-arch §1). The `dialogue` service
is injected through aiogram workflow data from `app/app.py`.
"""

from __future__ import annotations

import html

import structlog
from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Message

from bot.formatting import markdown_to_telegram_html
from constants import LLM_ERROR_TEXT
from services.dialog_service import DialogueError, DialogueService

log = structlog.get_logger(__name__)

router = Router(name="dialogue")


@router.message(F.text, ~F.text.startswith("/"))
async def on_text(message: Message, dialogue: DialogueService) -> None:
    """Answer a plain text message with the default model.

    Inputs: owner's text message that is not a command; injected `DialogueService`.
    Output: none; sends the model reply converted from Markdown to Telegram HTML, or
    `LLM_ERROR_TEXT` on failure. If Telegram rejects the HTML, the reply is sent escaped as plain text.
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
    try:
        await message.answer(markdown_to_telegram_html(reply))
    except TelegramBadRequest as exc:
        log.warning("telegram_html_rejected", error=str(exc))
        await message.answer(html.escape(reply))
