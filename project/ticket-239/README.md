# Ticket 239: Keep diagnosis menu choices for emoji-prefixed headings

- **ID**: ticket-239
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-12-19

## Goal and scope

A heading such as `🔴 **Problem 1: Disk pressure**` gave an empty diagnosis
menu, while the same heading without the emoji gave a choice (issue #303).
The heading parser now removes a leading severity marker and uses it as the
severity. Remediation parsing and validation do not change.

The change was written in ticket-238 by the coding agent and was never
published. It continues here with the owner's approval.

## Acceptance criteria

- [x] AC-01: Headings with a known emoji give numbered, selectable choices.
- [x] AC-02: Plain headings, deduplication and severity keep their tests.
- [x] AC-03: Prose stays a diagnostic choice and never becomes a remediation action.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 52/100 |
| Complexity | M |
| Estimated effort | 51 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
