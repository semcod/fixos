---
{
  "schema": "wellmanifest.docs/document/v2",
  "id": "fixos-auto-lockerless-followup",
  "kind": "analysis",
  "version": 1,
  "title": "FixOS Auto i Lockerless po weryfikacji na hoście",
  "status": "proposed",
  "owner": "semcod/fixos",
  "scope": "repository",
  "updated": "2026-12-18",
  "source_revision": "1cd4cce562257e9355bcd951d8103addb5a3787f",
  "priority": "P2",
  "evidence": [
    "https://github.com/semcod/fixos/pull/288",
    "https://github.com/semcod/fixos/pull/300",
    "https://github.com/semcod/fixos/pull/301"
  ]
}
---

# FixOS Auto i Lockerless po weryfikacji na hoście

<!-- docs:section summary -->
## Wykonane

ApiFit 0.4.1 w środowisku FixOS rozpoznaje polecenia diagnostyczne. Lokalny
UriBus przyjął zdarzenie o stanie zasobów. FixOS pobrał z Lockerless klucz
OpenRouter, a serwer potwierdził jego ważność. [Instrukcja](../lockerless-integrations.md)

Automatyczne czyszczenie odzyskało 2,3 GiB na `/`. Usunięto cache i dwie
wyłączone rewizje Snap. Journald zmniejszył się do około 437 MiB. PR #301
rozdzielił ocenę presji od celu wolnego miejsca, włączył żądaną analizę także
po pominięciu sprzątania i skorygował odzysk do zera w sesji bez akcji.

<!-- docs:section details -->
## Otwarte zgłoszenia

| Zgłoszenie | Do ukończenia |
| --- | --- |
| [FixOS #302](https://github.com/semcod/fixos/issues/302) | Wymusić symulację `--dry-run` we wszystkich ścieżkach wykonania HITL. |
| [FixOS #303](https://github.com/semcod/fixos/issues/303) | Wyświetlać opcje diagnostyczne z nagłówków oznaczonych emoji. |
| [FixOS #304](https://github.com/semcod/fixos/issues/304) | Objąć skan stanu w triage budżetem i jawnie raportować wynik częściowy. |
| [FixOS #305](https://github.com/semcod/fixos/issues/305) | Maskować identyfikatory dysków LVM i krótkie identyfikatory systemu plików. |
| [FixOS #306](https://github.com/semcod/fixos/issues/306) | Ustalić zajęcie dysku według źródeł i przedstawić operatorowi konkretne dalsze działania. |
| [FixOS #307](https://github.com/semcod/fixos/issues/307) | Powiązać testowane źródło z zawartością dystrybuowanego koła Python. |
| [FixOS #308](https://github.com/semcod/fixos/issues/308) | Wpisać raport do indeksu dokumentacji po zwolnieniu rezerwacji indeksu. |
| [URTLog #283](https://github.com/uritime/urtlog/issues/283) | Uwierzytelniać klientów dzierżaw Lockerless na współdzielonym UriBus. |
| [Lockerless Python #5](https://github.com/lockerless/lockerless-py/issues/5) | Domknąć indeksy dokumentacji i błędów, metadane wydania oraz powiązanie Planfile. |

Centralna kolejka Coding Agent potwierdziła pięć powiązań. FixOS #302–305
odpowiadają kolejno PLF-37141–37144, a FixOS #307 to PLF-37145. W chwili
odczytu wszystkie miały stan `open`.

<!-- docs:section validation -->
## Dowody i ograniczenia

Przeszło 59 testów integracji FixOS, 5 testów adaptera Lockerless i 68 testów
poprawki Auto. OpenRouter zwrócił HTTP 200 w teście uwierzytelnienia bez
wnioskowania. Test na hoście z celem 20 GiB potwierdził stan
`disk_pressure_remaining` oraz 0 B odzyskanych po pominięciu czyszczenia.

Podczas przeglądu `/` miał około 27 GiB wolnego i 99% według `df`. Pomiar
Dockera przekroczył budżet czasu, a skan domowy był częściowy. Rozmiar aktywnego
sysloga nie wystarcza do wyjaśnienia zajętości. Kontrole pakietowania wykazały
rozbieżność lokalnego koła FixOS oraz braki formalne w Lockerless Python.
Kontrola dokumentacji wskazała brak wpisu w indeksie zarezerwowanym dla
raportu o presji hosta (ticket 220). Zależność jest opisana w FixOS #308.

<!-- docs:section risks -->
## Kolejność dalszych prac

Najpierw zabezpieczyć symulację HITL i anonimizację oraz ustalić źródła presji
dyskowej. Dalsze usuwanie danych wymaga wyboru konkretnych kandydatów przez
operatora. FixOS może pobierać klucz bezpośrednio przez `lockerless exec`.
Udostępnienie dzierżaw na współdzielonym UriBus zależy od weryfikacji
uwierzytelnienia klientów. Import rzeczywistych haseł z GNOME Keyring wymaga
wskazania usługi przez właściciela.
