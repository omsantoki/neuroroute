from __future__ import annotations

import pytest

from benchmark.checkers import (
    Checker,
    Judge,
    check_code,
    check_exact,
    check_numeric,
    extract_code,
    final_answer_number,
)
from benchmark.schema import BenchItem
from tests.fakes import FakeAdapter


def test_alias_inside_sentence() -> None:
    assert check_exact("It was David Seville.", {"aliases": ["david seville"]}).correct


def test_alias_must_be_whole_phrase() -> None:
    assert not check_exact("Parisian food", {"aliases": ["paris"]}).correct
    assert not check_exact("I don't know", {"aliases": ["seville"]}).correct


def test_case_sensitive_exact() -> None:
    expected = {"aliases": ["APPLE"], "case_sensitive": True}
    assert check_exact("The answer is APPLE.", expected).correct
    assert not check_exact("apple", expected).correct


def test_numeric_currency_formatting() -> None:
    assert check_numeric("Working...\nFinal answer: $1,250", {"value": 1250}).correct


def test_numeric_wrong_number() -> None:
    result = check_numeric("16 eggs left.\nFinal answer: 16", {"value": 18})
    assert not result.correct and "16" in result.detail


def test_clock_times_read_as_hours() -> None:
    assert check_numeric("Start 3 hours before 5:00 pm, so 2:00 pm.", {"value": 2}).correct
    assert final_answer_number("at 1:30") == 1.5


def test_numeric_last_number_fallback_and_any_mode() -> None:
    assert final_answer_number("first 3 then 7") == 7
    assert check_numeric("Use 201 Created, not 200.", {"value": 201, "match": "any"}).correct
    assert not check_numeric("Use 201 Created, not 200.", {"value": 201}).correct
    assert not check_numeric("no digits here", {"value": 1}).correct


def test_extract_code_prefers_largest_python_block() -> None:
    answer = "```bash\npip install x\n```\n```python\ndef f():\n    return 1\n```\n```py\nx=1\n```"
    assert extract_code(answer).startswith("def f()")
    assert extract_code("def g(): pass") == "def g(): pass"


async def test_passing_code() -> None:
    answer = "```python\ndef add(a, b):\n    return a + b\n```"
    result = await check_code(answer, {"tests": ["assert add(1, 2) == 3", "assert add(0, 0) == 0"]})
    assert result.correct, result.detail


async def test_failing_code() -> None:
    result = await check_code(
        "def add(a, b):\n    return a - b", {"tests": ["assert add(1, 2) == 3"]}
    )
    assert not result.correct and "AssertionError" in result.detail


async def test_infinite_loop_times_out() -> None:
    result = await check_code("while True:\n    pass", {"tests": []}, timeout_s=1)
    assert not result.correct and "timeout" in result.detail


async def test_code_does_not_inherit_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-not-leak")
    code = "import os\nassert 'OPENAI_API_KEY' not in os.environ"
    assert (await check_code(code, {"tests": []})).correct


async def test_judge_verdict_is_cached(tmp_path) -> None:
    adapter = FakeAdapter("judge-model", ['{"correct": true, "reason": "matches"}'])
    cache = tmp_path / "judge.jsonl"
    judge = Judge(adapter, cache)
    first = await judge.judge("Q?", "ref", "answer")
    second = await judge.judge("Q?", "ref", "answer")
    assert first.correct and second.correct
    assert len(adapter.calls) == 1 and "cached" in second.detail
    # A new Judge reads the cache file: still no model call.
    assert (await Judge(adapter, cache).judge("Q?", "ref", "answer")).correct
    assert len(adapter.calls) == 1


def test_judge_parse_fallback() -> None:
    assert Judge.parse('Sure: {"correct": false, "reason": "wrong"}') == (False, "wrong")
    assert Judge.parse("garbage")[0] is False


async def test_checker_dispatch_and_empty_answer() -> None:
    item = BenchItem(id="x", query="q", category="chat", checker="exact",
                     expected={"aliases": ["hola"]})  # fmt: skip
    checker = Checker()
    assert (await checker.check(item, "¡Hola!")).correct
    assert (await checker.check(item, "   ")).detail == "empty answer"
    judged = item.model_copy(update={"checker": "judge"})
    with pytest.raises(RuntimeError):
        await checker.check(judged, "hola")


def test_alias_matches_without_trailing_parenthetical() -> None:
    from benchmark.checkers import alias_variants, check_exact

    expected = {"aliases": ["White (Colour)", "Rgb(255, 255, 255)"]}
    assert check_exact("White. The door is black.", expected).correct
    assert alias_variants(["White (Colour)"]) == ["White (Colour)", "White"]
    assert not check_exact("Yellow", expected).correct


def test_markdown_emphasis_does_not_hide_the_answer() -> None:
    from benchmark.checkers import check_exact

    assert check_exact("The series was **_Wild Palms_**.", {"aliases": ["Wild Palms"]}).correct


def test_identifiers_keep_their_underscores() -> None:
    from benchmark.checkers import check_exact

    answer = "Use `response_model_exclude_unset` [2]."
    assert check_exact(answer, {"aliases": ["response_model_exclude_unset"]}).correct
    assert check_exact("jsonable_encoder() [1]", {"aliases": ["jsonable_encoder"]}).correct
