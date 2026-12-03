## ADDED Requirements

### Requirement: Cache survives a stack restart
The Redis service SHALL store its data in a named volume with append-only persistence, so cached answers, including preloaded demo answers, are still served after the stack is stopped and started again. Entries MUST still expire after their TTL.

#### Scenario: Restart before a demo
- **WHEN** the demo run was loaded, the stack is stopped with `docker compose down` and started again
- **THEN** a demo query is served from the cache without loading the demo again
