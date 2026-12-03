from __future__ import annotations

import time

import pytest

from neuroroute.confidence.hard_checks import (
    code_check,
    grounding_check,
    math_check,
    run_hard_checks,
)

QUERY = "Write add(a, b).\nYour code should pass this test:\nassert add(1, 2) == 3"


async def test_code_passes_query_asserts() -> None:
    check = await code_check("```python\ndef add(a, b):\n    return a + b\n```", QUERY)
    assert check.status == "pass"


async def test_code_fails_query_asserts() -> None:
    check = await code_check("```python\ndef add(a, b):\n    return a - b\n```", QUERY)
    assert check.status == "fail" and "AssertionError" in check.detail


async def test_code_without_asserts_only_compiles() -> None:
    assert (await code_check("def f(:\n  pass", "Write f")).status == "fail"
    assert (await code_check("import os\nos.remove('x')", "Write f")).detail.startswith("compiles")


def test_wrong_arithmetic_step_fails() -> None:
    check = math_check("27 pens is 9 groups. 9 × 2 = 16\nFinal answer: 16")
    assert check.status == "fail" and "9 × 2 = 16" in check.detail


def test_correct_steps_and_rounding_pass() -> None:
    assert math_check("3 pens cost $2. 27/3 = 9 groups, 9 × $2 = $18.").status == "pass"
    assert math_check("10/3 = 3.33").status == "pass"
    assert math_check("The year 2024 was long.").status == "n/a"


def test_calculator_mismatch_fails() -> None:
    assert math_check("Final answer: 36", calculator_value=36.0).status == "pass"
    assert math_check("Final answer: 35", calculator_value=36.0).status == "fail"


def test_final_answer_written_as_power_matches_calculator() -> None:
    answer = "2^10 is 1024 and 10^3 is 1000, so 2^10 is larger.\nFinal answer: 2^10"
    assert math_check(answer, calculator_value=1024.0).status == "pass"
    assert math_check("Final answer: 2^9", calculator_value=1024.0).status == "fail"


def test_oversized_power_in_answer_does_not_stall() -> None:
    started = time.perf_counter()
    assert math_check("9^9^9 = 1").status == "n/a"
    assert math_check("9^9^9 = 1\n2 × 3 = 7").status == "fail"
    assert time.perf_counter() - started < 2


def test_grounding() -> None:
    excerpts = ["To use forms, first install python-multipart.", "CORS settings."]
    assert grounding_check("Install python-multipart to use forms [1].", excerpts).status == "pass"
    assert grounding_check("Use the Celery task queue with Redis.", excerpts).status == "fail"
    assert grounding_check("Yes.", excerpts).status == "n/a"
    assert grounding_check("Install python-multipart.", []).status == "n/a"


async def test_run_hard_checks_selects_by_task_and_drops_na() -> None:
    checks = await run_hard_checks("math", "What is 9 times 2?", "9 × 2 = 18\nFinal answer: 18")
    assert [c.name for c in checks] == ["math"]
    assert await run_hard_checks("chat", "hi", "hello") == []


def test_chained_equalities_are_not_misread() -> None:
    assert math_check("(47 + 52 + 57) / 3 = 156 / 3 = 52").status == "pass"
    assert math_check("(400 + 420) / 2 = 820 / 2 = 410").status == "pass"


def test_grounding_failure_does_not_cap() -> None:
    from neuroroute.confidence.basic import combine_components
    from neuroroute.planner.policy import ConfidencePolicy

    check = grounding_check("Use the Celery task queue with Redis.", ["install python-multipart"])
    assert check.status == "fail" and check.blocking is False
    components = {"agreement": 1.0, "format": 1.0, "hard_checks": [check.as_dict()]}
    assert combine_components(components, ConfidencePolicy()) > ConfidencePolicy().hard_fail_cap


def test_bullets_and_unicode_minus() -> None:
    assert math_check("- factor = 1 - 0.21 = 0.79\n- next = 2").status == "pass"
    assert math_check("Wednesday = 41 − (4 + 24) = 41 − 28 = 13 miles.").status == "pass"
    assert math_check("41 − 28 = 12").status == "fail"


def test_fragments_and_thousands_are_not_misread() -> None:
    assert math_check("5 years × 3 × 2 = $30").status != "fail"
    assert math_check("76,000 × (1 − 0.30) = 76,000 × 0.70 = 53,200").status == "pass"


CPP = "```cpp\nclass Solution {\npublic:\n    string f(string s) { return s; }\n};\n```"


@pytest.mark.parametrize(
    ("query", "answer", "language"),
    [
        ("Longest palindrome. give in c++", CPP, "cpp"),
        ("Longest palindrome. give in c++", CPP.replace("```cpp", "```"), "c++"),
        ("Solve it", CPP.replace("```cpp", "```"), "non-Python"),
        ("Write it in Java", "```java\nclass A { }\n```", "java"),
        ("FizzBuzz in javascript", "```\nconsole.log(1)\n```", "javascript"),
    ],
)
async def test_non_python_code_is_not_checked(query: str, answer: str, language: str) -> None:
    check = await code_check(answer, query)
    assert check.status == "n/a" and check.detail.startswith(language)
    assert await run_hard_checks("code", query, answer) == []  # n/a checks are dropped


async def test_python_is_still_checked_even_if_another_language_is_mentioned() -> None:
    query = "Port this C++ to Python: write add"
    broken = "```python\ndef add(a, b:\n    return a + b\n```"
    assert (await code_check(broken, query)).status == "fail"
    untagged = "```\ndef add(a, b):\n    return a + b\n```"
    assert (await code_check(untagged, "Write add in python, not in c++")).status == "pass"
