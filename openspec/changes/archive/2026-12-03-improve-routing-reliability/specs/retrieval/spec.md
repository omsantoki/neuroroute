## ADDED Requirements

### Requirement: Corpus is loaded on first start
On `docker compose up`, a one-shot service SHALL check the retrieval collection and, when it is missing or empty, download the pinned documentation pages (if not present) and ingest them. Any failure MUST be reported and MUST NOT prevent the API from starting. A collection that already has points MUST be left unchanged.

#### Scenario: Fresh install
- **WHEN** the stack starts with an empty Qdrant volume
- **THEN** the documentation corpus is ingested before the API starts

#### Scenario: No network
- **WHEN** the download fails
- **THEN** the failure is printed and the API still starts without retrieval
