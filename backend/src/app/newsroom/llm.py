"""The language-model provider behind one small interface, so it can be swapped or faked.

Every agent call asks for a JSON answer that matches a pydantic model (structured outputs), so
nothing downstream parses free text. What a call cost is computed from the token counts the API
returns and the price table below.
"""

import base64
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import anthropic
from pydantic import BaseModel

# Dollars per million tokens: input, output, cache read. Cache writes cost 1.25x input.
# Checked 2026-12-01 against the API pricing page. An unknown model (a fallback, say) is
# priced at the most expensive row, so the budget errs on the safe side.
PRICES: dict[str, tuple[float, float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50, 0.01),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-opus-5": (5.00, 25.00, 0.50),
    "claude-opus-4-8": (5.00, 25.00, 0.50),
}
_FALLBACK_PRICE = max(PRICES.values())
# Models that accept the server-side refusal fallback (Haiku has none).
_SERVER_FALLBACK = ("claude-opus-5-5", "claude-sonnet-5-5")


type Effort = Literal["low", "medium", "high", "xhigh", "max"]


class LLMError(Exception):
    """The call didn't produce a usable answer."""


class RefusedError(LLMError):
    """The model declined the request (stop_reason "refusal")."""


@dataclass(frozen=True)
class Usage:
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    request_id: str | None = None

    @property
    def cost_usd(self) -> float:
        price_in, price_out, price_cache = PRICES.get(self.model, _FALLBACK_PRICE)
        return (
            self.input_tokens * price_in
            + self.cache_write_tokens * price_in * 1.25
            + self.cache_read_tokens * price_cache
            + self.output_tokens * price_out
        ) / 1_000_000


class LLM(Protocol):
    def structured[T: BaseModel](
        self,
        *,
        model: str,
        effort: Effort,
        system: str,
        user: str,
        schema: type[T],
        images: Sequence[tuple[bytes, str]] = (),
    ) -> tuple[T, Usage]: ...


class AnthropicLLM:
    """Claude through the official SDK."""

    def __init__(self, api_key: str, *, timeout_seconds: float = 300.0) -> None:
        self.client = anthropic.Anthropic(api_key=api_key, timeout=timeout_seconds, max_retries=2)

    def structured[T: BaseModel](
        self,
        *,
        model: str,
        effort: Effort,
        system: str,
        user: str,
        schema: type[T],
        images: Sequence[tuple[bytes, str]] = (),
    ) -> tuple[T, Usage]:
        # Images (base64) come first, then the text, as the API recommends.
        content: list[dict[str, Any]] = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": media_type,
                    "data": base64.standard_b64encode(data).decode(),
                },
            }
            for data, media_type in images
        ]
        content.append({"type": "text", "text": user})
        messages: list[anthropic.types.MessageParam] = [
            {"role": "user", "content": content}  # type: ignore[list-item,misc]
        ]
        try:
            if model in _SERVER_FALLBACK:
                # If a safety classifier declines, the API retries on a fallback model it picks.
                response = self.client.beta.messages.parse(
                    model=model,
                    max_tokens=16000,
                    system=system,
                    messages=messages,  # type: ignore[arg-type]
                    output_config={"effort": effort},
                    output_format=schema,
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                )
            else:
                response = self.client.messages.parse(  # type: ignore[assignment]
                    model=model,
                    max_tokens=16000,
                    system=system,
                    messages=messages,
                    output_config={"effort": effort},
                    output_format=schema,
                )
        except anthropic.APIConnectionError as error:
            raise LLMError(f"could not reach the API: {error}") from error
        except anthropic.APIStatusError as error:
            raise LLMError(f"API error {error.status_code}: {error.message}") from error

        raw = response.usage
        usage = Usage(
            model=response.model,
            input_tokens=raw.input_tokens or 0,
            output_tokens=raw.output_tokens or 0,
            cache_write_tokens=raw.cache_creation_input_tokens or 0,
            cache_read_tokens=raw.cache_read_input_tokens or 0,
            request_id=response._request_id,
        )
        if response.stop_reason == "refusal":
            raise RefusedError(f"the model declined ({response.model})")
        if response.stop_reason == "max_tokens":
            raise LLMError("the answer was cut off at max_tokens")
        parsed = response.parsed_output
        if parsed is None:
            raise LLMError("the answer didn't match the expected format")
        return parsed, usage
