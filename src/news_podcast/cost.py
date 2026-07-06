"""Token usage and cost estimation.

PydanticAI reports token counts per run via `result.usage`, but not dollar
costs. We combine those counts with a configurable price table (`PricingConfig`)
to produce per-step `UsageRecord`s that feed the HTML report.

All prices are USD. LLM prices are per 1,000,000 tokens; TTS prices are per
1,000,000 characters.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

from .schema import UsageRecord

if TYPE_CHECKING:
    from pydantic_ai.usage import RunUsage

logger = logging.getLogger(__name__)

_PER_MILLION = 1_000_000


class ModelPrice(BaseModel):
    """Per-million-token price for a single chat model."""

    input: float = Field(default=0.0, ge=0.0, description="USD per 1M input tokens")
    output: float = Field(default=0.0, ge=0.0, description="USD per 1M output tokens")


class PricingConfig(BaseModel):
    """Price table used to estimate run costs.

    Lookups are by exact OpenRouter model id; unknown models fall back to
    `default`. TTS is billed per character via `tts_per_million_chars`.
    """

    models: dict[str, ModelPrice] = Field(default_factory=dict)
    tts_per_million_chars: dict[str, float] = Field(default_factory=dict)
    default: ModelPrice = Field(default_factory=ModelPrice)
    tts_default_per_million_chars: float = Field(default=0.0, ge=0.0)

    def llm_cost(self, model_id: str, input_tokens: int, output_tokens: int) -> float:
        price = self.models.get(model_id, self.default)
        return (
            input_tokens * price.input + output_tokens * price.output
        ) / _PER_MILLION

    def tts_cost(self, model_id: str, characters: int) -> float:
        rate = self.tts_per_million_chars.get(
            model_id, self.tts_default_per_million_chars
        )
        return characters * rate / _PER_MILLION


def record_llm_usage(
    pricing: PricingConfig,
    step_name: str,
    model_id: str,
    usage: RunUsage,
) -> UsageRecord:
    """Build a `UsageRecord` from a PydanticAI `RunUsage` object."""
    input_tokens = usage.input_tokens or 0
    output_tokens = usage.output_tokens or 0
    return UsageRecord(
        step_name=step_name,
        model_id=model_id,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        requests=usage.requests or 0,
        cost_usd=pricing.llm_cost(model_id, input_tokens, output_tokens),
    )


def record_tts_usage(
    pricing: PricingConfig,
    step_name: str,
    model_id: str,
    characters: int,
) -> UsageRecord:
    """Build a `UsageRecord` for a character-billed TTS call."""
    return UsageRecord(
        step_name=step_name,
        model_id=model_id,
        characters=characters,
        requests=1,
        cost_usd=pricing.tts_cost(model_id, characters),
    )
