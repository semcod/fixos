## [Unreleased]

## [2.10.0] - 2027-01-01

### Added

- `fixos flow run storage`: pokazuje, co zapełnia dysk i `/tmp` oraz które procesy
  tego używają. Z `--apply` usuwa po potwierdzeniu nieużywane pozostałości po testach
  i mierzy ponownie (`ticket-270`).
- `fixos flow run memory`: pokazuje, co zajmuje RAM i swap, także pliki trzymane
  w pamięci; niczego nie zatrzymuje (`ticket-270`).
- `fixos flow list` i własne pliki `*.uri.flow.yaml` złożone z operacji rejestru
  URI. Kroki odczytu są dostępne także przez MCP (`ticket-270`).
- `fixos dirs`: katalogi, które zajmują najwięcej miejsca, także te z wieloma
  małymi plikami; tylko odczyt (`ticket-268`).
- `fixos run-scratch`: pokazuje, a z `--apply` usuwa pozostałości po testach
  z zakończonych przebiegów `wellman run` (`ticket-269`).

### Changed

- Ostrzeżenie `fixos quick` o limicie liczby plików wskazuje też
  `fixos flow run storage` (`ticket-271`).

### Fixed

- `fixos cleanup --tmp` znajduje katalogi `garbage-*` po przerwanym usuwaniu
  pytest oraz katalogi testowe mające ponad 2000 plików (`ticket-271`).
- Skan Ollama odrzuca odpowiedzi pośrednika zamiast uznawać je za lokalne
  modele (`ticket-266`).
- Czyszczenie Dockera zachowuje obrazy, które inny kontener wymienia w swoim
  poleceniu (`ticket-267`).

## [2.9.0] - 2026-12-31

### Added

- Raport sprzętu: pole `gpu_stats` ze sterownikiem, VRAM, obciążeniem,
  temperaturą i poborem mocy każdej karty, gdy zainstalowany jest opcjonalny
  pakiet `fixgpu` (`ticket-263`).
- `fixos orphans`: wykrywa osierocone sesje pulpitu, a z `--stop` kończy te
  oznaczone jako bezpieczne (`ticket-216`).
- `fixos storage --attribute-root`: zajętość głównego systemu plików według
  właścicieli i plan czyszczenia; nic nie usuwa (`ticket-258`).
- `fixos storage --verify-native`: weryfikacja binarki `fixos-native`, która
  przyspiesza wyszukiwanie dużych plików (`ticket-199`, `ticket-203`).
- `fixos cleanup --ai-sessions`: usuwanie starych sesji agentów AI na wyraźne
  żądanie (`ticket-253`).
- `fixos cleanup --include-data`: `--docker-volumes --yes` domyślnie pomija
  wolumeny wyglądające na dane; ta opcja pozwala je usunąć (`ticket-230`).
- `fixos cleanup --privileged`: `--free-gb` sięga po pule wymagające `sudo -n`,
  gdy cel nie został osiągnięty (`ticket-221`).
- `fixos auto`: `--preserve-ide`, `--triage-on-pressure` i
  `--state-retention-on-pressure` (`ticket-226`, `ticket-201`, `ticket-203`).
- `fixos watch --auto-remediate`: bezpieczne czyszczenie bez LLM przy
  krytycznym alercie, domyślnie wyłączone (`ticket-203`).
- `fixos anomalies`: dławienie pamięci cgroup, swap wyłącznie na dysku oraz
  limit czasu i postęp pełnego skanu (`ticket-262`, `ticket-211`).
- `fixos quick`: stan usług autonomii, pętle restartów i zużycie i-węzłów
  `/tmp` (`ticket-207`, `ticket-210`, `ticket-257`).
- `fixos ask`: opcjonalne dopasowanie poleceń przez ApiFit (`ticket-225`).

### Changed

- Swap, commit i PSI liczą się jako ryzyko zawieszenia, a `fixos auto` reaguje
  na nie działaniami dla pamięci (`ticket-217`, `ticket-228`).
- `fixos cleanup --tmp` usuwa zakończone przebiegi pytest pojedynczo, także gdy
  ich katalog nadrzędny jest w użyciu (`ticket-257`).

### Fixed

- `fixos fix --dry-run` nie wykonuje już poleceń w sesji HITL (`ticket-249`,
  `ticket-250`).
- Stare obrazy Dockera są usuwane; wcześniej nazwy stref czasowych w datach
  sprawiały, że żaden się nie kwalifikował (`ticket-240`).
- `fixos cleanup --free-gb` ma ograniczony czas skanu i czyści to, co zdążył
  sprawdzić (`ticket-227`, `ticket-243`, `ticket-246`).
- `fixos quick` nie pyta o pogłębioną analizę w trybie nieinteraktywnym i nie
  zawyża alertu commit (`ticket-245`, `ticket-231`).
- Menu diagnozy nie jest puste, gdy nagłówki zaczynają się od emoji
  (`ticket-239`).
- `/run/credentials/*` nie jest zgłaszane jako awaria dysku, a port nasłuchujący
  na IPv4 i IPv6 liczy się raz (`ticket-213`).

### Security

- Raporty maskują identyfikatory dysków LVM `by-id` i krótkie FAT `by-uuid`
  (`ticket-256`).

## [2.8.0] - 2026-11-29

### Added

- `fixos anomalies --processes-only`: lekki raport stanów procesów Linuksa oddzielający nieprzerywalne oczekiwania I/O `D` (zgrupowane po `comm` i `wchan` z przykładowymi PID) od procesów zombie `Z`, bez skanowania dysku (`#242` / `PR #260` / `ticket-194`).
- `fixos auto --json`: pole `disk_candidates` z jawnym podziałem katalogów cache na bezpieczne do usunięcia (`removable`) oraz chronione przez aktywne procesy (`protected_active` na podstawie otwartych deskryptorów i `cwd` w `/proc`) przed uruchomieniem etapów czyszczenia (`#213` / `PR #261` / `ticket-195`).
- `fixos auto`: propozycja zamknięcia bezczynnych aplikacji GUI zajmujących pamięć (`memory_candidates`) przy krytycznym zużyciu RAM lub swapu (`PR #256` / `ticket-190`).
- Emisja ustrukturyzowanych rekordów `uritime.urtlog.record/v2` dla podsumowań diagnostyki i blokad (`veto`) czyszczenia (`PR #240` / `ticket-185`).
- Egzekwowanie 6 twardych blokad (`hard vetos`) standardu `wellmanifest/git-lifecycle` w skanerze projektów (`PR #239` / `ticket-184`).
- `fixos cleanup --docker-networks [--days N]` oraz `-c docker-networks`:
  bezpieczny podgląd i usuwanie niestandardowych sieci Docker bez endpointów,
  z ochroną sieci aktywnych/wbudowanych i końcowym testem puli adresowej.
- `fixos cleanup --docker-all` / `-c docker-all`: jedna operacja dla wszystkich
  nieużywanych obrazów, build cache i osieroconych sieci, bez kontenerów i
  wolumenów. `--docker-old` oraz interaktywne czyszczenie Dockera również
  dołączają osierocone sieci.
- `fixos projects --docker-networks`: opcjonalne usuwanie sieci `dangling`
  należących do wybranych projektów Compose, z dopasowaniem po etykiecie,
  osobnym potwierdzeniem i usuwaniem wyłącznie wcześniej pokazanych ID.
- `fixos cleanup --docker-old [--days N]` oraz `-c docker-old`: usuwa
  nieużywane obrazy Docker i build cache starsze niż N dni (domyślnie 30)
  oraz osierocone sieci; bez wolumenów i obrazów używanych przez kontenery.
- `fixos cleanup --ollama-old [--days N]` oraz `-c ollama-old`: usuwa modele
  Ollama niezmieniane od N dni (domyślnie 90), z pominięciem modeli
  aktualnie załadowanych (`/api/ps`).
- Opcja interaktywna **[1] Wszystkie bezpieczne** obejmuje teraz także:
  - **Docker (nieużywane zasoby)** — pełną pulę unused Images+Build Cache
    oraz osierocone sieci, bez filtra wieku,
  - **Ollama (modele >90 dni)** — gdy takie modele istnieją.
- Pomiar zwolnionego miejsca Dockera przez `docker system df` przed/po oraz
  parsowanie `Total reclaimed space`; ostrzeżenie przy 0.00 GB mimo sukcesu
  komendy; przypomnienie, że listy po `[1]` pochodzą ze skanu sprzed cleanup.
- `fixos quick`: ograniczona czasowo analiza heurystyczna bez LLM, która od razu
  pokazuje presję CPU/RAM/dysku i maksymalny rozmiar jawnie odtwarzalnych cache.
- Lokalna historia szybkich próbek z porównaniem ostatnich godzin i bieżącego
  dnia oraz alarmami o szybkim wzroście dysku, RAM, swapu lub obciążenia CPU.
- Rozpoznawanie systemu, profilu użytkownika i stosu technologicznego oraz
  opcjonalne przejście do wolniejszej analizy przez `fixos quick --deep`.
- Uporządkowana dokumentacja użytkownika: szybki start, model bezpieczeństwa
  cleanup, aktualna architektura i rozdzielenie aktywnego TODO od archiwalnych
  artykułów.

### Changed

- Podniesiono wersję pakietu `fixos` do `2.8.0` w `VERSION` i `pyproject.toml` (`PR #262` / `ticket-196`).
- Flagi `--state-old` oraz `--projects-old` w `fixos auto` wymagają teraz jawnego włączenia (`opt-in`) zamiast uruchamiania domyślnego (`PR #257` / `ticket-191`).
- Włączono politykę `coordination.idleTakeover` w `.governance/manifest.json` (`PR #253` / `ticket-189`).
- Zrekoncyliowano projekcję `.governance/standard-adoption.json` po aktualizacji
  pakietu `wellmanifest/new-project` do `0.20.162` (skrót `manifest.json`,
  poziomy S4 i wpis `wellmanifest/docs@0.6.0`).
- Dokumentacja README / getting-started / architecture opisuje model trzech
  poziomów ryzyka z nowymi flagami `--docker-old` / `--ollama-old` i różnicą
  między reclaimable a filtrem wieku.
- Zakończone elementy historycznych roadmap zostały przeniesione z TODO do
  changelogu: modułowy pakiet CLI, klasowe sesje HITL, wspólny
  `SessionTimeout`, plugin registry, structured output LLM, rollback, profile
  diagnostyczne i watch mode.
- `TODO.md` zawiera teraz wyłącznie ręcznie zweryfikowane, aktualne zadania;
  usunięto nieaktualny raport statyczny z 311 wpisami opartymi na dawnych
  numerach linii i fałszywych alarmach.

### Fixed

- `fixos auto` przerywa kolejne etapy czyszczenia dysku natychmiast po osiągnięciu docelowego progu wolnego miejsca (`--free-target-gb` / cel domyślny) i weryfikuje cel po każdym etapie (`#210`, `#211`, `#212` / `PR #255` / `ticket-163`).
- Deduplikacja nakładających się katalogów usług (`VAGRANT`/`VBOX`, `FLUTTER`/`DART`, `STEAM`, `VSCODE`, `BRAVE`, `SPOTIFY`) oraz blokada `fail-closed` dla nieznanych lub niezakotwiczonych ścieżek czyszczenia (`PR #258` / `ticket-192`).
- Utwardzono kontrakt kompletności `measure_batch` i `scan_dir_native` w `native_scan.py` oraz bezpieczne zachowywanie częściowych pomiarów i błędów dostępu bez oznaczania niepełnego skanu jako kompletnego (`PR #252` / `ticket-188`, `PR #254` / `ticket-179`).
- Obsługa skanowania i czyszczenia cache przeglądarek Flatpak (Firefox, Microsoft Edge) w `fixos cleanup` (`PR #251` / `ticket-187`).
- Respektowanie flagi `--yes` w czyszczeniu pojedynczej usługi oraz ochrona przed zawieszeniem bez TTY w `fixos dns --fix` (`PR #241` / `ticket-186`).
- Szacunek Dockera w opcji `[1]` nie obiecuje już całej puli RECLAIMABLE przy
  filtrze `until=30d` (świeże unused images nie były kasowane, a UI pokazywało
  0.00 GB).
- Zablokowano zbiorcze kasowanie chronionych danych LM Studio, Hugging Face,
  Podman/containerd, Jupyter, Minikube, AppImage, VirtualBox, VMware oraz
  rozszerzeń VS Code/Cursor. Takie wpisy pokazują teraz wyłącznie bezpieczny
  podgląd i wymagają ręcznego wskazania konkretnego elementu poza fixOS.
- Doprecyzowano estymatę Dockera: wartość `RECLAIMABLE` jest informacyjna,
  natomiast ograniczony filtr cache buildów starszych niż 7 dni może zwolnić
  znacznie mniej miejsca.
- Tryb `fixos cleanup` → „Wybierz pojedyncze” przechodzi teraz kolejno przez
  wszystkie usługi: bezpieczne, wymagające przeglądu i chronione. Pozycje bez
  bezpiecznej operacji zbiorczej pokazują komendę podglądu, dane chronione
  wymagają dodatkowego potwierdzenia, a wykonanie jest przypięte do dokładnie
  wybranej ścieżki i poziomu ryzyka.
- Skany cache npm, pnpm, Yarn, Maven i uv obejmują teraz wyłącznie
  odtwarzalne katalogi. `~/.local/share/uv` (narzędzia, interpretery i
  credentials) oraz `.tools` pnpm nie są już błędnie liczone jako bezpieczne
  cache; czyszczenie npm faktycznie obejmuje raportowane `_npx`.
- Naprawiono scenariusze TestQL i dodano punkt wejścia `python -m fixos`.
  `cleanup -c <chroniona-usługa> --dry-run` pokazuje bezpieczną komendę
  diagnostyczną zamiast kończyć się mylącym błędem.
- Stabilny raport Docker z osobnym rozmiarem aktywnym i odzyskiwalnym oraz
  poprawnym pomiarem przed/po czyszczeniu.
- Usunięto niebezpieczne zbiorcze komendy kasowania wolumenów Docker i
  wszystkich modeli Ollama.
- Skrócono domyślną diagnostykę przez równoległe moduły i usunięcie
  rekurencyjnych skanów `/` oraz `/home` z szybkich kontroli.
- Czyszczenie cache JetBrains trafia w aktualną ścieżkę i wymaga zamknięcia IDE.

## [2.7.4] - 2026-11-23

### Added

- Deterministyczna diagnostyka i naprawa DNS (`fixos dns`, wtyczka `auto`) oraz wydanie `2.7.4` (`PR #237` / `ticket-182`, `PR #238` / `ticket-183`).

## [2.7.3] - 2026-11-19

### Added
- Utrzymanie jednego kontekstu `AnonymizationContext` przez wiele tur sesji HITL (`HITLSession`, `session_handlers`) ze spójnym rozwiązywaniem aliasów numerowanych i blokadą `fail-closed` dla aliasów spoza wybranego zakresu (`PR #217` / `ticket-167`).
- Atomowe zapisy snapshotów `RollbackSession` (`fixos.rollback-snapshot/v2`) z podpisem `HMAC-SHA256` / `SHA-256`, wykrywaniem manipulacji (`SnapshotIntegrityError`), dziennikiem sprzed wykonania (`fixos.rollback-journal/v1`) i odtwarzaniem po awarii wraz z testami integracyjnymi (`PR #217` / `ticket-167`).
- Natywne reguły szybkiego skanu i klasyfikacji cache/Electron dla macOS (`~/Library/Caches`, `~/Library/Application Support`) oraz Windows (`%LOCALAPPDATA%`, `%APPDATA%`), przenośność blokad plikowych bez `fcntl`/`SIGALRM` oraz testy integracyjne uruchamiane natywnie w CI na `macos-latest` i `windows-latest` (`PR #218` / `ticket-168`, `PR #219` / `ticket-169`).

### Changed
- Ujednolicono formatowanie wyjścia i pełne adnotacje typów PEP 604/585 w starszych komendach CLI (`scan`, `features`, `provider` / `llm` / `test-llm`) bez zmiany ich publicznych opcji (`PR #217` / `ticket-167`).

### Fixed
- Uwzględniono katalogi XDG (`~/.cache`, `~/.config`) obok natywnych lokalizacji na macOS i Windows, pominięto złącza NTFS junction (`Application Data`, `Temporary Internet Files`, `History`) oraz znormalizowano separatory ścieżek w `cache_discovery.py`, a testy rollbacku używają `sys.executable` (`PR #220` / `ticket-171`, `PR #223` / `ticket-174`).
- Usunięto błędnie zatwierdzony artefakt ze spacją i kropką na końcu nazwy blokujący `git checkout` na Windows NTFS (`Since no actual code in*/**`), zabezpieczono `.gitignore` oraz przełączono obraz testowy Ubuntu 24.04 w CI na mirror Fastly `mirrors.edge.kernel.org` (`PR #221` / `ticket-172`, `PR #222` / `ticket-173`).

## [2.7.2] - 2026-11-19

### Changed
- Wykonano autoryzowaną przez właściciela dyspozycję `archive-and-retire` dla historycznego refa `refs/heads/ticket/110-sync-standard-requirements-backup`, zamknięto `wellmanifest/new-project#575`, czysto wyrejestrowano scalony worktree `ticket-138` i zaktualizowano analizę `docs/analysis/legacy-workspace-reconciliation.md` (`#174` / `PLF-21812`).
- Udowodniono pełną pętlę autonomiczną Heyasa → Willman → Central Planfile (`PLF-28514`) → Coding Agent (`ticket-164`) → OneDev → niezależny `ifuri-validator-agent` (`PR #214`, `willman.project-observation/v1` ze statusem `merged` i `writer_released: true`), zgłaszając zidentyfikowane luki do repozytoriów właścicielskich `semcod/planfile#403` oraz `subactor/coding-agent#320/#322/#323` (`#171` / `PLF-21822`).
- Zrekoncyliowano projekcję `.governance/standard-adoption.json` po aktualizacji `wellmanifest/new-project` do `0.20.162` (`PR #208`).

### Fixed
- Utwardzono walidację portów ASCII (`1..65535`) z przycinaniem białych znaków w `parse_posix_probe_output` oraz bezwarunkowe zamykanie gniazda UDP (`with socket.socket(...) as udp:`) w `REMOTE_PYTHON_PROBE` w `fixos/plugins/builtin/mesh.py` wraz z testami jednostkowymi (`#209` / `PR #214`).

## [2.7.1] - 2026-11-18

### Added
- Testy kontraktowe `tests/unit/test_planfile_sprint_contract.py` weryfikujące roundtrip oficjalnego writera `planfile` -> zapis sprintu YAML -> `planfile validate schema --file-type sprint` oraz migrację z kopią i CAS SHA-256 bez utraty historii (`#170`).
- Przypięcie niemutowalnych rewizji i digestów SHA-256 dla `wellmanifest/docs`, `wellmanifest/logs`, `wellmanifest/worktrees`, `wellmanifest/license` oraz `wellmanifest/report` w `.governance/standards-lock.json` (`PLF-033`) wraz z audytem `docs/ANALYSIS/PLANFILE_GITHUB_SYNC_AUDIT.md`.

### Fixed
- Wzmocniono reguły wykluczania flag w `fixos/core/service_cleanup_usecase.py` (`-c docker-containers`, wyłączność `--artifacts`) oraz izolację wyjątków na pojedynczą usługę w `execute_service_cleanup`.
- Uporządkowano `TODO.md`, usuwając historyczne dostarczone zadania `ticket-001`..`ticket-062` i pozostawiając wyłącznie zweryfikowane otwarte i zewnętrznie zablokowane pozycje (`#171`, `#174`).

## [2.7.0] - 2026-11-18

### Added
- Kanoniczny 31-operacyjny rejestr POA/MCP (`fixos/poa_registry.py`), zasoby URN `urn:uuid:` (`fixos/mcp_resources.py`), powiązane z wejściem receipty `fsync` (`fixos/mcp_receipts.py`), plany `minimal-plan/v1` i jednorazowe granty (`fixos/poa_grants.py`), dwujęzyczny router NL-do-URI `semantic-v1` (`fixos/nl_router.py`) oraz kanarek uruchomieniowy `fixos/poa_canary.py` (`#163`–`#168`).
- Wydzielenie planowania, wykonania za zgodą i weryfikacji read-back usług do `fixos/core/service_cleanup_usecase.py` (redukcja złożoności cyklomatycznej `cleanup_services` z `98` do `3`, `#169`) oraz diagnostyka wielowęzłowa `fixos mesh` i naprawy drukarek IPP/LPD (`#183`, `#185`).

## [2.2.48] - 2026-09-12

### Docs
- Update TODO.md
- Update docs/autonomy-status.md
- Update docs/registry-integration.md
- Update project/TICKETS.md
- Update project/ticket-018/README.md
- Update project/ticket-018/ai-codex.md
- Update project/ticket-018/changelog.md
- Update project/ticket-018/preprompt.md
- Update project/ticket-020/README.md
- Update project/ticket-020/ai-codex.md
- ... and 2 more files

### Test
- Update tests/unit/test_ask_and_nl_group.py

### Other
- Update fixos/cli/ask_cmd.py
- Update fixos/cli/main.py
- Update fixos/cli/shared.py
- Update fixos/cli/shell_cmd.py
- Update project/ticket-018/ai-codex-logs.txt
- Update project/ticket-018/intent.json
- Update project/ticket-020/ai-codex-logs.txt
- Update project/ticket-020/intent.json

## [2.2.48] - 2026-09-01

### Docs
- Update TODO.md
- Update project/TICKETS.md
- Update project/ticket-013/README.md
- Update project/ticket-013/ai-codex.md
- Update project/ticket-013/changelog.md
- Update project/ticket-013/preprompt.md

### Test
- Update tests/unit/test_core.py

### Other
- Update fixos/agent/hitl_session.py
- Update fixos/agent/session_io.py
- Update project/ticket-013/ai-codex-logs.txt
- Update project/ticket-013/intent.json
- Update project/planfile-tickets.yaml

## [2.2.48] - 2026-09-01

### Docs
- Update TODO.md
- Update project/TICKETS.md
- Update project/ticket-012/README.md
- Update project/ticket-012/ai-codex.md
- Update project/ticket-012/changelog.md
- Update project/ticket-012/preprompt.md

### Test
- Update tests/unit/test_core.py

### Other
- Update fixos/agent/hitl_session.py
- Update fixos/agent/session_core.py
- Update fixos/agent/session_handlers.py
- Update fixos/agent/session_io.py
- Update project/ticket-012/ai-codex-logs.txt
- Update project/ticket-012/intent.json
- Update project/planfile-tickets.yaml

## [2.2.47] - 2026-08-13

### Docs
- Update CHANGELOG.md
- Update README.md
- Update docs/architecture.md
- Update docs/getting-started.md

### Test
- Update tests/unit/test_cleanup_cmd.py
- Update tests/unit/test_docker_network_cleanup.py
- Update tests/unit/test_projects_cmd.py
- Update tests/unit/test_service_cleanup.py

### Other
- Update fixos/cli/cleanup_cmd.py
- Update fixos/cli/main.py
- Update fixos/cli/projects_cmd.py
- Update fixos/diagnostics/docker_network_cleanup.py
- Update fixos/diagnostics/service_cleanup.py
- Update uv.lock

## [2.2.46] - 2026-08-07

### Docs
- Update CHANGELOG.md
- Update README.md
- Update docs/architecture.md
- Update docs/getting-started.md

### Test
- Update tests/unit/test_service_cleanup.py

### Other
- Update fixos/cli/cleanup_cmd.py
- Update fixos/diagnostics/service_cleanup.py
- Update project/planfile-tickets.yaml

## [2.2.45] - 2026-08-07

### Docs
- Update README.md

### Test
- Update tests/unit/test_cleanup_cmd.py
- Update tests/unit/test_service_cleanup.py

### Other
- Update VERSION
- Update fixos/__init__.py
- Update fixos/cli/cleanup_cmd.py
- Update fixos/cli/main.py
- Update fixos/diagnostics/service_cleanup.py
- Update uv.lock

## [2.2.41] - 2026-07-23

### Docs
- Update CHANGELOG.md
- Update README.md

### Test
- Update tests/unit/test_cleanup_cmd.py
- Update tests/unit/test_service_cleanup.py
- Update tests/unit/test_service_scanner.py

### Other
- Update fixos/cli/cleanup_cmd.py
- Update fixos/diagnostics/service_cleanup.py

## [2.2.40] - 2026-07-23

### Docs
- Update CHANGELOG.md
- Update README.md

### Test
- Update testql-scenarios/generated-cli-tests.testql.toon.yaml
- Update testql-scenarios/generated-from-pytests.testql.toon.yaml
- Update tests/unit/test_cleanup_cmd.py
- Update tests/unit/test_service_cleanup.py
- Update tests/unit/test_service_scanner.py

### Other
- Update fixos/__main__.py
- Update fixos/cli/cleanup_cmd.py
- Update fixos/diagnostics/quick_snapshot.py
- Update fixos/diagnostics/service_cleanup.py
- Update fixos/diagnostics/service_scanner.py
- Update uv.lock

## [2.2.39] - 2026-07-23

### Docs
- Update CHANGELOG.md
- Update README.md

### Test
- Update tests/unit/test_dev_project_analyzer.py
- Update tests/unit/test_quick_cmd.py
- Update tests/unit/test_quick_snapshot.py
- Update tests/unit/test_service_scanner.py
- Update tests/unit/test_system_checks_parallel.py

### Other
- Update fixos/agent/session_handlers.py
- Update fixos/cli.py
- Update fixos/cli/fix_cmd.py
- Update fixos/cli/main.py
- Update fixos/cli/quick_cmd.py
- Update fixos/diagnostics/__init__.py
- Update fixos/diagnostics/dev_project_analyzer.py
- Update fixos/diagnostics/quick_snapshot.py
- Update fixos/diagnostics/service_scanner.py
- Update fixos/diagnostics/system_checks.py
- ... and 2 more files

## [2.2.0] - 2026-04-04

### Summary

feat(pyqual): auto-kalibracja progów metryk, wymagany publish

### Added

- Skrypt `scripts/pyqual-calibrate.py` do auto-kalibracji progów metryk
- Target `publish` w Makefile dla PyPI

### Changed

- Progi metryk w `pyqual.yaml` dostosowane do aktualnych wartości
- `publish` w pyqual pipeline jest teraz wymagany (nie opcjonalny)
- Ujednolicenie wersji do 2.2.0 we wszystkich plikach

## [2.1.23] - 2026-02-26

### Summary

refactor(goal): CLI interface improvements

### Other

- update fixos/cli.py
- update fixos/interactive/cleanup_planner.py


## [2.1.22] - 2026-02-26

### Summary

refactor(docs): code analysis engine

### Docs

- docs: update README
- docs: update TODO.md

### Other

- update fixos/cli.py
- update fixos/diagnostics/disk_analyzer.py
- update fixos/diagnostics/system_checks.py


## [2.1.21] - 2026-02-26

### Summary

refactor(goal): CLI interface improvements

### Other

- update fixos/cli.py
- update fixos/interactive/cleanup_planner.py
- update fixos/orchestrator/orchestrator.py
- update fixos/utils/terminal.py


## [2.1.20] - 2026-02-26

### Summary

fix(goal): CLI interface improvements

### Test

- update test_kwarg.py

### Other

- update fixos/cli.py
- update img.png


## [2.1.19] - 2026-02-26

### Summary

fix(goal): CLI interface improvements

### Other

- update fixos/cli.py


## [2.1.18] - 2026-02-26

### Summary

refactor(goal): code analysis engine

### Test

- update test_click.py
- update test_click2.py

### Other

- update fixos/diagnostics/disk_analyzer.py
- update fixos/interactive/cleanup_planner.py
- update patch_cli.py
- update patch_cli2.py
- update patch_cli3.py
- update patch_cli4.py
- update patch_docs.py
- update patch_parser.py


## [2.1.17] - 2026-02-26

### Summary

fix(goal): code analysis engine

### Docs

- docs: update README

### Test

- update test_click.py
- update test_click2.py

### Other

- update TICKET
- update fixos/cli.py
- update fixos/diagnostics/disk_analyzer.py
- update fixos/interactive/__init__.py
- update fixos/interactive/cleanup_planner.py
- update fixos/providers/llm_analyzer.py
- update patch_cli.py
- update patch_cli2.py
- update patch_cli3.py
- update patch_cli4.py
- ... and 2 more


## [Unreleased]

### Added

- **feat(disk):** Nowa funkcja `--disc` (`--disk`) dla poleceń `fix` i `scan` do analizy zajętości dysku.
- **feat(interactive):** Kreator czyszczenia dysku (CleanupPlanner) z priorytetami (🔴/🟡/🟢).
- **feat(llm):** Fallback LLM dla błędów podczas czyszczenia dysku.
- **fix(cli):** Naprawa parsera grupowego (NaturalLanguageGroup) w celu poprawnego działania komend.
- **refactor(cli):** Usunięto zduplikowany kod ujednolicając funkcje analizy dysku do wspólnego helpera `_run_disk_analysis`.
- **refactor(ui):** Usunięto ikony Unicode z CLI i sformatowano wyjście `stderr` oraz standardowego logowania na czysty kod Markdown dla poprawy czytelności w oknach terminalowych.

## [2.2.38] - 2026-07-23

### Docs
- Update README.md

### Test
- Update tests/unit/test_resources_quick.py
- Update tests/unit/test_security_quick.py
- Update tests/unit/test_service_cleanup.py
- Update tests/unit/test_service_scanner.py
- Update tests/unit/test_system_checks_parallel.py

### Other
- Update fixos/cli/cleanup_cmd.py
- Update fixos/cli/fix_cmd.py
- Update fixos/diagnostics/checks/resources.py
- Update fixos/diagnostics/checks/security.py
- Update fixos/diagnostics/service_cleanup.py
- Update fixos/diagnostics/service_scanner.py
- Update fixos/diagnostics/system_checks.py
- Update img_1.png
- Update uv.lock

## [2.2.37] - 2026-07-15

### Docs
- Update README.md

### Other
- Update fixos/cli/cleanup_cmd.py
- Update img.png

## [2.2.36] - 2026-07-15

### Docs
- Update project/README.md
- Update project/context.md

### Test
- Update tests/unit/test_service_cleanup.py
- Update tests/unit/test_service_scanner.py

### Other
- Update fixos/cli/cleanup_cmd.py
- Update fixos/diagnostics/cache_discovery.py
- Update fixos/diagnostics/service_cleanup.py
- Update fixos/diagnostics/service_scanner.py
- Update project.sh
- Update project/analysis.toon.yaml
- Update project/calls.mmd
- Update project/calls.png
- Update project/calls.toon.yaml
- Update project/calls.yaml
- ... and 13 more files

## [2.2.35] - 2026-06-16

### Other
- Update uv.lock

## [2.2.34] - 2026-06-16

### Test
- Update tests/unit/test_cache_discovery.py

### Other
- Update fixos/cli/cleanup_cmd.py
- Update fixos/constants.py
- Update fixos/diagnostics/cache_discovery.py
- Update fixos/diagnostics/service_cleanup.py
- Update fixos/diagnostics/service_scanner.py
- Update uv.lock

## [2.2.33] - 2026-06-16

### Other
- Update uv.lock

## [2.2.32] - 2026-06-16

### Test
- Update tests/unit/test_service_cleanup.py
- Update tests/unit/test_service_scanner.py

### Other
- Update fixos/cli/cleanup_cmd.py
- Update fixos/cli/main.py
- Update fixos/cli/output_formatter.py
- Update fixos/cli/shared.py
- Update fixos/diagnostics/service_cleanup.py
- Update fixos/diagnostics/service_scanner.py
- Update uv.lock

## [2.2.31] - 2026-06-16

### Other
- Update uv.lock

## [2.2.30] - 2026-06-16

### Docs
- Update README.md

### Other
- Update nlp2uri.yaml
- Update uv.lock

## [2.2.29] - 2026-05-08

### Docs
- Update README.md
- Update SUMD.md
- Update SUMR.md
- Update project/README.md
- Update project/context.md

### Test
- Update tests/e2e/test_diagnostics_integration.py
- Update tests/unit/test_core.py

### Other
- Update app.doql.less
- Update fixos/agent/session_core.py
- Update fixos/cli/_cleanup_flatpak.py
- Update fixos/cli/_cleanup_home.py
- Update fixos/cli/_cleanup_snap.py
- Update fixos/cli/_cleanup_system.py
- Update fixos/cli/_cleanup_utils.py
- Update fixos/cli/cleanup_cmd.py
- Update fixos/cli/config_cmd.py
- Update fixos/cli/scan_cmd.py
- ... and 36 more files

## [2.2.28] - 2026-05-06

### Docs
- Update README.md
- Update SUMD.md
- Update SUMR.md
- Update project/README.md
- Update project/context.md

### Test
- Update tests/unit/test_core.py

### Other
- Update app.doql.less
- Update docker/docker-compose.yml
- Update fixos/agent/session_core.py
- Update project/analysis.toon.yaml
- Update project/calls.mmd
- Update project/calls.png
- Update project/calls.toon.yaml
- Update project/calls.yaml
- Update project/compact_flow.mmd
- Update project/compact_flow.png
- ... and 10 more files

## [2.2.27] - 2026-05-04

### Docs
- Update README.md

### Other
- Update docker/docker-compose.yml
- Update docker/test-scenarios.sh
- Update docker/validate-scenario.py
- Update fixos/cli/fix_cmd.py
- Update fixos/cli/output_formatter.py
- Update fixos/cli/report_cmd.py
- Update fixos/cli/scan_cmd.py
- Update fixos/cli/shared.py
- Update uv.lock

## [2.2.26] - 2026-05-04

### Docs
- Update README.md

### Test
- Update tests/e2e/test_anonymization_layers.py

### Other
- Update uv.lock

## [2.2.25] - 2026-05-04

### Docs
- Update README.md
- Update REFACTORING_PROGRESS.md

### Test
- Update tests/unit/test_core.py

### Other
- Update fixos/agent/autonomous_session.py
- Update fixos/agent/hitl_session.py
- Update fixos/agent/session_handlers.py
- Update fixos/platform_utils.py
- Update fixos/utils/__init__.py
- Update fixos/utils/anonymizer.py
- Update uv.lock

## [2.2.24] - 2026-05-04

### Docs
- Update README.md
- Update REFACTORING_PROGRESS.md

### Other
- Update fixos/agent/session_handlers.py
- Update fixos/cli/ask_cmd.py
- Update fixos/cli/cleanup_cmd.py
- Update fixos/cli/config_cmd.py
- Update fixos/cli/report_cmd.py
- Update fixos/cli/scan_cmd.py
- Update fixos/constants.py
- Update fixos/diagnostics/checks/_shared.py
- Update fixos/diagnostics/checks/audio.py
- Update fixos/diagnostics/checks/resources.py
- ... and 9 more files

## [2.2.23] - 2026-05-04

### Docs
- Update README.md
- Update REFACTORING_PROGRESS.md
- Update SUMD.md
- Update SUMR.md
- Update project/README.md
- Update project/context.md

### Other
- Update app.doql.less
- Update fixos/agent/autonomous_session.py
- Update fixos/agent/hitl_session.py
- Update fixos/agent/session_core.py
- Update fixos/agent/session_handlers.py
- Update fixos/agent/session_io.py
- Update fixos/cli/cleanup_cmd.py
- Update fixos/cli/config_cmd.py
- Update fixos/cli/features_cmd.py
- Update fixos/cli/fix_cmd.py
- ... and 23 more files

## [2.2.22] - 2026-05-04

### Docs
- Update README.md
- Update REFACTORING_PROGRESS.md

### Other
- Update fixos/agent/session_core.py
- Update fixos/agent/session_handlers.py
- Update fixos/agent/session_io.py
- Update fixos/cli/ask_cmd.py
- Update fixos/cli/cleanup_cmd.py
- Update fixos/platform_utils.py
- Update uv.lock

## [2.2.21] - 2026-05-04

### Docs
- Update README.md

### Other
- Update uv.lock

## [2.2.20] - 2026-05-04

### Docs
- Update README.md

### Other
- Update fixos/cli/ask_cmd.py
- Update fixos/cli/features_cmd.py
- Update fixos/cli/fix_cmd.py
- Update fixos/cli/main.py
- Update fixos/cli/quickfix_cmd.py
- Update fixos/cli/report_cmd.py
- Update fixos/cli/rollback_cmd.py
- Update fixos/cli/scan_cmd.py
- Update fixos/cli/shared.py
- Update fixos/cli/token_cmd.py
- ... and 3 more files

## [2.2.19] - 2026-05-04

### Docs
- Update README.md

### Other
- Update fixos/cli/config_cmd.py
- Update fixos/config.py
- Update uv.lock

## [2.2.18] - 2026-05-04

### Docs
- Update README.md

### Other
- Update uv.lock

## [2.2.17] - 2026-05-04

### Docs
- Update README.md
- Update project/README.md
- Update project/context.md

### Other
- Update fixos/orchestrator/executor.py
- Update project/analysis.toon.yaml
- Update project/calls.mmd
- Update project/calls.png
- Update project/calls.toon.yaml
- Update project/calls.yaml
- Update project/compact_flow.mmd
- Update project/compact_flow.png
- Update project/duplication.toon.yaml
- Update project/evolution.toon.yaml
- ... and 8 more files

## [2.2.16] - 2026-05-04

### Docs
- Update README.md

### Test
- Update test-results/alpine-build.log
- Update test-results/alpine-scan-help.log
- Update test-results/alpine-unit-tests.log
- Update test-results/alpine-version.log
- Update test-results/arch-build.log
- Update test-results/arch-scan-help.log
- Update test-results/arch-unit-tests.log
- Update test-results/arch-version.log
- Update test-results/debian-build.log
- Update test-results/debian-scan-help.log
- ... and 10 more files

### Other
- Update Makefile
- Update fixos/cli/cleanup_cmd.py
- Update fixos/cli/fix_cmd.py
- Update fixos/diagnostics/storage_analyzer.py
- Update fixos/interactive/cleanup_planner.py
- Update fixos/llm_shell.py
- Update fixos/providers/llm.py
- Update fixos/utils/anonymizer.py
- Update uv.lock

## [2.2.15] - 2026-05-04

### Docs
- Update README.md
- Update SUMD.md
- Update SUMR.md
- Update project/README.md
- Update project/context.md

### Other
- Update app.doql.less
- Update fixos/agent/autonomous_session.py
- Update fixos/cli/cleanup_cmd.py
- Update fixos/cli/config_cmd.py
- Update fixos/cli/features_cmd.py
- Update fixos/cli/main.py
- Update fixos/cli/profile_cmd.py
- Update fixos/diagnostics/flatpak_analyzer.py
- Update project/analysis.toon.yaml
- Update project/calls.mmd
- ... and 15 more files

## [2.2.14] - 2026-05-04

### Docs
- Update README.md
- Update REFACTORING_PROGRESS.md
- Update SUMD.md
- Update SUMR.md
- Update project/README.md
- Update project/context.md

### Other
- Update app.doql.less
- Update fixos/agent/__init__.py
- Update fixos/agent/hitl_session.py
- Update fixos/agent/session_core.py
- Update fixos/agent/session_handlers.py
- Update fixos/agent/session_io.py
- Update fixos/cli/ask_cmd.py
- Update fixos/cli/cleanup_cmd.py
- Update fixos/cli/config_cmd.py
- Update fixos/cli/fix_cmd.py
- ... and 33 more files

## [2.2.13] - 2026-05-04

### Docs
- Update OPTIMIZATION.md
- Update README.md
- Update SUMD.md
- Update SUMR.md
- Update project/README.md
- Update project/context.md

### Test
- Update test_timeout_fix.py
- Update testql-scenarios/generated-cli-tests.testql.toon.yaml
- Update testql-scenarios/generated-from-pytests.testql.toon.yaml

### Other
- Update Makefile
- Update app.doql.less
- Update fixos/agent/hitl_session.py
- Update fixos/agent/session_io.py
- Update project.sh
- Update project/analysis.toon.yaml
- Update project/calls.mmd
- Update project/calls.png
- Update project/calls.toon.yaml
- Update project/calls.yaml
- ... and 13 more files

## [2.2.12] - 2026-04-09

### Docs
- Update docs/README.md
- Update project/README.md
- Update project/context.md

### Other
- Update project/analysis.toon.yaml
- Update project/calls.mmd
- Update project/calls.png
- Update project/compact_flow.mmd
- Update project/compact_flow.png
- Update project/evolution.toon.yaml
- Update project/flow.mmd
- Update project/flow.png
- Update project/index.html
- Update project/map.toon.yaml
- ... and 2 more files

## [2.2.11] - 2026-04-09

### Docs
- Update docs/README.md
- Update project/README.md
- Update project/context.md

### Other
- Update project/analysis.toon.yaml
- Update project/calls.mmd
- Update project/calls.png
- Update project/compact_flow.mmd
- Update project/compact_flow.png
- Update project/duplication.toon.yaml
- Update project/evolution.toon.yaml
- Update project/flow.mmd
- Update project/flow.png
- Update project/index.html
- ... and 4 more files

## [2.2.10] - 2026-04-09

### Other
- Update No changes needed for /home/tom/github/wronai/fixOS/agent/__init__.py
- Update fixos/cli/cleanup_cmd.py
- Update fixos/config.py
- Update fixos/diagnostics/flatpak_analyzer.py
- Update fixos/diagnostics/storage_analyzer.py

## [2.2.9] - 2026-04-04

### Docs
- Update .pyqual/report.md

### Other
- Update .pyqual/pipeline.db
- Update VERSION
- Update fixos/__init__.py

## [2.2.7] - 2026-04-04

### Docs
- Update CHANGELOG.md
- Update README.md
- Update docs/modules.md

### Other
- Update fixos/cli/fix_cmd.py

## [2.2.6] - 2026-04-04

### Added
- **StorageAnalyzer** - pełny audit systemu z wykrywaniem:
  - DNF cache, stare kernele, journal logs
  - Docker/Podman (dangling images, build cache)
  - Btrfs snapshots, Timeshift backups
  - Coredumps, orphaned packages, debug symbols
  - Browser profiles, Flatpak user data, OSTree repo
- **DevProjectAnalyzer** - wykrywanie folderów zależności w projektach prywatnych:
  - `node_modules`, `venv`, `.venv`, `target` (Rust/Maven)
  - `build`, `dist`, `__pycache__`, `.tox`, `.pytest_cache`
  - `vendor` (PHP), `.gradle`, `bin/obj` (.NET)
  - Automatyczne wykrywanie możliwości odtworzenia
- **Zaawansowane opcje filtrowania** w `fixos cleanup --full`:
  - `type:NAME` - usuń wybrany typ (np. `type:venv`)
  - `type:A,B,C` - usuń wiele typów (np. `type:venv,node_modules`)
  - `category:NAME` - usuń kategorię (np. `category:dev_projects`)
  - `large` - tylko duże (>1 GB)
  - `huge` - tylko bardzo duże (>5 GB)
  - `old` - stare (>30 dni)
  - `stale` - bardzo stare (>90 dni)
  - `top:N` - N największych
  - `select` - interaktywny wybór po numerach

### Fixed
- **FlatpakAnalyzer** - poprawione obliczanie rozmiaru z użyciem `du` zamiast sum logicznych
- Eliminacja fałszywych alarmów o "80 GB śmieci w Flatpak"
- Realne szacunki odzyskiwania miejsca (ratio > 2.5x dla bloat)

### Changed
- `cleanup --full` pokazuje ranking typów zależności z rozmiarami
- Lepsze kategoryzowanie elementów do czyszczenia (risk: none/low/medium)

## [2.2.5] - 2026-04-04

### Other
- Update fixos/cli/cleanup_cmd.py

## [2.2.4] - 2026-04-04

### Other
- Update fixos/diagnostics/dev_project_analyzer.py
- Update fixos/diagnostics/storage_analyzer.py

## [2.2.3] - 2026-04-04

### Other
- Update fixos/cli/cleanup_cmd.py
- Update fixos/diagnostics/flatpak_analyzer.py
- Update fixos/diagnostics/storage_analyzer.py

## [2.2.2] - 2026-04-04

### Docs
- Update .pyqual/report.md

### Other
- Update .pyqual/pipeline.db
- Update fixos/cli/cleanup_cmd.py
- Update fixos/diagnostics/flatpak_analyzer.py
- Update fixos/diagnostics/service_cleanup.py

## [2.2.1] - 2026-04-04

### Docs
- Update .pyqual/report.md

### Other
- Update .pyqual/pipeline.db

## [2.1.32] - 2026-04-04

### Docs
- Update .pyqual/report.md

### Other
- Update .pyqual/pipeline.db

## [2.1.31] - 2026-03-15

### Docs
- Update docs/README.md
- Update docs/api-changelog.md
- Update docs/architecture.md
- Update project/context.md

### Other
- Update project/analysis.toon
- Update project/analysis.yaml
- Update project/calls.mmd
- Update project/calls.png
- Update project/dashboard.html
- Update project/flow.mmd
- Update project/flow.png
- Update project/flow.toon
- Update project/map.toon
- Update project/project.yaml

## [2.1.30] - 2026-03-15

### Docs
- Update docs/README.md
- Update docs/api-changelog.md
- Update docs/api.md
- Update docs/architecture.md
- Update docs/coverage.md
- Update docs/dependency-graph.md
- Update docs/index.html
- Update docs/modules.md
- Update project/README.md
- Update project/context.md

### Test
- Update test-results/alpine-build.log
- Update test-results/arch-build.log
- Update test-results/arch-unit-tests.log
- Update test-results/debian-build.log
- Update test-results/debian-unit-tests.log
- Update test-results/fedora-build.log
- Update test-results/ubuntu-build.log
- Update tests/e2e/test_cli.py

### Other
- Update fixos/agent/__init__.py
- Update fixos/agent/autonomous.py
- Update fixos/agent/autonomous_session.py
- Update fixos/agent/hitl.py
- Update fixos/agent/hitl_session.py
- Update fixos/cli/features_cmd.py
- Update fixos/cli/main.py
- Update fixos/diagnostics/service_cleanup.py
- Update fixos/diagnostics/service_details.py
- Update fixos/diagnostics/service_scanner.py
- ... and 25 more files

## [2.1.29] - 2026-03-15

### Docs
- Update docker/TEST_RESULTS_V2.md

### Test
- Update test-results/alpine-build.log
- Update test-results/alpine-version.log
- Update test-results/arch-build.log
- Update test-results/arch-unit-tests.log
- Update test-results/arch-version.log
- Update test-results/debian-build.log
- Update test-results/debian-unit-tests.log
- Update test-results/debian-version.log

### Other
- Update fixos/cli.py
- Update fixos/cli/__init__.py
- Update fixos/cli/ask_cmd.py
- Update fixos/cli/cleanup_cmd.py
- Update fixos/cli/config_cmd.py
- Update fixos/cli/fix_cmd.py
- Update fixos/cli/history_cmd.py
- Update fixos/cli/main.py
- Update fixos/cli/orchestrate_cmd.py
- Update fixos/cli/profile_cmd.py
- ... and 8 more files

## [2.1.28] - 2026-03-15

### Docs
- Update docs/README.md
- Update docs/api-changelog.md
- Update docs/api.md
- Update docs/architecture.md
- Update docs/coverage.md
- Update docs/dependency-graph.md
- Update docs/getting-started.md
- Update docs/modules.md
- Update project/README.md
- Update project/context.md

### Test
- Update test-results/alpine-build.log
- Update test-results/alpine-scan-help.log
- Update test-results/arch-build.log
- Update test-results/arch-scan-help.log
- Update test-results/debian-build.log
- Update test-results/debian-scan-help.log
- Update test-results/fedora-build.log
- Update test-results/fedora-version.log
- Update test-results/ubuntu-build.log
- Update test-results/ubuntu-scan-help.log
- ... and 1 more files

### Other
- Update fixos/cli.py
- Update fixos/diagnostics/service_scanner.py
- Update project/analysis.toon
- Update project/analysis.yaml
- Update project/calls.mmd
- Update project/calls.png
- Update project/compact_flow.mmd
- Update project/compact_flow.png
- Update project/dashboard.html
- Update project/evolution.toon
- ... and 7 more files

## [2.1.27] - 2026-03-15

### Docs
- Update docs/README.md
- Update docs/api-changelog.md
- Update docs/api.md
- Update docs/architecture.md
- Update docs/coverage.md
- Update docs/dependency-graph.md
- Update docs/modules.md
- Update project/README.md
- Update project/context.md

### Test
- Update test-results/fedora-build.log
- Update test-results/fedora-scan-help.log
- Update test-results/ubuntu-build.log

### Other
- Update fixos/diagnostics/flatpak_analyzer.py
- Update project/analysis.toon
- Update project/analysis.yaml
- Update project/calls.mmd
- Update project/calls.png
- Update project/compact_flow.mmd
- Update project/compact_flow.png
- Update project/dashboard.html
- Update project/evolution.toon
- Update project/flow.mmd
- ... and 6 more files

## [2.1.26] - 2026-03-15

### Docs
- Update docker/TEST_RESULTS.md
- Update docs/README.md
- Update docs/architecture.md
- Update docs/modules.md
- Update project/context.md

### Test
- Update test-results/alpine-build.log
- Update test-results/alpine-scan-help.log
- Update test-results/alpine-unit-tests.log
- Update test-results/alpine-version.log
- Update test-results/arch-build.log
- Update test-results/arch-unit-tests.log
- Update test-results/debian-build.log
- Update test-results/fedora-build.log
- Update test-results/fedora-unit-tests.log
- Update test-results/ubuntu-build.log

### Other
- Update docker/test-multi-system.sh
- Update fixos/agent/autonomous.py
- Update fixos/agent/hitl.py
- Update fixos/cli.py
- Update fixos/llm_shell.py
- Update fixos/orchestrator/rollback.py
- Update fixos/plugins/__init__.py
- Update fixos/plugins/base.py
- Update fixos/plugins/builtin/__init__.py
- Update fixos/plugins/builtin/audio.py
- ... and 27 more files

## [2.1.25] - 2026-03-15

### Test
- Update test-results/alpine-build.log
- Update test-results/arch-build.log
- Update test-results/arch-scan-help.log
- Update test-results/arch-unit-tests.log
- Update test-results/arch-version.log
- Update test-results/debian-build.log
- Update test-results/debian-scan-help.log
- Update test-results/debian-unit-tests.log
- Update test-results/debian-version.log
- Update test-results/ubuntu-build.log
- ... and 2 more files

### Other
- Update .env.example
- Update docker/debian/Dockerfile
- Update docker/test-multi-system.sh
- Update docker/ubuntu/Dockerfile
- Update fixos/utils/anonymizer.py

## [2.1.24] - 2026-03-15

### Docs
- Update docker/README.md
- Update docs/CONTRIBUTING.md
- Update docs/README.md
- Update docs/api-changelog.md
- Update docs/api.md
- Update docs/architecture.md
- Update docs/configuration.md
- Update docs/coverage.md
- Update docs/dependency-graph.md
- Update docs/examples/advanced_usage.py
- ... and 6 more files

### Test
- Update test-results/debian-build.log
- Update test-results/debian-scan-help.log
- Update test-results/fedora-build.log
- Update test-results/fedora-scan-help.log
- Update test-results/fedora-unit-tests.log
- Update test-results/fedora-version.log
- Update test-results/ubuntu-build.log
- Update test-results/ubuntu-scan-help.log
- Update test-results/ubuntu-unit-tests.log
- Update test-results/ubuntu-version.log
- ... and 1 more files

### Other
- Update Makefile
- Update docker/alpine/Dockerfile
- Update docker/arch/Dockerfile
- Update docker/debian/Dockerfile
- Update docker/docker-compose.multi-system.yml
- Update docker/fedora/Dockerfile
- Update docker/test-multi-system.sh
- Update docker/ubuntu/Dockerfile
- Update fixos/cli.py
- Update fixos/diagnostics/service_scanner.py
- ... and 17 more files

## [2.1.16] - 2026-02-26

### Summary

feat(build): deep code analysis engine with 2 supporting modules

### Ci

- config: update ci.yml


## [2.1.15] - 2026-02-22

### Summary

fix(goal): CLI interface improvements

### Other

- update fixos/cli.py


## [2.1.14] - 2026-02-22

### Summary

fix(goal): CLI interface improvements

### Other

- update fixos/cli.py


## [2.1.13] - 2026-02-22

### Summary

fix(goal): CLI interface improvements

### Build

- update pyproject.toml

### Other

- update fixos/cli.py


## [2.1.12] - 2026-02-22

### Summary

feat(config): core module improvements

### Build

- update setup.py


## [2.1.11] - 2026-02-22

### Summary

fix(docs): CLI interface improvements

### Docs

- docs: update README
- docs: update TODO.md

### Other

- update fixos/cli.py


## [2.1.10] - 2026-02-22

### Summary

docs(docs): deep code analysis engine with 3 supporting modules

### Docs

- docs: update README
- docs: update TODO.md


## [2.1.9] - 2026-02-18

### Summary

refactor(goal): CLI interface improvements

### Other

- update fixos/agent/hitl.py
- update fixos/cli.py
- update fixos/orchestrator/orchestrator.py
- update fixos/utils/terminal.py
- update requirements.txt


## [2.1.8] - 2026-02-18

### Summary

feat(tests): CLI interface improvements

### Docs

- docs: update README

### Test

- update tests/conftest.py
- update tests/e2e/test_executor.py
- update tests/unit/test_executor.py

### Other

- docker: update docker-compose.yml
- update fixos/agent/hitl.py
- update fixos/cli.py
- update fixos/config.py
- update fixos/diagnostics/system_checks.py
- update fixos/orchestrator/orchestrator.py
- update fixos/utils/anonymizer.py
- update fixos/utils/terminal.py


## [2.1.7] - 2026-02-18

### Summary

fix(tests): CLI interface improvements

### Docs

- docs: update README

### Test

- update tests/e2e/test_cli.py
- update tests/e2e/test_executor.py
- update tests/e2e/test_network_broken.py
- update tests/unit/test_anonymizer.py
- update tests/unit/test_executor.py

### Other

- docker: update Dockerfile


## [2.1.6] - 2026-02-18

### Summary

feat(goal): CLI interface improvements

### Other

- update fixos/agent/hitl.py
- update fixos/cli.py
- update fixos/config.py


## [2.2.0] - 2026-02-18

### Naprawione błędy (Bug Fixes)

- **fix(diagnostics):** `NameError: name '_IS_LINUX' is not defined` w `diagnose_system()` –
  dodano brakujący import `IS_LINUX/IS_WINDOWS/IS_MAC/SYSTEM` z `platform_utils`
- **fix(anonymizer):** ścieżki `/home/user/.pyenv/versions/...` nie były anonimizowane –
  regex `/home/[^\s/\"']+` dopasowywał tylko jeden segment; naprawiono na pełną ścieżkę;
  zmieniono kolejność zastąpień (home path → regex → username)
- **fix(executor):** `apt-get install` bez flagi `-y` powodował interaktywny prompt i abort –
  dodano metodę `_make_noninteractive()` automatycznie wstrzykującą `-y` dla apt/apt-get/dnf/yum
- **fix(executor):** `sudo systemctl --user` powodował błąd DBUS (`$DBUS_SESSION_BUS_ADDRESS not defined`) –
  `needs_sudo()` teraz pomija `systemctl --user` (user-scope nie wymaga sudo)

### Dodane (Added)

- **feat(cli):** `fixos` bez argumentów wyświetla stylizowany ekran powitalny z listą komend,
  aktualnym statusem (provider, API key, .env) i kontekstowymi wskazówkami
- **feat(cli):** nowa komenda `fixos llm` – lista 12 providerów LLM z:
  - opisem, modelem domyślnym, zmienną env
  - klikalnym URL do strony generowania klucza API
  - oznaczeniami FREE/PAID i aktywnym providerem (`◀ aktywny`)
  - gotowymi komendami do skopiowania
  - flagą `--free` filtrującą tylko darmowe providery
- **feat(config):** rozszerzono `PROVIDER_DEFAULTS` z 5 do 12 providerów:
  anthropic, mistral, groq, together, cohere, deepseek, cerebras
- **feat(token):** auto-detekcja providera po prefiksie klucza rozszerzona o `sk-ant-` (Anthropic) i `gsk_` (Groq)
- **feat(hitl):** koloryzowany markdown output odpowiedzi LLM (ANSI):
  - 🔴/🟡/🟢 severity z kolorami
  - `` `inline code` `` → cyan, `**bold**` → biały bold
  - bloki kodu z ramkami box-drawing (`┌─ bash ─┐` / `│` / `└─┘`)
  - stdout/stderr z kolorowymi ramkami i tłem
- **feat(cli):** nowe logo ASCII fixOS zastępuje stare `fixfedora`
- **feat(providers):** `fixos providers` zaktualizowany do nowego formatu z FREE/PAID badge

### Testy (Tests)

- Dodano testy jednostkowe dla nowych funkcji anonymizera (pyenv paths, kolejność zastąpień)
- Dodano testy jednostkowe dla `CommandExecutor._make_noninteractive()` i `needs_sudo()`
- Dodano testy e2e dla scenariusza broken-network
- Dodano testy e2e dla CLI (welcome screen, llm command, token set)
- Dodano testy e2e dla executora (apt-get -y injection, systemctl --user bez sudo)
- Dodano Docker environment `broken-network`

## [2.1.5] - 2026-02-18

### Summary

fix(build): configuration management system

### Docs

- docs: update README

### Test

- update tests/test_fixos.py

### Build

- update setup.py

### Other

- update .gitignore
- update LICENSE
- update MANIFEST.in
- build: update Makefile
- docker: update Dockerfile
- docker: update Dockerfile
- docker: update Dockerfile
- docker: update Dockerfile
- docker: update docker-compose.yml
- update fixos.conf.example
- ... and 6 more


## [2.1.4] - 2026-02-18

### Summary

fix(goal): CLI interface improvements

### Other

- update fixos/cli.py
- update fixos/llm_shell.py


## [2.1.3] - 2026-02-18

### Summary

refactor(docs): CLI interface improvements

### Docs

- docs: update CONTRIBUTING.md
- docs: update INSTALL.md
- docs: update README

### Other

- update LICENSE
- update fixos/agent/autonomous.py
- update fixos/cli.py
- update fixos/diagnostics/system_checks.py
- update fixos/llm_shell.py
- update fixos/system_checks.py
- update fixos/utils/web_search.py


## [2.1.1] - 2026-02-18

### Breaking Changes

- **Package renamed**: `fixfedora` → `fixos`
- **Cross-platform support**: Linux, Windows, macOS

### Added

- **Cross-platform diagnostics** for Linux/Windows/macOS
- **platform_utils.py** module with OS detection, elevation commands, package manager detection
- **Interactive action menu** in HITL mode: `[D]` describe problem, `[1-N]` select fix, `[A]` all, `[S]` skip, `[!cmd]` run command
- **Markdown-formatted output** for command results (stdout/stderr in code blocks)
- **OS-specific diagnostics**: WMI (Windows), system_profiler (macOS), systemd/journal (Linux)

### Changed

- Class `FixFedoraConfig` → `FixOsConfig`
- CLI command `fixfedora` → `fixos`
- All imports updated from `fixfedora` to `fixos`
- Documentation updated for cross-platform support
- LLM exception handling now mock-safe (type-name matching instead of hardcoded classes)

### Removed

- Duplicate `fixfedora/` package directory
- Duplicate `fixfedora.egg-info/`
- Old `.venv/` (keeping `venv/`)

---

# Changelog

Wszystkie istentne zmiany projektu fixos.
Format oparty na [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [2.0.0] – 2025-06

### Dodane
- Moduł diagnostyki **audio** (ALSA, PipeWire, SOF firmware, mikrofon)
- Moduł diagnostyki **thumbnails** (ffmpegthumbnailer, totem-nautilus, cache ~/.cache/thumbnails)
- Moduł diagnostyki **hardware** (DMI, BIOS, GPU, touchpad, ACPI, czujniki)
- Tryb agenta **Human-in-the-Loop** (HITL) – użytkownik zatwierdza każdą akcję
- Tryb agenta **Autonomous** – protokół JSON (`EXEC`/`SEARCH`/`SKIP`/`DONE`), lista zabronionych komend
- Obsługa wielu **providerów LLM**: Google Gemini (domyślny), OpenAI, xAI, OpenRouter, Ollama
- Domyślny model: **gemini-2.5-flash-preview-04-17**
- **Zewnętrzne źródła wiedzy** jako fallback: Bugzilla, fora, Arch Wiki, GitHub Issues, DuckDuckGo, SerpAPI
- Podgląd **zanonimizowanych danych** dla użytkownika przed wysłaniem do LLM + raport co zamaskowano
- Nowe komendy CLI: `token set/show/clear`, `config show/init/set`, `providers`, `test-llm`, `scan`, `fix`
- Konfiguracja przez **plik .env** (python-dotenv)
- **3 środowiska Docker** dla testów: `broken-audio`, `broken-thumbnails`, `broken-full`
- **Testy e2e i unit** z fixtures i mock LLM (pytest + pytest-mock)
- `pyproject.toml` jako standard pakietowania

### Zmienione
- Przepisana architektura na moduły: `agent/`, `diagnostics/`, `providers/`, `utils/`
- Anonimizacja teraz zwraca `tuple(anon_str, AnonymizationReport)` z kategoryzacją
- LLMClient z retry logic (3 próby), obsługą rate limit, streamingiem
- Timeout sesji przez `signal.SIGALRM` z graceful shutdown (Linux/macOS)

### Usunięte
- Monolityczny `diagnose.py` i `llm_shell.py` z v1.0
- Zależność od `tabulate` (zbędna)

---

## [1.0.0] – 2025-05

### Dodane
- Podstawowa diagnostyka systemu (CPU, RAM, dyski, usługi)
- Anonimizacja IP, hostname, ścieżek
- Interaktywny shell LLM z timeoutem 1h
- CLI: `fixos --token sk-...`
- Obsługa OpenAI API
- `setup.py`, `requirements.txt`
