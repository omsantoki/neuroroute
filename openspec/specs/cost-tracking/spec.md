# cost-tracking Specification

## Purpose
Converts token usage reported by model calls into a USD cost using a price table kept outside the code, so every node execution can be priced.

## Requirements

### Requirement: Prices come from an external table
The system SHALL load per-model prices, in USD per one million tokens for input and output, from a YAML price table and MUST NOT hard-code prices in code.

#### Scenario: Price table loaded
- **WHEN** the price table lists a model with input 0.05 and output 0.40
- **THEN** the cost lookup for that model uses those prices

### Requirement: Cost is computed from tokens
The cost of a call SHALL equal `input_tokens * input_price / 1e6 + output_tokens * output_price / 1e6` (plus cached input at the cached rate when given).

#### Scenario: Known model
- **WHEN** a call to a model priced at 1.00 input and 10.00 output uses 1,000 input and 500 output tokens
- **THEN** the computed cost is 0.006 USD

### Requirement: Unknown models do not break execution
When a model is missing from the price table the system SHALL return a cost of zero and flag the cost as unknown instead of failing.

#### Scenario: Unpriced model
- **WHEN** cost is requested for a model not in the price table
- **THEN** the result is 0.0 USD and is marked as not priced

#### Scenario: Provider-prefixed model id
- **WHEN** cost is requested for `openai:gpt-5-nano`
- **THEN** the lookup uses the price entry for `gpt-5-nano`
