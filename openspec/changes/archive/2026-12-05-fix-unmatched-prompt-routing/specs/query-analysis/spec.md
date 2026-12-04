## ADDED Requirements

### Requirement: Unmatched prompts are marked
The analyzer SHALL mark a profile as unmatched when its task type is chat only because no other task type matched, that is, when the query is not a greeting. Greetings and every other task type MUST NOT be marked unmatched.

#### Scenario: Instruction with no keyword
- **WHEN** "Design a multi-region distributed rate limiter with exactly-once semantics" is analyzed
- **THEN** the task type is chat and the profile is unmatched

#### Scenario: Greeting
- **WHEN** "Hi there!" is analyzed
- **THEN** the task type is chat and the profile is not unmatched
