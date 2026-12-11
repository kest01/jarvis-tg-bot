"""Async SQLite adapter, schema initialization and chat/message persistence."""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import event, insert, select, update
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from infra.db.base import ChatRecord, MessageRecord, RepositoryError
from infra.db.models import Base, Chat, Message

# Roles accepted by the OpenAI message format and written by the dialogue service.
ALLOWED_MESSAGE_ROLES = frozenset({"system", "user", "assistant", "tool"})


def utc_now_iso() -> str:
    """Return the current UTC instant as an ISO-8601 string with a `Z` suffix (SPEC §5)."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_session_id() -> str:
    """Return an opaque dialogue-session identifier (SPEC §11, `chats.session_id`)."""
    return uuid.uuid4().hex


class SQLiteDatabase:
    """Own one async SQLAlchemy engine configured for the SPEC SQLite database."""

    def __init__(self, db_path: str) -> None:
        if db_path != ":memory:":
            Path(db_path).expanduser().parent.mkdir(parents=True, exist_ok=True)

        self.engine: AsyncEngine = create_async_engine(
            URL.create("sqlite+aiosqlite", database=db_path),
        )
        event.listen(self.engine.sync_engine, "connect", self._configure_connection)

    @staticmethod
    def _configure_connection(dbapi_connection: Any, _connection_record: Any) -> None:
        """Apply required SQLite pragmas before any schema creation."""
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA auto_vacuum=INCREMENTAL")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

    async def initialize(self) -> None:
        """Create all declared tables after SQLite connection pragmas are applied."""
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    async def checkpoint(self) -> None:
        """Truncate the WAL during graceful shutdown, as required by SPEC §2."""
        async with self.engine.connect() as connection:
            result = await connection.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
            result.all()

    async def close(self) -> None:
        """Dispose the engine and close all pooled connections."""
        await self.engine.dispose()


class SQLiteChatRepository:
    """`ChatRepository` adapter storing chats and messages in the SPEC SQLite schema.

    Each call opens a short transaction; no session outlives a single operation (01-arch §6).
    """

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def get_or_create_chat(
        self,
        tg_chat_id: int,
        user_id: int,
        model_code: str,
    ) -> ChatRecord:
        """Return the current session row for `tg_chat_id`, inserting it when absent.

        Inputs: Telegram chat id, owner user id, model code for the first session.
        Output: `ChatRecord` of the newest session row for the chat.
        Failure: raises `RepositoryError` when the row cannot be read or written.
        """
        try:
            existing = await self._select_chat(tg_chat_id)
            if existing is not None:
                return existing

            now = utc_now_iso()
            async with self._engine.begin() as connection:
                await connection.execute(
                    insert(Chat).values(
                        tg_chat_id=tg_chat_id,
                        user_id=user_id,
                        model_code=model_code,
                        summary=None,
                        summary_upto_message_id=None,
                        session_id=new_session_id(),
                        created_at=now,
                        updated_at=now,
                    )
                )
            created = await self._select_chat(tg_chat_id)
        except SQLAlchemyError as exc:
            raise RepositoryError(str(exc)) from exc

        if created is None:
            raise RepositoryError("chat row could not be read after creation")
        return created

    async def start_new_session(
        self,
        tg_chat_id: int,
        user_id: int,
        default_model_code: str,
        model_code: str | None = None,
    ) -> ChatRecord:
        """Insert a new session row for `tg_chat_id` and return it (FR-1.6).

        Inputs: Telegram chat id, owner user id, model code used only when the chat is unknown,
        and an optional explicit model code overriding the inherited one (`/model`, FR-1.2).
        Output: `ChatRecord` of the new row: fresh `session_id`, empty `summary`, the explicit
        or inherited `model_code`, and the inherited `max_context_messages`.
        Failure: raises `RepositoryError` when the row cannot be read or written.
        """
        try:
            previous = await self._select_chat(tg_chat_id)
            now = utc_now_iso()
            inherited_model = previous.model_code if previous is not None else default_model_code
            values: dict[str, Any] = {
                "tg_chat_id": tg_chat_id,
                "user_id": user_id,
                "model_code": model_code if model_code is not None else inherited_model,
                "summary": None,
                "summary_upto_message_id": None,
                "session_id": new_session_id(),
                "created_at": now,
                "updated_at": now,
            }
            if previous is not None:
                values["max_context_messages"] = previous.max_context_messages
            async with self._engine.begin() as connection:
                await connection.execute(insert(Chat).values(**values))
            created = await self._select_chat(tg_chat_id)
        except SQLAlchemyError as exc:
            raise RepositoryError(str(exc)) from exc

        if created is None:
            raise RepositoryError("new session row could not be read after creation")
        return created

    async def add_message(
        self,
        chat_id: int,
        role: str,
        content: Sequence[Mapping[str, Any]],
        tg_message_id: int | None = None,
    ) -> int:
        """Append one message with OpenAI-format content parts and return its id.

        Inputs: internal chat id, role, non-empty content parts, optional Telegram message id.
        Output: id of the inserted `messages` row.
        Failure: raises `RepositoryError` for an unsupported role, empty content or write error.
        """
        if role not in ALLOWED_MESSAGE_ROLES:
            raise RepositoryError(f"unsupported message role: {role!r}")
        parts = list(content)
        if not parts:
            raise RepositoryError("message content must not be empty")

        now = utc_now_iso()
        payload = json.dumps(parts, ensure_ascii=False)
        try:
            async with self._engine.begin() as connection:
                result = await connection.execute(
                    insert(Message).values(
                        chat_id=chat_id,
                        role=role,
                        content_json=payload,
                        tg_message_id=tg_message_id,
                        created_at=now,
                    )
                )
                message_id = result.inserted_primary_key[0]
                await connection.execute(
                    update(Chat).where(Chat.id == chat_id).values(updated_at=now)
                )
        except SQLAlchemyError as exc:
            raise RepositoryError(str(exc)) from exc

        if message_id is None:
            raise RepositoryError("inserted message id is unavailable")
        return int(message_id)

    async def list_messages(self, chat_id: int, limit: int) -> list[MessageRecord]:
        """Read a bounded chat history, oldest first, excluding tool-role messages."""
        if limit < 1:
            raise RepositoryError("message history limit must be positive")

        try:
            async with self._engine.connect() as connection:
                rows = (
                    await connection.execute(
                        select(Message.id, Message.role, Message.content_json)
                        .where(Message.chat_id == chat_id, Message.role != "tool")
                        .order_by(Message.id.desc())
                        .limit(limit)
                    )
                ).all()
        except SQLAlchemyError as exc:
            raise RepositoryError(str(exc)) from exc

        messages: list[MessageRecord] = []
        for row in reversed(rows):
            try:
                content = json.loads(row.content_json)
            except (json.JSONDecodeError, TypeError) as exc:
                raise RepositoryError(f"message {row.id} has invalid JSON content") from exc
            if not isinstance(content, list) or not all(isinstance(part, dict) for part in content):
                raise RepositoryError(f"message {row.id} has invalid content parts")
            messages.append(MessageRecord(id=row.id, role=row.role, content=content))
        return messages

    async def _select_chat(self, tg_chat_id: int) -> ChatRecord | None:
        """Read the newest session row for a Telegram chat; `None` when it does not exist."""
        async with self._engine.connect() as connection:
            row = (
                await connection.execute(
                    select(
                        Chat.id,
                        Chat.tg_chat_id,
                        Chat.session_id,
                        Chat.model_code,
                        Chat.max_context_messages,
                    )
                    .where(Chat.tg_chat_id == tg_chat_id)
                    .order_by(Chat.id.desc())
                    .limit(1)
                )
            ).first()
        if row is None:
            return None
        return ChatRecord(
            id=row.id,
            tg_chat_id=row.tg_chat_id,
            session_id=row.session_id,
            model_code=row.model_code,
            max_context_messages=row.max_context_messages,
        )
