# Ticket 276: Repair access and boot ordering with fixos fix auto

- **ID**: ticket-276
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-01

## Goal and scope

On 2027-01-01 the login screen failed in a loop. A local zRAM service was ordered
before `swap.target` with default dependencies. systemd broke that cycle by
dropping the early `/tmp` mount, and a user process then recreated
`/tmp/.X11-unix` with the wrong owner. `fixos fix auto` repairs the access rules
of semcod-fixaccess (the result) and the boot order (the cause).

## Acceptance criteria

- [x] AC-01: `fixos fix auto` runs only the repair rules and honours dry run.
- [x] AC-02: The boot cycle is found, repaired once with a copy of the old file,
  and left alone when the simulation does not confirm the repair.

## Authorization

`SESSION_EXECUTION_AUTHORIZATION`: on 2027-01-01 the owner asked to repair this
through `fixos fix auto`, deploy it and test it.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 60/100 |
| Complexity | L |
| Estimated effort | 63 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
