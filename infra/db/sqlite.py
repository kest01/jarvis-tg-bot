"""Async SQLite adapter and schema initialization."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from infra.db.models import Base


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
