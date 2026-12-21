---
{
  "schema": "wellmanifest.docs/document/v2",
  "id": "root-storage-attribution",
  "kind": "analysis",
  "version": 1,
  "title": "Atrybucja zajętości partycji głównej i plan czyszczenia po bezpiecznym sprzątaniu",
  "status": "proposed",
  "owner": "semcod/fixos",
  "scope": "repository",
  "updated": "2026-12-21",
  "source_revision": "86b775518f0fddff59f6866608e0c0c1ab7c44c9",
  "priority": "P2",
  "evidence": [
    "https://github.com/semcod/fixos/issues/306",
    "https://user.cotutorial.com/?tab=plan&run=run_fixos-issue306-storage-inventory-20261221_83ab5f4d#plan",
    "receipt://cotutorial/run_fixos-issue306-storage-inventory-20261221_83ab5f4d"
  ]
}
---

# Atrybucja zajętości partycji głównej i plan czyszczenia po bezpiecznym sprzątaniu

<!-- docs:section summary -->
## Stan partycji głównej

Bezdestrukcyjna inwentaryzacja CoTutorial (`run_fixos-issue306-storage-inventory-20261221_83ab5f4d`, 2026-12-21T19:26:37Z) wykazała na `/` (`/dev/mapper/ubuntu--vg-ubuntu--lv`): **1843.6 GiB** zajęte z **1873.7 GiB** (**99%**), **25.3 GiB** dostępne. Nie wykonano żadnych usunięć ani zmian usług.

<!-- docs:section details -->
## Pomiary, braki widoczności i rotacja logów

| Obszar | Widoczny pomiar | Status pomiaru | Ograniczenia |
| --- | --- | --- | --- |
| `/` (poziom główny) | `/lost+found`, `/workspace` | `timed_out_partial` (15 s) | 1 odmowa dostępu (`/lost+found`) |
| `/var` | przekroczony limit 15 s | `timed_out_partial` | 26 katalogów bez dostępu |
| `/var/lib` | 29,0 GB (`27,0 GiB`): `snapd` 13,3 GB, `safetytwin` 8,1 GB, `uriloop-native` 5,1 GB, `apport` 0,71 GB, `kdump` 0,62 GB | `partial_permission_denied` | 84 ścieżki niedostępne (m.in. `/var/lib/docker`, `udisks2`, `gdm3`, `NetworkManager`) |
| `/var/log` | 2,65 GB: `journal` 1,10 GB, `syslog` 1,24 GB, `sysstat` 0,10 GB | `partial_permission_denied` | 5 katalogów bez dostępu (`pods`, `private`, `gdm3`, `sssd`) |
| `/usr` | `lib` 11,17 GB, `src` 0,47 GB | `timed_out_partial` (15 s) | 1 odmowa (`/usr/share/ollama/.nv`) |
| `/home/tom` | `gitlab` 5,29 GB, `.rustup` 1,70 GB, `.wine` 1,45 GB, `.cargo` 1,36 GB, `.claude` 0,48 GB | `timed_out_partial` (15 s) | główne repozytoria przekroczyły limit 15 s |
| `/opt` | 6,70 GB: `subactor-supervisor` 3,46 GB, `antigravity-ide` 0,81 GB, `teamviewer`/`google`/`OpenCode` | `partial_permission_denied` | 2 odmowy (`/opt/subactor`, `/opt/containerd`) |
| `docker system df` | brak pełnej tabeli | `timed_out` (15 s) | daemon Docker nie zwrócił odpowiedzi w limicie |

- **Atrybucja vs odzysk logów:** `/var/log/syslog` ma **1,24 GB** (`1 240 747 868 B`), a `/var/log/kern.log` łącznie **0,16 GB** (`kern.log`–`kern.log.4.gz`). W `/etc/logrotate.d/rsyslog` ustawiono rotację `weekly` + `rotate 4` bez limitu rozmiaru (`size`/`maxsize`), przez co bieżący `syslog` rośnie bez rotacji między cyklami tygodniowymi.
- **`systemd-journald`:** `/var/log/journal` zajmuje **1,10 GB** (`1,0 GiB`). Drop-in `95-hostguard-retention.conf` (`SystemMaxUse=2G`, `SystemKeepFree=8G`, `MaxRetentionSec=3day`) nadpisuje alfabetycznie wcześniejszy `90-maskservice-hour-retention.conf` (`MaxRetentionSec=50min`).

<!-- docs:section validation -->
## Kandydaci do decyzji właściciela

| Kandydat | Zakres / właściciel | Atrybucja / szacowany odzysk | Skutek operacyjny i wymagana zgoda |
| --- | --- | --- | --- |
| Audyt `root` (`du` + `docker system df`) | `root` (`/var/lib/docker`, `/var/log/pods`) | pozostała część z 1,84 TiB na `/` (obecnie nieprzypisana) | Brak zmian; wymaga odczytu uprzywilejowanego przez operatora |
| Rotacja i przycięcie `/var/log/syslog` | `rsyslog` / `logrotate` | atrybucja 1,24 GB; odzysk ~0,9–1,1 GB po kompresji | Dodanie limitu rozmiaru i wymuszenie rotacji wymaga zgody operatora |
| Korekta retencji `journald` | `systemd-journald` | atrybucja 1,10 GB; odzysk ~0,6–0,8 GB poniżej `350M` | Zostawia bieżące logi z 50 min; wymaga decyzji nadpisania `95-hostguard` |
| Zrzuty awarii `/var/lib/apport` i `kdump` | system (`/var/lib/{apport,kdump}`) | łącznie 1,33 GB (`0,71 GB + 0,62 GB`) | Usunięcie historycznych crash-dumpów wymaga przeglądu operatora |
| `snapd`, `safetytwin`, `uriloop-native`, `/home/tom` | aplikacje i dane właściciela | widoczne >26 GB + niezmierzone podkatalogi | **Zachowane bez zmian** — aktywne runtime, dane aplikacji i modele |

<!-- docs:section risks -->
## Granice i cofnięcie

Pomiary `fixos anomalies --json` i `fixos cleanup --dry-run` przekroczyły limit 30 s (`timed_out: true`), więc szacunek automatycznego sprzątania nie zastępuje powyższej atrybucji. Wycofanie raportu polega na cofnięciu tego dokumentu i wpisu w indeksie bez wpływu na działający system.
