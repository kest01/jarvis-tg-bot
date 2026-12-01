"""Database lifecycle port for application startup and shutdown."""

from __future__ import annotations

from typing import Protocol


class Database(Protocol):
    """Port for initializing and cleanly shutting down the persistent database."""

    async def initialize(self) -> None:
        """Initialize connection settings and create the declared schema."""
        ...

    async def checkpoint(self) -> None:
        """Checkpoint the SQLite WAL before process shutdown."""
        ...

    async def close(self) -> None:
        """Dispose the database engine and its pooled connections."""
        ...
