## ADDED Requirements

### Requirement: Risk level
The analyzer SHALL set `risk` to `high` and list the matching domains in `risk_domains` when a query asks about a high-stakes domain (medical, legal, financial, security) and is not a math problem, and `low` otherwise, without any model call and without changing the learned router's feature vector.

#### Scenario: Medical dosage question
- **WHEN** the query is "What is the maximum safe dose of ibuprofen per day?"
- **THEN** the profile has `risk` `high` and `risk_domains` containing `medical`

#### Scenario: Money word problem
- **WHEN** the query is a math word problem about a loan's interest
- **THEN** the profile has `risk` `low`
