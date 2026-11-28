"""LLM port: the only LLM surface `services` may depend on (SPEC §6)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol


class LLMError(Exception):
    """Raised by an LLM adapter when the provider call fails or returns an unusable reply."""


@dataclass(frozen=True, slots=True)
class ToolCall:
    """A tool call requested by the model. `arguments` is the raw JSON text from the model.

    Kept unparsed so the service layer can validate it and return errors to the model.
    """

    id: str
    name: str
    arguments: str


@dataclass(frozen=True, slots=True)
class LLMReply:
    """Normalized chat-completion reply.

    `tokens_in` / `tokens_out` are `None` when the provider did not report usage.
    `raw` is the provider response as a plain dict, for diagnostics only.
    """

    content: str | None
    tool_calls: tuple[ToolCall, ...]
    tokens_in: int | None
    tokens_out: int | None
    raw: dict[str, Any]


class LLMClient(Protocol):
    """Port for chat-completion providers.

    Inputs: OpenAI-format messages and tool specs, `max_tokens` (always required).
    Outputs: `LLMReply`.
    Failures: `LLMError` for any provider-side failure, including timeouts.
    """

    async def complete(
        self,
        model: str,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]] | None,
        max_tokens: int,
        temperature: float,
    ) -> LLMReply:
        """Run one chat completion. Raises `LLMError` on failure."""
        ...

    async def list_models(self) -> list[str]:
        """Return provider model identifiers. Raises `LLMError` on failure."""
        ...
