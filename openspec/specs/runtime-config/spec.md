# runtime-config Specification

## Purpose
Defines how the NeuroRoute gateway loads its configuration and secrets, which settings are required, and how model identifiers are expressed.

## Requirements

### Requirement: Settings are read from the environment
The system SHALL read configuration from process environment variables and from a `.env` file in the working directory, with environment variables taking precedence.

#### Scenario: Value present in environment
- **WHEN** `MAX_COST_PER_QUERY_USD` is set in the environment to `0.10`
- **THEN** the loaded settings report a per-query cost cap of 0.10 USD

### Requirement: Only the OpenAI key is required
The system SHALL start with only `OPENAI_API_KEY` set. `GROQ_API_KEY`, `GEMINI_API_KEY`, `OLLAMA_URL` and `TAVILY_API_KEY` MUST be optional. Infrastructure and budget settings MUST have defaults. Model settings have no built-in model names: they come from the environment only, and resolving an unset model MUST fail with an error naming the setting.

#### Scenario: Minimal configuration
- **WHEN** only `OPENAI_API_KEY` is set
- **THEN** settings load successfully and every optional provider is reported as disabled

#### Scenario: Unset model is resolved
- **WHEN** `MODEL_TIER3` is empty and the tier-3 model is resolved
- **THEN** resolution fails with an error naming `MODEL_TIER3`

#### Scenario: Missing OpenAI key
- **WHEN** `OPENAI_API_KEY` is not set or is empty
- **THEN** loading settings fails with a validation error that names `OPENAI_API_KEY`

### Requirement: Model identifiers use provider-prefixed form
Model settings (`MODEL_TIER1`, `MODEL_TIER2`, `MODEL_TIER3`, `MODEL_VERIFIER`, `MODEL_VISION`, `EMBEDDING_MODEL`) SHALL use the form `provider:model-id`. A value without a prefix MUST be treated as provider `openai`. Unknown providers MUST be rejected.

#### Scenario: Prefixed model id
- **WHEN** `MODEL_TIER1` is `groq:llama-3.1-8b-instant`
- **THEN** the tier-1 model resolves to provider `groq` and model id `llama-3.1-8b-instant`

#### Scenario: Unprefixed model id
- **WHEN** `MODEL_TIER2` is `gpt-5-mini`
- **THEN** the tier-2 model resolves to provider `openai` and model id `gpt-5-mini`

#### Scenario: Unknown provider
- **WHEN** a model setting is `acme:model-x`
- **THEN** resolving that model fails with an error naming the unknown provider

### Requirement: Secrets are never exposed
The system MUST NOT include secret values in string representations, logs or API responses.

#### Scenario: Settings printed
- **WHEN** the settings object is converted to a string
- **THEN** the output does not contain the value of any API key

### Requirement: Containerised API uses the trained router
The API container SHALL read the learned router model from the host's `models/` folder, so the Docker stack routes with the same model as host-side runs. Without a trained model it MUST fall back to the policy rules.

#### Scenario: Model trained on the host
- **WHEN** `models/router.pkl` exists and the stack is started
- **THEN** routes from the API include the `router` node

### Requirement: Trained router ships with the repository
The repository SHALL include the trained router model at `models/router.pkl`, so a fresh clone routes with it. Candidate models written by retraining MUST stay out of version control.

#### Scenario: Fresh clone
- **WHEN** the repository is cloned and the stack started without training
- **THEN** routes from the API include the `router` node
