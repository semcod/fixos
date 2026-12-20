# Ticket 219: Defer optional maintenance under measured host pressure

- **ID**: ticket-219
- **Owner**: unresolved:human
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-12

## Goal and scope

Protect active projects by delaying explicitly enrolled periodic maintenance when measured pressure persists.

## Acceptance criteria

- [ ] AC-01 Only opted-in jobs can be deferred before they start, with a bounded delay.
- [ ] AC-02 Show the local decision, UriBus advisory and a read-only Cotutorial verification path.
- [ ] AC-03 Verify backlog recovery and fail-open behavior when fresh evidence is unavailable.
