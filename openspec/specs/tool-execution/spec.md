# tool-execution Specification

## Purpose
Gives the router exact tools for computation and execution, so cheap models can be checked against ground truth instead of trusted blindly.

## Requirements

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

### Requirement: Sandboxed code runner
The code runner SHALL execute Python in a separate process with a time limit, CPU and memory limits, an environment without secrets, and network access blocked, and report whether it succeeded with the last error line.

#### Scenario: Network attempt
- **WHEN** the executed code tries to open a network connection
- **THEN** the connection fails inside the sandbox

#### Scenario: Endless loop
- **WHEN** the code does not finish within the time limit
- **THEN** the process is stopped and a timeout is reported

### Requirement: Web search
When a query needs current information and a search key is configured, a web search node SHALL fetch result snippets and give them to the samples as context. Without a key the node MUST NOT be added.

#### Scenario: No search key
- **WHEN** the search key is empty and the query asks for the latest news
- **THEN** the attempt graph contains no web search node

### Requirement: Key-free web lookup
When no Tavily key is set and `WEB_SEARCH_FALLBACK` is on, the web search tool SHALL query Wikipedia's public search API and return the top pages' titles, URLs and intro text, sending only the query text and a generic user agent; failures SHALL leave the query answerable without the tool's context.

#### Scenario: No Tavily key
- **WHEN** a query needs web search and `TAVILY_API_KEY` is unset
- **THEN** a `web_search` tool node runs with provider `wikipedia` and its results are given to the samples

#### Scenario: Tavily key set
- **WHEN** `TAVILY_API_KEY` is set
- **THEN** Tavily is used instead of Wikipedia
