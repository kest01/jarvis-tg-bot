"""Owner-only access gate for Telegram updates (SPEC §2, §4).

`AccessMiddleware` runs before every handler. Only the owner reaches feature handlers.
A non-owner gets a single refusal on `/start`; every other update from a non-owner is dropped.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from enum import StrEnum
from typing import Any

import structlog
from aiogram.dispatcher.middlewares.base import BaseMiddleware
from aiogram.dispatcher.middlewares.user_context import UserContextMiddleware
from aiogram.types import TelegramObject, Update

from constants import OWNER_USER_ID, REFUSAL_TEXT

log = structlog.get_logger(__name__)


class AccessDecision(StrEnum):
    """Outcome of the access check for one update."""

    ALLOW = "allow"
    REFUSE = "refuse"
    IGNORE = "ignore"


def is_start_command(text: str | None) -> bool:
    """Return True when the text is the `/start` command, with or without a bot suffix.

    Inputs: message text or None (non-text updates).
    Output: True for `/start`, `/start payload`, `/start@botname`; False otherwise.
    Failure: none; empty or missing text returns False.
    """
    if not text:
        return False
    parts = text.split(maxsplit=1)
    return bool(parts) and parts[0].split("@", 1)[0] == "/start"


def resolve_access(user_id: int | None, is_start: bool) -> AccessDecision:
    """Decide what to do with an update from `user_id`.

    Inputs: sender id (None when the update has no sender) and whether it is `/start`.
    Output: ALLOW for the owner; REFUSE for a non-owner `/start`; IGNORE otherwise.
    Failure: none; this is a pure function.
    """
    if user_id == OWNER_USER_ID:
        return AccessDecision.ALLOW
    if user_id is not None and is_start:
        return AccessDecision.REFUSE
    return AccessDecision.IGNORE


class AccessMiddleware(BaseMiddleware):
    """Outer update middleware enforcing `resolve_access` before any handler runs."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        """Allow, refuse with `REFUSAL_TEXT`, or drop the update.

        Inputs: next handler, the update, and the aiogram context dict.
        Output: the handler result when allowed; None when refused or ignored.
        Failure: a failed refusal reply is logged and the update is still dropped.
        """
        if not isinstance(event, Update):
            return await handler(event, data)

        context = UserContextMiddleware.resolve_event_context(event)
        message = event.message
        is_start = message is not None and is_start_command(message.text)
        decision = resolve_access(context.user_id, is_start)

        if decision is AccessDecision.ALLOW:
            return await handler(event, data)

        if decision is AccessDecision.REFUSE and message is not None:
            log.info("access_refused", user_id=context.user_id)
            try:
                await message.answer(REFUSAL_TEXT)
            except Exception as exc:  # noqa: BLE001 - refusal must never break polling
                log.error("access_refusal_failed", user_id=context.user_id, error=str(exc))
        return None
