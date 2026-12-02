"""First confidence signal: self-consistency between samples plus a format check."""

from __future__ import annotations

import logging
import math
import re
from collections import Counter
from itertools import combinations
from typing import Any

from pydantic import BaseModel, Field

from neuroroute.executor.adapters.base import AdapterError
from neuroroute.executor.adapters.embeddings import Embedder
from neuroroute.planner.policy import ConfidencePolicy
from neuroroute.types import TaskType

logger = logging.getLogger(__name__)

_PUNCT = re.compile(r"[^\w\s.\-]")
_SPACE = re.compile(r"\s+")
_NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?(?:/\d+)?")
_FINAL = re.compile(r"final answer\s*[:=]?\s*(.+)", re.IGNORECASE)
_BOXED = re.compile(r"\\boxed\{([^}]*)\}")
_CODE_FENCE = re.compile(r"```")
_CODE_HINT = re.compile(r"\b(def|class|return|function|import|const|let|SELECT)\b|[{};]|=>")
_WORD = re.compile(r"\w+")
REFUSALS = (
    "i can't help", "i cannot help", "i can't assist", "i cannot assist", "i'm unable to",
    "i am unable to", "i won't be able", "as an ai language model", "i'm sorry, but i can't",
)  # fmt: skip


def normalize_answer(text: str) -> str:
    """Lowercase, drop markdown and punctuation, collapse whitespace."""
    lowered = text.lower().replace("**", "").replace("__", "")
    cleaned = _PUNCT.sub(" ", lowered)
    return _SPACE.sub(" ", cleaned).strip(" .-")


def _parse_number(raw: str) -> float | None:
    raw = raw.replace(",", "")
    try:
        if "/" in raw:
            num, den = raw.split("/", 1)
            return float(num) / float(den)
        return float(raw)
    except (ValueError, ZeroDivisionError):
        return None


def final_number(text: str) -> float | None:
    """Final numeric answer: `Final answer: X`, `\\boxed{X}`, or an answer that is just a number."""
    candidates: list[str] = []
    finals = _FINAL.findall(text)
    if finals:
        candidates.append(finals[-1])
    boxed = _BOXED.findall(text)
    if boxed:
        candidates.append(boxed[-1])
    stripped = normalize_answer(text).replace(" ", "")
    if _NUMBER.fullmatch(stripped):
        candidates.append(stripped)
    for candidate in candidates:
        match = _NUMBER.search(candidate)
        if match:
            value = _parse_number(match.group())
            if value is not None:
                return value
    return None


def answers_match(a: str, b: str, short_answer_words: int = 12) -> bool:
    """Normalized equality, or a short answer contained (as whole words) in the other."""
    na, nb = normalize_answer(a), normalize_answer(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    shorter, longer = sorted((na, nb), key=len)
    if len(shorter.split()) > short_answer_words:
        return False
    return re.search(rf"(?<!\w){re.escape(shorter)}(?!\w)", longer) is not None


def cosine(u: list[float], v: list[float]) -> float:
    dot = sum(x * y for x, y in zip(u, v, strict=False))
    nu = math.sqrt(sum(x * x for x in u))
    nv = math.sqrt(sum(y * y for y in v))
    return dot / (nu * nv) if nu and nv else 0.0


def lexical_similarity(a: str, b: str) -> float:
    """Bag-of-words cosine; the fallback when embeddings are unavailable."""
    ca = Counter(_WORD.findall(a.lower()))
    cb = Counter(_WORD.findall(b.lower()))
    dot = sum(ca[w] * cb[w] for w in ca.keys() & cb.keys())
    na = math.sqrt(sum(c * c for c in ca.values()))
    nb = math.sqrt(sum(c * c for c in cb.values()))
    return dot / (na * nb) if na and nb else 0.0


def rescale(sim: float, low: float, high: float) -> float:
    return max(0.0, min(1.0, (sim - low) / (high - low)))


def pair_agreement(
    a: str, b: str, similarity: float, policy: ConfidencePolicy
) -> tuple[float, str]:
    """Agreement of two answers in 0..1 and which rule decided it."""
    fa, fb = final_number(a), final_number(b)
    if fa is not None and fb is not None:
        equal = math.isclose(fa, fb, rel_tol=1e-6, abs_tol=1e-9)
        return (1.0 if equal else 0.0), "numeric"
    if answers_match(a, b, policy.short_answer_words):
        return 1.0, "match"
    return rescale(similarity, policy.sim_low, policy.sim_high), "similarity"


def format_check(
    text: str, task_type: TaskType | str = TaskType.CHAT, finish_reason: str | None = None
) -> tuple[float, list[str]]:
    """Score 0..1 for answer shape; returns the score and the issues found."""
    task = TaskType(task_type)
    if not text.strip():
        return 0.0, ["empty"]
    score = 1.0
    issues: list[str] = []
    if finish_reason == "length":
        score -= 0.5
        issues.append("truncated")
    lowered = text.lower()
    if any(phrase in lowered for phrase in REFUSALS):
        return 0.0, ["refusal"]  # a refusal is not an answer, whatever else it contains
    if task is TaskType.CODE and not (_CODE_FENCE.search(text) or _CODE_HINT.search(text)):
        score -= 0.4
        issues.append("no_code")
    if task is TaskType.MATH and not re.search(r"\d", text):
        score -= 0.3
        issues.append("no_number")
    return max(0.0, score), issues


def combine_components(components: dict[str, Any], policy: ConfidencePolicy) -> float:
    """Weighted average over the components that are present.

    Keys: `agreement` (None -> `prior` stands in), `format`, and optionally `verifier`,
    `retrieval` (raw top score, rescaled) and `hard_checks` (list of {"status": ...}).
    An empty/refused answer (format 0) scores 0; a failed hard check caps the result.
    """
    format_score = float(components.get("format", 0.0))
    if format_score <= 0:
        return 0.0
    agreement = components.get("agreement")
    if agreement is None:
        agreement = components.get("prior", 0.5)
    parts = [(policy.agreement_weight, float(agreement)), (policy.format_weight, format_score)]
    if components.get("verifier") is not None:
        parts.append((policy.verifier_weight, float(components["verifier"])))
    if components.get("retrieval") is not None:
        score = rescale(float(components["retrieval"]), policy.retrieval_low, policy.retrieval_high)
        parts.append((policy.retrieval_weight, score))
    checks = [c for c in components.get("hard_checks", []) if c["status"] != "n/a"]
    statuses = [c["status"] for c in checks]
    if statuses:
        parts.append((policy.hard_check_weight, 1.0 if "fail" not in statuses else 0.0))
    blocking_failed = any(c["status"] == "fail" and c.get("blocking", True) for c in checks)
    total = sum(w for w, _ in parts)
    value = sum(w * v for w, v in parts) / total if total else 0.0
    if blocking_failed:
        value = min(value, policy.hard_fail_cap)
    return max(0.0, min(1.0, value))


def combine(
    agreement: float | None, prior: float, format_score: float, policy: ConfidencePolicy
) -> float:
    """Agreement (or the tier prior) and format only."""
    return combine_components(
        {"agreement": agreement, "prior": prior, "format": format_score}, policy
    )


class ConfidenceReport(BaseModel):
    """Outcome of scoring one attempt's samples."""

    score: float = Field(ge=0, le=1)
    chosen_index: int | None = None
    agreement: float | None = None
    agreement_rule: str | None = None
    similarity: float | None = None
    similarity_source: str | None = None
    format_score: float = 0.0
    format_issues: list[str] = Field(default_factory=list)
    usable_samples: int = 0
    embedding_tokens: int = 0
    embedding_model: str | None = None

    def details(self) -> dict[str, Any]:
        return self.model_dump(exclude={"score"})


async def _similarities(
    texts: list[str], embedder: Embedder | None
) -> tuple[dict[tuple[int, int], float], str, int, str | None]:
    pairs = list(combinations(range(len(texts)), 2))
    if embedder is not None:
        try:
            result = await embedder.embed(texts)
            sims = {(i, j): cosine(result.vectors[i], result.vectors[j]) for i, j in pairs}
            return sims, "embedding", result.tokens, embedder.model_ref
        except AdapterError as exc:
            logger.warning("embedding failed, using lexical similarity: %s", exc)
    sims = {(i, j): lexical_similarity(texts[i], texts[j]) for i, j in pairs}
    return sims, "lexical", 0, None


async def score_samples(
    texts: list[str | None],
    *,
    task_type: TaskType | str,
    prior: float,
    policy: ConfidencePolicy,
    embedder: Embedder | None = None,
    finish_reasons: list[str | None] | None = None,
) -> ConfidenceReport:
    """Score an attempt. `None` entries are samples that failed."""
    reasons = finish_reasons or [None] * len(texts)
    usable = [(i, t) for i, t in enumerate(texts) if t is not None and t.strip()]
    if not usable:
        return ConfidenceReport(score=0.0, format_issues=["no_usable_sample"])

    formats = {i: format_check(t, task_type, reasons[i]) for i, t in usable}
    chosen = next((i for i, _ in usable if formats[i][0] >= 1.0), usable[0][0])
    format_score, issues = formats[chosen]

    if len(usable) < 2:
        return ConfidenceReport(
            score=combine(None, prior, format_score, policy),
            chosen_index=chosen,
            format_score=format_score,
            format_issues=issues,
            usable_samples=1,
        )

    usable_texts = [t for _, t in usable]
    sims, source, tokens, model = await _similarities(usable_texts, embedder)
    scored = [
        pair_agreement(usable_texts[i], usable_texts[j], s, policy) for (i, j), s in sims.items()
    ]
    agreement = sum(score for score, _ in scored) / len(scored)
    rules = sorted({rule for _, rule in scored})
    return ConfidenceReport(
        score=combine(agreement, prior, format_score, policy),
        chosen_index=chosen,
        agreement=agreement,
        agreement_rule=",".join(rules),
        similarity=sum(sims.values()) / len(sims),
        similarity_source=source,
        format_score=format_score,
        format_issues=issues,
        usable_samples=len(usable),
        embedding_tokens=tokens,
        embedding_model=model,
    )
