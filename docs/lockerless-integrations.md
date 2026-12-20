# ApiFit, UriBus i hasła w Lockerless

ApiFit dobiera polecenia diagnostyczne dla `fixos ask`. UriBus odbiera zdarzenia
o stanie hosta. Lockerless przechowuje hasła i wydaje krótkie dzierżawy
przypisane do adresu usługi.

## Sprawdzenie integracji

- **ApiFit.** Uruchom `fixos ask 'pokaż miejsce na dysku' --dry-run`.
  Oczekiwany wynik zawiera `source: apifit` oraz `fixos scan --disc`.
  Integracja wymaga ApiFit w środowisku Pythona uruchamiającym FixOS.
  Na Pythonie 3.11+ można zainstalować zatwierdzone lokalne koła według
  [listy zależności](../tests/apifit/requirements.txt). Samo polecenie
  `apifit` zainstalowane w osobnym środowisku nie udostępnia modułu FixOS.
- **UriBus.** Sprawdź `GET /v1/uribus/status` na lokalnym serwerze. Włącz
  publikowanie zdarzeń poleceniem `FIXOS_EMIT_URIBUS=1 fixos quick --no-save`,
  jeśli lista procedur zawiera `proc://uribus/eval/record`. Do wskazania innego
  adresu loopback służy `FIXOS_URIBUS_URL`. W trybie `auto` szybka diagnostyka
  może wysłać to samo zdarzenie o zasobach.
- **Lockerless.** Publiczne `GET https://lockerless.com/api/v1/health`
  sprawdza dostępność usługi. `lockerless doctor --json` dodatkowo sprawdza
  lokalny kontrakt i uwierzytelnienie. Procedury `proc://lockerless/*`
  na lokalnym UriBus wymagają osobnej konfiguracji klienta i uprawnień po
  stronie Urtlog. Import haseł odbywa się przez CLI Lockerless.

## Import z GNOME Keyring i użycie hasła

Zaloguj się do wskazanego sejfu przez `lockerless login --base https://lockerless.com`.
Poniższy przykład zakłada odblokowaną sesję GNOME, zainstalowany
`secret-tool` i wpis z atrybutem `service=example.com`. Zastąp
`example.com` rzeczywistym atrybutem i adresem usługi. Sprawdź nazwę wpisu
i adres `origin` w podglądzie, zwłaszcza gdy na jednym hoście jest kilka kont.

```bash
lockerless import --from keyring --keyring-service example.com --only example.com --dry-run
lockerless import --from keyring --keyring-service example.com --only example.com
```

W przypadku haseł z przeglądarki odpowiednim źródłem jest `--from browser`
z takim samym filtrem `--only`. Podgląd pokazuje przewidziane wpisy i pola.
Ponowny import pomija istniejące nazwy. Zmianę hasła przeprowadź jako osobną
operację dla wybranego wpisu po sprawdzeniu jego nazwy i adresu.

Dla aplikacji używaj Lockerless jako źródła hasła. Podaj nazwę wpisu z
podglądu, dokładny `origin` i pole, a klient pobierze dzierżawę i przekaże
wartość w zmiennej środowiskowej wskazanego procesu.

```bash
lockerless exec --name example.com --origin https://example.com \
  --field password --as APP_PASSWORD -- /ścieżka/do/aplikacji
```

To jednokierunkowy import z późniejszym odczytem przez dzierżawę. Jeżeli
potrzebny jest cykliczny import nowych wpisów, uruchamiaj go osobno w sesji
użytkownika ze stałą listą usług i bez `--overwrite`. Przy rotacji hasła
aktualizuj zatwierdzony wpis w sejfie. Hasła i tokeny pozostają poza
`fixos auto`, promptami ApiFit oraz zdarzeniami UriBus.

## Wyniki weryfikacji

17 grudnia 2026 r. Lockerless zwracał `ok: true` i wersję `0.17.0`.
Lokalny UriBus ogłaszał `proc://uribus/eval/record` i nie ogłaszał procedur
`proc://lockerless/*`. Test z izolowanym sejfem i fikcyjnym hasłem potwierdził
podgląd bez zapisu, pomijanie duplikatów, dzierżawę dla właściwego adresu
i odmowę dla innego adresu. Test dostawców Lockerless potwierdził import
z symulowanego `secret-tool`.

Więcej szczegółów zawiera [dokumentacja importu Lockerless](https://github.com/lockerless/lockerless-com/blob/main/packages/cli/docs/import.md).
