# service-health Specification

## Purpose
Gives operators and container orchestration a cheap way to check that the NeuroRoute API process is up and which model tiers it is configured with.

## Requirements

### Requirement: Health endpoint
The API SHALL expose `GET /health` that returns HTTP 200 with a JSON body containing `status: "ok"`, the service version, and the configured model id for each tier, without calling any external model provider.

#### Scenario: Service running
- **WHEN** a client sends `GET /health`
- **THEN** the response is 200 with `status` equal to `ok` and a `models` object listing the tier ids

#### Scenario: No secrets in health output
- **WHEN** a client sends `GET /health`
- **THEN** the response body does not contain any API key value
