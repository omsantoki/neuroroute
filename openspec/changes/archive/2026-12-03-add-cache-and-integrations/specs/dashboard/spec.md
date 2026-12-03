## ADDED Requirements

### Requirement: Cache and feedback in the live view
The live view SHALL offer a "Use cache" option, show when an answer was served from the cache together with the original query id, and offer "Correct" and "Wrong" buttons that send feedback for the shown query. The telemetry table SHALL show whether each query was a cache hit.

#### Scenario: Marking an answer wrong
- **WHEN** the user clicks "Wrong" under a routed answer
- **THEN** feedback with `correct` false is posted for that query id and a confirmation is shown
