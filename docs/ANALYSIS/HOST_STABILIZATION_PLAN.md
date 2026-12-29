---
{
  "schema": "wellmanifest.docs/document/v2",
  "id": "host-stabilization-plan",
  "kind": "analysis",
  "version": 1,
  "title": "Plan odciążenia pamięci i procesora hosta",
  "status": "proposed",
  "owner": "semcod/fixos",
  "scope": "repository",
  "updated": "2026-12-30",
  "source_revision": "06a8798f19dce21db9edff739d775f314c700459",
  "priority": "P1",
  "evidence": [
    "https://github.com/semcod/fixos/blob/main/docs/ANALYSIS/HOST_PRESSURE_MAINTENANCE.md",
    "https://github.com/semcod/fixos/blob/main/docs/ANALYSIS/ROOT_STORAGE_ATTRIBUTION.md"
  ]
}
---

# Plan odciążenia pamięci i procesora hosta

<!-- docs:section summary -->
## Wniosek

Pomiar z 29/30 grudnia 2026 (23:54–00:03 CET) był tylko do odczytu. Swap jest pełny: 39,9 z 40 GiB. Najwięcej da przeniesienie plików emulatora z `/tmp` na dysk oraz zamknięcie nieużywanych kart Chrome. Zmiana częstotliwości timerów da mało. Nic nie zostało zatrzymane ani usunięte. Każdy krok poniżej wymaga zgody właściciela.

<!-- docs:section details -->
## Pomiar i kolejność działań

| Miara | Wynik |
| --- | --- |
| Load przy 16 CPU | 83 / 75 / 60 |
| Użycie CPU przez 40 s | 15,3 z 16 rdzeni |
| CPU PSI some, 60 s | 70% |
| IO PSI full, 60 s | 2,3% |
| Dostępny RAM | 24 z 61 GiB |
| `/tmp` (tmpfs, limit 31 GiB) | 17 GiB |
| Wolny dysk | 36 GiB (99% zajęte) |

`/tmp` jest w pamięci. Pliki, których nie widać w `Shmem` (6 GiB), trafiły do swapu. To szacunkowo 11 GiB.

| Krok | Działanie | Możliwy efekt | Decyduje |
| --- | --- | --- | --- |
| 1 | Usunąć katalogi zakończonych prób emulatora Androida, nowe próby zapisywać na dysku | do 12 GiB pamięci | właściciel prób |
| 2 | Zamknąć nieużywane karty Chrome (327 procesów kart) | do 6,6 GiB swapu i 2 GiB RAM | użytkownik |
| 3 | Zwolnić bezczynny model Ollama i skrócić `OLLAMA_KEEP_ALIVE` z 24 h | 2,1 GiB swapu | właściciel hosta |
| 4 | Ograniczyć liczbę równoległych agentów i audytów floty | zależnie od liczby | właściciel hosta |
| 5 | Ustalić limit `/tmp` dla prób i alarm przy 8 GiB | zapobiega powrotowi | FixOS, osobny ticket |

Obciążenie CPU jest rozproszone. Czternaście największych usług i sesji zużywa razem 7,2 rdzenia, żadna nie przekracza jednego. Zadania cykliczne użytkownika zużyły w 30 minut średnio 1,1 rdzenia. Most OneDev–URTLog startuje co około 6 s, ale jego koszt jest mały.

<!-- docs:section validation -->
## Sprawdzenie po każdym kroku

Po kroku trzeba odczekać 10 minut i powtórzyć pomiar: `free -h`, `df -h /tmp`, `/proc/pressure/{cpu,memory,io}`, stan kontenerów i nieudanych usług. Proponowany cel to swap poniżej 70%, `/tmp` poniżej 8 GiB i CPU PSI some poniżej 40%. Jeśli usługa przestanie być zdrowa, dalsze kroki się wstrzymuje.

Zajęty swap nie opróżni się sam po zwolnieniu RAM. Spadnie od razu tylko po usunięciu plików z `/tmp` albo zamknięciu procesów.

<!-- docs:section risks -->
## Granice i cofnięcie

- Nie wykonywać `swapoff`, dopóki dostępny RAM jest mniejszy od zajętego swapu. Może to zatrzymać procesy.
- Nie usuwać katalogu próby, która działa lub nie ma zachowanych dowodów. Usunięcia nie da się cofnąć.
- Przeniesienie prób na dysk zużywa około 1,3 GiB na próbę. Najpierw trzeba odzyskać miejsce na dysku.
- Karty Chrome można przywrócić z historii, ale niezapisane formularze przepadną.
- Zmianę `OLLAMA_KEEP_ALIVE` cofa usunięcie dodanego pliku ustawień i restart usługi. Pierwsze zapytanie po przerwie będzie wolniejsze.

Lista kandydatów do odzyskania miejsca na dysku powstaje osobno. Ten plan jej nie zastępuje.
