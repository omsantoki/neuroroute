## ADDED Requirements

### Requirement: Trained router ships with the repository
The repository SHALL include the trained router model at `models/router.pkl`, so a fresh clone routes with it. Candidate models written by retraining MUST stay out of version control.

#### Scenario: Fresh clone
- **WHEN** the repository is cloned and the stack started without training
- **THEN** routes from the API include the `router` node
