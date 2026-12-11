"""Reset service: implements `/reset` (SPEC §4, FR-1.6).

A reset starts a new logical dialogue session: a new `chats` row with a new `session_id` and an
empty `summary`, so later messages belong to it and carry no earlier context (SPEC §8.5). Old
rows are kept as history (SPEC §11). Telegram messages are never deleted: the Bot API cannot
remove messages older than 48 hours, so chat cleaning is out of scope by SPEC §4.

Depends only on the `ChatRepository` port (SPEC §6); the adapter is injected from `app/app.py`.
"""

from __future__ import annotations

import structlog

from infra.db.base import ChatRepository, RepositoryError

log = structlog.get_logger(__name__)


class ResetError(Exception):
    """Raised when a new dialogue session cannot be started."""


class ResetService:
    """Starts a new dialogue session for `/reset`.

    Inputs at construction: chat repository port, owner user id, and the model code used for a
    chat that has no session yet.
    """

    def __init__(
        self,
        repository: ChatRepository,
        user_id: int,
        default_model_code: str,
    ) -> None:
        self._repository = repository
        self._user_id = user_id
        self._default_model_code = default_model_code

    async def reset(self, chat_id: int) -> None:
        """Start a new logical dialogue session for the chat.

        Inputs: Telegram chat id of the `/reset` command.
        Output: none; the new session row owns every later message of the chat.
        Failure: raises `ResetError` when the session row cannot be written, because a reset
        that left the old session current would silently keep answering with old context.
        """
        try:
            session = await self._repository.start_new_session(
                tg_chat_id=chat_id,
                user_id=self._user_id,
                default_model_code=self._default_model_code,
            )
        except RepositoryError as exc:
            log.error("reset_session_failed", tg_chat_id=chat_id, error=str(exc))
            raise ResetError(str(exc)) from exc
        log.info(
            "reset_session_started",
            tg_chat_id=chat_id,
            chat_id=session.id,
            session_id=session.session_id,
        )
