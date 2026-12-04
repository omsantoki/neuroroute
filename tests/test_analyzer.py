from __future__ import annotations

import pytest

from neuroroute.analyzer.heuristics import analyze, attachment_modalities
from neuroroute.types import TaskType


def test_greeting_is_trivial_chat() -> None:
    profile = analyze("hi there")
    assert profile.difficulty == 1
    assert profile.task_type is TaskType.CHAT
    assert profile.modality == ["text"]
    assert profile.source == "heuristic"


def test_deterministic() -> None:
    query = "Compare quicksort and mergesort and explain why one is stable."
    assert analyze(query) == analyze(query)


def test_proof_is_hard() -> None:
    profile = analyze("Prove that the square root of 2 is irrational.")
    assert profile.difficulty >= 4
    assert profile.task_type is TaskType.MATH


def test_difficulty_is_clamped() -> None:
    query = (
        "1. Explain why TCP uses a three-way handshake?\n2. Compare it with QUIC?\n"
        "3. Prove that two messages are not enough?\n```python\nimport socket\n```\n"
        "Also analyze the trade-offs. " + "detail " * 200
    )
    assert analyze(query).difficulty == 5


def test_arithmetic_needs_calculator() -> None:
    profile = analyze("calculate 15% of 240")
    assert profile.task_type is TaskType.MATH
    assert "calculator" in profile.needs_tools
    assert profile.difficulty <= 2


def test_code_block_bug_fix() -> None:
    profile = analyze("Fix the bug:\n```python\ndef f(x):\n    return x +\n```")
    assert profile.task_type is TaskType.CODE
    assert profile.difficulty >= 3


def test_image_attachment() -> None:
    profile = analyze("What does this chart show?", ["chart.png"])
    assert "image" in profile.modality
    assert profile.task_type is TaskType.VISION


def test_documentation_question_needs_retrieval() -> None:
    profile = analyze("What does the documentation say about dependency injection?")
    assert profile.needs_retrieval is True
    assert profile.task_type is TaskType.RETRIEVAL


def test_current_events_need_web_search() -> None:
    assert "web_search" in analyze("What's the latest news on the Mars mission?").needs_tools


def test_factual_question() -> None:
    profile = analyze("Who wrote Hamlet?")
    assert profile.task_type is TaskType.FACTUAL
    assert profile.difficulty == 1


def test_reasoning_scores_higher_than_factual() -> None:
    reasoning = analyze("Compare REST and GraphQL and explain why one suits mobile apps better.")
    assert reasoning.task_type is TaskType.REASONING
    assert reasoning.difficulty > analyze("Who wrote Hamlet?").difficulty


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (["a.PNG"], ["image"]),
        (["memo.mp3", "scan.pdf"], ["audio", "pdf"]),
        (["audio/wav"], ["audio"]),
        (["notes.txt"], []),
    ],
)
def test_attachment_modalities(names: list[str], expected: list[str]) -> None:
    assert attachment_modalities(names) == expected


def test_features_are_recorded() -> None:
    features = analyze("Solve x^2 - 5x + 6 = 0").features
    assert features["has_algebra"] is True
    assert features["word_count"] > 0


def test_named_documentation_needs_retrieval() -> None:
    profile = analyze("According to the FastAPI documentation, which package handles forms?")
    assert profile.needs_retrieval is True


@pytest.mark.parametrize(
    ("query", "domain"),
    [
        ("What is the maximum safe dose of ibuprofen per day?", "medical"),
        ("Can my landlord sue me for breaking the lease?", "legal"),
        ("Should I invest my retirement savings in crypto?", "financial"),
        ("How do attackers use SQL injection against login forms?", "security"),
    ],
)
def test_high_stakes_queries_are_high_risk(query: str, domain: str) -> None:
    profile = analyze(query)
    assert profile.risk == "high"
    assert domain in profile.risk_domains


@pytest.mark.parametrize(
    "query",
    [
        "John took a loan of $2000 at 5% interest. How much does he owe after 2 years?",
        "Who wrote Hamlet?",
        "Hi there!",
    ],
)
def test_ordinary_queries_are_low_risk(query: str) -> None:
    profile = analyze(query)
    assert profile.risk == "low"
    assert profile.risk_domains == []


def test_risk_terms_do_not_change_router_features() -> None:
    from neuroroute.analyzer.heuristics import KEYWORDS, RISK_TERMS

    assert not set(RISK_TERMS) & set(KEYWORDS)
    assert "risk" not in analyze("What dose of insulin?").features.get("keyword_hits", {})


def test_embedded_wh_question_is_factual() -> None:
    assert (
        analyze("Richard Daley was mayor of which city for 21 years?").task_type.value == "factual"
    )
    assert analyze("The age of the railway began in which year?").task_type.value == "factual"


def test_word_problem_with_numbers_is_not_factual() -> None:
    query = "Of the 20 cars, 12 are automatic and 4 are manual. How many are semi-automatic?"
    assert analyze(query).task_type.value != "factual"


def test_instruction_without_keywords_is_unmatched_chat() -> None:
    profile = analyze("Design a multi-region distributed rate limiter with exactly-once semantics")
    assert profile.task_type is TaskType.CHAT and profile.difficulty == 1
    assert profile.unmatched


def test_greetings_and_questions_are_not_unmatched() -> None:
    assert not analyze("Hi there!").unmatched
    assert not analyze("thanks").unmatched
    factual = analyze("Who wrote Hamlet?")
    assert factual.task_type is TaskType.FACTUAL and not factual.unmatched
    assert not analyze("Calculate 15% of 240.").unmatched
