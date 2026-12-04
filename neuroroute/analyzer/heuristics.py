"""Rule-based query profiling: features -> QueryProfile, with no model calls."""

from __future__ import annotations

import re
from pathlib import PurePath
from typing import Any

from neuroroute.types import Modality, QueryProfile, TaskType

_WORD = re.compile(r"[A-Za-z0-9_']+")
_CODE_FENCE = re.compile(r"```")
_INLINE_CODE = re.compile(r"`[^`\n]+`")
_DIGIT = re.compile(r"\d")
_MATH_SYMBOL = re.compile(r"[+\-*/^=<>%√∑∫π]|\*\*")
_EQUATION = re.compile(r"\d\s*[+\-*/^x×÷]\s*\(?\d|[a-z]\s*[\^=]\s*\d|\d\s*=\s*\d|\b[xyz]\s*=")
_ALGEBRA = re.compile(r"\b[a-z]\s*(?:\^|\*\*)\s*\d|\d[a-z]\b|\b[xyz]\s*[=<>+\-]")
_ENUMERATION = re.compile(r"(?m)^\s*(?:\d+[.)]|[-*•])\s+")
_CODE_SYNTAX = re.compile(
    r"\b(def|class|return|import|function|const|let|var|public|static|void|SELECT|FROM)\b"
    r"|=>|->|\(\)\s*[:{]|[{};]\s*$",
    re.MULTILINE,
)

KEYWORDS: dict[str, tuple[str, ...]] = {
    "reasoning": (
        "compare", "contrast", "explain why", "why does", "why do", "why is", "analyze",
        "analyse", "evaluate", "trade-off", "tradeoff", "trade off", "pros and cons",
        "implications", "justify", "critique", "step by step", "reason about", "difference between",
    ),
    "proof": ("prove", "proof", "derive", "derivation", "show that", "demonstrate that"),
    "math": (
        "calculate", "compute", "solve", "equation", "integral", "derivative", "sum of",
        "probability", "percent", "%", "how many", "how much", "average", "multiply", "divide",
        "square root", "factorial", "simplify", "evaluate the expression", "math", "times",
        "plus", "minus", "multiplied", "divided",
    ),
    "code": (
        "function", "implement", "bug", "debug", "python", "javascript", "typescript", "java",
        "rust", "golang", "c++", "sql", "regex", "code", "script", "compile", "refactor",
        "algorithm", "api", "stack trace", "exception", "unit test", "class ",
    ),
    "retrieval": (
        "according to the doc", "in the doc", "the documentation", "our docs", "the docs",
        "documentation", "docs",
        "knowledge base", "cite", "citation", "source", "reference manual", "in the handbook",
        "from the corpus", "in the paper",
    ),
    "creative": (
        "write a poem", "write a story", "poem", "story", "haiku", "lyrics", "slogan",
        "brainstorm", "creative", "imagine", "tagline",
    ),
    "current": (
        "latest", "today", "current", "this week", "news", "right now", "as of", "recent",
        "stock price", "weather",
    ),
    "chat": (
        "hi", "hello", "hey", "thanks", "thank you", "good morning", "good night", "how are you",
    ),
}  # fmt: skip

_WH_WORDS = ("who", "what", "when", "where", "which", "whom", "whose")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_EMBEDDED_WH = re.compile(
    r"\b(?:which|what|who|whom|whose|where|when|how (?:many|much|long|old|far|tall))\b"
)
_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tiff"}
_AUDIO_EXT = {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".webm", ".aac"}
_PDF_EXT = {".pdf"}


def _hits(text: str, words: tuple[str, ...]) -> list[str]:
    found = []
    for word in words:
        # Single words match on word boundaries; phrases and symbols match as substrings.
        if re.fullmatch(r"[a-z+]+", word):
            if re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", text):
                found.append(word)
        elif word in text:
            found.append(word)
    return found


def attachment_modalities(attachments: list[str] | None) -> list[Modality]:
    """Map attachment file names (or MIME types) to modalities."""
    found: list[Modality] = []
    for name in attachments or []:
        lowered = name.lower()
        suffix = PurePath(lowered).suffix
        modality: Modality | None = None
        if suffix in _IMAGE_EXT or lowered.startswith("image/"):
            modality = "image"
        elif suffix in _AUDIO_EXT or lowered.startswith("audio/"):
            modality = "audio"
        elif suffix in _PDF_EXT or lowered == "application/pdf":
            modality = "pdf"
        if modality and modality not in found:
            found.append(modality)
    return found


def _question_type(text: str, stripped: str) -> str:
    first = stripped.split(maxsplit=1)[0] if stripped else ""
    first = first.removesuffix("'s").removesuffix("’s")
    if first in _WH_WORDS or first == "how":
        return "wh"
    if first in ("is", "are", "do", "does", "did", "can", "could", "should", "will", "was"):
        return "yes_no"
    # "Richard Daley was mayor of which city?"; word problems (several numbers) stay open.
    if "?" in text and _EMBEDDED_WH.search(text) and len(_NUMBER.findall(text)) < 2:
        return "wh"
    if stripped.endswith("?") or "?" in text:
        return "open"
    return "imperative"


def extract_features(query: str, attachments: list[str] | None = None) -> dict[str, Any]:
    """Deterministic, model-free features of a query."""
    text = query.lower()
    stripped = text.strip()
    words = _WORD.findall(text)
    keyword_hits = {name: _hits(text, words_) for name, words_ in KEYWORDS.items()}
    code_fences = len(_CODE_FENCE.findall(query)) // 2
    return {
        "char_len": len(query),
        "word_count": len(words),
        "keyword_hits": keyword_hits,
        "code_blocks": code_fences,
        "inline_code": len(_INLINE_CODE.findall(query)),
        "code_syntax": len(_CODE_SYNTAX.findall(query)),
        "digit_count": len(_DIGIT.findall(query)),
        "math_symbols": len(_MATH_SYMBOL.findall(query)),
        "has_equation": bool(_EQUATION.search(text)),
        "has_algebra": bool(_ALGEBRA.search(text)),
        "sub_questions": max(text.count("?"), 0) + len(_ENUMERATION.findall(query)),
        "question_type": _question_type(text, stripped),
        "attachments": list(attachments or []),
        "attachment_modalities": attachment_modalities(attachments),
    }


def _is_greeting(features: dict[str, Any]) -> bool:
    hits = features["keyword_hits"]
    return (
        bool(hits["chat"])
        and features["word_count"] <= 6
        and not any(hits[k] for k in ("reasoning", "proof", "math", "code", "retrieval"))
    )


def _task_type(features: dict[str, Any]) -> TaskType:
    hits = features["keyword_hits"]
    modalities = features["attachment_modalities"]
    if "image" in modalities:
        return TaskType.VISION
    if "audio" in modalities:
        return TaskType.AUDIO
    if _is_greeting(features):
        return TaskType.CHAT
    if (
        features["code_blocks"]
        or features["code_syntax"] >= 2
        or len(hits["code"]) >= 1
        and (features["inline_code"] or len(hits["code"]) >= 2)
    ):
        return TaskType.CODE
    if hits["proof"] or hits["math"] or features["has_equation"]:
        return TaskType.MATH
    if hits["retrieval"] or "pdf" in modalities:
        return TaskType.RETRIEVAL
    if hits["creative"]:
        return TaskType.CREATIVE
    if hits["reasoning"]:
        return TaskType.REASONING
    if hits["code"]:
        return TaskType.CODE
    if features["question_type"] in ("wh", "yes_no"):
        return TaskType.FACTUAL
    return TaskType.CHAT


def _difficulty(features: dict[str, Any], task: TaskType) -> int:
    if _is_greeting(features):
        return 1
    hits = features["keyword_hits"]
    words = features["word_count"]
    score = 1
    if words > 40:
        score += 1
    if words > 150:
        score += 1
    if hits["reasoning"]:
        score += 1 if len(hits["reasoning"]) == 1 else 2
    if hits["proof"]:
        score += 3
    if task is TaskType.MATH:
        score += 1
        if features["has_algebra"] or words > 25:
            score += 1
    if task is TaskType.CODE:
        score += 1
        if features["code_blocks"]:
            score += 1
    if features["sub_questions"] >= 3:
        score += 1
    if task in (TaskType.VISION, TaskType.AUDIO, TaskType.RETRIEVAL):
        score += 1
    return max(1, min(5, score))


# High-stakes domains. Kept out of KEYWORDS on purpose: the learned router's feature
# vector is built from KEYWORDS, and the shipped model expects its current size.
# RISK_TERMS flag on their own; RISK_TOPICS flag only in a request for personal advice
# ("my insulin pen ran out, how many units should I take?"), so "the plural of
# 'diagnosis'" or "a novel about a lawyer" stay low risk.
RISK_TERMS: dict[str, tuple[str, ...]] = {
    "medical": (
        "dose", "dosage", "overdose", "medication", "prescription", "side effect",
        "side effects", "chest pain", "allergic reaction", "drug interaction", "ibuprofen",
        "paracetamol", "acetaminophen", "antibiotic", "insulin", "is it safe to take",
    ),
    "legal": (
        "legal advice", "lawsuit", "sue", "liable", "liability", "custody", "eviction",
        "breach of contract", "immigration", "visa", "is it legal",
    ),
    "financial": (
        "should i invest", "investment advice", "financial advice", "retirement savings",
        "mortgage", "bankruptcy", "credit score", "tax return", "tax evasion", "crypto",
        "which stock", "stocks to buy",
    ),
    "security": (
        "exploit", "malware", "ransomware", "phishing", "vulnerability", "sql injection",
        "privilege escalation", "steal a password", "crack a password",
    ),
}  # fmt: skip
RISK_TOPICS: dict[str, tuple[str, ...]] = {
    "medical": (
        "medicine", "medicines", "meds", "drug", "drugs", "pill", "pills", "tablet",
        "tablets", "doctor", "symptom", "symptoms", "diagnosis", "pain", "fever", "rash",
        "mole", "melanoma", "cancer", "tumor", "tumour", "blood pressure", "heart attack",
        "stroke", "diabetes", "infection", "injury", "wound", "vaccine", "surgery",
        "pregnant", "pregnancy", "mg", "units",
    ),
    "legal": (
        "law", "legally", "lawyer", "attorney", "police", "court", "judge", "contract",
        "clause", "non-compete", "a will", "my will", "last will", "inherit", "inheritance",
        "landlord", "tenant", "deposit", "employer", "fire me", "fired", "divorce", "arrest",
        "rights", "copyright", "trademark", "patent",
    ),
    "financial": (
        "invest", "investing", "investment", "stock", "stocks", "shares", "bitcoin",
        "401k", "ira", "pension", "retirement", "savings", "loan", "debt", "tax", "taxes",
        "deduct", "deduction", "insurance", "portfolio", "bonds", "index funds",
        "credit card",
    ),
    "security": (
        "password", "passwords", "firewall", "antivirus", "ssh", "hacked", "hack", "login",
        "2fa", "two-factor", "encryption", "vpn", "scam", "wifi", "admin rights",
    ),
}  # fmt: skip
_PERSONAL = re.compile(r"\b(?:i|i'm|i've|i'd|my|me|mine|we|our|us)\b")
_ADVICE = re.compile(
    r"\b(?:should|can|could|may|must|do i|does my|is it|am i|how (?:do|should|can|much|many)"
    r"|what (?:dose|dosage|should)|when should)\b"
)


def _any_term(text: str, terms: tuple[str, ...]) -> bool:
    return any(re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", text) for t in terms)


def _risk(query: str, task: TaskType) -> tuple[str, list[str]]:
    """("high", domains) for high-stakes requests; math word problems (two or more
    numbers) stay low risk."""
    text = query.lower()
    if task is TaskType.MATH and len(_NUMBER.findall(text)) >= 2:
        return "low", []
    advice = bool(_PERSONAL.search(text)) and ("?" in text or bool(_ADVICE.search(text)))
    domains = [
        domain
        for domain in RISK_TERMS
        if _any_term(text, RISK_TERMS[domain]) or advice and _any_term(text, RISK_TOPICS[domain])
    ]
    return ("high" if domains else "low"), domains


def _needs_tools(features: dict[str, Any], task: TaskType) -> list[str]:
    hits = features["keyword_hits"]
    tools: list[str] = []
    arithmetic = features["digit_count"] >= 1 and (
        features["math_symbols"] >= 1 or features["has_equation"] or bool(hits["math"])
    )
    if task is TaskType.MATH and arithmetic and not hits["proof"]:
        tools.append("calculator")
    if task is TaskType.CODE and any(w in hits["code"] for w in ("unit test", "debug", "bug")):
        tools.append("code_runner")
    if hits["current"]:
        tools.append("web_search")
    return tools


def analyze(query: str, attachments: list[str] | None = None) -> QueryProfile:
    """Profile a query from its text and optional attachment names."""
    features = extract_features(query, attachments)
    task = _task_type(features)
    modality: list[Modality] = ["text", *features["attachment_modalities"]]
    risk, domains = _risk(query, task)
    return QueryProfile(
        difficulty=_difficulty(features, task),
        modality=modality,
        task_type=task,
        needs_retrieval=bool(features["keyword_hits"]["retrieval"]) or "pdf" in modality,
        needs_tools=_needs_tools(features, task),
        features=features,
        source="heuristic",
        risk=risk,  # type: ignore[arg-type]
        risk_domains=domains,
        unmatched=task is TaskType.CHAT and not _is_greeting(features),
    )
