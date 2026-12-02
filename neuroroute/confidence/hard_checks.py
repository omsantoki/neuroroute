"""Hard checks: verifiable facts about an answer that override soft agreement signals.

- code: the answer's code passes the asserts given in the query (sandboxed), or at least
  compiles when the query has no asserts (generated code is never run without tests)
- math: arithmetic equalities in the answer re-evaluate correctly with SymPy, and the
  final number matches the calculator result when there is one
- grounding: the answer's key terms appear in the retrieved excerpts it relies on
  (non-blocking: a failure lowers confidence but does not cap it)
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass
from typing import Literal

from neuroroute.confidence.basic import final_number
from neuroroute.executor.tools.calculator import evaluate_number
from neuroroute.executor.tools.code_runner import run_python
from neuroroute.types import TaskType

Status = Literal["pass", "fail", "n/a"]

_FENCE = re.compile(r"```[ \t]*([\w+-]*)[^\n]*\n(.*?)```", re.DOTALL)
_ASSERT = re.compile(r"(?m)^\s*(assert\s.+)$")
_EQUALITY = re.compile(
    r"(?<![\w.])([\d(][\d\s.,()$+\-*/×÷·^]*[+\-*/×÷·^][\d\s.,()$+\-*/×÷·^]*[\d)])"
    # The right side must be a plain number, not the start of "156 / 3 = 52".
    r"\s*=\s*\$?\s*(-?\d[\d,]*(?:\.\d+)?)(?![\d]|[.,]\d|[ \t]*[+\-*/×÷·^(])"
)
_BOUNDARY = re.compile(r"[.,](\s)")
_CITATION = re.compile(r"\[(\d+)\]")
_WORD = re.compile(r"[a-z][a-z0-9_\-]{2,}")
STOPWORDS = frozenset(
    [
        "the",
        "and",
        "for",
        "are",
        "but",
        "not",
        "you",
        "all",
        "any",
        "can",
        "had",
        "her",
        "was",
        "one",
        "our",
        "out",
        "has",
        "have",
        "from",
        "this",
        "that",
        "with",
        "what",
        "when",
        "where",
        "which",
        "who",
        "will",
        "would",
        "there",
        "their",
        "them",
        "then",
        "than",
        "these",
        "those",
        "into",
        "about",
        "also",
        "only",
        "just",
        "like",
        "more",
        "most",
        "some",
        "such",
        "very",
        "use",
        "used",
        "using",
        "should",
        "could",
        "does",
        "answer",
        "according",
        "documentation",
        "docs",
        "fastapi",
        "need",
        "needs",
        "must",
        "make",
        "makes",
        "get",
        "gets",
        "set",
        "called",
        "call",
        "calls",
        "first",
        "then",
        "here",
        "want",
        "way",
        "ways",
        "thing",
        "things",
        "able",
    ]
)


@dataclass
class HardCheck:
    name: str
    status: Status
    detail: str = ""
    # A blocking failure caps confidence; a non-blocking one only lowers it.
    blocking: bool = True

    def as_dict(self) -> dict[str, str | bool]:
        return asdict(self)


def extract_code(answer: str) -> str:
    blocks = _FENCE.findall(answer)
    if not blocks:
        return answer.strip()
    python = [code for lang, code in blocks if lang.lower() in ("", "python", "py", "python3")]
    return max(python or [code for _, code in blocks], key=len)


async def code_check(answer: str, query: str, timeout_s: float = 10.0) -> HardCheck:
    code = extract_code(answer)
    if not code.strip():
        return HardCheck("code", "fail", "no code in answer")
    asserts = _ASSERT.findall(query)
    if not asserts:
        try:
            compile(code, "<answer>", "exec")
        except SyntaxError as exc:
            return HardCheck("code", "fail", f"syntax error: {exc.msg}")
        return HardCheck("code", "pass", "compiles (no tests in query)")
    result = await run_python(code + "\n\n" + "\n".join(asserts) + "\n", timeout_s)
    return HardCheck("code", "pass" if result.ok else "fail", result.detail)


def _close_to_shown(value: float, shown: str) -> bool:
    """Equal up to the rounding of the number as written (e.g. 10/3 = 3.33 passes)."""
    target = float(shown.replace(",", ""))
    decimals = len(shown.split(".", 1)[1]) if "." in shown else 0
    tolerance = 0.5 * 10 ** (-decimals) + 1e-9 if decimals else 1e-6 * max(1.0, abs(target))
    return math.isclose(value, target, abs_tol=tolerance)


def math_check(answer: str, calculator_value: float | None = None) -> HardCheck:
    checked = 0
    # A period or comma followed by whitespace ends a phrase ("costs $2. 27/3 = 9");
    # thousands separators never have a space after them.
    text = _BOUNDARY.sub(r";\1", answer.replace("−", "-").replace("–", "-"))
    for match in _EQUALITY.finditer(text):
        left, right = match.group(1), match.group(2)
        # "5 years × 3 × 2 = 30": a left side right after an operator is only a fragment.
        if "%" in left or text[: match.start(1)].rstrip().endswith(tuple("+-*/×÷·^")):
            continue
        value = evaluate_number(left.replace("$", ""))
        if value is None:
            continue
        checked += 1
        if not _close_to_shown(value, right):
            return HardCheck("math", "fail", f"{left.strip()} = {right} (is {value:g})")
    if calculator_value is not None:
        final = final_number(answer)
        if final is not None:
            if not math.isclose(final, calculator_value, rel_tol=1e-6, abs_tol=1e-9):
                return HardCheck(
                    "math", "fail", f"final {final:g} != calculator {calculator_value:g}"
                )
            return HardCheck("math", "pass", "final answer matches calculator")
    if checked:
        return HardCheck("math", "pass", f"{checked} arithmetic step(s) verified")
    return HardCheck("math", "n/a", "nothing to verify")


def content_words(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in STOPWORDS]


def grounding_check(answer: str, excerpts: list[str], min_overlap: float = 0.5) -> HardCheck:
    if not excerpts:
        return HardCheck("grounding", "n/a", "no excerpts")
    cited = [int(n) for n in _CITATION.findall(answer) if 0 < int(n) <= len(excerpts)]
    sources = [excerpts[n - 1] for n in dict.fromkeys(cited)] or excerpts
    stripped = _CITATION.sub("", answer).strip()
    first_sentence = re.split(r"(?<=[.!?])\s+|\n", stripped, maxsplit=1)[0]
    words = list(dict.fromkeys(content_words(first_sentence)))
    if len(words) < 2:
        return HardCheck("grounding", "n/a", "answer too short to check")
    haystack = " ".join(sources).lower()
    found = sum(1 for w in words if w in haystack)
    ratio = found / len(words)
    status: Status = "pass" if ratio >= min_overlap else "fail"
    # Word overlap is a weak test (paraphrases fail it), so it never caps confidence.
    return HardCheck(
        "grounding", status, f"{found}/{len(words)} key terms in excerpts", blocking=False
    )


async def run_hard_checks(
    task_type: TaskType | str,
    query: str,
    answer: str,
    *,
    calculator_value: float | None = None,
    excerpts: list[str] | None = None,
) -> list[HardCheck]:
    """The checks that apply to this task; not-applicable results are dropped."""
    task = TaskType(task_type)
    checks: list[HardCheck] = []
    if task is TaskType.CODE:
        checks.append(await code_check(answer, query))
    if task is TaskType.MATH or calculator_value is not None:
        checks.append(math_check(answer, calculator_value))
    if excerpts:
        checks.append(grounding_check(answer, excerpts))
    return [c for c in checks if c.status != "n/a"]
