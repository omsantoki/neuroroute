## ADDED Requirements

### Requirement: Proxy forwards the client address
The web container's `/api/` proxy SHALL append the client address to `X-Forwarded-For`, so the gateway can rate limit browser users per client.

#### Scenario: Browser route
- **WHEN** a browser sends a route through the web frontend
- **THEN** the API sees the browser's address in `X-Forwarded-For`
