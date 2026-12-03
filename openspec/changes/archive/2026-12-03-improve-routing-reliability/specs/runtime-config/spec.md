## ADDED Requirements

### Requirement: Containerised API uses the trained router
The API container SHALL read the learned router model from the host's `models/` folder, so the Docker stack routes with the same model as host-side runs. Without a trained model it MUST fall back to the policy rules.

#### Scenario: Model trained on the host
- **WHEN** `models/router.pkl` exists and the stack is started
- **THEN** routes from the API include the `router` node
