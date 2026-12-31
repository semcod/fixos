---
{
  "schema": "wellmanifest.docs/document/v1",
  "id": "uri-flows",
  "kind": "information",
  "version": 1,
  "title": "Przepływy URI: dysk i pamięć",
  "status": "proposed",
  "owner": "semcod/fixos",
  "created": "2026-12-31",
  "updated": "2026-12-31",
  "review_after": "2027-01-31",
  "source_revision": "fc54d48e496c14bfec7a3cedccca6bc790bb315ficket/270-uri-flows",
  "affected_repositories": [
    "semcod/fixos"
  ],
  "evidence": [
    "https://github.com/semcod/fixos/blob/fc54d48e496c14bfec7a3cedccca6bc790bb315ficket/270-uri-flows/fixos/uriflow.py",
    "https://github.com/semcod/fixos/blob/fc54d48e496c14bfec7a3cedccca6bc790bb315ficket/270-uri-flows/fixos/diagnostics/storage_pressure.py",
    "https://github.com/semcod/fixos/blob/fc54d48e496c14bfec7a3cedccca6bc790bb315ficket/270-uri-flows/fixos/diagnostics/memory_pressure.py",
    "https://github.com/semcod/fixos/blob/fc54d48e496c14bfec7a3cedccca6bc790bb315ficket/270-uri-flows/tests/unit/test_storage_pressure.py"
  ]
}
---

# Przepływy URI: dysk i pamięć

<!-- docs:section purpose -->
## Cel

`fixos flow` wykonuje całą analizę jednym poleceniem: mierzy, znajduje przyczynę,
układa plan, a na życzenie wykonuje go i sprawdza wynik. Działa bez LLM.

<!-- docs:section scope -->
## Zakres

Są dwa wbudowane przepływy: `storage` (dysk i katalogi tymczasowe) oraz `memory`
(RAM i swap). Przepływ `storage` usuwa tylko pozostałości po zakończonych testach.
Przepływ `memory` niczego nie zmienia.

<!-- docs:section evidence -->
## Dowody

31 grudnia 2026 na `/tmp` skończył się limit liczby plików (i-węzłów), choć miejsce
było wolne. Programy zgłaszały „No space left on device”. Przyczynę trzeba było
ustalić ręcznie. Przepływ `storage` powtarza te same kroki; na tym komputerze podgląd
trwał 28 sekund.

<!-- docs:section content -->
## Użycie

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

### Kroki przepływu `storage`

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

### Pliki w pamięci

`/tmp` bywa systemem plików w RAM. Te pliki zajmują pamięć, choć nie należą do żadnego
procesu. Przepływ `memory` pokazuje je osobno i podaje polecenie, które je zbada.

### Własny przepływ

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

<!-- docs:section limitations -->
## Ograniczenia

- Usuwanie wymaga `/proc`, więc działa tylko w Linuksie. Gdzie indziej plan jest pusty.
- Procesów innych użytkowników nie widać w całości. Dlatego plan obejmuje tylko
  rozpoznane katalogi testowe bieżącego użytkownika.
- Miejsca na dużym dysku przepływ nie zwalnia; podaje polecenia `fixos cleanup`
  i `fixos run-scratch`.
- `uri2flow` wczytuje i rozwija te pliki, ale pełna walidacja w `uri3` nie zna jeszcze
  schematu `fixos`.

<!-- docs:section next_actions -->
## Następne kroki

Zarejestrować schemat `fixos` w `uri3`, aby pełna walidacja `uri2flow` przechodziła.

<!-- docs:section history -->
## Historia

- 2026-12-31, wersja 1: pierwszy opis (ticket-272, kod w ticket-270).
