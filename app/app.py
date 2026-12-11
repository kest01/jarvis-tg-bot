"""Composition root: the only place where layers are wired together.

Runs aiogram long polling and shuts down cleanly on SIGINT/SIGTERM.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import sys

import structlog
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from dotenv import load_dotenv

from app.config import ConfigError, Settings
from app.logging_setup import configure_logging
from constants import DEFAULT_MODEL_ALIAS, MODEL_ALIASES
from bot.handlers.access import AccessMiddleware
from bot.handlers.root import build_router
from constants import OWNER_USER_ID
from infra.db.base import Database
from infra.db.sqlite import SQLiteChatRepository, SQLiteDatabase
from infra.llm.routerai import RouterAILLMClient, create_openai_client
from services.dialog_service import DialogueService
from services.model_service import ModelService
from services.reset_service import ResetService

log = structlog.get_logger(__name__)


def _install_signal_handlers(stop: asyncio.Event) -> None:
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:  # Windows event loop does not support add_signal_handler
            signal.signal(sig, lambda _signum, _frame: loop.call_soon_threadsafe(stop.set))


async def run(settings: Settings) -> None:
    """Run long polling until a shutdown signal arrives or polling fails.

    Inputs: validated settings.
    Output: none; returns after shutdown.
    Failure: exceptions raised by polling propagate after the bot session is closed.
    """
    sqlite = SQLiteDatabase(settings.db_path)
    database: Database = sqlite
    repository = SQLiteChatRepository(sqlite.engine)
    bot: Bot | None = None
    database_initialized = False
    try:
        bot = Bot(
            token=settings.telegram_bot_token,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
        await database.initialize()
        database_initialized = True

        llm = RouterAILLMClient(
            create_openai_client(settings.routerai_api_key, settings.routerai_base_url)
        )

        dispatcher = Dispatcher()
        dispatcher.update.outer_middleware(AccessMiddleware())
        dispatcher.workflow_data["dialogue"] = DialogueService(
            llm=llm,
            repository=repository,
            model=MODEL_ALIASES[DEFAULT_MODEL_ALIAS],
            max_tokens=settings.max_tokens_default,
        )
        dispatcher.workflow_data["reset"] = ResetService(
            repository=repository,
            user_id=OWNER_USER_ID,
            default_model_code=MODEL_ALIASES[DEFAULT_MODEL_ALIAS],
        )
        dispatcher.workflow_data["model"] = ModelService(
            repository=repository,
            user_id=OWNER_USER_ID,
            default_model_code=MODEL_ALIASES[DEFAULT_MODEL_ALIAS],
        )
        dispatcher.include_router(build_router())

        stop = asyncio.Event()
        _install_signal_handlers(stop)

        polling = asyncio.create_task(dispatcher.start_polling(bot, handle_signals=False))
        stopper = asyncio.create_task(stop.wait())
        try:
            await asyncio.wait({polling, stopper}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            log.info("shutdown_started")
            polling.cancel()
            stopper.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await polling
            with contextlib.suppress(asyncio.CancelledError):
                await stopper
    finally:
        try:
            if bot is not None:
                await bot.session.close()
        finally:
            try:
                if database_initialized:
                    await database.checkpoint()
            finally:
                await database.close()
        log.info("shutdown_complete")


def main() -> None:
    """Load configuration, configure logging and start the bot.

    Exits with a message on stderr when configuration is invalid.
    """
    try:
        load_dotenv()
        settings = Settings.from_env(os.environ)
    except ConfigError as exc:
        sys.exit(f"configuration error: {exc}")

    configure_logging(settings.log_level)
    log.info("starting", default_model=MODEL_ALIASES[DEFAULT_MODEL_ALIAS])
    asyncio.run(run(settings))
