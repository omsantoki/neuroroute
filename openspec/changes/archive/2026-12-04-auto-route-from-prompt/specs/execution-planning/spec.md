## MODIFIED Requirements

### Requirement: Policy table drives tier selection
The planner SHALL read a policy file that defines, per routing mode (cheap, balanced, best), a confidence threshold, a tier offset and a highest allowed tier, and an ordered list of rules that match on difficulty range and task type to a starting tier. The first matching rule MUST win. When the profile carries a learned tier suggestion, it MUST replace the rule tier, unless the policy's `start_from_difficulty` is on; then the rule tier is the lowest base tier and the suggestion can only raise it. The resulting starting tier MUST be the base tier plus the mode offset, clamped between 1 and the mode's highest tier.

#### Scenario: Easy query in balanced mode
- **WHEN** a profile with difficulty 1 is planned in balanced mode
- **THEN** the plan starts at tier 1

#### Scenario: Best mode shifts up
- **WHEN** a profile with difficulty 1 is planned in best mode
- **THEN** the plan starts at tier 2

#### Scenario: Cheap mode caps the tier
- **WHEN** a profile with difficulty 5 is planned in cheap mode
- **THEN** the plan never goes above the cheap mode's highest tier

#### Scenario: Invalid policy file
- **WHEN** the policy file references a tier that is not defined
- **THEN** loading the policy fails with a validation error

#### Scenario: Difficulty floor
- **WHEN** `start_from_difficulty` is on and a difficulty-4 math profile with a learned suggestion of tier 1 is planned in balanced mode
- **THEN** the plan starts at the rule tier 3

#### Scenario: Learned suggestion raises the start
- **WHEN** `start_from_difficulty` is on and a difficulty-1 profile with a learned suggestion of tier 2 is planned in balanced mode
- **THEN** the plan starts at tier 2
