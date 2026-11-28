"""Reset service: implements `/reset` (SPEC §4, FR-1.6).

Stage 1 without a DB: the chat is cleared by deleting Telegram messages. Bot API cannot list
chat history, so the service walks message ids backwards from the `/reset` command.
Depends only on the `ChatCleaner` port (SPEC §6); the adapter is injected from `app/app.py`.
"""

from __future__ import annotations

import structlog

from infra.telegram.base import ChatCleaner, ChatCleanerError

log = structlog.get_logger(__name__)

# Bot API accepts at most 100 message ids per deleteMessages call.
RESET_BATCH_SIZE = 100
# How many message ids back from the `/reset` command are probed. Ids that do not exist
# are rejected by Telegram and skipped; nothing is stored between restarts.
RESET_SCAN_DEPTH = 300


class ResetService:
    """Clears a chat for `/reset`.

    Inputs at construction: chat cleaner port and the number of message ids to probe.
    """

    def __init__(self, cleaner: ChatCleaner, scan_depth: int = RESET_SCAN_DEPTH) -> None:
        self._cleaner = cleaner
        self._scan_depth = scan_depth

    async def reset(self, chat_id: int, command_message_id: int) -> None:
        """Reset the chat: reset the session, then delete messages backwards from the command.

        Inputs: chat id; id of the `/reset` message, which is deleted too.
        Output: none.
        Failure: a failed batch is logged as a warning and skipped, so the remaining batches
        still run. Never raises `ChatCleanerError`.
        """
        await self._reset_session(chat_id)
        await self._delete_history(chat_id, command_message_id)

    async def _reset_session(self, chat_id: int) -> None:
        """Extension point for SPEC FR-1.6 (new `session_id`, `summary` cleared, `messages` deleted).

        Needs the DB, which does not exist yet, so it does nothing in stage 1.
        """
        log.info("reset_session_noop", chat_id=chat_id)

    async def _delete_history(self, chat_id: int, command_message_id: int) -> None:
        """Delete existing message ids from `command_message_id` down to 1 in batches."""
        lowest = max(1, command_message_id - self._scan_depth + 1)
        ids = list(range(command_message_id, lowest - 1, -1))
        failed = 0
        for start in range(0, len(ids), RESET_BATCH_SIZE):
            batch = ids[start : start + RESET_BATCH_SIZE]
            try:
                await self._cleaner.delete_messages(chat_id=chat_id, message_ids=batch)
            except ChatCleanerError as exc:
                failed += 1
                log.warning(
                    "reset_batch_failed",
                    chat_id=chat_id,
                    batch_size=len(batch),
                    error=str(exc),
                )
        log.info("chat_reset", chat_id=chat_id, probed=len(ids), failed_batches=failed)
