# multimodal-input Specification

## Purpose
Lets users send images and audio with a query by turning them into text first, so the same text router handles every modality.

## Requirements

### Requirement: Attachments become text before routing
Image attachments SHALL be described by the configured vision model with the user's question in mind, audio attachments SHALL be transcribed locally, and PDF attachments SHALL have their text layer extracted locally without a model call. The resulting text MUST be appended to the query, the combined text MUST be analyzed again, and the conversion steps MUST appear as nodes in the route with their cost and latency.

#### Scenario: Image with a question
- **WHEN** a query arrives with a PNG attachment
- **THEN** a vision node runs first, its description is added to the query, and the answer is routed from the combined text

#### Scenario: PDF with a question
- **WHEN** a query arrives with a PDF that has a text layer
- **THEN** a `pdf_text` tool node runs at zero cost, the extracted text is added to the query and the profile modality includes `pdf`

#### Scenario: PDF without text
- **WHEN** a PDF has no extractable text
- **THEN** a note says so and the query is still answered

#### Scenario: Unsupported attachment
- **WHEN** an attachment type is neither image, audio nor PDF
- **THEN** it is ignored with a note in the result and the query is still answered
