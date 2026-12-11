# Ticket 213: diagnostics: ignore systemd credential mounts and count each exposed port once

- **ID**: ticket-213
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-11

## Goal and scope

When the ticket-212 changes listed the problems `fixos auto` detected on the
workstation, three of them were false positives:

- Two CRITICAL findings flagged `/run/credentials/systemd-journald.service`
  and `/run/credentials/systemd-resolved.service` as read-only partitions and
  suggested fsck or remount. systemd mounts unit credentials read-only by
  design.
- "2 ryzykownych otwartych portów: 5432, 5432" reported one PostgreSQL
  listener bound on both IPv4 (`0.0.0.0`) and IPv6 (`[::]`) as two ports.
  Loopback-only listeners (`127.0.0.1`, `[::1]`) were also flagged as exposed.

## Acceptance criteria

- [x] AC-01: `/run/credentials/*` mounts are ignored; other read-only mounts are still reported.
- [x] AC-02: A dual-stack listener counts as one risky port; loopback-only listeners are not risky.

## Session authorization

SESSION_EXECUTION_AUTHORIZATION: on 2026-12-11 the user asked to use `fixos
auto`, investigate what can be improved in the package, update it and merge.

## Tracking boundary

This directory contains the minimal reviewed intent. Optional participant prose
and raw command logs are not required delivery output.
