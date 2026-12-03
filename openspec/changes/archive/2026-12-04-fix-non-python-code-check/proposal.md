## Why

Code questions that ask for another language always end with confidence 0.20. With no
`assert` tests in the query, the code check compiles the answer with Python's
`compile()`; C++, Java or JavaScript never compile as Python, so the blocking check
fails, confidence is capped at 0.20 and the ladder escalates to the top tier for
nothing. Seen live: two LeetCode questions asked "give in c++" both went to tier 2
or 3 and still ended at 0.20.

## What Changes

- The code check only compile-checks or runs Python. Code in another language (from
  the fence tag, a language named in the query, or unmistakable syntax) gets "not
  applicable", so confidence comes from agreement, format and the verifier.

## Capabilities

### New Capabilities

### Modified Capabilities
- `confidence-scoring`: hard code checks apply to Python code only.

## Impact

`neuroroute/confidence/hard_checks.py` and its tests. Python answers are checked as
before; the benchmark's code items are all Python.
