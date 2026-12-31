# Ticket 270: Run storage and memory analysis as URI flows

- **ID**: ticket-270
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-31

## Goal and scope

On 2026-12-31 `/tmp` ran out of inodes again. The cause was found by hand: measure
both limits, find the directories, check which processes use them, remove only
finished test runs, measure again. fixos had single tools but no such sequence.

- `fixos flow run storage` performs these steps as a URI flow over the existing registry.
- `fixos flow run memory` explains RAM and swap, including files kept in memory.

Interrupted pytest removals (`garbage-*`) in the `/tmp` scan are a separate ticket.

The owner requested this work in the session (2026-12-31).

## Acceptance criteria

- [x] AC-01: A flow can name only registered operations; a mutating step needs `--apply` and a confirmation.
- [x] AC-02: The flow names the cause and removes only unchanged, unused test leftovers.
- [x] AC-03: The existing tests pass.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 64/100 |
| Complexity | L |
| Estimated effort | 87 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
