## ADDED Requirements

### Requirement: Code checks apply to Python only
The code hard check SHALL determine the answer's language from the code fence tag, a language named in the query, or syntax that cannot be Python. Only Python code MUST be run against the query's asserts or compile-checked; code in any other language MUST report the check as not applicable, so it neither passes nor caps the confidence.

#### Scenario: C++ answer
- **WHEN** the query says "give in c++" and the answer is a fenced `cpp` block with no Python asserts in the query
- **THEN** the code check is not applicable and the confidence is not capped at 0.20

#### Scenario: Python answer
- **WHEN** the answer is a fenced `python` block that fails to compile
- **THEN** the code check fails as before
