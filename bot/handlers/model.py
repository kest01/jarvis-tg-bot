"""`/model` handler: starts a new session on the model chosen by an alias argument (FR-1.2).

Only aiogram and the `services` layer are used here (01-arch §1).
"""

from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from constants import MODEL_SWITCHED_TEXT, MODEL_UNKNOWN_TEXT, RESET_ERROR_TEXT
from services.model_service import ModelService, ModelSwitchError, UnknownModelError

router = Router(name="model")


@router.message(Command("model", "m"))
async def on_model(message: Message, model: ModelService) -> None:
    """Switch the chat's model and start a new dialogue session.

    Inputs: owner's `/model [flash|pro|gpt]` message; injected `ModelService`.
    Output: none; the chat gets a confirmation line with the resolved alias. A missing
    argument means `flash` (FR-1.2). An unknown alias answers with a short hint and changes
    nothing; a session write failure answers with `RESET_ERROR_TEXT` and keeps the old session.
    Failure: `UnknownModelError` and `ModelSwitchError` are turned into user messages; other
    errors propagate to aiogram and do not stop polling.
    """
    if message.chat is None:
        return
    parts = (message.text or "").split(maxsplit=1)
    alias = parts[1].strip() if len(parts) > 1 else None
    try:
        chosen = await model.switch(chat_id=message.chat.id, alias=alias or None)
    except UnknownModelError:
        await message.answer(MODEL_UNKNOWN_TEXT)
        return
    except ModelSwitchError:
        await message.answer(RESET_ERROR_TEXT)
        return
    await message.answer(MODEL_SWITCHED_TEXT.format(alias=chosen))
