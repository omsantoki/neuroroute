# answer-checking Specification

## Purpose
Decides automatically whether a system's answer is correct, so accuracy can be measured over hundreds of mixed queries without manual grading.

## Requirements

### Requirement: Exact and alias match
The exact checker SHALL mark an answer correct when, after normalizing case, punctuation and whitespace, it equals the expected answer or contains any accepted alias as a whole phrase.

#### Scenario: Alias inside a sentence
- **WHEN** the expected aliases include "david seville" and the answer is "It was David Seville."
- **THEN** the answer is correct

### Requirement: Numeric tolerance
The numeric checker SHALL extract the answer's final number (an explicit final-answer line, otherwise the last number) and mark it correct when it is within the tolerance of the expected value. Thousands separators and currency signs MUST be ignored.

#### Scenario: Currency formatting
- **WHEN** the expected value is 1250 and the answer ends with "Final answer: $1,250"
- **THEN** the answer is correct

#### Scenario: Wrong number
- **WHEN** the expected value is 18 and the final answer is 16
- **THEN** the answer is incorrect

### Requirement: Code runs tests
The code checker SHALL extract the code from the answer, run it together with the item's test assertions in a separate process with a time limit and no inherited secrets, and mark it correct only when every assertion passes.

#### Scenario: Passing code
- **WHEN** the answer contains a function that satisfies all asserts
- **THEN** the answer is correct

#### Scenario: Infinite loop
- **WHEN** the answer's code never terminates
- **THEN** the check stops at the time limit and the answer is incorrect

### Requirement: LLM judge
The judge checker SHALL ask the configured verifier model whether the answer is correct given the question and the reference answer or criteria, and MUST return a correct/incorrect verdict. Verdicts MUST be cached so re-running does not call the model again.

#### Scenario: Cached verdict
- **WHEN** the same question, reference and answer are judged twice
- **THEN** the second verdict comes from the cache without a model call
