# openai-compatible-api Specification

## Purpose
TBD - created by archiving change add-cache-and-integrations. Update Purpose after archive.

## Requirements

### Requirement: Chat completions endpoint
The API SHALL expose `POST /v1/chat/completions` accepting the OpenAI chat completions body and returning a `chat.completion` object whose single choice holds the routed answer, with `usage` summed from the model nodes and a `neuroroute` field holding the query id, cost, confidence, escalations, path and cache flag. The `model` field MUST select the mode: `neuroroute-cheap`, `neuroroute-balanced` and `neuroroute-best` pick that mode, and any other name means balanced. Sampling options such as `temperature` and `max_tokens` MUST be accepted and ignored.

#### Scenario: Official client
- **WHEN** an OpenAI SDK client with its base URL set to the gateway calls `chat.completions.create(model="neuroroute-cheap", messages=[{"role": "user", "content": "Hi"}])`
- **THEN** it receives a valid completion whose content is the routed answer, routed in cheap mode

#### Scenario: Conversation history
- **WHEN** the messages contain earlier user and assistant turns
- **THEN** the routed query starts with the last user message, followed by the earlier turns as context, and is profiled like the last user message alone

### Requirement: Streaming and errors in OpenAI format
When `stream` is true, the endpoint SHALL return the routed answer as server-sent events in the `chat.completion.chunk` format, ending with `data: [DONE]`. Unsupported requests (`n` above 1, `tools`, remote image URLs, no user message) MUST return 400, and routing failures the matching status, all with an OpenAI-style `{"error": {"message", "type", "code"}}` body. `Cache-Control: no-cache` MUST skip the cache.

#### Scenario: Streaming client
- **WHEN** a client sends `stream: true`
- **THEN** the response is `text/event-stream` with a role chunk, a content chunk with the answer, a chunk with `finish_reason` "stop" and `[DONE]`

#### Scenario: Image as data URL
- **WHEN** a user message has an `image_url` part with a `data:image/png;base64,...` URL
- **THEN** the image is routed as an attachment

### Requirement: Model list
The API SHALL expose `GET /v1/models` listing `neuroroute`, `neuroroute-cheap`, `neuroroute-balanced` and `neuroroute-best` in the OpenAI list format.

#### Scenario: Client lists models
- **WHEN** a client calls `GET /v1/models`
- **THEN** the four model names are returned
