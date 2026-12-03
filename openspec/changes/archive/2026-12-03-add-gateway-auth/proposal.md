## Why

Every endpoint that routes a query spends the operator's OpenAI key, and none of them
checks who is calling. That is fine on a laptop but not once port 8000 is reachable by
anyone else.

## What Changes

- Optional `GATEWAY_API_KEY`. When set, every endpoint except `/health` and the API
  docs requires `Authorization: Bearer <key>` (what OpenAI clients already send) or
  `X-API-Key: <key>`; anything else gets 401. When unset, the gateway stays open as now.
- The dashboard, the MCP server and the scripts that call the API send the key from
  the same environment variable; docker compose passes it to the dashboard and MCP
  containers.

## Capabilities

### New Capabilities
- `gateway-auth`: optional API key for the gateway and its clients.

### Modified Capabilities

## Impact

No change while `GATEWAY_API_KEY` is unset. With it set, callers that send no key get
401, including OpenAI clients configured with a different key.
