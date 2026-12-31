# Ticket 263: Add optional fixgpu statistics to hardware diagnostics

- **ID**: ticket-263
- **Issue**: https://github.com/semcod/fixos/issues/350 (`PLF-44448`)
- **Owner**: agent:claude
- **Status**: IN_PROGRESS
- **Workflow state**: EDIT
- **Created**: 2026-12-31

## Goal and scope

The hardware report names the GPU but says nothing about its driver, memory,
load or temperature. When fixgpu is installed, add them as `gpu_stats`.

The first idea was to take `gpu_info` and `drm_drivers` from fixgpu. That would
lose data: `lspci` names AMD and Intel cards and the DRM listing shows
connectors, and fixgpu reports neither. Both fields stay as they are.

## Acceptance criteria

- [x] AC-01: Without fixgpu the report is unchanged; with it only `gpu_stats` is added.
- [x] AC-02: A missing card or a failing fixgpu does not break the report.

## Authorization

`SESSION_EXECUTION_AUTHORIZATION`: the owner accepted this work on 2026-12-31.
