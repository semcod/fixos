---
{
  "schema": "wellmanifest.docs/document/v2",
  "id": "host-pressure-maintenance",
  "kind": "analysis",
  "version": 1,
  "title": "Obciążenie nvidia i odraczanie prac w tle",
  "status": "implemented",
  "owner": "semcod/fixos",
  "scope": "repository",
  "updated": "2026-12-12",
  "source_revision": "8fd7fd7c26e6392ccf00d1c15f7fea2bc7594125",
  "priority": "P2",
  "evidence": [
    "http://127.0.0.1:18880/api/state",
    "http://127.0.0.1:18890/api/optimization",
    "http://127.0.0.1:18799/v1/evaluation/circuit-breaker?target_urn=urn:fixos:maintenance:nvidia"
  ]
}
---

# Obciążenie nvidia i odraczanie prac w tle

<!-- docs:section summary -->
## Stan hosta

12 grudnia 2026 o 10:06 CET PortalHub pokazał load 37,3 przy 16 logicznych CPU, 96,6% zajętego swapu, 27,7 GiB dostępnego RAM-u i 56,4 GiB wolnego miejsca na dysku systemowym. CPU PSI some za 60 s wynosiło 34,3%. Kolejne próbki pokazały także okresy wysokiego IO PSI full, do 12,7% za 60 s.

<!-- docs:section details -->
## Przyczyny i wdrożenie

Pomiar różnic liczników procesów wykazał jednoczesne obciążenie centralnego Planfile, szybkiego wykonawcy OneDev, Docker Engine, walidatora, agentów i indeksowania. W próbce z Planfile powtarzały się odczyty list zgłoszeń i zapisy zgłoszeń. Najwyższy RSS pojedynczego procesu Cline przekraczał 6 GiB. Wysoki swap opisuje stan nagromadzony w czasie. Decyzję o odroczeniu oparto na bieżącym PSI.

HostGuard odczytuje liczniki jądra. FixOS używa okien 10 s i 60 s do oceny presji. Odracza tylko start indeksowania Subactor Search, które ma własny timer. Próby wracają co 10 min, a maksymalny okres odroczenia wynosi 20 min. OQLLM czyta oceny hosta przez UriBus w trybie doradczym. PortalHub wykrywa panel FixOS na lokalnym porcie 18890. Panel udostępnia scenariusz CoTutorial ze sprawdzeniem JSON.

Dalszy zysk można uzyskać przez rozłożenie cyklicznych odczytów Planfile w czasie, ograniczenie zdublowanego odpytywania i wyrównanie startów zadań CI. Tę zmianę należy mierzyć czasem kolejki i opóźnieniem obsługi zgłoszeń.

<!-- docs:section validation -->
## Dowody działania

O 10:21 CET bramka FixOS zapisała odroczenie z powodu `ioFull`. Systemd pominął start indeksowania i wyznaczył kolejną próbę. PortalHub rozpoznał tytuł panelu i zwrócił HTTP 200. CoTutorial zakończył odczyt statusem `completed`. UriBus zarejestrował ocenę FixOS. Testy objęły przejściową presję, pełny swap, granicę odroczenia, braki danych i idempotencję.

<!-- docs:section risks -->
## Zakres i wycofanie

Pojedyncze odroczenie potwierdza działanie bramki. W kolejnej próbce, około 10:24 CET, load wynosił 27,5, swap był zajęty w 99,8%, a IO PSI full za 60 s wynosiło 16,0%. Długoterminowy wpływ na load i opóźnienia wymaga porównania kolejnych cykli. Panel działa lokalnie przez katalog PortalHub. Usunięcie pliku `99-fixos-pressure-admission.conf` z katalogu ustawień użytkownika dla indeksowania i przeładowanie systemd przywraca wcześniejszą częstotliwość startu.
