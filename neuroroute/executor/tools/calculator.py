"""Exact calculator built on SymPy: arithmetic, percentages and one-variable equations."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

import sympy
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)

_TRANSFORMS = (*standard_transformations, implicit_multiplication_application, convert_xor)
_NUM = r"\d[\d,]*(?:\.\d+)?"
_PERCENT_OF = re.compile(rf"({_NUM})\s*(?:%|percent)\s*of\s*\$?\s*({_NUM})", re.IGNORECASE)
_WORD_OPS = [
    (re.compile(r"\s+multiplied\s+by\s+", re.I), " * "),
    (re.compile(r"\s+divided\s+by\s+", re.I), " / "),
    (re.compile(r"\s+times\s+", re.I), " * "),
    (re.compile(r"\s+plus\s+", re.I), " + "),
    (re.compile(r"\s+minus\s+", re.I), " - "),
]
# A run of math characters that contains at least one operator between operands.
_EXPRESSION = re.compile(r"[\d(][\d\s.,+\-*/^()×÷·]*[\d)]")
_EQUATION = re.compile(r"([0-9a-z\s.+\-*/^()]*[a-z][0-9a-z\s.+\-*/^()]*)=([0-9a-z\s.+\-*/^()]+)")
_WORDS = re.compile(r"\b[a-z]{2,}\b")
_OPERAND = r"[0-9a-z.()^]+"
_TAIL = re.compile(rf"(?:{_OPERAND}\s*[+\-*/^]\s*)*{_OPERAND}\s*$")
_HEAD = re.compile(rf"^\s*(?:{_OPERAND}\s*[+\-*/^]\s*)*{_OPERAND}")
_OPERATOR = re.compile(r"\d\s*[+\-*/^×÷·]\s*[\d(]|\)\s*[+\-*/^]")
# Exact math computes every digit: 9^9^9 has ~370 million of them. Larger results are refused.
MAX_DIGITS = 10_000
MAX_DEGREE = 100


@dataclass
class CalcResult:
    expression: str
    value: str
    numeric: float | None

    def as_text(self) -> str:
        return f"{self.expression} = {self.value}"


def _check_size(expr: sympy.Basic) -> None:
    """Raise ValueError if any power in the unevaluated tree would be too large to compute.

    Children are checked first, so evaluating an exponent here is always cheap.
    """
    for arg in expr.args:
        _check_size(arg)
    if not isinstance(expr, sympy.Pow):
        return
    base, exponent = expr.args
    if exponent.free_symbols:
        return
    try:
        size = abs(complex(exponent.evalf()))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("exponent too large") from exc
    if base.free_symbols:
        if size > MAX_DEGREE:
            raise ValueError("degree too large")
        return
    try:
        magnitude = abs(complex(base.evalf()))
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("base too large") from exc
    if magnitude and size * abs(math.log10(magnitude)) > MAX_DIGITS:
        raise ValueError("result too large")


def _parse(expr: str) -> sympy.Expr:
    cleaned = expr.replace(",", "").replace("×", "*").replace("÷", "/").replace("·", "*")
    _check_size(parse_expr(cleaned, transformations=_TRANSFORMS, evaluate=False))
    return parse_expr(cleaned, transformations=_TRANSFORMS, evaluate=True)


def _fmt(value: sympy.Expr) -> tuple[str, float | None]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value), None
    if number.is_integer():
        return str(int(number)), number
    return f"{number:.10g}", number


def percent_of(text: str) -> CalcResult | None:
    match = _PERCENT_OF.search(text)
    if not match:
        return None
    pct, base = (sympy.Rational(g.replace(",", "")) for g in match.groups())
    value, numeric = _fmt(pct / 100 * base)
    return CalcResult(f"{match.group(1)}% of {match.group(2)}", value, numeric)


def solve_equation(text: str) -> CalcResult | None:
    for match in _EQUATION.finditer(text.lower()):
        # Drop words ("solve", "find") so only the algebra is parsed.
        left_match = _TAIL.search(_WORDS.sub(" ", match.group(1)))
        right_match = _HEAD.search(_WORDS.sub(" ", match.group(2)))
        if not left_match or not right_match:
            continue
        # Only the expression touching "=" on each side, not stray letters before it.
        left, right = left_match.group().strip(), right_match.group().strip()
        if not re.search(r"\d", left + right):
            continue
        try:
            lhs, rhs = _parse(left), _parse(right)
        except (sympy.SympifyError, SyntaxError, TypeError, ValueError, TokenError):
            continue
        symbols = (lhs - rhs).free_symbols
        if len(symbols) != 1:
            continue
        symbol = symbols.pop()
        solutions = sympy.solve(sympy.Eq(lhs, rhs), symbol)
        if not solutions:
            continue
        shown = ", ".join(_fmt(s)[0] for s in solutions)
        numeric = _fmt(solutions[0])[1] if len(solutions) == 1 else None
        return CalcResult(f"solve {left} = {right} for {symbol}", shown, numeric)
    return None


def evaluate_arithmetic(text: str) -> CalcResult | None:
    for pattern, replacement in _WORD_OPS:
        text = pattern.sub(replacement, text)
    found = (m.group().strip() for m in _EXPRESSION.finditer(text))
    candidates = list(dict.fromkeys(c for c in found if _OPERATOR.search(c)))
    if len(candidates) > 1:
        # "Which is larger, 2^10 or 10^3?": no single value answers a comparison or a list.
        return None
    for candidate in candidates:
        try:
            value = _parse(candidate)
        except (sympy.SympifyError, SyntaxError, TypeError, ValueError, TokenError):
            continue
        if value.free_symbols:
            continue
        shown, numeric = _fmt(sympy.nsimplify(value) if value.is_Float else value)
        return CalcResult(candidate, shown, numeric)
    return None


MAX_OTHER_WORDS = 8


def _is_direct(text: str, expression: str) -> bool:
    """True when the text is essentially a request to compute `expression`.

    Word problems also contain fragments like "3/5" or "20% of 50", but their result is
    not the answer; only short requests ("What is 6 times 7?") are computed.
    """
    words = re.findall(r"[A-Za-z]+", text)
    expression_words = re.findall(r"[A-Za-z]+", expression)
    return len(words) - len(expression_words) <= MAX_OTHER_WORDS


def calculate(text: str) -> CalcResult | None:
    """Exact result for a direct calculation request, or None (also for word problems)."""
    for finder in (percent_of, solve_equation, evaluate_arithmetic):
        try:
            result = finder(text)
        except (ZeroDivisionError, OverflowError, RecursionError):
            result = None
        if result is not None:
            return result if _is_direct(text, result.expression) else None
    return None


def evaluate_number(expression: str) -> float | None:
    """Numeric value of a closed arithmetic expression, or None if it is not one."""
    try:
        value = _parse(expression)
    except (sympy.SympifyError, SyntaxError, TypeError, ValueError, TokenError, ZeroDivisionError):
        return None
    if value.free_symbols:
        return None
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


try:  # TokenError moved between Python versions
    from tokenize import TokenError
except ImportError:  # pragma: no cover
    TokenError = SyntaxError  # type: ignore[misc,assignment]
