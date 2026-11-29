---
{
  "schema": "wellmanifest.docs/document/v2",
  "id": "github-bounded-inventory-audit",
  "kind": "analysis",
  "version": 1,
  "title": "Bounded /home/tom/github inventory and cleanup candidate qualification",
  "status": "implemented",
  "owner": "semcod/fixos",
  "scope": "repository",
  "updated": "2026-11-29",
  "source_revision": "1ab0708911bfa7e10b7c3045e6cd179184871678",
  "priority": "P1",
  "evidence": [
    "https://github.com/semcod/fixos/issues/246",
    "https://github.com/semcod/fixos/pull/252",
    "https://github.com/semcod/fixos/pull/254"
  ]
}
---

# Bounded /home/tom/github inventory and cleanup candidate qualification

<!-- docs:section summary -->
## Scope and Bounded Inventory Result

Read-only inventory of `/home/tom/github` executed on `2026-11-29` (`17:18:56Z`–`17:23:39Z`) across `113` top-level entries in `8` batches (`<=15` roots/batch, `12.0s` / `150,000` entry cap per root) for [`semcod/fixos#246`](https://github.com/semcod/fixos/issues/246). Zero files were modified or deleted.

- **Measured lower-bound (`overall_complete: false`)**: `166,980,355,092` unique-inode logical bytes (`155.51 GiB`) and `165,392,224,256` allocated bytes (`154.03 GiB`).
- **Coverage**: `98/113` roots completed (`0` errors); `14` hit per-root timeout/entry caps (`interrupted: true, complete: false`); `4` hit `Errno 13` permission errors (`stream-ware`, `tom-sapletta-com`, `twinerd`, `wellmanifest`). Partial measurements remain marked incomplete.

<!-- docs:section details -->
## Prior Incomplete Roots & Candidate Qualification

| Prior Incomplete Root | Python Bounded Walk | `fixos-native batch-measure` | Qualification |
| --- | --- | --- | --- |
| `/home/tom/github/autogrammar` | `interrupted` (`entry_cap>=150000`, `3,499.68 MiB`) | `4,684,464,128` B (`217,505` entries, `complete=True`) | Complete under `fixos-native` |
| `/home/tom/github/broxeen` | `complete=True` (`16,348.02 MiB`, `34,435` entries) | `17,162,321,920` B (`34,436` entries, `0` errors) | Complete |
| `/home/tom/github/cliKVM` | `complete=True` (`1,511.79 MiB`, `42,949` entries) | `1,619,972,096` B (`42,950` entries, `0` errors) | Complete |
| `/home/tom/github/coboarding` | `complete=True` (`2,566.21 MiB`, `10,715` entries) | `2,698,285,056` B (`10,716` entries, `0` errors) | Complete |
| `/home/tom/github/digitaltwin-run` | `complete=True` (`4,876.61 MiB`, `68,661` entries) | `5,159,178,240` B (`68,662` entries, `0` errors) | Complete |

- **Cammesh `target` directories (`wellmanifest/cammesh`)**: `cammesh/target` (`0.000 GiB`), `.worktrees/ticket-034--local-verify/target` (`0.735 GiB`), `.worktrees/ticket-037--governance/target` (`0.304 GiB`), and `paxlet-com/.../cammesh` (`0.001 GiB`, no `target`). They share `0` hardlinked inodes across worktrees, carry `1` lease (`ticket-001--initial-publication.json`), and `6` active `cammesh` runner PIDs (`3116841`, `3116844`, `3116879`, `3116923`, `3116934`, `3117001`) are running. Do not auto-delete; retire only with worktrees.
- **Bioxfoundry ChemOS & Lab ZIPs (`/home/tom/github/bioxfoundry`)**: `28` ZIPs occupy `2,535.37 MiB` logical (`2,535.52 MiB` allocated), `0` git-tracked, `0` leases/PIDs. Eight archives under `projects/nanobionic-laboratory/imports/project/` (~`1,191.48 MiB`, led by `ChemOS2.0-master.zip` `1,069.88 MiB`, SHA-256 `b3951d6c...`) are byte-identical copies of originals in `nanobionic-laboratory/`, while extracted `ChemOS2.0-master/` (`3,514.16 MiB`) holds unique unextracted nested DFT ZIPs (`C001..C039.zip`, `107.00 MiB`).

<!-- docs:section validation -->
## Verification

- Saved raw batch JSON receipt and SHA-256 manifest in `.subactor/recovery/plf-31030-quarantine-20261129/github-bounded-inventory-246.json` (`sha256sum -c SHA256SUMS` passed; `0` host files altered).
- `check.py --deliverable docs/ANALYSIS/GITHUB_BOUNDED_INVENTORY_AUDIT.md`, `./project/governance-check.sh`, and adoption/version parity unit tests pass.

<!-- docs:section risks -->
## Operational Guardrails

- Partial inventories must stay tagged `overall_complete: false` until interrupted/permission roots are re-measured explicitly.
- Never auto-delete Cammesh `target/` trees or Bioxfoundry archives by size/age alone; preserve unique nested DFT/microscopy ZIPs (`148.18 MiB`) and require explicit per-path owner confirmation before pruning redundant `imports/project/` duplicates (`~1.16 GiB`).
