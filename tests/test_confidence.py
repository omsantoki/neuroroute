from __future__ import annotations

import pytest

from neuroroute.confidence.basic import (
    answers_match,
    combine,
    final_number,
    format_check,
    lexical_similarity,
    normalize_answer,
    pair_agreement,
    rescale,
    score_samples,
)
from neuroroute.planner.policy import ConfidencePolicy
from neuroroute.types import TaskType
from tests.fakes import FakeEmbedder

POLICY = ConfidencePolicy()


def test_normalize() -> None:
    assert normalize_answer("  **Paris**!  ") == "paris"


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("Working...\nFinal answer: 42", 42.0),
        ("Final answer: 1,250.5 dollars", 1250.5),
        ("The result is \\boxed{3/4}", 0.75),
        ("7", 7.0),
        ("Paris has 2 million people", None),
        ("Final answer: 2^10", 1024.0),
        ("2^10", 1024.0),
        ("Final answer: 2**10", 1024.0),
        ("Final answer: 2¹⁰", 1024.0),
        ("The answer is \\boxed{2^{10}}", 1024.0),
        ("\\boxed{\\frac{3}{4}}", 0.75),
        ("Final answer: 1.5 × 10^3 meters", 1500.0),
        ("Final answer: 3 \\times 4", 12.0),
        ("Final answer: 2^10 = 1024", 1024.0),
        ("Final answer: x = 5", 5.0),
        ("Final answer: 7 (since 3 + 4 = 7, not 2 × 4 = 8)", 7.0),
        ("Final answer: 3-4 hours", 3.0),
        ("**42**.", 42.0),
        ("42%", 42.0),
        ("Final answer: 9^9^9", None),
        ("Final answer: 1/0", None),
    ],
)
def test_final_number(text: str, value: float | None) -> None:
    assert final_number(text) == value


def test_same_answer_different_wording() -> None:
    assert answers_match("Paris", "The capital of France is Paris.")
    score, rule = pair_agreement("Paris", "The capital of France is Paris.", 0.1, POLICY)
    assert score == 1.0 and rule == "match"


def test_different_final_numbers_disagree_even_if_similar() -> None:
    score, rule = pair_agreement("x Final answer: 42", "x Final answer: 41", 0.99, POLICY)
    assert score == 0.0 and rule == "numeric"


def test_power_and_its_value_agree() -> None:
    score, rule = pair_agreement("Final answer: 2^10", "Final answer: 1024", 0.1, POLICY)
    assert score == 1.0 and rule == "numeric"


def test_long_answers_use_similarity() -> None:
    a = "one two three four five six seven eight nine ten eleven twelve thirteen"
    b = "something entirely different with many words and no overlap at all here"
    score, rule = pair_agreement(a, b, 0.9, POLICY)
    assert rule == "similarity" and score == 1.0
    assert rescale(0.55, 0.55, 0.9) == 0.0
    assert rescale(0.725, 0.55, 0.9) == pytest.approx(0.5)


def test_lexical_similarity() -> None:
    assert lexical_similarity("a b c", "a b c") == pytest.approx(1.0)
    assert lexical_similarity("a b", "c d") == 0.0


def test_format_empty() -> None:
    assert format_check("", TaskType.CHAT) == (0.0, ["empty"])


def test_format_code_task_without_code() -> None:
    score, issues = format_check("Use a loop to sum the list.", TaskType.CODE)
    assert score < 1 and "no_code" in issues
    assert format_check("```python\nprint(1)\n```", TaskType.CODE)[0] == 1.0


def test_format_truncated_and_refusal() -> None:
    assert "truncated" in format_check("partial", TaskType.CHAT, "length")[1]
    assert "refusal" in format_check("I'm sorry, but I can't do that.", TaskType.CHAT)[1]


def test_combine_single_sample_uses_prior() -> None:
    assert combine(None, 0.5, 1.0, POLICY) == pytest.approx(0.8 * 0.5 + 0.2)
    assert combine(1.0, 0.5, 0.0, POLICY) == 0.0


async def test_score_samples_with_embeddings() -> None:
    a = "Rust uses ownership with a borrow checker to guarantee memory safety at compile time."
    b = "Memory safety in Rust comes from ownership rules enforced by the borrow checker."
    embedder = FakeEmbedder({a: [1.0, 0.0], b: [0.98, 0.2]})
    report = await score_samples(
        [a, b], task_type="factual", prior=0.5, policy=POLICY, embedder=embedder
    )
    assert report.similarity_source == "embedding"
    assert report.embedding_tokens == 20
    assert report.score > 0.9
    assert report.chosen_index == 0


async def test_embedding_failure_falls_back_to_lexical() -> None:
    a = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu"
    report = await score_samples(
        [a, a + " xi"], task_type="chat", prior=0.5, policy=POLICY,
        embedder=FakeEmbedder(fail=True),
    )  # fmt: skip
    assert report.similarity_source == "lexical"
    assert 0 <= report.score <= 1


async def test_one_failed_sample_uses_prior() -> None:
    report = await score_samples(["Paris", None], task_type="factual", prior=0.5, policy=POLICY)
    assert report.usable_samples == 1
    assert report.score == pytest.approx(0.6)


async def test_no_usable_samples() -> None:
    report = await score_samples([None, "  "], task_type="chat", prior=0.5, policy=POLICY)
    assert report.score == 0.0 and report.chosen_index is None


async def test_prefers_sample_that_passes_format() -> None:
    report = await score_samples(
        ["no code here", "```py\nx = 1\n```"], task_type="code", prior=0.5, policy=POLICY
    )
    assert report.chosen_index == 1
