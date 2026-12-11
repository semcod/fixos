# Ticket 212: auto: explain target-met skips, list detected problems, non-interactive journal vacuum

- **ID**: ticket-212
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-11

## Goal and scope

Running `fixos auto` on the workstation (disk 97% full, 66.8 GB free) exposed
three defects:

1. **Silent no-op.** With the default `--free-gb 10` already met, the real run
   executed no stage (`steps_executed: []`), with no explanation. The dry run
   listed eight stages and `rm -rf` commands, so the preview promised work the
   real run never does. Both modes now print a notice and JSON reports
   `cleanup_skipped_reason: "target_met"`. Stage gating is unchanged.
2. **Problems hidden.** The report showed `Wykryte problemy: 12` and JSON only
   `problems_found: 12`. JSON now adds `problems` (titles). The text summary lists
   up to 10 titles and points to `--json` for the rest.
3. **Journal vacuum could hang.** Unattended runs called `sudo journalctl
   --vacuum-size=500M` without `-n`, so sudo could wait for a password for up to
   300 s. They did this even when the journal (392.6 MB) was already below the
   500 MB target. `--yes` now uses `sudo -n` and skips a vacuum already within
   target.

## Acceptance criteria

- [x] AC-01: Target-met real and dry runs report the skip; a run below the target
  executes its stages with `cleanup_skipped_reason: null`.
- [x] AC-02: The summary lists problem titles (truncated at 10); JSON carries the full list.
- [x] AC-03: An unattended journal vacuum uses `sudo -n` and is skipped below the target.

## Session authorization

SESSION_EXECUTION_AUTHORIZATION: on 2026-12-11 the user asked to use `fixos
auto`, investigate what can be improved in the package, update it and merge
("używaj fixos auto, zbadaj co można poprawić w tej paczce i zaktualizuj zmerguj").

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
