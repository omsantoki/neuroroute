## ADDED Requirements

### Requirement: Embedding contract
The adapter layer SHALL provide an asynchronous embedding call for the configured embedding model that takes a list of texts and returns one vector per text, the token count and the latency, bounded by the adapter timeout. When no embedding model is configured the registry MUST report that embeddings are unavailable instead of failing at startup.

#### Scenario: Embed two texts
- **WHEN** two texts are embedded
- **THEN** two vectors of equal length and a token count are returned

#### Scenario: No embedding model
- **WHEN** `EMBEDDING_MODEL` is empty
- **THEN** the registry returns no embedder and the service still starts
