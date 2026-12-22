# Ticket 256: Mask persistent LVM by-id and short FAT by-uuid storage identifiers

- **ID**: ticket-256
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: VALIDATION
- **Created**: 2026-12-22

## Goal and scope

Issue: `semcod/fixos#305` (`PLF-37144`, `SESSION_EXECUTION_AUTHORIZATION` from user
autonomous continuation).

Synthetic `fstab` samples show that `fixos/utils/anonymizer.py` currently masks
canonical RFC 4122 UUIDs while leaving persistent LVM identifiers in
`/dev/disk/by-id/...` paths and short 8-hex-digit FAT volume IDs in
`/dev/disk/by-uuid/XXXX-YYYY` or `UUID=XXXX-YYYY` visible in outbound
diagnostic payloads and previews.

Scope:
- `fixos/utils/anonymizer.py`
- `tests/unit/test_anonymizer.py`

## Acceptance criteria

- [x] AC-01: LVM `by-id` (`dm-uuid-LVM-*`, `dm-uuid-partN-LVM-*`,
  `lvm-pv-uuid-*`) and short FAT `by-uuid` / `UUID=` (`XXXX-YYYY`) identifiers
  are masked consistently to `[UUID-N]` aliases in both outbound diagnostic
  payloads and `display_anonymized_preview`.
- [x] AC-02: Canonical UUIDs, alias stability (`AnonymizationContext`),
  idempotence, and selective `deanonymize()` behavior retain test coverage.
- [x] AC-03: Filesystem types, mount points, partition suffixes (`-partN`), and
  ordinary unrelated text (years, hex/numeric ranges) remain readable and
  unmasked.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
