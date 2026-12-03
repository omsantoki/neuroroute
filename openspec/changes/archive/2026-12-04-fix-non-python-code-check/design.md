## Context

`code_check` (`neuroroute/confidence/hard_checks.py`) takes the longest fenced block
(Python blocks preferred) or the whole answer, then runs the query's `assert` lines
against it in the sandbox, or, with no asserts, `compile()`s it as Python. A failure
is blocking and caps confidence at `hard_fail_cap` (0.20).

## Goals / Non-Goals

**Goals:** never fail a non-Python answer for not being Python; keep every Python
check exactly as it is.

**Non-Goals:** compiling or running other languages (no compilers in the image, and
the sandbox is Python-only).

## Decisions

**Decide the language before checking.** In order:
1. the fence tag: `python`/`py`/`python3` means Python; a known other tag (`cpp`,
   `c++`, `java`, `js`, `ts`, `go`, `rust`, `cs`, `kotlin`, `swift`, `ruby`, `php`,
   `sql`, `bash`, ...) means that language;
2. the query naming another language ("in c++", "using Java", "give in rust") and not
   Python;
3. syntax that cannot be Python (`#include`, `std::`, `public:`, `System.out`,
   `console.log`, `fn main`, `class X {`, a line that is just `}` or `};`).
Otherwise the code is treated as Python. Non-Python code returns `n/a` with the
language in the detail, which drops the check from the confidence.

**Offline check.** All code answers stored in the latest results file must still be
classified as Python, so benchmark scoring is unchanged.

## Risks / Trade-offs

- A non-Python answer gets no hard check. → Agreement and the verifier still score it;
  before, it was always capped, which was wrong.

## Impact / Blast radius

From `graphify explain "code_check"`: called by `run_hard_checks`; uses
`extract_code` and `run_python`.

Modify:
- `neuroroute/confidence/hard_checks.py`: language detection in `code_check`
- `tests/test_hard_checks.py`: C++/Java/JS answers are n/a; Python unchanged

Create: none.
