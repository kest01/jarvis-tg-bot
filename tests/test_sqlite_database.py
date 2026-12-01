"""Offline integration tests for async SQLite initialization and schema."""

from __future__ import annotations

import asyncio
from pathlib import Path

from sqlalchemy import inspect, text

from infra.db.sqlite import SQLiteDatabase


def test_sqlite_database_initializes_schema_and_required_pragmas(tmp_path: Path) -> None:
    async def run() -> None:
        database = SQLiteDatabase(str(tmp_path / "nested" / "app.db"))
        try:
            await database.initialize()

            async with database.engine.connect() as connection:
                table_names = await connection.run_sync(
                    lambda sync_connection: set(inspect(sync_connection).get_table_names())
                )
                assert table_names == {"chats", "messages", "tool_audit"}

                pragmas = {
                    name: (await connection.exec_driver_sql(f"PRAGMA {name}")).scalar_one()
                    for name in (
                        "journal_mode",
                        "synchronous",
                        "busy_timeout",
                        "foreign_keys",
                        "auto_vacuum",
                    )
                }
                assert str(pragmas["journal_mode"]).lower() == "wal"
                assert pragmas["synchronous"] == 1
                assert pragmas["busy_timeout"] == 5000
                assert pragmas["foreign_keys"] == 1
                assert pragmas["auto_vacuum"] == 2

                indexes = await connection.run_sync(
                    lambda sync_connection: {
                        row["name"] for row in inspect(sync_connection).get_indexes("messages")
                    }
                )
                assert indexes == {"ix_messages_chat_id_id", "ix_messages_created_at"}

                await connection.execute(
                    text(
                        "INSERT INTO chats "
                        "(tg_chat_id, user_id, model_code, session_id, created_at, updated_at) "
                        "VALUES (1, 2, 'model', 'session', '2026-01-01T00:00:00Z', "
                        "'2026-01-01T00:00:00Z')"
                    )
                )
                await connection.execute(
                    text(
                        "INSERT INTO messages (chat_id, role, content_json, created_at) "
                        "VALUES (1, 'user', '[]', '2026-01-01T00:00:00Z')"
                    )
                )
                await connection.commit()
                await connection.execute(text("DELETE FROM chats WHERE id = 1"))
                await connection.commit()
                count = (
                    await connection.execute(text("SELECT COUNT(*) FROM messages"))
                ).scalar_one()
                assert count == 0
        finally:
            await database.close()

    asyncio.run(run())


def test_sqlite_database_checkpoints_wal_before_disposal(tmp_path: Path) -> None:
    async def run() -> None:
        database = SQLiteDatabase(str(tmp_path / "app.db"))
        await database.initialize()
        await database.checkpoint()
        await database.close()

    asyncio.run(run())
