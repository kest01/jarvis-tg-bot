"""Model service: implements `/model` (SPEC §4, FR-1.2).

`/model` starts a new logical dialogue session, exactly like `/reset` (FR-1.6), and stores the
model of the requested alias as the chat's `model_code`, so the next reply uses it (FR-1.2).
Unknown aliases change nothing.

Depends only on the `ChatRepository` port (SPEC §6); the adapter is injected from `app/app.py`.
"""

from __future__ import annotations

import structlog

from constants import DEFAULT_MODEL_ALIAS, MODEL_ALIASES
from infra.db.base import ChatRepository, RepositoryError

log = structlog.get_logger(__name__)


class ModelSwitchError(Exception):
    """Raised when the new session with the requested model cannot be written."""


class UnknownModelError(Exception):
    """Raised when the alias is not one of the `MODEL_ALIASES` keys (FR-1.2)."""


class ModelService:
    """Switches the chat's model by starting a new dialogue session.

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

    async def switch(self, chat_id: int, alias: str | None) -> str:
        """Start a new session using the alias's model and return the resolved alias.

        Inputs: Telegram chat id of the `/model` command and the optional alias argument;
        an empty or missing alias means `DEFAULT_MODEL_ALIAS`.
        Output: the resolved alias, suitable for the user-facing confirmation.
        Failure: raises `UnknownModelError` before any write when the alias is unknown;
        raises `ModelSwitchError` when the new session row cannot be written, in which case
        the previous session and its model stay current.
        """
        chosen = (alias or "").strip().lower() or DEFAULT_MODEL_ALIAS
        model_code = MODEL_ALIASES.get(chosen)
        if model_code is None:
            log.warning("model_unknown_alias", tg_chat_id=chat_id, alias=alias)
            raise UnknownModelError(chosen)

        try:
            session = await self._repository.start_new_session(
                tg_chat_id=chat_id,
                user_id=self._user_id,
                default_model_code=self._default_model_code,
                model_code=model_code,
            )
        except RepositoryError as exc:
            log.error("model_switch_failed", tg_chat_id=chat_id, alias=chosen, error=str(exc))
            raise ModelSwitchError(str(exc)) from exc

        log.info(
            "model_switched",
            tg_chat_id=chat_id,
            chat_id=session.id,
            session_id=session.session_id,
            alias=chosen,
            model=session.model_code,
        )
        return chosen
