# model-adapters Specification

## Purpose
Provides one asynchronous contract for calling language model providers so the executor can run any tier without provider-specific code, with bounded latency and visible token usage.

## Requirements

### Requirement: Uniform async completion contract
Every provider adapter SHALL expose an asynchronous completion call that accepts chat messages and generation options and returns the generated text, the model id, input tokens, output tokens and latency in milliseconds.

#### Scenario: Successful completion
- **WHEN** an adapter completes a prompt and the provider responds
- **THEN** the result contains non-empty text, the model id, token counts greater than or equal to zero and a latency value

### Requirement: Calls are bounded by a timeout
Each provider call SHALL be bounded by a configurable timeout. A call that exceeds it MUST be treated as a failed attempt.

#### Scenario: Provider hangs
- **WHEN** the provider does not answer within the timeout and no retries remain
- **THEN** the adapter raises an adapter error that identifies a timeout

### Requirement: Transient failures are retried with backoff
Adapters SHALL retry transient failures (timeouts, rate limits, server errors, connection errors) up to a configurable number of attempts with exponentially increasing delay. Non-transient errors such as invalid requests or authentication failures MUST NOT be retried.

#### Scenario: Transient failure then success
- **WHEN** the first call fails with a rate-limit error and the second succeeds
- **THEN** the adapter returns the second result and reports that two attempts were made

#### Scenario: Retries exhausted
- **WHEN** every attempt fails with a transient error
- **THEN** the adapter raises an adapter error after the configured number of attempts

#### Scenario: Non-transient failure
- **WHEN** the provider rejects the request as invalid
- **THEN** the adapter raises immediately without retrying

### Requirement: Token usage is always reported
When the provider reports token usage the adapter SHALL return it. When the provider does not, the adapter MUST estimate token counts locally from the prompt and the output.

#### Scenario: Provider omits usage
- **WHEN** a provider response has no usage data
- **THEN** the result contains locally estimated input and output token counts greater than zero

### Requirement: Optional providers are skipped when not configured
The adapter registry SHALL create adapters only for providers whose credentials or URL are configured. OpenAI MUST always be available. Requesting an unconfigured provider MUST fail with a clear error.

#### Scenario: Groq not configured
- **WHEN** `GROQ_API_KEY` is empty and a `groq:` model is requested
- **THEN** the registry raises an error stating that the groq provider is not configured

### Requirement: Embedding contract
The adapter layer SHALL provide an asynchronous embedding call for the configured embedding model that takes a list of texts and returns one vector per text, the token count and the latency, bounded by the adapter timeout. When no embedding model is configured the registry MUST report that embeddings are unavailable instead of failing at startup.

#### Scenario: Embed two texts
- **WHEN** two texts are embedded
- **THEN** two vectors of equal length and a token count are returned

#### Scenario: No embedding model
- **WHEN** `EMBEDDING_MODEL` is empty
- **THEN** the registry returns no embedder and the service still starts
