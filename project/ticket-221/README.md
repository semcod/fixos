# Ticket 221: Add privileged syslog/snap/journal cleanup tiers and Planfile 503 recovery plugin

- **ID**: ticket-221
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-13

## Goal and scope

Automate the manual host disk-reclamation and autonomy recovery operations inside `fixos`:
- Non-interactive `sudo -n` support in `_cleanup_snap_old`, `snap set system refresh.retain=2`, rotated `/var/log/syslog.<N>*` cleanup (`--syslog`), and privileged `--free-gb` ladder fallback (`journal-vacuum`, `snap-old`, `syslog-rotations`) when `--privileged` or `--yes` with passwordless `sudo -n` is active.
- Builtin `autonomy` diagnostic plugin detecting Planfile `/tickets/discovery` `503 (ticket_index_stale)` stalls and surfacing bounded `docker restart --time 30 <container>` recovery in `fixos quickfix` (plus `--yes`).

## Acceptance criteria

- [x] AC-01: `--snap-old --yes`, `--syslog`, and `--free-gb --yes`/`--privileged` execute `sudo -n` cleanup tiers without failing on missing `$` variables or TTY prompts while keeping the 7-tier default behavior when neither `--yes` nor `--privileged` is given.
- [x] AC-02: `syslog` cleanup removes only rotated `syslog.<N>*` files and never active `/var/log/syslog`.
- [x] AC-03: Builtin `autonomy` plugin detects Planfile `/tickets/discovery` 503 (`ticket_index_stale`), resolves the publishing container cleanly, provides `docker restart --time 30 <container>` for `fixos quickfix`, fails open when Planfile is healthy or unreachable, and is registered in `PluginRegistry` and `poa_registry`.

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
| Estimated effort | 81 min |
| Planning budget | 30 min |
| Split recommended | yes |

Diagnostics: RADAR-ACCEPTANCE-MISSING, RADAR-BUDGET-EXCEEDED.
<!-- ticket-radar:end -->
