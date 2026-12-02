# multimodal-input Specification

## Purpose
Lets users send images and audio with a query by turning them into text first, so the same text router handles every modality.

## Requirements

### Requirement: Attachments become text before routing
Image attachments SHALL be described by the configured vision model with the user's question in mind, and audio attachments SHALL be transcribed locally. The resulting text MUST be appended to the query, the combined text MUST be analyzed again, and the conversion steps MUST appear as nodes in the route with their cost and latency.

#### Scenario: Image with a question
- **WHEN** a query arrives with a PNG attachment
- **THEN** a vision node runs first, its description is added to the query, and the answer is routed from the combined text

#### Scenario: Unsupported attachment
- **WHEN** an attachment type is neither image nor audio
- **THEN** it is ignored with a note in the result and the query is still answered
