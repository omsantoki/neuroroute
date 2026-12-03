## Why

The calculator evaluates exactly with SymPy, so `9^9^9` makes it compute an
integer with about 370 million digits. A query "What is 9^9^9?" keeps the
calculator busy for minutes, and because the calculator node runs on the API's
event loop every other request waits too. The math hard check uses the same
evaluator, so a model answer containing "9^9^9 = 1" stalls scoring in the
same way.

## What Changes

- Before evaluating, the calculator estimates the size of every power and
  refuses an expression whose result would exceed 10,000 digits, or a symbolic
  power above degree 100. Refused expressions give no result, like any other
  expression the calculator cannot read.
- `evaluate_number` returns nothing instead of raising when a value is too large
  for a float.

## Capabilities

### New Capabilities

### Modified Capabilities
- `tool-execution`: the calculator refuses expressions with oversized powers.

## Impact

`neuroroute/executor/tools/calculator.py` and its tests. The math hard check
benefits through `evaluate_number`. No API or schema change.
