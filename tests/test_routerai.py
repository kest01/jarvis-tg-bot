"""Offline tests for the routerai.ru adapter.

The adapter receives an `AsyncOpenAI`-shaped client; these tests inject a stub with the same
`chat.completions.create` / `models.list` surface, so no network and no `httpx` import are needed.
Replies are real `openai` pydantic models, validated from provider-shaped JSON.
"""

from __future__ import annotations

from typing import Any

import pytest
from openai import NOT_GIVEN, OpenAIError
from openai.types import Model
from openai.types.chat import ChatCompletion

from infra.llm.base import LLMError
from infra.llm.routerai import RouterAILLMClient


def _completion_body(
    *, content: str | None = "hi", tool_calls: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    return {
        "id": "chatcmpl-1",
        "object": "chat.completion",
        "created": 0,
        "model": "test/model",
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
    }


class _Completions:
    def __init__(self, result: ChatCompletion | Exception) -> None:
        self._result = result
        self.kwargs: dict[str, Any] = {}

    async def create(self, **kwargs: Any) -> ChatCompletion:
        self.kwargs = kwargs
        if isinstance(self._result, Exception):
            raise self._result
        return self._result


class _Models:
    def __init__(self, result: list[Model] | Exception) -> None:
        self._result = result

    async def list(self) -> Any:
        if isinstance(self._result, Exception):
            raise self._result
        return _Page(self._result)


class _Page:
    def __init__(self, data: list[Model]) -> None:
        self.data = data


class _Chat:
    def __init__(self, completions: _Completions) -> None:
        self.completions = completions


class StubOpenAI:
    """Minimal stand-in for `AsyncOpenAI` exposing only the used surface."""

    def __init__(
        self,
        completion: ChatCompletion | Exception | None = None,
        models: list[Model] | Exception | None = None,
    ) -> None:
        self.completions = (
            _Completions(completion)
            if completion is not None
            else _Completions(ChatCompletion.model_validate(_completion_body()))
        )
        self.chat = _Chat(self.completions)
        self.models = _Models(models if models is not None else [])


async def test_complete_maps_content_and_tokens() -> None:
    stub = StubOpenAI(ChatCompletion.model_validate(_completion_body(content="pong")))

    reply = await RouterAILLMClient(stub).complete(  # type: ignore[arg-type]
        model="test/model",
        messages=[{"role": "user", "content": "ping"}],
        tools=None,
        max_tokens=100,
        temperature=0.5,
    )

    assert reply.content == "pong"
    assert reply.tool_calls == ()
    assert reply.tokens_in == 11
    assert reply.tokens_out == 7
    assert reply.raw["id"] == "chatcmpl-1"
    assert stub.completions.kwargs["max_tokens"] == 100
    assert stub.completions.kwargs["tools"] is NOT_GIVEN


async def test_complete_sends_tools_and_maps_tool_calls() -> None:
    body = _completion_body(
        content=None,
        tool_calls=[
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "get_current_time", "arguments": "{}"},
            }
        ],
    )
    stub = StubOpenAI(ChatCompletion.model_validate(body))
    tools = [
        {
            "type": "function",
            "function": {"name": "get_current_time", "parameters": {"type": "object"}},
        }
    ]

    reply = await RouterAILLMClient(stub).complete(  # type: ignore[arg-type]
        model="test/model",
        messages=[{"role": "user", "content": "time?"}],
        tools=tools,
        max_tokens=256,
        temperature=0.0,
    )

    assert stub.completions.kwargs["tools"] == tools
    assert stub.completions.kwargs["max_tokens"] == 256
    assert reply.content is None
    assert len(reply.tool_calls) == 1
    assert reply.tool_calls[0].id == "call_1"
    assert reply.tool_calls[0].name == "get_current_time"
    assert reply.tool_calls[0].arguments == "{}"


async def test_complete_reports_missing_usage_as_none() -> None:
    body = _completion_body()
    del body["usage"]
    stub = StubOpenAI(ChatCompletion.model_validate(body))

    reply = await RouterAILLMClient(stub).complete(  # type: ignore[arg-type]
        model="test/model",
        messages=[],
        tools=None,
        max_tokens=10,
        temperature=0.0,
    )

    assert reply.tokens_in is None
    assert reply.tokens_out is None


async def test_complete_wraps_sdk_error_as_llm_error() -> None:
    stub = StubOpenAI(OpenAIError("boom"))

    with pytest.raises(LLMError):
        await RouterAILLMClient(stub).complete(  # type: ignore[arg-type]
            model="test/model",
            messages=[],
            tools=None,
            max_tokens=10,
            temperature=0.0,
        )


async def test_complete_rejects_empty_choices() -> None:
    body = _completion_body()
    body["choices"] = []
    stub = StubOpenAI(ChatCompletion.model_validate(body))

    with pytest.raises(LLMError):
        await RouterAILLMClient(stub).complete(  # type: ignore[arg-type]
            model="test/model",
            messages=[],
            tools=None,
            max_tokens=10,
            temperature=0.0,
        )


async def test_list_models_returns_ids() -> None:
    stub = StubOpenAI(
        models=[
            Model.model_validate({"id": "a/one", "object": "model", "created": 0, "owned_by": "x"})
        ]
    )

    models = await RouterAILLMClient(stub).list_models()  # type: ignore[arg-type]

    assert models == ["a/one"]


async def test_list_models_wraps_sdk_error_as_llm_error() -> None:
    stub = StubOpenAI(models=OpenAIError("boom"))

    with pytest.raises(LLMError):
        await RouterAILLMClient(stub).list_models()  # type: ignore[arg-type]
