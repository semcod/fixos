---
{
  "schema": "wellmanifest.docs/document/v1",
  "id": "storage-triage",
  "kind": "information",
  "scope": "repository",
  "version": 3,
  "title": "Diagnostyka dużych plików i decyzje bez LLM",
  "status": "proposed",
  "owner": "semcod/fixos",
  "created": "2026-11-04",
  "updated": "2027-01-01",
  "review_after": "2027-02-01",
  "source_revision": "fc54d48e496c14bfec7a3cedccca6bc790bb315f",
  "affected_repositories": [
    "semcod/fixos"
  ],
  "evidence": [
    "https://github.com/semcod/fixos/blob/cfeea5b8060082350c185b00e300641a46cc64b3/fixos/diagnostics/large_files.py",
    "https://github.com/semcod/fixos/blob/d039c49b4f290657bb7ddcab92bd7c9b30f28e85/tests/unit/test_large_file_triage.py",
    "https://github.com/semcod/fixos/blob/d039c49b4f290657bb7ddcab92bd7c9b30f28e85/fixos/diagnostics/large_files.py",
    "https://github.com/semcod/fixos/blob/fc54d48e496c14bfec7a3cedccca6bc790bb315f/fixos/uriflow.py",
    "https://github.com/semcod/fixos/blob/fc54d48e496c14bfec7a3cedccca6bc790bb315f/fixos/diagnostics/storage_pressure.py",
    "https://github.com/semcod/fixos/blob/fc54d48e496c14bfec7a3cedccca6bc790bb315f/fixos/diagnostics/memory_pressure.py"
  ]
}
---

# Diagnostyka dużych plików i decyzje bez LLM

<!-- docs:section purpose -->
## Cel

`fixos storage` znajduje duże pliki i grupuje je do szybkiego przeglądu.
Wyjaśnia rolę danych i powód proponowanej decyzji. Nie usuwa plików ani nie
uruchamia procedur czyszczenia. Silnik reguł działa lokalnie bez LLM, kluczy API
i wywoływania poleceń zewnętrznych.

<!-- docs:section scope -->
## Zakres

Domyślnie badany jest katalog domowy, jeden system plików, pliki **ściśle
większe niż 500 MB** (500 000 000 B). Podaj konkretne katalogi albo `/` dla
diagnostyki hosta. Dowiązania symboliczne oraz wirtualne `/proc`, `/sys`, `/dev`
i `/run` nie są rekursywnie skanowane jako dane użytkownika. `/proc` jest
osobno odczytywany dla dowodów aktywnego użycia.

<!-- docs:section evidence -->
## Dowody

Źródło początkowe: ticket-124, cfeea5b; dokumentacja ticket-125.
Weryfikacja i poprawka aliasów: ticket-127, commit wskazany w metadanych.
**55 testów obszaru PASS**, pełny zestaw **1119 PASS, 5 istniejących pominięć,
16 domyślnych wyłączeń**; natywna bramka governance i Ruff PASS.
Aktualizacja dokumentacji i buildu z wersją 2.3.0: ticket-128 / PLF-21811.
Stan commitu, PR, merge i instalacji należy sprawdzać oddzielnie; dokument
nie jest dowodem wdrożenia tej wersji na komputerze lub urządzeniu IMG.

<!-- docs:section content -->
## Użycie i decyzje

```bash
# Szybki przegląd katalogu domowego
fixos storage

# Wybrane katalogi, największe 100 plików w zaobserwowanym zakresie
fixos storage ~/Downloads ~/github --limit 100 --max-seconds 60

# Raporty w nowych plikach; istniejący plik nie jest nadpisywany
fixos storage ~/Downloads --json --output przeglad.json
fixos storage ~/Downloads --format csv --output przeglad.csv
fixos storage ~/Downloads --format html --output przeglad.html

# Dłuższy, nadal ograniczony skan hosta
fixos storage / --max-seconds 300 --max-entries 5000000 --limit 100
```

Raport HTML ma rozwijane grupy, wyszukiwanie po ścieżce i uzasadnieniu,
filtr decyzji oraz eksport zaznaczonych ścieżek do osobnego JSON. Ten wybór
tworzy listę do dalszego przeglądu; `authorizedDelete` pozostaje `false`.

| Decyzja | Znaczenie | Przykłady i następny krok |
| --- | --- | --- |
| `protected` | Zachowaj na podstawie wykrytego kontekstu lub użycia. | Aktywny swap, otwarty/mapowany plik, baza danych, Git/worktree, historia IDE, kopia zapasowa, trwały stan aplikacji. |
| `manager-review` | Potrzebna kontrola zależności przez właściciela magazynu. | Modele i aliasy, warstwy kontenerów, obrazy VM/IMG, skompresowane obrazy, artefakty wydań. Sprawdź manifesty, piny, backing chain i retencję. |
| `review` | Plik do decyzji człowieka, z niepotwierdzonymi zależnościami. | Duże archiwa, multimedia, logi, dane o nieznanej roli lub przypuszczalny cache. Sprawdź przeznaczenie i odtwarzalność. |

Reguły mają stałe identyfikatory i ustaloną kolejność: pozytywny dowód
ochrony ma pierwszeństwo przed heurystyką cache. Te same fakty dają tę samą
decyzję. To wyjaśnialny system reguł, bez modelu językowego.

JSON `fixos.storage-triage/v1` zawiera m.in.:

- Ścieżkę, typ i źródło rozpoznania typu: sygnatura do 32 B, rozszerzenie
  albo brak rozpoznania; właściciela, mtime i liczbę dni od modyfikacji.
- Bajty logiczne i przydzielone bloki, rozpoznanie plików rzadkich oraz
  hardlinki według pary device/inode. Znane ścieżki hardlinków są podane
  z informacją o możliwej niepełności. Każdy wykryty alias jest oceniany;
  obowiązuje najsilniejsza decyzja: `protected`, potem `manager-review`,
  następnie `review`. `decision_path` wskazuje ścieżkę uzasadniającą wybór.
  Tabela, HTML i CSV pokazują aliasy, ścieżkę decyzji oraz czas obserwacji UTC.
- Dowód aktywnego swapu i PID-y procesów trzymających deskryptor lub mapowanie.
  Niepełny dostęp, limity i znikające procesy są raportowane.
- Grupowanie według decyzji, typu, lokalizacji/repozytorium i właściciela.
- Status skanu, liczbę wpisów, błędy odczytu, pominięcia i limit wyników.
  Największe pliki są wybierane ze wszystkich zaobserwowanych plików,
  bez zatrzymania po pierwszych N trafieniach.

`reclaimable_bytes` pozostaje niepotwierdzone. `reclaim_upper_bound_bytes`
jest co najwyżej górną granicą przydzielonych bloków dla pojedynczego linku
pliku do przeglądu. Nie jest obietnicą odzysku. Dla danych chronionych,
magazynów zależnych i hardlinków nie sugeruje się takiego odzysku.

### Cała analiza jednym poleceniem: `fixos flow`

Przepływ wykonuje kolejno pomiar, znalezienie przyczyny i plan, a na życzenie także
usunięcie i sprawdzenie wyniku. Działa bez LLM. Przepływ `storage` dotyczy dysku
i katalogów tymczasowych, a `memory` tylko opisuje RAM i swap.

Powód powstania: 31 grudnia 2026 na `/tmp` skończył się limit liczby plików (i-węzłów),
choć miejsce było wolne, a przyczynę trzeba było ustalić ręcznie.

```bash
fixos flow list
fixos flow run storage
fixos flow run storage --set path=/tmp
fixos flow run storage --apply
fixos flow run memory
```

Bez `--apply` polecenie tylko pokazuje wynik. Z `--apply` pyta o zgodę na plan, który
właśnie pokazało. `--json` zwraca cały przebieg, a `--set nazwa=wartość` ustawia parametr
kroków, na przykład `max_seconds=600` dla dużego dysku.

#### Kroki przepływu `storage`

| Krok | Co robi |
| --- | --- |
| `observe` | Mierzy miejsce i liczbę plików, wskazuje bliższy limit i tempo wzrostu. |
| `consumers` | Pokazuje największe katalogi, czas ostatniej zmiany i procesy, które ich używają. |
| `classify` | Oddziela pozostałości po testach od danych, które musi ocenić człowiek. |
| `plan` | Podaje dokładną listę usunięć i jej skrót. |
| `apply` | Sprawdza każdy katalog ponownie i usuwa tylko niezmienione i nieużywane. |
| `verify` | Mierzy jeszcze raz i porównuje z początkiem. |

Katalog trafia do planu tylko wtedy, gdy spełnia wszystkie warunki: ma znaną nazwę
katalogu testowego, należy do bieżącego użytkownika, jest dość stary i żaden widoczny
proces go nie używa. fixOS sprawdza katalog roboczy, otwarte pliki, argumenty
i zmienne środowiskowe procesów. Sam rozmiar ani wiek nie wystarcza.

#### Pliki w pamięci

`/tmp` bywa systemem plików w RAM. Te pliki zajmują pamięć, choć nie należą do żadnego
procesu. Przepływ `memory` pokazuje je osobno i podaje polecenie, które je zbada.

#### Własny przepływ

```yaml
flow:
  id: tylko-tmp
do:
  - id: observe
    uri: fixos://storage/observe
    operation: storage_observe
    kind: query
    with: {path: /tmp}
  - id: consumers
    uri: fixos://storage/consumers
    operation: storage_consumers
    kind: query
    after: observe
```

Plik uruchamia `fixos flow run tylko-tmp.uri.flow.yaml`. Krok może wskazać tylko operację
z rejestru `fixos/poa_registry.py`, która ma wykonawcę w `fixos/uriflow.py`. Plik nie może
zawierać poleceń. Pola `operation` i `kind` są w fixOS opcjonalne, ale wymaga ich `uri2flow`.

Klient MCP może wywołać osobno każdy krok odczytu. Usuwania przez MCP nie ma.

#### Ograniczenia przepływów

- Usuwanie wymaga `/proc`, więc działa tylko w Linuksie. Gdzie indziej plan jest pusty.
- Procesów innych użytkowników nie widać w całości. Dlatego plan obejmuje tylko
  rozpoznane katalogi testowe bieżącego użytkownika.
- Miejsca na dużym dysku przepływ nie zwalnia; podaje polecenia `fixos cleanup`
  i `fixos run-scratch`.
- `uri2flow` wczytuje i rozwija te pliki, ale pełna walidacja w `uri3` nie zna jeszcze
  schematu `fixos`.

<!-- docs:section limitations -->
## Ograniczenia

Domyślny budżet to 30 s i 200 000 wpisów, wynik do 50 plików. Część czasu
jest zarezerwowana na aktywne użycie. Limity kooperacyjne nie przerywają
pojedynczego blokującego wywołania systemowego na uszkodzonym lub wolnym FS.
`partial` i `results_truncated` oznaczają różne rzeczy: niepełny zakres skanu
oraz ograniczoną liczbę prezentowanych trafień. Brak trafień w niepełnym
skanie nie jest pełnym rozliczeniem zajętości dysku.

Brak wykrytego procesu nie dowodzi nieużywania danych. Kontrola `/proc`
widzi tylko dostępne przestrzenie nazw i jest ograniczona liczbą odczytów.
mtime nie oznacza ostatniego użycia. Reflinki, snapshoty, kompresja i równoległe
zapisy mogą zmienić faktyczny odzysk względem `st_blocks`. GB=10^9 B,
GiB=2^30 B. Starsze pola DiskAnalyzer zachowują dotychczasowe binarne jednostki.

Same modele, obrazy i kontenery nie są jeszcze analizowane przez natywne API
ich menedżerów. Obecna wersja wskazuje potrzebną kontrolę zależności i nie
przedstawia nieznanych danych jako automatycznie usuwalnych.

<!-- docs:section next_actions -->
## Następne kroki

Otwórz HTML albo porównaj grupy w terminalu, wybierz zakres do dalszego
sprawdzenia i wykonaj wskazane kontrole właściciela danych. Przed ewentualnym
usuwaniem trzeba ponownie odczytać stan dokładnego celu.
[Analiza dalszych usprawnień](../analysis/storage-diagnostics.md).

<!-- docs:section history -->
## Historia

- Wersja 1: pierwotny zakres cfeea5b, ticket-125.
- Wersja 2: ochrona kontekstu aliasów d039c49, aktualizacja dowodów i wydanie 2.3.0 w ticket-128. Liczby testów opisują sprawdzony commit aplikacyjny, nie dowodzą publikacji pakietu na PyPI.
- Wersja 3: opis `fixos flow` (kod w ticket-270, opis w ticket-272).
