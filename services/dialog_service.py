"""Dialogue service: answers one user message and persists the turn (SPEC §2, §5, FR-1.1).

Depends only on ports — `LLMClient` for the reply and `ChatRepository` for history (SPEC §6);
concrete adapters are injected from `app/app.py`.
"""

from __future__ import annotations

import structlog

from constants import SYSTEM_PROMPT
from infra.db.base import ChatRecord, ChatRepository, RepositoryError
from infra.llm.base import LLMClient, LLMError

log = structlog.get_logger(__name__)

# SPEC is silent on temperature; this is a neutral default and must be confirmed in SPEC.
DIALOGUE_TEMPERATURE = 0.5


class DialogueError(Exception):
    """Raised when no usable reply can be produced for a user message."""


class DialogueService:
    """Produces a model reply for a single user message and stores both turns.

    Inputs at construction: LLM port, chat repository port, the model id used for a chat with
    no session yet (`DEFAULT_MODEL`), and `max_tokens` per reply (SPEC §6, FR-1.2).
    """

    def __init__(
        self,
        llm: LLMClient,
        repository: ChatRepository,
        model: str,
        max_tokens: int,
    ) -> None:
        self._llm = llm
        self._repository = repository
        self._model = model
        self._max_tokens = max_tokens

    async def reply(
        self,
        user_text: str,
        tg_chat_id: int,
        user_id: int,
        tg_message_id: int | None = None,
    ) -> str:
        """Answer the user text using persisted history and persist the completed turn.

        Inputs: non-empty user text, Telegram chat id, owner user id, optional Telegram
        message id of the incoming message.
        Output: the model reply, stripped of surrounding whitespace.
        Failure: raises `DialogueError` when the provider call fails or returns no text.
        History read/write failures are logged and do not block the reply; if the incoming
        message cannot be read back, it is still sent to the model once.

        The reply uses the model stored in the chat's current session (`chats.model_code`), so a
        `/model` switch takes effect on the next reply without a restart (FR-1.2).
        """
        log.info("User request", tg_chat_id=tg_chat_id, user_text=user_text)
        chat = await self._ensure_chat(tg_chat_id, user_id)
        model = chat.model_code
        await self._store(chat_id=chat.id, role="user", text=user_text, tg_message_id=tg_message_id)

        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        history = await self._history(chat)
        messages.extend(history)
        if not history or history[-1] != {"role": "user", "content": user_text}:
            messages.append({"role": "user", "content": user_text})

        try:
            result = await self._llm.complete(
                model=model,
                messages=messages,
                tools=None,
                max_tokens=self._max_tokens,
                temperature=DIALOGUE_TEMPERATURE,
            )
        except LLMError as exc:
            log.error("dialogue_llm_failed", model=model, error=str(exc))
            raise DialogueError(str(exc)) from exc

        content = (result.content or "").strip()
        if not content:
            log.error("dialogue_empty_reply", model=model)
            raise DialogueError("model returned an empty reply")

        await self._store(chat_id=chat.id, role="assistant", text=content)
        log.info("Model answer: ", model=model, content=content)

        return content

    async def _ensure_chat(self, tg_chat_id: int, user_id: int) -> ChatRecord:
        """Return the chat row, creating it on first contact.

        Raises `DialogueError` when the chat cannot be resolved: without it no history
        can be persisted, and SPEC §5 requires every turn to be stored.
        """
        try:
            return await self._repository.get_or_create_chat(
                tg_chat_id=tg_chat_id,
                user_id=user_id,
                model_code=self._model,
            )
        except RepositoryError as exc:
            log.error("dialogue_chat_failed", tg_chat_id=tg_chat_id, error=str(exc))
            raise DialogueError(str(exc)) from exc

    async def _history(self, chat: ChatRecord) -> list[dict[str, object]]:
        """Load chronological model messages from the database, or none on read failure."""
        try:
            stored_messages = await self._repository.list_messages(
                chat_id=chat.id,
                limit=chat.max_context_messages,
            )
        except RepositoryError as exc:
            log.error("dialogue_history_failed", chat_id=chat.id, error=str(exc))
            return []

        messages: list[dict[str, object]] = []
        for message in stored_messages:
            parts = message.content
            if len(parts) == 1 and parts[0].get("type") == "text":
                content: object = parts[0].get("text", "")
            else:
                content = parts
            messages.append({"role": message.role, "content": content})
        return messages

    async def _store(
        self,
        chat_id: int,
        role: str,
        text: str,
        tg_message_id: int | None = None,
    ) -> None:
        """Write one text message; failures are logged and never block the reply."""
        try:
            await self._repository.add_message(
                chat_id=chat_id,
                role=role,
                content=[{"type": "text", "text": text}],
                tg_message_id=tg_message_id,
            )
        except RepositoryError as exc:
            log.error("dialogue_message_failed", chat_id=chat_id, role=role, error=str(exc))
