# TODO

Aktualna, ręcznie zweryfikowana lista zadań projektu. Zakończone pozycje są
przenoszone do sekcji `Unreleased` / wydań w [CHANGELOG.md](CHANGELOG.md),
zamiast pozostawać tutaj jako rosnąca lista zaznaczonych pól.

Ostatni przegląd: 2026-11-29.

## Zablokowane zewnętrznie i decyzje właściciela

- [ ] Odblokować i dokończyć poprawkę uprawnień plików regularnych w `_remove_tree`
  (`#206` / `PLF-21827` / `ticket-161`). Stan: `BLOCKED` na zewnętrznym właścicielu
  `subactor/coding-agent#322` i obcej dzierżawie `agent:coding-agent`; uruchomiono
  kampanię Heyasa `eaeb1939-e028-5c09-972f-0c42d395b3ea`.
- [ ] Dokończyć publikację kanonicznych raportów `docs/ANALYSIS/*` dla `#248`
  (`PR #259` / `ticket-193`) oraz `#246` (`PLF-21836`). Stan: `BLOCKED` na
  autoryzacji właściciela `archive-and-retire` dla kwarantannowanych worktree
  `/home/tom/github/subactor/.worktrees/.quarantine/PLF-31030-*` nakładających
  się na `.governance/standard-adoption.json`; zweryfikowane kopie SHA-256 i łatka
  są przygotowane w `.subactor/recovery/plf-31030-quarantine-20261129/`.
- [ ] Natywny skaner dużych plików (`top-files`) i jego integracja w Pythonie
  (`#245` / `#250`). Stan: `BLOCKED` na zadaniach upstream `PLF-001` / `PLF-002`
  w repozytorium `semcod/fixos-native`.
- [ ] Kwalifikacja i rozstrzygnięcie katalogów kopii zapasowych właściciela
  `/home/tom/github-layout-rescue-20260820` (`49.0 GiB`, aktywny proces Python
  PID 3887), `/home/tom/bck` oraz `/home/tom/gitive-isolated` (`#247` /
  `PLF-21837`). Stan: `BLOCKED` na `owner-decision`.

## Zasady utrzymania

- Dodawaj tylko zadania, które zostały potwierdzone w aktualnym kodzie lub aktywnym rejestrze zgłoszeń.
- Nie wpisuj tu automatycznie każdego ostrzeżenia lintera. Import względny,
  blok `if __name__ == "__main__"` albo stała liczbowa nie są same w sobie
  defektem.
- Po wykonaniu zadania usuń je z tego pliku i opisz efekt w `CHANGELOG.md`.
- Zadania należące do zewnętrznych repozytoriów (`subactor/registry`, `heyasa/heyasa`,
  `semcod/planfile`, `subactor/coding-agent`) śledź w ich repozytoriach właścicielskich.

## Archiwum

Pliki w katalogu [TODO/](TODO/) są artykułami i historycznymi planami z marca
2026. Nie stanowią bieżącej listy zadań.
