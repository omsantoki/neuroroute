# benchmark-datasets Specification

## Purpose
Provides a reproducible, mixed set of benchmark queries with known answers, so every system is measured on the same realistic workload.

## Requirements

### Requirement: Mixed benchmark dataset
The dataset builder SHALL produce a JSONL file of about 250 items, each with a unique `id`, the `query` text, a `category`, the `expected` answer data and the `checker` to use. The mix MUST contain roughly 40% easy chat and factual items, a math subset from GSM8K, a code subset from MBPP with its test cases, about 30 questions over the documentation corpus, and image/audio placeholder items.

#### Scenario: Build the dataset
- **WHEN** the builder runs with network access
- **THEN** the JSONL file is written with about 250 items, unique ids and every category represented

#### Scenario: Deterministic selection
- **WHEN** the builder runs twice with the same seed
- **THEN** both runs select the same items in the same order

### Requirement: Pinned sources and raw files kept out of git
Public data SHALL be downloaded from pinned dataset splits and a pinned documentation version, cached under a gitignored raw-data directory, and reused when already present.

#### Scenario: Cached download
- **WHEN** the builder runs a second time
- **THEN** it reads the cached raw files instead of downloading again

### Requirement: Placeholder items are marked
Image and audio items SHALL carry a placeholder flag until multimodal input is supported, and evaluation MUST skip them and report them as skipped rather than as failures.

#### Scenario: Placeholder item
- **WHEN** the evaluation reaches a placeholder item
- **THEN** it is counted as skipped and excluded from accuracy

### Requirement: Large held-out dataset
A builder SHALL write a large dataset of GSM8K, TriviaQA and MBPP items that excludes every item of the mixed dataset, with all items in the test split.

#### Scenario: No overlap
- **WHEN** the large dataset is built
- **THEN** none of its ids appear in `mixed.jsonl`

### Requirement: Hard factual dataset
A builder SHALL write a SimpleQA sample graded by the LLM judge against the reference answer.

#### Scenario: Judge item
- **WHEN** a SimpleQA row is converted
- **THEN** the item uses the `judge` checker with the dataset answer as its reference

### Requirement: Unmatched prompt dataset
The benchmark SHALL include a hand-written test set of prompts with no task keyword whose answers can be checked (numeric, or judged against a short reference). Every item MUST be analyzed as unmatched at difficulty 1.

#### Scenario: Analyzer agreement
- **WHEN** the unmatched dataset is analyzed
- **THEN** every item's profile is unmatched with difficulty 1
