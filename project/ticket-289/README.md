# Ticket 289: fixos: align auto and --free-gb disk free-space target with hostguard 5% floor (PLF-44919)

- **ID**: ticket-289
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2027-01-02

## Goal and scope

Align the default free-space target of `fixos auto` (`fixos/cli/fix_cmd.py`) and
`fixos cleanup --free-gb` (`fixos/cli/_cleanup_free_target.py`,
`fixos/cli/cleanup_cmd.py`) with the hostguard 5% storage floor
(`100 - DISK_USAGE_CRITICAL = 5%`, minimum `DEFAULT_FREE_TARGET_GB = 10.0` GiB,
no 50 GB upper cap). Tracked by Planfile `PLF-44919` / `semcod/fixos#380`.

## Acceptance criteria

- [x] AC-01: Default free-space target in `fixos auto` and `fixos cleanup --free-gb` aligns with the 5% disk floor rather than capping at 50 GB or 10 GB on 2 TB disks.
- [x] AC-02: `fixos auto` does not skip with 0 actions while emitting a `>=95%` full disk warning when free space is at or below the 5% floor.
- [x] AC-03: Targeted pytest suite, `./project/governance-check.sh`, and `wellman check` pass.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.

<!-- ticket-radar:start -->
## Ticket Radar

Initial planned-scope estimate; advisory only, not execution or merge approval.

| Measure | Initial assessment |
| --- | --- |
| Impact score | 56/100 |
| Complexity | M |
| Estimated effort | 57 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
