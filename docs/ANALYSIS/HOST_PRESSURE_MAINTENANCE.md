---
{
  "schema": "wellmanifest.docs/document/v2",
  "id": "host-pressure-maintenance",
  "kind": "analysis",
  "version": 3,
  "title": "Obciążenie nvidia i odraczanie prac w tle",
  "status": "implemented",
  "owner": "semcod/fixos",
  "scope": "repository",
  "updated": "2026-12-21",
  "source_revision": "8fd7fd7c26e6392ccf00d1c15f7fea2bc7594125",
  "priority": "P2",
  "evidence": [
    "github://semcod/fixos/commit/8fd7fd7c26e6392ccf00d1c15f7fea2bc7594125",
    "artifact://portalhub/nvidia/2026-12-12/api-state",
    "artifact://fixos/nvidia/2026-12-12/api-optimization",
    "artifact://hostguard/nvidia/2026-12-12/circuit-breaker"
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

Drugi etap objął Ops Observer. W jednej próbce sprzed zmiany wysłał 90 żądań `POST /tickets` odrzuconych kodem 422 w trzy minuty. Wdrożenie rewizji `44927c4` przeniosło metadane do `source.context`, ograniczyło próby po błędzie walidacji i pomija odczyt Planfile, gdy nie ma nowych zdarzeń. Obecny centralny Planfile nie obsługuje `trigger_events`. Obserwator zachowuje taki kontrakt incydentu i czeka do pięciu minut przed ponowieniem.

Eksport MaskFleet zachowuje cykl pięciominutowy i startuje w 45. sekundzie zamiast w pełnej minucie. Czyszczenie obrazów OneDev przeniesiono na 01:10–01:30 CET, poza okno nocnego audytu. Timer wykonał jednorazowe nadrobienie terminu po przeładowaniu, z zerową liczbą usunięć.

<!-- docs:section validation -->
## Dowody działania

O 10:21 CET bramka FixOS zapisała odroczenie z powodu `ioFull`. Systemd pominął start indeksowania i wyznaczył kolejną próbę. PortalHub rozpoznał tytuł panelu i zwrócił HTTP 200. CoTutorial zakończył odczyt statusem `completed`. UriBus zarejestrował ocenę FixOS. Testy objęły przejściową presję, pełny swap, granicę odroczenia, braki danych i idempotencję. O 10:41 FixOS wpuścił indeksowanie po upływie limitu. Ops Observer przeszedł testy w izolowanym obrazie oraz próbę zdrowia po wdrożeniu. Identyfikatory i czasy startu Planfile oraz wykonawców OneDev pozostały zgodne z pomiarem sprzed wdrożenia. W porównaniu równych dwuminutowych okien tuż przed i po przełączeniu liczba odrzuconych zapisów Ops Observer spadła z 49 do 1. Odczyty `GET /tickets` wyniosły po 6 w każdej próbce.

<!-- docs:section risks -->
## Zakres i wycofanie

Pojedyncze odroczenie potwierdza działanie bramki. W kolejnej próbce, około 10:24 CET, load wynosił 27,5, swap był zajęty w 99,8%, a IO PSI full za 60 s wynosiło 16,0%. Długoterminowy wpływ na load i opóźnienia wymaga porównania kolejnych cykli. Panel działa lokalnie przez katalog PortalHub. Usunięcie pliku `99-fixos-pressure-admission.conf` z katalogu ustawień użytkownika dla indeksowania i przeładowanie systemd przywraca wcześniejszą częstotliwość startu.

Wycofanie drugiego etapu wykorzystuje zachowany obraz Ops Observer i dwa odrębne pliki `95-host-load-stagger.conf` przy timerach MaskFleet i czyszczenia obrazów. Rewizja, pomiary i stan sprzed wdrożenia są zapisane pod `.subactor/recovery/ops-observer-planfile-44927c4/` w repozytorium Observability.
