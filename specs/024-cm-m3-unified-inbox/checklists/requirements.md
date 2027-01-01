# Specification Quality Checklist: CM-M3 — The unified inbox

**Purpose**: Validate specification completeness and quality before proceeding to planning
**Created**: 2026-12-31
**Feature**: [spec.md](../spec.md)

## Content Quality

- [x] No implementation details (languages, frameworks, APIs). *Deliberate exception, as in specs 014–023:* the spec names the revision, permissions and the clauses it amends, because the operator approves at that level.
- [x] Focused on user value and business needs
- [x] Written for non-technical stakeholders (the operator)
- [x] All mandatory sections completed

## Requirement Completeness

- [x] No open decision remains. *The operator approved the seven points on 2026-12-31.*
- [x] Requirements are testable and unambiguous
- [x] Success criteria are measurable
- [x] Success criteria are technology-agnostic, within the exception above
- [x] All acceptance scenarios are defined
- [x] Edge cases are identified
- [x] Scope is clearly bounded
- [x] Dependencies and assumptions identified

## Feature Readiness

- [x] All functional requirements have clear acceptance criteria
- [x] User scenarios cover primary flows
- [x] Feature meets measurable outcomes defined in Success Criteria
- [x] No implementation details leak into specification, within the exception above

## The plan's items

| Item | Requirements |
|---|---|
| E1 | FR-1602…FR-1616, FR-1623…FR-1632, FR-1641, FR-1642. Accounts and templates exist since CM-M2 |
| E2 | FR-1650 |
| E3 | FR-1610, FR-1652, FR-1653, SC-1613 |
| E4 | FR-1607, FR-1608 |
| E5 | FR-1614, FR-1655 |
| E6 | FR-1652; another form (research F169) |
| E7 | FR-1649, SC-1603, SC-1611 |
| E8 | FR-1636…FR-1639 |
| E9 | FR-1643…FR-1645 |
| "What CM-M3 finds in CM-M2" | FR-1613, FR-1628…FR-1630, FR-1632…FR-1634, FR-1643, FR-1616, EC-12, FR-1653 |
| A1…A8 | SC-1603, SC-1611, SC-1611, SC-1608, SC-1601, SC-1603, SC-1604, SC-1607 |
| Not in the plan | FR-1630 and FR-1631 (approval 4), FR-1609 (5), FR-1634 (3), FR-1620 (research F168) |
