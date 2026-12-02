"""Answer checkers: exact/alias, numeric tolerance, code-runs-tests and LLM judge."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from benchmark.schema import BenchItem
from neuroroute.confidence.basic import normalize_answer
from neuroroute.executor.adapters.base import AdapterError, CompletionOptions, LLMAdapter
from neuroroute.telemetry.cost import PriceTable, default_price_table

_NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?(?:/\d+)?")
_FINAL = re.compile(r"final answer\s*[:=]?\s*(.+)", re.IGNORECASE)
_BOXED = re.compile(r"\\boxed\{([^}]*)\}")
_FENCE = re.compile(r"```[ \t]*([\w+-]*)[^\n]*\n(.*?)```", re.DOTALL)
_SPACE = re.compile(r"\s+")
_CLOCK = re.compile(r"\b(\d{1,2}):([0-5]\d)\b")

CODE_TIMEOUT_S = 10.0


@dataclass
class CheckResult:
    correct: bool
    detail: str = ""


# -- exact ---------------------------------------------------------------


def _contains_phrase(haystack: str, needle: str) -> bool:
    if not needle:
        return False
    return re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", haystack) is not None


def check_exact(answer: str, expected: dict[str, Any]) -> CheckResult:
    """Normalized equality or whole-phrase containment of any alias."""
    aliases = [str(a) for a in expected.get("aliases", [])]
    if expected.get("case_sensitive"):
        text = _SPACE.sub(" ", answer)
        for alias in aliases:
            if _contains_phrase(text, _SPACE.sub(" ", alias.strip())):
                return CheckResult(True, f"matched '{alias}'")
        return CheckResult(False, "no case-sensitive alias match")
    normalized = normalize_answer(answer)
    for alias in aliases:
        target = normalize_answer(alias)
        if target and (normalized == target or _contains_phrase(normalized, target)):
            return CheckResult(True, f"matched '{alias}'")
    return CheckResult(False, "no alias match")


# -- numeric -------------------------------------------------------------


def _to_float(raw: str) -> float | None:
    raw = raw.replace(",", "")
    try:
        if "/" in raw:
            num, den = raw.split("/", 1)
            return float(num) / float(den)
        return float(raw)
    except (ValueError, ZeroDivisionError):
        return None


def _time_to_hours(match: re.Match[str]) -> str:
    return f"{int(match.group(1)) + int(match.group(2)) / 60:g}"


def extract_numbers(text: str) -> list[float]:
    cleaned = text.replace("$", " ").replace("€", " ").replace("£", " ")
    cleaned = _CLOCK.sub(_time_to_hours, cleaned)  # "2:00 pm" -> 2, "1:30" -> 1.5
    values = (_to_float(m.group()) for m in _NUMBER.finditer(cleaned))
    return [v for v in values if v is not None]


def final_answer_number(text: str) -> float | None:
    """`Final answer: X` or `\\boxed{X}` if present, otherwise the last number in the text."""
    for pattern in (_FINAL, _BOXED):
        found = pattern.findall(text)
        if found:
            numbers = extract_numbers(found[-1])
            if numbers:
                return numbers[0]
    numbers = extract_numbers(text)
    return numbers[-1] if numbers else None


def _close(a: float, b: float, tolerance: float) -> bool:
    return math.isclose(a, b, rel_tol=tolerance, abs_tol=tolerance)


def check_numeric(answer: str, expected: dict[str, Any]) -> CheckResult:
    target = float(expected["value"])
    tolerance = float(expected.get("tolerance", 1e-6))
    if expected.get("match") == "any":
        hit = any(_close(v, target, tolerance) for v in extract_numbers(answer))
        return CheckResult(hit, f"{'found' if hit else 'missing'} {target:g}")
    value = final_answer_number(answer)
    if value is None:
        return CheckResult(False, "no number found")
    return CheckResult(_close(value, target, tolerance), f"got {value:g}, expected {target:g}")


# -- code ----------------------------------------------------------------


def extract_code(answer: str) -> str:
    """The largest fenced block (Python preferred), or the whole answer when unfenced."""
    blocks = _FENCE.findall(answer)
    if not blocks:
        return answer.strip()
    python = [code for lang, code in blocks if lang.lower() in ("", "python", "py", "python3")]
    return max(python or [code for _, code in blocks], key=len)


async def run_python(source: str, timeout_s: float = CODE_TIMEOUT_S) -> tuple[bool, str]:
    """Run source in an isolated interpreter with a scrubbed environment and a timeout."""
    with tempfile.TemporaryDirectory(prefix="nr-check-") as tmp:
        script = Path(tmp) / "check.py"
        script.write_text(source)
        env = {"PATH": os.environ.get("PATH", ""), "PYTHONDONTWRITEBYTECODE": "1"}
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-I", str(script),
            cwd=tmp, env=env, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )  # fmt: skip
        try:
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout_s)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            return False, f"timeout after {timeout_s:g}s"
        if proc.returncode == 0:
            return True, "all tests passed"
        lines = stderr.decode(errors="replace").strip().splitlines()
        return False, lines[-1][:200] if lines else f"exit code {proc.returncode}"


async def check_code(answer: str, expected: dict[str, Any], timeout_s: float = CODE_TIMEOUT_S):
    code = extract_code(answer)
    if not code:
        return CheckResult(False, "no code")
    imports = "\n".join(expected.get("imports", []))
    tests = "\n".join(expected.get("tests", []))
    passed, detail = await run_python(f"{imports}\n{code}\n\n{tests}\n", timeout_s)
    return CheckResult(passed, detail)


# -- judge ---------------------------------------------------------------

JUDGE_SYSTEM = (
    "You grade answers. Decide whether the ANSWER correctly and adequately responds to the "
    "QUESTION, using the REFERENCE as the expected answer or grading criteria. Ignore style "
    "and length unless the question asks for them. Reply with JSON only: "
    '{"correct": true or false, "reason": "<one short sentence>"}'
)


class Judge:
    """LLM judge with a JSONL verdict cache keyed by model, question, reference and answer."""

    def __init__(
        self,
        adapter: LLMAdapter,
        cache_path: Path | None = None,
        prices: PriceTable | None = None,
    ) -> None:
        self.adapter = adapter
        self.cache_path = cache_path
        self.prices = prices or default_price_table()
        self.cost_usd = 0.0
        self.calls = 0
        self._cache: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()
        if cache_path and cache_path.exists():
            for line in cache_path.read_text().splitlines():
                if line.strip():
                    row = json.loads(line)
                    self._cache[row["key"]] = row

    def key(self, question: str, reference: str, answer: str) -> str:
        raw = json.dumps([self.adapter.model_ref, question, reference, answer])
        return hashlib.sha256(raw.encode()).hexdigest()

    @staticmethod
    def parse(text: str) -> tuple[bool, str]:
        try:
            data = json.loads(text[text.index("{") : text.rindex("}") + 1])
            return bool(data.get("correct")), str(data.get("reason", ""))
        except (ValueError, json.JSONDecodeError):
            lowered = text.lower()
            correct = '"correct": true' in lowered or lowered.strip().startswith("true")
            return correct, "unparsed verdict"

    async def judge(self, question: str, reference: str, answer: str) -> CheckResult:
        key = self.key(question, reference, answer)
        if key in self._cache:
            row = self._cache[key]
            return CheckResult(row["correct"], f"judge (cached): {row['reason']}")
        prompt = f"QUESTION:\n{question}\n\nREFERENCE:\n{reference}\n\nANSWER:\n{answer}"
        result = await self.adapter.complete(
            [{"role": "system", "content": JUDGE_SYSTEM}, {"role": "user", "content": prompt}],
            CompletionOptions(reasoning_effort="low", max_output_tokens=2000,
                              response_format={"type": "json_object"}),
        )  # fmt: skip
        correct, reason = self.parse(result.text)
        cost = self.prices.cost(self.adapter.model_ref, result.tokens_in, result.tokens_out)
        row = {"key": key, "correct": correct, "reason": reason}
        async with self._lock:
            self.cost_usd += cost.usd
            self.calls += 1
            self._cache[key] = row
            if self.cache_path:
                self.cache_path.parent.mkdir(parents=True, exist_ok=True)
                with self.cache_path.open("a") as fh:
                    fh.write(json.dumps(row) + "\n")
        return CheckResult(correct, f"judge: {reason}")


# -- dispatch ------------------------------------------------------------


class Checker:
    """Routes an item to its checker."""

    def __init__(self, judge: Judge | None = None, code_timeout_s: float = CODE_TIMEOUT_S):
        self.judge = judge
        self.code_timeout_s = code_timeout_s

    async def check(self, item: BenchItem, answer: str) -> CheckResult:
        if not answer.strip():
            return CheckResult(False, "empty answer")
        if item.checker == "exact":
            return check_exact(answer, item.expected)
        if item.checker == "numeric":
            return check_numeric(answer, item.expected)
        if item.checker == "code":
            return await check_code(answer, item.expected, self.code_timeout_s)
        if item.checker == "judge":
            if self.judge is None:
                raise RuntimeError("judge checker needs a Judge")
            reference = str(item.expected.get("reference", ""))
            try:
                return await self.judge.judge(item.query, reference, answer)
            except AdapterError as exc:
                return CheckResult(False, f"judge failed: {exc}")
        raise ValueError(f"unknown checker '{item.checker}'")
