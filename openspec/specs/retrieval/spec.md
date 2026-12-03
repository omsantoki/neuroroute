# retrieval Specification

## Purpose
Grounds answers in a document corpus so that documentation questions can be answered by cheaper models and the grounding can be checked.

## Requirements

### Requirement: Corpus ingestion
An ingest command SHALL split Markdown documents into chunks, embed them with the configured embedding model and store them with their source in a vector collection. Re-running the ingest MUST replace the previous contents of the collection rather than duplicating them.

#### Scenario: Ingest twice
- **WHEN** the same corpus is ingested twice
- **THEN** the collection holds each chunk once

### Requirement: Retrieval node
For queries whose profile needs retrieval, the attempt graph SHALL include a retrieval node that returns the top-k chunks with similarity scores. The model sample nodes MUST receive the retrieved excerpts as context, and the best score MUST be available to confidence scoring. If the vector store is unreachable, the node MUST fail without failing the query.

#### Scenario: Documentation question
- **WHEN** a query asks what the documentation says about a topic
- **THEN** the samples receive numbered excerpts and the retrieval node reports the top score

#### Scenario: Vector store down
- **WHEN** the vector store cannot be reached
- **THEN** the retrieval node records an error and the samples answer without excerpts

### Requirement: Corpus is loaded on first start
On `docker compose up`, a one-shot service SHALL check the retrieval collection and, when it is missing or empty, download the pinned documentation pages (if not present) and ingest them. Any failure MUST be reported and MUST NOT prevent the API from starting. A collection that already has points MUST be left unchanged.

#### Scenario: Fresh install
- **WHEN** the stack starts with an empty Qdrant volume
- **THEN** the documentation corpus is ingested before the API starts

#### Scenario: No network
- **WHEN** the download fails
- **THEN** the failure is printed and the API still starts without retrieval
