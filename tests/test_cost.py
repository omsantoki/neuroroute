from __future__ import annotations

import pytest

from neuroroute.telemetry.cost import ModelPrice, PriceTable, compute_cost, default_price_table


@pytest.fixture
def table() -> PriceTable:
    return PriceTable({"m": ModelPrice(input=1.0, output=10.0, cached_input=0.1)})


def test_cost_from_tokens(table: PriceTable) -> None:
    c = table.cost("m", tokens_in=1000, tokens_out=500)
    assert c.priced and c.usd == pytest.approx(0.006)


def test_cached_input_uses_cached_rate(table: PriceTable) -> None:
    c = table.cost("m", tokens_in=1000, tokens_out=0, cached_tokens_in=400)
    assert c.usd == pytest.approx((600 * 1.0 + 400 * 0.1) / 1e6)


def test_unknown_model_is_free_and_flagged(table: PriceTable) -> None:
    c = table.cost("nope", 1000, 1000)
    assert c.usd == 0.0 and c.priced is False


def test_provider_prefix_is_stripped(table: PriceTable) -> None:
    assert table.cost("openai:m", 1000, 0).usd == pytest.approx(0.001)


def test_yaml_loading(tmp_path) -> None:
    path = tmp_path / "prices.yaml"
    path.write_text("models:\n  tiny: {input: 0.05, output: 0.40}\n")
    t = PriceTable.from_yaml(path)
    assert t.get("tiny") == ModelPrice(input=0.05, output=0.40)


def test_bundled_table_prices_configured_tiers() -> None:
    table = default_price_table()
    for model in ("gpt-5-nano", "gpt-5-mini", "gpt-5.5", "text-embedding-3-small"):
        assert model in table
    assert compute_cost("openai:gpt-5-nano", 1_000_000, 0).usd == pytest.approx(0.05)
