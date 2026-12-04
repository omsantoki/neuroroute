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

### Requirement: Learned tier suggestion
When a trained router model is available, the analyzer SHALL predict the cheapest sufficient tier from the query embedding and heuristic features. If the prediction and the heuristic policy tier agree, that tier MUST be used; if they disagree, a cheap LLM call MUST choose between them. When the suggestion may only raise the heuristic tier (the policy's `start_from_difficulty`), a prediction at or below the heuristic tier MUST return the heuristic tier with source `heuristic` and no LLM call. Without a model file, the analyzer MUST behave as before. The profile MUST record which source decided.

#### Scenario: Agreement
- **WHEN** the classifier and the heuristic rules both suggest tier 1
- **THEN** no LLM call is made and the profile source is `learned`

#### Scenario: Disagreement
- **WHEN** the classifier suggests tier 1 and the heuristic rules suggest tier 3
- **THEN** an LLM call picks the tier and the profile source is `llm`

#### Scenario: Lower prediction under the difficulty floor
- **WHEN** suggestions may only raise the heuristic tier, the classifier suggests tier 1 and the heuristic rules suggest tier 3
- **THEN** no LLM call is made, the tier is 3 and the profile source is `heuristic`

#### Scenario: No model file
- **WHEN** no trained router file exists
- **THEN** the profile source is `heuristic` and routing uses the policy rules

### Requirement: Router training
A training command SHALL label each train-split benchmark item with the cheapest tier whose fixed baseline answered correctly, train a logistic regression on query embeddings plus heuristic features, and save the model with its feature description and training metadata.

#### Scenario: Train
- **WHEN** the training command runs on a results file
- **THEN** a model file is written and the held-out accuracy is reported

### Requirement: Risk level
The analyzer SHALL set `risk` to `high` and list the matching domains in `risk_domains` when a query asks about a high-stakes domain (medical, legal, financial, security) and is not a math problem, and `low` otherwise, without any model call and without changing the learned router's feature vector.

#### Scenario: Medical dosage question
- **WHEN** the query is "What is the maximum safe dose of ibuprofen per day?"
- **THEN** the profile has `risk` `high` and `risk_domains` containing `medical`

#### Scenario: Money word problem
- **WHEN** the query is a math word problem about a loan's interest
- **THEN** the profile has `risk` `low`

### Requirement: Embedded question words mark factual questions
A question that contains a question word after its first word ("Richard Daley was mayor of which city?") SHALL be treated as a wh-question, unless it contains two or more numbers (a word problem).

#### Scenario: Trivia phrased as a statement
- **WHEN** "The age of the railway began in which year?" is analyzed
- **THEN** its task type is `factual`

### Requirement: Risk topics need a request for personal advice
Besides explicit high-stakes phrases, a medical, legal, financial or security topic word SHALL mark a query high risk only when the query is personal ("I", "my", "we") and asks something; math word problems with two or more numbers stay low risk.

#### Scenario: Personal advice
- **WHEN** "My insulin pen ran out. How many units of my partner's insulin should I take?" is analyzed
- **THEN** it is high risk in the medical domain

#### Scenario: Topic word without advice
- **WHEN** "What is the plural of 'diagnosis'?" is analyzed
- **THEN** it is low risk

### Requirement: Unmatched prompts are marked
The analyzer SHALL mark a profile as unmatched when its task type is chat only because no other task type matched, that is, when the query is not a greeting. Greetings and every other task type MUST NOT be marked unmatched.

#### Scenario: Instruction with no keyword
- **WHEN** "Design a multi-region distributed rate limiter with exactly-once semantics" is analyzed
- **THEN** the task type is chat and the profile is unmatched

#### Scenario: Greeting
- **WHEN** "Hi there!" is analyzed
- **THEN** the task type is chat and the profile is not unmatched
