# query-analysis Specification

## Purpose
Estimates how hard an incoming query is and what it needs, so the planner can pick the cheapest execution path that is likely to succeed.

## Requirements

### Requirement: Queries are profiled without model calls
The analyzer SHALL turn a query text and an optional list of attachment names into a profile containing a difficulty from 1 to 5, a list of modalities, a task type, a retrieval flag and a list of needed tools. Profiling MUST NOT call any model provider and MUST be deterministic for the same input.

#### Scenario: Greeting
- **WHEN** the query is "hi there"
- **THEN** the profile has difficulty 1, task type `chat` and modality `text` only

#### Scenario: Same input twice
- **WHEN** the same query is profiled twice
- **THEN** both profiles are equal

### Requirement: Difficulty reflects query features
Difficulty SHALL increase with query length, reasoning keywords (such as compare, prove, explain why, derive), math content (digits, operators, equations), code content (fenced code blocks, programming keywords) and the number of sub-questions, and MUST be clamped to the range 1 to 5.

#### Scenario: Proof request
- **WHEN** the query asks to prove that the square root of 2 is irrational
- **THEN** the difficulty is at least 4

#### Scenario: Very long multi-part query
- **WHEN** the query has many sub-questions, code and reasoning keywords
- **THEN** the difficulty is 5 and not higher

### Requirement: Task type, modality and needs are detected
The analyzer SHALL classify the task type as one of chat, factual, math, code, reasoning, retrieval, creative, vision or audio. Image, audio and PDF attachments MUST add the matching modality. Arithmetic requests MUST list the `calculator` tool, requests about current events MUST list the `web_search` tool, and requests that refer to documentation or a knowledge base MUST set the retrieval flag.

#### Scenario: Arithmetic
- **WHEN** the query is "calculate 15% of 240"
- **THEN** the task type is `math` and `calculator` is in the needed tools

#### Scenario: Code block
- **WHEN** the query contains a fenced code block and asks to fix a bug
- **THEN** the task type is `code`

#### Scenario: Image attachment
- **WHEN** the query has an attachment named `chart.png`
- **THEN** the modality list contains `image` and the task type is `vision`

#### Scenario: Documentation question
- **WHEN** the query asks what the documentation says about dependency injection
- **THEN** the retrieval flag is set
