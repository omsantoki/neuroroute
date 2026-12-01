"""Token-to-USD cost calculation backed by `prices.yaml`."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

DEFAULT_PRICES_PATH = Path(__file__).with_name("prices.yaml")
_PER = 1_000_000


class ModelPrice(BaseModel):
    """USD per 1M tokens."""

    input: float = Field(ge=0)
    output: float = Field(ge=0)
    cached_input: float | None = Field(default=None, ge=0)


class CostBreakdown(BaseModel):
    usd: float = Field(ge=0)
    priced: bool
    model: str


class PriceTable:
    """Per-model prices loaded from YAML."""

    def __init__(self, prices: dict[str, ModelPrice]) -> None:
        self._prices = prices

    @classmethod
    def from_yaml(cls, path: Path | str = DEFAULT_PRICES_PATH) -> PriceTable:
        data = yaml.safe_load(Path(path).read_text()) or {}
        models = data.get("models") or {}
        return cls({name: ModelPrice(**entry) for name, entry in models.items()})

    @staticmethod
    def bare_model_id(model: str) -> str:
        """Strip a ``provider:`` prefix, if any."""
        return model.split(":", 1)[1] if ":" in model else model

    def get(self, model: str) -> ModelPrice | None:
        return self._prices.get(self.bare_model_id(model))

    def __contains__(self, model: str) -> bool:
        return self.get(model) is not None

    def cost(
        self, model: str, tokens_in: int, tokens_out: int, cached_tokens_in: int = 0
    ) -> CostBreakdown:
        """Cost of one call. Cached input tokens are a subset of `tokens_in`."""
        price = self.get(model)
        if price is None:
            return CostBreakdown(usd=0.0, priced=False, model=model)
        cached = max(0, min(cached_tokens_in, tokens_in))
        cached_rate = price.cached_input if price.cached_input is not None else price.input
        usd = (
            (tokens_in - cached) * price.input + cached * cached_rate + tokens_out * price.output
        ) / _PER
        return CostBreakdown(usd=usd, priced=True, model=model)


@lru_cache(maxsize=1)
def default_price_table() -> PriceTable:
    return PriceTable.from_yaml(DEFAULT_PRICES_PATH)


def compute_cost(
    model: str, tokens_in: int, tokens_out: int, cached_tokens_in: int = 0
) -> CostBreakdown:
    """Cost using the bundled price table."""
    return default_price_table().cost(model, tokens_in, tokens_out, cached_tokens_in)
