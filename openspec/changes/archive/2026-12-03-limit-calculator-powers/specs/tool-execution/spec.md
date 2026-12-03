## MODIFIED Requirements

### Requirement: Calculator
The calculator SHALL evaluate arithmetic expressions, percentages ("x% of y") and single-variable equations found in a query with exact symbolic math, and its result MUST be given to the model samples as context. When a query contains two or more separate arithmetic expressions, such as a comparison, the calculator MUST return no result, because no single value answers it. Before evaluating, the calculator MUST estimate the size of every power and return no result when one would exceed 10,000 digits or when a power of a variable exceeds degree 100, so that no input can keep it busy.

#### Scenario: Percentage
- **WHEN** the query is "calculate 15% of 240"
- **THEN** the calculator result is 36

#### Scenario: Equation
- **WHEN** the query asks to solve x^2 - 5x + 6 = 0
- **THEN** the calculator returns the solutions 2 and 3

#### Scenario: Comparison of two expressions
- **WHEN** the query is "Which is larger, 2^10 or 10^3?"
- **THEN** the calculator returns no result

#### Scenario: Oversized power
- **WHEN** the query is "What is 9^9^9?" or an answer contains "9^9^9 = 1"
- **THEN** the calculator and the math check return within a second without a value
