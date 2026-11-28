"""Dialogue service: answers one user message with the default model (SPEC §2, FR-1.1).

Depends only on the `LLMClient` port (SPEC §6); the concrete adapter is injected from `app/app.py`.
"""

from __future__ import annotations

import structlog

from infra.llm.base import LLMClient, LLMError
from constants import SYSTEM_PROMPT

log = structlog.get_logger(__name__)

# SPEC is silent on temperature; this is a neutral default and must be confirmed in SPEC.
DIALOGUE_TEMPERATURE = 0.5


class DialogueError(Exception):
    """Raised when no usable reply can be produced for a user message."""


class DialogueService:
    """Produces a model reply for a single user message.

    Inputs at construction: LLM port, model id, and `max_tokens` per reply (SPEC §6).
    """

    def __init__(self, llm: LLMClient, model: str, max_tokens: int) -> None:
        self._llm = llm
        self._model = model
        self._max_tokens = max_tokens

    async def reply(self, user_text: str) -> str:
        """Send the user text to the model and return the reply text.

        Inputs: non-empty user message text.
        Output: the model reply, stripped of surrounding whitespace.
        Failure: raises `DialogueError` when the provider call fails or returns no text.
        """
        log.info("User request", user_text=user_text)
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT },
            {"role": "user", "content": user_text}
        ]
        try:
            result = await self._llm.complete(
                model=self._model,
                messages=messages,
                tools=None,
                max_tokens=self._max_tokens,
                temperature=DIALOGUE_TEMPERATURE,
            )
        except LLMError as exc:
            log.error("dialogue_llm_failed", model=self._model, error=str(exc))
            raise DialogueError(str(exc)) from exc

        content = (result.content or "").strip()
        if not content:
            log.error("dialogue_empty_reply", model=self._model)
            raise DialogueError("model returned an empty reply")

        log.info("Model answer: ", model=self._model, content=content)

        return content
