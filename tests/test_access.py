from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from aiogram.types import Chat, Message, Update, User

from bot.handlers.access import (
    AccessDecision,
    AccessMiddleware,
    is_start_command,
    resolve_access,
)
from constants import GREETING_TEXT, OWNER_USER_ID, REFUSAL_TEXT

OTHER_USER_ID = 111


def test_owner_id_and_texts_are_verbatim() -> None:
    assert OWNER_USER_ID == 234436619
    assert GREETING_TEXT == "Добрый день. Меня зовут Джарвис. Чем могу вам помочь?"
    assert REFUSAL_TEXT == "Этот бот служит только одному человеку, и это не вы"


@pytest.mark.parametrize("is_start", [True, False])
def test_owner_is_always_allowed(is_start: bool) -> None:
    assert resolve_access(OWNER_USER_ID, is_start) is AccessDecision.ALLOW


def test_non_owner_start_is_refused() -> None:
    assert resolve_access(OTHER_USER_ID, True) is AccessDecision.REFUSE


@pytest.mark.parametrize("is_start", [True, False])
def test_update_without_sender_is_ignored(is_start: bool) -> None:
    assert resolve_access(None, is_start) is AccessDecision.IGNORE


def test_non_owner_other_message_is_ignored() -> None:
    assert resolve_access(OTHER_USER_ID, False) is AccessDecision.IGNORE


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("/start", True),
        ("/start payload", True),
        ("/start@jarvis_bot", True),
        ("/help", False),
        ("привет /start", False),
        ("/starting", False),
        ("", False),
        (None, False),
    ],
)
def test_is_start_command(text: str | None, expected: bool) -> None:
    assert is_start_command(text) is expected


def _message(user_id: int, text: str) -> Message:
    return Message(
        message_id=1,
        date=datetime(2026, 1, 1, tzinfo=UTC),
        chat=Chat(id=user_id, type="private"),
        from_user=User(id=user_id, is_bot=False, first_name="test"),
        text=text,
    )


def _update(user_id: int, text: str) -> Update:
    return Update(update_id=1, message=_message(user_id, text))


async def _next_handler(event: Any, data: dict[str, Any]) -> str:
    return "handled"


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    sent: list[str] = []

    async def fake_answer(self: Message, text: str, **_: Any) -> None:
        sent.append(text)

    monkeypatch.setattr(Message, "answer", fake_answer)
    return sent


async def test_middleware_passes_owner_to_handler(answers: list[str]) -> None:
    result = await AccessMiddleware()(_next_handler, _update(OWNER_USER_ID, "/start"), {})

    assert result == "handled"
    assert answers == []


async def test_middleware_refuses_non_owner_start(answers: list[str]) -> None:
    called: list[bool] = []

    async def handler(event: Any, data: dict[str, Any]) -> None:
        called.append(True)

    result = await AccessMiddleware()(handler, _update(OTHER_USER_ID, "/start"), {})

    assert result is None
    assert called == []
    assert answers == [REFUSAL_TEXT]


async def test_middleware_drops_non_owner_other_message_silently(answers: list[str]) -> None:
    called: list[bool] = []

    async def handler(event: Any, data: dict[str, Any]) -> None:
        called.append(True)

    result = await AccessMiddleware()(handler, _update(OTHER_USER_ID, "hello"), {})

    assert result is None
    assert called == []
    assert answers == []


async def test_middleware_swallows_refusal_send_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    async def failing_answer(self: Message, text: str, **_: Any) -> None:
        raise RuntimeError("telegram down")

    monkeypatch.setattr(Message, "answer", failing_answer)

    result = await AccessMiddleware()(_next_handler, _update(OTHER_USER_ID, "/start"), {})

    assert result is None
