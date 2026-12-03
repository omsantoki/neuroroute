# mcp-server Specification

## Purpose
TBD - created by archiving change add-cache-and-integrations. Update Purpose after archive.

## Requirements

### Requirement: MCP route tool
An optional MCP server SHALL expose a `route_query` tool over streamable HTTP that takes a query and a mode, routes it through the NeuroRoute API and returns the answer with its cost, confidence, escalations, path and cache flag. It MUST need no model keys and MUST report an API failure as a tool error rather than crash.

#### Scenario: MCP host calls the tool
- **WHEN** an MCP client calls `route_query` with query "What is 2+2?" and mode "cheap"
- **THEN** the result contains the routed answer and its cost

#### Scenario: API down
- **WHEN** the NeuroRoute API is unreachable
- **THEN** the tool call returns an error result naming the API address
