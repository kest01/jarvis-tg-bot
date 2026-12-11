"""Root aiogram router. Feature routers are included here as they are implemented."""

from aiogram import Router

from bot.handlers.dialogue import router as dialogue_router
from bot.handlers.model import router as model_router
from bot.handlers.reset import router as reset_router
from bot.handlers.start import router as start_router


def build_router() -> Router:
    """Return the root router that the dispatcher is built with.

    Output: a `Router` with the feature routers included.
    """
    root = Router(name="root")
    root.include_router(start_router)
    root.include_router(model_router)
    root.include_router(reset_router)
    root.include_router(dialogue_router)
    return root
