## ADDED Requirements

### Requirement: Upload endpoint
The API SHALL expose `POST /route/upload` accepting a multipart form with `query`, optional `mode` and one or more files, and MUST return the same route result as `POST /route`, including the conversion nodes. Files larger than the configured limit MUST be rejected with HTTP 413.

#### Scenario: Image upload
- **WHEN** a client uploads a PNG with a question
- **THEN** the response is 200 and the path starts with a vision node

#### Scenario: File too large
- **WHEN** a client uploads a file above the limit
- **THEN** the response is 413
