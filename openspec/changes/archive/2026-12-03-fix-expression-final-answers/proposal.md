## Why

The query "Which is larger, 2^10 or 10^3?" escalates even when tier 1 answers
it correctly. The answer ends with "Final answer: 2^10"; the final-number parser
takes the first number it sees (2), the math check compares 2 with the
calculator's 1024, the blocking failure caps confidence at 0.2 and the ladder
escalates. A bare answer "2^10" is read as 210, because normalization drops the
caret and joins the digits. The calculator has a related problem: for a
comparison it evaluates only one of the expressions, so "10^3 or 2^10" yields
1000 and a correct "2^10" answer would fail the check.

## What Changes

- The final numeric answer is the value of the expression after "Final answer:",
  inside `\boxed{}` or as the whole answer, so `2^10`, `2**10`, `2¹⁰`,
  `1.5 × 10^3` and `\boxed{2^{10}}` give their value. When the final answer is
  written as `expression = value`, the value after the last `=` is used.
- The calculator returns no result when the query holds two or more separate
  expressions (a comparison or a list), because no single value is the answer.

## Capabilities

### New Capabilities

### Modified Capabilities
- `confidence-scoring`: final numeric answers written as expressions are evaluated.
- `tool-execution`: the calculator skips queries with several separate expressions.

## Impact

`neuroroute/confidence/basic.py`, `neuroroute/executor/tools/calculator.py` and
their tests. Math checks and numeric self-consistency agreement change for
answers written as powers or products; no API or schema change.
