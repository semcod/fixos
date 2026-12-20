# Ticket 231: Calibrate commit pressure critical alert under heuristic overcommit

- **ID**: ticket-231
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION
- **Created**: 2026-12-17

## Goal and scope

SESSION_EXECUTION_AUTHORIZATION: user requested implementing Planfile PLF-21849
on 2026-12-17.

`fixos quick` reported commit pressure 226% as critical while
`vm.overcommit_memory=0`, PSI memory full avg10 was ~0.18 and available RAM was
~38 GiB; URTLog therefore records recurring `FIXOS_COMMIT_CRITICAL` and
`HOSTGUARD_MEMORY_PRESSURE` failures. Read `vm.overcommit_memory` and treat the
commit ratio as critical only under strict overcommit (mode=2, or unknown
mode) or when PSI/available memory confirms real pressure.

## Acceptance criteria

- [x] AC-01: Commit pressure under heuristic overcommit (mode=0/1) and without PSI/RAM pressure is a warning, not critical.
- [x] AC-02: Strict overcommit (mode=2) or confirmed PSI/RAM pressure keeps the commit alert critical; `_read_commit` reports the overcommit mode.
- [x] AC-03: Unit tests cover all paths and the full suite plus governance gate pass.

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
