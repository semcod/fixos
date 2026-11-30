# Ticket 205: Publish owner-authorized rescue backup disposition report and close #247

- **ID**: ticket-205
- **Owner**: agent:antigravity
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-11-30

## Goal and scope

Execute and document the explicit owner disposition (`2026-11-30`) for `semcod/fixos#247` (`PLF-21837`):
- Verify zero active process file descriptors, mappings, or working directories inside the rescue backup directory, delete user-owned data (`52,629,979,136 B` of `52,631,781,376 B`), and preserve `~/bck` (`45,056 B`) and `~/gitive-isolated` (`20,480 B`) untouched.
- Record the `fixos cleanup --threshold-gb 10 --yes` run (`12.46 GB` Docker buildx + `115 MB` temp) raising root filesystem free space from `17,297,723,392 B` (`16.1 GiB`) to `84,212,809,728 B` (`78.4 GiB`), plus the `1,802,240 B` (`1.72 MiB`) `root:root`-owned leftover notice.
- Publish `docs/ANALYSIS/RESCUE_BACKUP_DISPOSITION.md` (`wellmanifest/docs` v2), update `docs/README.md`, `.governance/standard-adoption.json`, and `TODO.md`.

SESSION_EXECUTION_AUTHORIZATION: explicit owner disposition on 2026-11-30 (`semcod/fixos#247` / `PLF-21837`); protected publication only.

## Acceptance criteria

- [x] AC-01: `docs/ANALYSIS/RESCUE_BACKUP_DISPOSITION.md` passes `wellmanifest/docs` `--prepare` and `--deliverable --complete` checks (`0` findings), with `docs/README.md` and `.governance/standard-adoption.json` S0 digest synchronized.
- [x] AC-02: `TODO.md` removes `#247`, and `test_standard_adoption_projection.py`, `test_version_parity.py`, and `./project/governance-check.sh --base origin/main` pass cleanly.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
