# Dokumentacja fixOS

Ta dokumentacja dotyczy narzędzia do diagnostyki i naprawy systemu fixOS.

## Dla użytkownika

- [Diagnostyka wielowęzłowa sieci](information/mesh.md) — `fixos mesh` i
  `fixos printers --mesh`, testy osiągalności hosta z każdego interfejsu i węzła
  LAN/SSH, detekcja pustej bramy SNMP oraz blokady multicast mDNS.
- [Diagnostyka i naprawa drukarek](information/printers.md) — `fixos printers`,
  nierozwiązywalne nazwy drukarek sieciowych, IPP Everywhere, CUPS i Windows.
- [Anomalie hosta poza zwykłym cache](information/host-anomalies.md) —
  `fixos anomalies`, pętle restartów usług, logi kontenerów, stare katalogi stanu
  i procesy zombie.
- [Przepływy URI: dysk i pamięć](information/uri-flows.md) — `fixos flow`, przyczyna
  zapełnienia dysku, `/tmp` lub RAM, plan i sprawdzone usunięcie.
- [Duże pliki i decyzje bez LLM](information/storage-triage.md) — `fixos storage`,
  grupy, uzasadnienia i raporty JSON/CSV/HTML.
- [Pierwsze kroki](getting-started.md) — instalacja, szybka analiza i bezpieczne
  czyszczenie.
- [Konfiguracja](configuration.md) — providery LLM, tryby pracy i zmienne
  środowiskowe.
- [README projektu](../README.md) — pełna lista komend i przykładów.

## Dla programisty

- [Architektura](architecture.md) — przepływ szybkiej i pogłębionej diagnostyki.
- [API](api.md) i [moduły](modules.md) — dokumentacja generowana z kodu.
- [Graf zależności](dependency-graph.md) i [pokrycie](coverage.md) — raporty
  generowane; przed publikacją należy je odświeżyć.
- [CONTRIBUTING](CONTRIBUTING.md) — uruchamianie testów i zasady zmian.
- [TODO](../TODO.md) — wyłącznie aktywne, ręcznie zweryfikowane zadania.

## Standardy i diagnostyka

- [Atrybucja zajętości partycji głównej i plan czyszczenia po bezpiecznym sprzątaniu (root-storage-attribution)](ANALYSIS/ROOT_STORAGE_ATTRIBUTION.md)
  — bezdestrukcyjna atrybucja zajętości `/` (`1,84 TiB`), oznaczenie pomiarów częściowych/zablokowanych, analiza rotacji `syslog`/`journald` oraz lista kandydatów do zatwierdzenia dla `#306`.

- [Obciążenie nvidia i odraczanie prac w tle](ANALYSIS/HOST_PRESSURE_MAINTENANCE.md) — pomiary PortalHub i wdrożenie FixOS.
- [FixOS Auto i Lockerless po weryfikacji na hoście](ANALYSIS/FIXOS_AUTO_LOCKERLESS_FOLLOWUP.md) — weryfikacja ApiFit 0.4.1, UriBus i integracji Lockerless.
- [Audyt wąskich gardeł autonomicznego scalania PR-ów i wykonywania issues (fleet-autonomy-bottlenecks-audit)](ANALYSIS/FLEET_AUTONOMY_BOTTLENECKS_AUDIT.md)
  — analiza przyczyn blokad PR-ów we flocie (`116` PR-ów, `9` w `semcod/*`) oraz zadań w Willmanie, `subactor-coding-agent`, Planfile (`semcod/planfile#403`) i `#206` (`subactor/coding-agent#322`).
- [Rozstrzygnięcie kopii ratunkowej właściciela i odzyskanie miejsca (rescue-backup-disposition)](ANALYSIS/RESCUE_BACKUP_DISPOSITION.md)
  — wykonana decyzja właściciela dla `#247` (`PLF-21837`): usunięcie `49.02 GiB` z `/home/tom/github-layout-rescue-20260820`, ponowny `fixos cleanup --threshold-gb 10 --yes` (`+66.9 GB` wolnego miejsca na `/`), zachowanie `~/bck` i `~/gitive-isolated` oraz nota o `1.72 MiB` pozostałości `root:root`.
- [Kanarek wdrożenia fixos-native 0.2.0 i test rollbacku (native-scanner-canary-rollout)](ANALYSIS/NATIVE_SCANNER_CANARY_ROLLOUT.md)
  — dowody wdrożenia binarnego `0.2.0` z `semcod/fixos-native#2`, parytet `38 615` wpisów (`bioxfoundry`), procedury rollbacku (`FIXOS_NATIVE=off`, `.prev-0.1.0`) i zamknięcie `#250`.
- [Wzmocnienie pętli autonomii runtime i CI (autonomy-loop-hardening)](ANALYSIS/AUTONOMY_LOOP_HARDENING.md)
  — odporny fallback heurystyczny `AutonomousSession`, opt-in triage presji dyskowej, telemetria `urtlog` (`PR #267`), parytet reguł Ruff (`py310`, `E4/E7/E9/F/I`) i granice zewnętrznych kontrolerów CI/Validator.
- [Ograniczona inwentaryzacja /home/tom/github i kwalifikacja kandydatów](ANALYSIS/GITHUB_BOUNDED_INVENTORY_AUDIT.md)
  — pomiar wsadowy 113 katalogów, weryfikacja `fixos-native` dla 5 niepełnych drzew oraz kwalifikacja artefaktów `cammesh` i `bioxfoundry` (`#246`).
- [Audyt zakresu pomiaru, czyszczenia i nakładania ścieżek usług](ANALYSIS/SERVICE_SCOPE_OVERLAP_AUDIT.md)
  — mapa porównawcza `SERVICE_PATHS` i `ServiceCleaner`, semantyka dowiązań i granic montowania oraz zamknięcie `#248` (`PR #258`).
- [Audyt synchronizacji Planfile–GitHub i pętli Heyasa](ANALYSIS/PLANFILE_GITHUB_SYNC_AUDIT.md)
  — dwukierunkowy worker systemd (`#170`), kanarek `PLF-21826` (`#202`), pełny
  kanarek merge Heyasa → Willman → Validator (`#171` / `#209` / `PR #214`) oraz
  zgłoszenia upstream (`semcod/planfile#403`, `subactor/coding-agent#320/#322/#323`).
- [Uzgodnienie starego workspace](analysis/legacy-workspace-reconciliation.md)
  — zrealizowana dyspozycja `archive-and-retire` dla backupu `ticket-110`,
  kwarantanna `ticket-109`, zamknięcie `#174` i `wellmanifest/new-project#575`.
- [Analiza diagnostyki miejsca](analysis/storage-diagnostics.md) — dostarczone
  reguły, dowody, ograniczenia i priorytety dalszego rozwoju.
- [Standardy Wellmanifest w fixos](INFORMATION/WELLMANIFEST_STANDARDS.md)
  — wellman, new-project, poa, mcp, nl-uri-dsl-llm, docs, logs, worktrees, license, report, ssot, semver.
- [Decyzje SSOT](ssot/) — wersja pakietu i adres Ollamy.
- [Rozwiązywanie problemów](SERVICE/TROUBLESHOOTING.md) — runbook.

## Zmiany (wellmanifest/docs v2)

- [BUGFIX: zwolnione miejsce przy hardlinkach](BUGFIX/CLEANUP_HARDLINK_FREED_SPACE.md)
  — `space_freed_gb` liczy tylko bloki zwrócone systemowi plików.
- [SERVICE: wydajność skanów](SERVICE/SCAN_PERFORMANCE.md) — budżet czasu
  `fixos quick` i jednorazowy pomiar `/tmp`.

## Ważne

Strony `api.md`, `modules.md`, `coverage.md` i `dependency-graph.md` mogą być
regenerowane automatycznie. Strony `README.md`, `getting-started.md` i
`architecture.md` są utrzymywane ręcznie i generator nie powinien ich
nadpisywać.
