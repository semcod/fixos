---
{
  "schema": "wellmanifest.docs/document/v2",
  "id": "native-scanner-canary-rollout",
  "kind": "analysis",
  "version": 1,
  "title": "Native scanner 0.2.0 deployment, read-only canary parity, and rollback drill",
  "status": "implemented",
  "owner": "semcod/fixos",
  "scope": "repository",
  "updated": "2026-11-30",
  "source_revision": "d9293232b1c086ff846f1b121c3384213ec9251f",
  "priority": "P1",
  "evidence": [
    "https://github.com/semcod/fixos/issues/250",
    "https://github.com/semcod/fixos/pull/265",
    "https://github.com/semcod/fixos/pull/269",
    "https://github.com/semcod/fixos-native/pull/2"
  ]
}
---

# Native scanner 0.2.0 deployment, read-only canary parity, and rollback drill

<!-- docs:section summary -->
## Deployment Provenance and Canary Result

Following independent merge of [`semcod/fixos-native#2`](https://github.com/semcod/fixos-native/pull/2) (`c1ae2ca2198844a9fc329a499a155fb9ed673bbf`), the `fixos-native 0.2.0` binary passed Rust workspace tests (`7 passed`) and replaced the `0.1.0` build atomically while preserving a verified rollback copy:

- **Deployed `0.2.0` binary**: `/home/tom/.local/bin/fixos-native` (`563,448` B, SHA-256 `935ea972f46238b4fde6bbc01861b67c3fac2176a07d552bc143f1da018de8ab`).
- **Retained `0.1.0` rollback binary**: `/home/tom/.local/bin/fixos-native.prev-0.1.0` (`526,032` B, SHA-256 `ae1bcb1d3fafeb5e25b6bdaf803e9157fc4e60a146bbead906a98933d5039004`).
- **Advertised protocol (`fixos-scan/v1`)**: `version = "0.2.0"`, commands `["measure", "batch-measure", "scan-dir", "discover", "large-files"]`.

<!-- docs:section details -->
## Gradual Read-Only Canary and Rollback Measurements

| Stage / Root | `native 0.2.0` | Python Reference (`FIXOS_NATIVE=off`) | Parity & Rollback |
| --- | --- | --- | --- |
| `semcod/fixos` (`> 1 MB`, `limit=25`) | `complete`, `50,852` entries, `92` files, `2.5739s` | `partial` (time budget), `34,594` entries, `68` files, `13.4952s` | `0` mutations; native completed inside budget where Python truncated |
| `bioxfoundry` (`> 50 MB`, `limit=50`) | `complete`, `38,615` entries, `36` files, `0.5681s` warm (`1.1484s` cold) | `complete`, `38,615` entries, `36` files, `0.9618s` warm (`10.5969s` cold) | `parity_matched: true`; exact path, byte-size, and decision match (`0` diffs) |
| Rollback: `FIXOS_NATIVE=off` | Disabled cleanly | `backend: python`, `36/36` matched on `bioxfoundry` | Immediate software rollback without uninstall |
| Rollback: `FIXOS_NATIVE_BIN=...prev-0.1.0` | `capabilities = null` (lacks `large-files`) | Fallback to `backend: python`, `36/36` matched | Prior binary triggers automatic Python fallback with `0` errors |

<!-- docs:section validation -->
## Verification

- Receipt saved at `.subactor/recovery/plf-21843-native-canary-20261130/receipt.json` confirming `data_mutations = 0`, `errors = 0`, SHA-256 digests, and exact-set parity (`limit=50`) across all `36` large files in `/home/tom/github/bioxfoundry`.
- Built-in CLI verification (`fixos storage --verify-native` in `semcod/fixos#269`) and unit tests verify `capabilities`, parity, `FIXOS_NATIVE=off` rollback, and canonical `storage.native_canary` telemetry.

<!-- docs:section risks -->
## Residual Risks and Guardrails

- **Top-N tie-breaking under `limit` truncation**: At `limit=25` on `bioxfoundry` (`36` files with `12+` copies tied at `64,699,434` B), Python's heap keeps descending-path ties whereas Rust keeps ascending-path ties; non-truncated scans (`limit=50`) match `100%`.
- **Fail-open fallback invariant**: Keep `python_fallback=True` for interactive `fixos storage` and preserve `.prev-0.1.0` on host so any future binary incompatibility degrades to Python cleanly with zero data loss.
