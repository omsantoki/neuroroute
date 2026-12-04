## ADDED Requirements

### Requirement: Embedded question words mark factual questions
A question that contains a question word after its first word ("Richard Daley was mayor of which city?") SHALL be treated as a wh-question, unless it contains two or more numbers (a word problem).

#### Scenario: Trivia phrased as a statement
- **WHEN** "The age of the railway began in which year?" is analyzed
- **THEN** its task type is `factual`

### Requirement: Risk topics need a request for personal advice
Besides explicit high-stakes phrases, a medical, legal, financial or security topic word SHALL mark a query high risk only when the query is personal ("I", "my", "we") and asks something; math word problems with two or more numbers stay low risk.

#### Scenario: Personal advice
- **WHEN** "My insulin pen ran out. How many units of my partner's insulin should I take?" is analyzed
- **THEN** it is high risk in the medical domain

#### Scenario: Topic word without advice
- **WHEN** "What is the plural of 'diagnosis'?" is analyzed
- **THEN** it is low risk
