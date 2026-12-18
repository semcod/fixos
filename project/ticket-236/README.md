# ticket-236: Add Makefile-driven wheel build and verification against exact source revision, with stale artifact detection.

- **ID**: ticket-236
- **Owner**: agent:coding-agent
- **Status**: IN_PROGRESS
- **Workflow state**: PUBLICATION

## Goal and scope

Add deterministic packaging targets that clean/isolate dist output, build a wheel from HEAD, and verify packaged Python files and version metadata against the source revision.

SESSION_EXECUTION_AUTHORIZATION: validated native ticket PLF-37145; Willman request f2d6133f-6186-44e9-860c-f35d19b2ef3b; protected publication only.

## Acceptance criteria

- [x] AC-01: Build the wheel from the exact source revision into a repository-owned isolated output path.
- [x] AC-02: Compare packaged Python files and declared version metadata against the source and record pass/fail.
- [x] AC-03: Detect or explicitly exclude stale older wheel artifacts in the output path.

## Evidence

`make wheel-verify` was run against frozen base
`1cd4cce562257e9355bcd951d8103addb5a3787f`.

- AC-01: The target records `git rev-parse HEAD`, refuses dirty packaged build
  inputs, and builds the wheel into the isolated repository-owned path
  `build/wheel-verify` (default `WHEEL_VERIFY_OUT`).
- AC-02: The target compares wheel metadata (`Name`, `Version`), pyproject and
  `VERSION` metadata, and every `fixos/**/*.py` path/byte content against the
  source. It writes `build/wheel-verify/wheel-verify-report.json` and exits
  non-zero on any mismatch. Observed result: PASS, 164/164 Python files,
  version 2.8.0.
- AC-03: Existing `*.whl` files in the output path are listed and deleted before
  the build. Verified by planting a `fixos-2.7.0` wheel, which was reported as
  excluded, after which verification still passed.
- A tampered wheel copy (modified `fixos/constants.py` and filename) produced
  `FAIL` and exit code 1, confirming the verification is not a no-op.
