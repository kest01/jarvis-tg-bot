"""routerai.ru adapter over `AsyncOpenAI` (SPEC §6, §9, §10; ADR-free per 01-arch §4)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, cast

from openai import NOT_GIVEN, AsyncOpenAI, OpenAIError
from openai.types.chat import ChatCompletion

from infra.llm.base import LLMError, LLMReply, ToolCall

LLM_TIMEOUT_SECONDS = 120.0


def create_openai_client(api_key: str, base_url: str) -> AsyncOpenAI:
    """Build the single `AsyncOpenAI` client pointed at routerai.ru.

    Inputs: API key (secret, from env) and base URL (`ROUTERAI_BASE_URL`).
    Output: configured client with the LLM timeout (SPEC §10).
    Failure: none at construction; the key is validated by the provider on first call.
    """
    return AsyncOpenAI(api_key=api_key, base_url=base_url, timeout=LLM_TIMEOUT_SECONDS)


class RouterAILLMClient:
    """`LLMClient` implementation backed by routerai.ru's OpenAI-compatible API."""

    def __init__(self, client: AsyncOpenAI) -> None:
        self._client = client

    async def complete(
        self,
        model: str,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]] | None,
        max_tokens: int,
        temperature: float,
    ) -> LLMReply:
        """Run one chat completion and map it to `LLMReply`.

        Inputs: model id, OpenAI-format messages, optional tool specs, `max_tokens`, temperature.
        Output: `LLMReply` with content, tool calls, and token usage (None if not reported).
        Failure: any `OpenAIError` (including timeouts) or an empty `choices` list
        is raised as `LLMError`.
        """
        try:
            response = await self._client.chat.completions.create(
                model=model,
                messages=cast(Any, list(messages)),
                tools=cast(Any, list(tools)) if tools else NOT_GIVEN,
                max_tokens=max_tokens,
                temperature=temperature,
            )
        except OpenAIError as exc:
            raise LLMError(f"chat completion failed: {type(exc).__name__}") from exc
        return _to_reply(response)

    async def list_models(self) -> list[str]:
        """Return model ids available on routerai.ru.

        Output: list of model identifiers in provider order.
        Failure: any `OpenAIError` is raised as `LLMError`.
        """
        try:
            page = await self._client.models.list()
        except OpenAIError as exc:
            raise LLMError(f"model listing failed: {type(exc).__name__}") from exc
        return [model.id for model in page.data]


def _to_reply(response: ChatCompletion) -> LLMReply:
    if not response.choices:
        raise LLMError("chat completion returned no choices")
    message = response.choices[0].message
    tool_calls = tuple(
        ToolCall(id=call.id, name=call.function.name, arguments=call.function.arguments)
        for call in message.tool_calls or ()
    )
    usage = response.usage
    return LLMReply(
        content=message.content,
        tool_calls=tool_calls,
        tokens_in=usage.prompt_tokens if usage is not None else None,
        tokens_out=usage.completion_tokens if usage is not None else None,
        raw=response.model_dump(mode="json"),
    )
