# Ticket 251: docs(storage): attribute remaining root disk use and present approval candidates

- **ID**: ticket-251
- **Owner**: `agent:antigravity`
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-21
- **Issue**: Part of `#306` (`ops(storage): attribute remaining root disk use after safe cleanup`)

## Goal and scope

Record read-only CoTutorial root storage attribution, explicit `partial_permission_denied` / `timed_out` bounds, syslog & systemd-journald growth/rotation findings, and approval-gated cleanup candidates in `docs/ANALYSIS/ROOT_STORAGE_ATTRIBUTION.md`, indexed from `docs/README.md` with matching S0 digest in `.governance/standard-adoption.json`.

## Acceptance criteria

- [x] AC-01: Root usage, major visible owners, partial/blocked measurements, and syslog/journald rotation findings are documented without deleting or mutating host state.
- [x] AC-02: `standard_pack_check.py`, `test_standard_adoption_projection.py`, `./project/governance-check.sh`, and `wellman check` pass cleanly.

## Verification

```bash
python3 .governance/standard_pack_check.py --root . --format json
.venv/bin/python -m pytest -q tests/unit/test_standard_adoption_projection.py
./project/governance-check.sh
wellman check
```
