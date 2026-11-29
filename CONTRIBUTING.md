# Contributing

Thanks for helping to improve Notification Journal!

- **Questions and help with setup:** ask in the [discussions](https://github.com/kimpenhaus/ha-notification-journal/discussions/categories/q-a).
- **Bugs & ideas:** open an [issue](https://github.com/kimpenhaus/ha-notification-journal/issues/new/choose).
- **Security issues:** see [SECURITY.md](SECURITY.md) – please report privately.

## Translations

Notification Journal speaks English and German; every other language is welcome, and half a translation too: what is missing stays English. No code is involved, only two files of texts.

**Without Git:** open a [translation issue](https://github.com/kimpenhaus/ha-notification-journal/issues/new?template=translation.yml), which explains what to download and where to send it back.

**As a pull request, in the browser:**

1. Copy [`custom_components/notification_journal/translations/en.json`](custom_components/notification_journal/translations/en.json) to `<language>.json` in the same folder, with the language code Home Assistant uses (`fr`, `nl`, `pt-BR`), and translate the texts on the right of each colon. This file holds the setup and the options; its title is the name of the panel in the sidebar.
2. Do the same with [`frontend/src/translations/en.json`](frontend/src/translations/en.json), the panel's texts.
3. Open a pull request titled `feat(i18n): add <language>`. Keep the words in curly braces, such as `{count}`, as they are; a test checks them and that every key exists in English.

## Pull requests

1. Fork the repository and create a branch from `main`; its name must not contain `tags/` or end in `tags`, or the HACS check fails.
2. Title the pull request as a [Conventional Commit](https://www.conventionalcommits.org/) with a scope from
   `.github/workflows/pr-title.yml` (`fix(panel): …`) and a summary starting with a lowercase letter, without a
   final period: it becomes the commit message and the changelog entry, and a check enforces it.
   Repairs to CI, tests, tooling or docs use `ci`, `test`, `chore` or `docs` with the scope of the part they
   concern (`test(store): …`), never `fix`, so they stay out of the changelog. A revert made with GitHub's
   button is renamed to `revert(<scope>): …`.
3. The description becomes the commit body, where release-please reads `BREAKING CHANGE:` (or `BREAKING-CHANGE:`) and
   `Release-As:` anywhere, even mid-sentence: write them only when they are meant.
4. Keep changes focused – one topic per pull request.
5. Work through the checklist of the pull request template; the commands are in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md#commands).

## Releases

Releases are made by the maintainer with release-please: once a beta of the version has been tested, merging its release pull request publishes a GitHub release, which the Marketplace offers as an update.
