## Context

`_parse()` in `neuroroute/executor/tools/calculator.py` turns text into a
SymPy expression with `evaluate=True`, so powers are computed while parsing.
It is the single entry point for `evaluate_arithmetic` and `solve_equation`
(the `calculator` tool node) and `evaluate_number` (the math hard check).

## Goals / Non-Goals

**Goals:** no input to the calculator or the math check can take more than a
moment; ordinary arithmetic and equations behave as before.

**Non-Goals:** running SymPy in a subprocess with a timeout (heavier, and the
size estimate removes the cause); factorials (`!` is not part of the
expression patterns, so they never reach the parser).

## Decisions

**Parse unevaluated, check the size, then evaluate.** `_parse` first parses
with `evaluate=False`, which builds the tree without computing anything. It
walks the tree bottom-up; for every power with a numeric base and exponent it
estimates the result size as `|exponent| × |log10 |base||` digits and rejects
anything above 10,000 digits (`2^30000` passes, `10^10001` and `9^9^9` do not).
Inner powers are checked first, so evaluating an exponent to estimate its size
is always cheap. A power with a symbolic base is rejected above degree 100,
which keeps `solve` away from huge polynomials. Only after the check passes is
the text parsed again with `evaluate=True`, so results are unchanged. A
rejected expression raises `ValueError`, which every caller already treats as
"not a number".

**`evaluate_number` catches `OverflowError`.** A 10,000-digit integer does not
fit in a float; the math check gets `None` and skips that step instead of
failing.

## Risks / Trade-offs

- A legitimate query about a huge power gets no calculator result. → The model
  still answers it; it just has no exact value to compare with.

## Impact / Blast radius

From `graphify explain "neuroroute_executor_tools_calculator_parse"`: `_parse`
is called by `evaluate_number`, `evaluate_arithmetic` and `solve_equation`;
`evaluate_number` is called by `math_check`.

Modify:
- `neuroroute/executor/tools/calculator.py`: size check in `_parse`, overflow handling in `evaluate_number`
- `tests/test_tools.py`: oversized powers give no result quickly; normal powers still work
- `tests/test_hard_checks.py`: "9^9^9 = 1" does not stall the math check

Create: none.
