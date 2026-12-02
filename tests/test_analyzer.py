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
