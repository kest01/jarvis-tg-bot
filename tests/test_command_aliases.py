"""Command names registered by the `/reset` and `/model` handlers, including short aliases."""

from __future__ import annotations

from aiogram import Router
from aiogram.filters import Command

from bot.handlers.model import router as model_router
from bot.handlers.reset import router as reset_router


def _command_names(router: Router) -> set[str]:
    names: set[str] = set()
    for handler in router.message.handlers:
        for filter_object in handler.filters:
            callback = filter_object.callback
            if isinstance(callback, Command):
                names.update(callback.commands)
    return names


def test_reset_registers_short_alias() -> None:
    assert {"reset", "r"} <= _command_names(reset_router)


def test_model_registers_short_alias() -> None:
    assert {"model", "m"} <= _command_names(model_router)


def test_aliases_do_not_collide_with_each_other() -> None:
    assert _command_names(reset_router).isdisjoint(_command_names(model_router))
