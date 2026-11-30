---
{
  "schema": "wellmanifest.docs/document/v2",
  "id": "rescue-backup-disposition",
  "kind": "analysis",
  "version": 1,
  "title": "Owner-authorized rescue directory disposition and disk recovery",
  "status": "implemented",
  "owner": "semcod/fixos",
  "scope": "repository",
  "updated": "2026-11-30",
  "source_revision": "dbc9af55f21693aba1799357792bb665ff745c28",
  "priority": "P1",
  "evidence": [
    "https://github.com/semcod/fixos/issues/247"
  ]
}
---

# Owner-authorized rescue directory disposition and disk recovery

<!-- docs:section summary -->
## Disposition Outcome (`semcod/fixos#247` / `PLF-21837`)

Following explicit owner disposition on `2026-11-30` after pre-removal `/proc/[0-9]*/{cwd,exe,fd,maps}` verification confirmed **0** active processes holding files or mappings inside `/home/tom/github-layout-rescue-20260820/`, unprivileged user-owned data was permanently removed and followed by `fixos cleanup --threshold-gb 10 --yes`:

- **Target rescue directory (`/home/tom/github-layout-rescue-20260820`)**: `52,631,781,376` B (`49.02` GiB, `24` top-level entries) reduced to `1,802,240` B (`1.72` MiB) across `6` `root:root`-owned container subdirectories (`52,629,979,136` B / `99.997%` removed as `tom`).
- **Root filesystem (`/`) headroom**: Free space increased from `17,297,723,392` B (`16.1` GiB, `100%` used) to `84,212,809,728` B (`78.4` GiB, `96%` used; **`+66,915,086,336` B** net gain including `12.46` GB Docker buildx cache and `115` MB `/tmp` reclaimed by `fixos cleanup`).
- **Preserved owner directories**: `/home/tom/bck` (`45,056` B) and `/home/tom/gitive-isolated` (`20,480` B) remained completely untouched.

<!-- docs:section details -->
## Measured Before / After Inventory

| Path / Metric | Before Disposition | After Disposition | Disposition |
| --- | --- | --- | --- |
| `/home/tom/github-layout-rescue-20260820` | `52,631,781,376` B (`24` entries) | `1,802,240` B (`6` `root:root` dirs) | User-owned trees removed (`99.997%`) |
| `/home/tom/bck` | `45,056` B | `45,056` B (`exists: true`) | Preserved per owner instruction |
| `/home/tom/gitive-isolated` | `20,480` B | `20,480` B (`exists: true`) | Preserved per owner instruction |
| `/` free space (`df` / `statvfs`) | `17,297,723,392` B (`16.1` GiB, `100%`) | `84,212,809,728` B (`78.4` GiB, `96%`) | `+66,915,086,336` B reclaimed |

<!-- docs:section validation -->
## Verification

- Precheck and disposition receipt archived at `.subactor/recovery/plf-21837-rescue-disposition-20261130/receipt.json` (`avail_before_bytes`, `avail_after_bytes`, sorted top-level entry inventory, `/proc` check, and preserved directory sizes).
- Re-ran `/home/tom/.local/bin/fixos cleanup --threshold-gb 10 --yes` after deletion; Docker buildx builder cache (`12.46` GB) and aged `/tmp` entries (`115` MB) were reclaimed cleanly while protected `/usr/share/ollama/.ollama/models` (`22.61` GB) stayed intact.

<!-- docs:section risks -->
## Residual Leftovers and Operator Note

- Six `root:root`-owned container output subdirectories (`oqlos-testql-stale/.aider.tags.cache.v4`, `semcod-codot-duplicate/godot/bundles/generated`, `semcod-nlp2dsl-after-change-port/examples/*/.nlp2dsl/generated/invoices`, `semcod-redsl-after-change-port/{redsl_output,www/.phpunit.cache}`, `semcod-curllm-after-change-port/test_results`) total `1,802,240` B (`1.72` MiB) and cannot be unlinked without `root`; owner may optionally clear the empty stub tree with `sudo rm -rf /home/tom/github-layout-rescue-20260820`.
