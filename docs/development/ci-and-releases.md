# CI and releases

What runs on each pull request, how updates, translations and issues are handled, and how a version is released.

## CI

`.github/workflows/ci.yml` runs on every pull request and on `main`:

| Job | Runs |
|-----|------|
| `integration` | Lint, tests with coverage and strict mypy, in `python:3.14-slim`; a second variant only tests and type-checks against the oldest Home Assistant in `hacs.json` |
| `panel` | Type check, build and unit tests with coverage, in `node:26-slim` |
| `hassfest`, `hacs` | Home Assistant's and HACS' checks |

Both test jobs write a test report and a coverage table to the run's summary (`scripts/pytest_job_summary.py` for pytest); the HTML coverage reports are artifacts. Coverage has no minimum. mypy runs also when the tests fail.

## Renovate

Renovate (`renovate.json`) keeps tools, images and actions current and merges once the CI is green. A new Home Assistant arrives with `pytest-homeassistant` and stays open when its tests fail. npm updates wait three days unless they fix a vulnerability; the weekly lockfile refresh of the panel does not wait. Playwright and sharp, which only `render.sh` uses, are merged by hand after rendering the screenshots with them.

## HACS

`hacs.json` asks for 2026.12.0, the first release whose notify groups log a member they could not reach, and hides the default branch, so the Marketplace never offers the unbuilt branch as an update.

> [!IMPORTANT]
> Branch names contain no `tags/` and do not end in `tags`: HACS strips `tags/` from a branch's download address, and the `hacs` check fails.

## Crowdin

Languages other than English and German are translated on [Crowdin](https://crowdin.com/project/ha-notification-journal) (public, free plan). The workflow `crowdin` uploads `strings.json` and the panel's `en.json` and keeps one pull request (`l10n/crowdin`) with the approved translations; one that adds a language is titled `feat(i18n): add <language>`, so it reaches the release notes. It is opened with the release app's token, so the CI runs on it.

| Secret | Holds |
|--------|-------|
| `CROWDIN_PROJECT_ID` | The project's number (*Settings → API*) |
| `CROWDIN_PERSONAL_TOKEN` | The owner's personal access token, granular to this project: *Languages*, *Projects (List, Get, Create, Edit)* and *Project progress* read; *Source files & strings* and *Translations* read and write. It expires after a year and is then replaced |

Translations are never uploaded from the repository: one that arrives by issue or pull request is entered and approved in Crowdin, or the next run replaces it. A text not translated yet arrives empty and fails `tests/test_translations.py`, so the pull request stays open until it is translated and approved in Crowdin. German and English are no target languages there, as they would overwrite `de.json` and `en.json`.

## Issues

The workflow `awaiting-maintainer` assigns an issue to the repository's owner and labels it `awaiting maintainer` when somebody else opens, reopens or comments on it, a closed one included. The owner's comment or closing the issue removes the label. Bots, pull requests and discussions are left out.

Issue events run the workflow of `main`, so a change to it takes effect only once merged. The label must exist, or every run fails.

## Releases

release-please (`.github/workflows/release.yml`, `release-please-config.json`) reads the squash commits: the pull request's title and description. The ruleset of `main` requires the title check `Conventional PR title` (`pr-title.yml`). It keeps a release pull request with the next version and the changelog (`feat`, `fix`, `perf`, `revert` only). Merging it tags the version, writes `manifest.json`, publishes the release and attaches `notification_journal.zip` with the built panel.

release-please acts as a GitHub App (`RELEASE_APP_CLIENT_ID`, `RELEASE_APP_PRIVATE_KEY`; contents and pull requests read and write), because the workflow token starts no workflows. A merged description can be corrected with an override block, effective from the next run.

### Betas

> [!IMPORTANT]
> The release pull request is merged only after a beta with everything it contains was tested on a Home Assistant installation.

Tag the next version, `v<next version>-beta.<n>`:

```sh
git tag -a v0.1.0-beta.1 -m v0.1.0-beta.1 && git push origin v0.1.0-beta.1
```

The workflow publishes a pre-release with the same archive (`scripts/package.sh`) and notes from `scripts/beta_notes.py`, in release-please's form. Only those who turn on pre-releases for the repository are offered it, and the pre-releases stay after the release.

`beta_notes.py` reads the commits themselves: it sees a breaking-change footer only at the start of a line, and no override block. Its notes stay out of `CHANGELOG.md`.

---

[← Panel](panel.md) · [Development](../../DEVELOPMENT.md)
