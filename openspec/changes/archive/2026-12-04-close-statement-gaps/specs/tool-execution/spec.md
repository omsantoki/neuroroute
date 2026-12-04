## ADDED Requirements

### Requirement: Key-free web lookup
When no Tavily key is set and `WEB_SEARCH_FALLBACK` is on, the web search tool SHALL query Wikipedia's public search API and return the top pages' titles, URLs and intro text, sending only the query text and a generic user agent; failures SHALL leave the query answerable without the tool's context.

#### Scenario: No Tavily key
- **WHEN** a query needs web search and `TAVILY_API_KEY` is unset
- **THEN** a `web_search` tool node runs with provider `wikipedia` and its results are given to the samples

#### Scenario: Tavily key set
- **WHEN** `TAVILY_API_KEY` is set
- **THEN** Tavily is used instead of Wikipedia
