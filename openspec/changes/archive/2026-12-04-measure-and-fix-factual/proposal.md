## Why

Factual questions are NeuroRoute's weakest category (24 of 30 on the held-out split).
Four of the six misses were flagged as unsure, escalated to tier 2, which knows little
more trivia than tier 1, and then hit the 18 s latency budget before reaching tier 3;
one more was graded wrong because TriviaQA aliases carry disambiguation suffixes
("White (Colour)"). The evaluation also stops at one 112-item table: it does not show
what each pipeline stage contributes, how good the confidence score is, how close the
router gets to a perfect one, how high-risk requests are routed, or how the numbers hold
on a larger set.

## What Changes

- **Factual escalation policy.** Per-task policy: unsure factual answers skip tier 2 and
  escalate straight to tier 3, with a minimum budget that leaves room for that attempt,
  and the escalated attempt first runs a web lookup (Wikipedia without a Tavily key).
- **Analyzer.** Questions with a question word after the first word ("mayor of which
  city?") are factual, so the factual policy reaches them (12 of 30 trivia test items were
  labelled chat). Risk topic words flag only requests for personal advice; explicit
  high-stakes phrases still flag on their own.
- **Grader fix.** Exact-match aliases also match without a trailing parenthetical
  ("White (Colour)" accepts "White"), and markdown emphasis around the answer is ignored.
- **Evaluation additions.**
  - Ablation and threshold variants of NeuroRoute in one run (`--variants`, `--thresholds`).
  - Reports gain a perfect-router (oracle) row, confidence buckets and accuracy/latency
    by difficulty.
  - A risk-flag evaluation over hand-written high-risk and look-alike items.
  - A semantic-cache evaluation over paraphrase and near-miss pairs.
  - A large held-out set (1,000+ GSM8K, TriviaQA and MBPP items) and a hard factual set
    (SimpleQA).
- **Docs and frontend** report the new results.

## Capabilities

### Modified Capabilities
- `query-analysis`: embedded question words; risk needs a request for personal advice.
- `execution-planning`: per-task escalation policy and minimum budget.
- `escalation`: tiers skipped per task; lookup before an escalated attempt.
- `benchmark-evaluation`: variants, oracle, calibration, difficulty, risk and cache evaluations, alias fix.
- `benchmark-datasets`: large and hard datasets.

## Impact

- Code: planner policy and policy file, ladder, benchmark checkers, systems, metrics,
  run_eval, plots, new evaluation scripts and dataset builders, web Characteristics.
- Paid runs, about $9.5 in total: the 112-item test split for the factual fix, 9 variants,
  risk and cache evaluations, a 100-item hard set and a ~1,060-item large set.
