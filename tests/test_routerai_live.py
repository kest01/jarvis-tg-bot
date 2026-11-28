"""Live smoke test against routerai.ru. Opt-in: makes real, billable API calls.

Loads `.env` from the project root via python-dotenv (existing env vars take precedence).
Run locally (PowerShell):
    .venv\\Scripts\\python.exe -m pytest tests/test_routerai_live.py -s

Required in `.env` or the environment: ROUTERAI_API_KEY, RUN_LIVE_LLM=1.
Edit MODEL, SYSTEM_PROMPT and USER_PROMPT below to change the request.
Without RUN_LIVE_LLM=1 or ROUTERAI_API_KEY the test is skipped.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from dotenv import load_dotenv

from infra.llm.routerai import RouterAILLMClient, create_openai_client

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env", override=False)

MODEL = "~deepseek/deepseek-v4-flash-latest"
SYSTEM_PROMPT = "You are a Telegram bot, personal assistant. Your name is Jarvis. Answer shortly."
USER_PROMPT = "Привет! Как тебя зовут?"
MAX_TOKENS = 1000
TEMPERATURE = 0.2

_API_KEY = os.environ.get("ROUTERAI_API_KEY", "").strip()
_BASE_URL = os.environ.get("ROUTERAI_BASE_URL", "").strip() or "https://routerai.ru/api/v1"

pytestmark = pytest.mark.skipif(
    not _API_KEY or os.environ.get("RUN_LIVE_LLM") != "1",
    reason="live test: set ROUTERAI_API_KEY and RUN_LIVE_LLM=1 (in .env or environment)",
)


async def test_live_complete_round_trip(capsys: pytest.CaptureFixture[str]) -> None:
    client = RouterAILLMClient(create_openai_client(_API_KEY, _BASE_URL))

    reply = await client.complete(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": USER_PROMPT},
        ],
        tools=None,
        max_tokens=MAX_TOKENS,
        temperature=TEMPERATURE,
    )

    with capsys.disabled():
        print(f"\nmodel={MODEL}\nreply={reply.content!r}")
        print(f"tokens_in={reply.tokens_in} tokens_out={reply.tokens_out}")

    assert reply.content and reply.content.strip()
    assert reply.tool_calls == ()
