## Context

`final_number()` in `neuroroute/confidence/basic.py` feeds two decisions:
numeric agreement between samples (`pair_agreement`) and the math hard check
against the calculator value (`math_check`). It takes the first number in the
text after "Final answer:", in `\boxed{}`, or the whole answer with
punctuation and spaces removed. `calculate()` in
`neuroroute/executor/tools/calculator.py` evaluates the longest
operator-containing expression in a direct calculation request.

## Goals / Non-Goals

**Goals:** read powers, products and quotients written as the final answer;
stop the calculator from answering comparisons with one side's value.

**Non-Goals:** understanding answers in words ("one thousand twenty-four"),
symbolic answers (`sqrt(2)`, `pi`), recalibrating confidence thresholds.

## Decisions

**Evaluate only power, product and quotient operators in final answers.**
After "Final answer:" the leading run of numbers joined by `^`, `**`, `×`, `·`,
`*`, `/` (and parentheses) is evaluated with the existing SymPy evaluator
`evaluate_number`. `+` and `-` are left out on purpose: "3-4 hours" and
"5 - 7 apples" are ranges or prose, not subtractions. Unicode superscript
digits become `^n`; LaTeX `\times`, `\cdot` and braces are mapped to their
plain forms. If the expression does not evaluate, the first plain number is
used as before.

**Value after the last `=` wins.** "Final answer: 2^10 = 1024" answers 1024,
and "x = 5" answers 5.

**Bare answers are parsed before normalization.** The whole answer, with
markdown emphasis, `$` and a trailing period stripped, is matched as an
expression first; the old normalized path (which removes spaces) is kept as
the fallback so "42%" and "**42**." still read as 42.

**Calculator: several separate expressions mean no single result.** When
`evaluate_arithmetic` finds two or more distinct operator-containing
expressions it returns nothing. The comparison query then runs without a
calculator node, so the math check compares nothing against it. Percentages
and equations are found before this step and are unaffected.

## Risks / Trade-offs

- Benchmark numbers can shift for items whose answers are written as
  expressions. → Checked offline against the stored answers of the latest
  results file; see tasks.
- A query listing several expressions to compute loses its calculator context.
  → Before, it got the value of one of them only, which was misleading.

## Impact / Blast radius

From `graphify explain "final_number"`, `graphify explain "math_check"` and
`graphify query "hard checks final_number math_check calculator confidence cap"`:
`final_number` is called by `pair_agreement` and `math_check`; `calculate` is
called by the tool handler for the `calculator` node.

Modify:
- `neuroroute/confidence/basic.py`: expression-aware `final_number`
- `neuroroute/executor/tools/calculator.py`: no result for several separate expressions
- `tests/test_confidence.py`: final-number cases for powers, products, `=` and boxed LaTeX
- `tests/test_tools.py`: calculator comparison case
- `tests/test_hard_checks.py`: math check passes for "Final answer: 2^10" against 1024

Create: none.
