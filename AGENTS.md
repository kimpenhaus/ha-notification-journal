# Agent Instructions

## Scope

- Home Assistant custom integration `notification_journal` in `custom_components/notification_journal/`, tests in `tests/` (`pytest-homeassistant`, Home Assistant's own test package), and the sidebar panel in `frontend/` (TypeScript, Lit, esbuild, unit tests in `frontend/test/` with Vitest), built into `custom_components/notification_journal/frontend/panel.js` (not committed).
- How it works, the database, the API and the release process: `DEVELOPMENT.md`; what is recorded for each kind of notify call: the section *Notify calls* of `docs/how-it-records.md`.
- User docs: `README.md` and the pages in `docs/` (index `docs/README.md`); how to write them and render their screenshots: the skill `user-docs` (`.claude/skills/user-docs/SKILL.md`).
- Database schema: `SCHEMA` in `store.py` is the current state for a new database; a change raises `SCHEMA_VERSION` and adds a step to `MIGRATIONS` (from the previous version), with a test in `tests/test_migrations.py`.
- `strings.json` is the source of the integration's texts; `translations/en.json` is a copy of it and `translations/de.json` has the same keys; other languages come from Crowdin (`crowdin.yml`, workflow `crowdin`, *CI and releases* in `DEVELOPMENT.md`) and may leave keys out, and Home Assistant shows those in English. Its `config.step.user.title` is also the panel's name in the sidebar. `tests/test_translations.py` checks the keys and placeholders of both the integration's and the panel's translations.
- Target the Home Assistant version in `hacs.json` and newer, Python 3.14. The tests run against the Home Assistant release that `pytest-homeassistant` pins (its version is that release's), and in CI once more against the one in `hacs.json` (`scripts/install-test-requirements.sh minimum`).

## Commands

| Task | Command |
|------|---------|
| Install tools | `python3 -m pip install -r requirements-dev.txt` |
| Lint and format check (as in CI) | `ruff check . && ruff format --check .` |
| Type check of the integration (as in CI) | `mypy` |
| Tests (installs the frontend wheel the tests need) | `scripts/install-test-requirements.sh && python3 -m pytest` |
| Test coverage of the integration (as in CI) | `scripts/install-test-requirements.sh && python3 -m pytest --cov --cov-report=html`, then open `htmlcov/index.html` |
| Panel: type check, format check, build, unit tests with coverage (as in CI) | `cd frontend && npm ci && npm run check && npm run build && npm run coverage` |
| Docs check (links, anchors, screenshots; also run by the tests) | `python3 scripts/check_docs.py` |
| Whitespace check | `git diff --check` |

## Conventions

- Code, comments, documentation, issues and commits in English; every user-facing text through translations with `en` and `de`.
- Built for any Home Assistant installation: no names, entity IDs or addresses of a particular home in code, defaults or tests; test data and screenshots (`scripts/screenshots/`) are made up.
- `README.md` and the pages in `docs/` are the user docs, laid out and written as the skill `user-docs` says (the README's section *How this project was made* is wanted by the maintainer and stays); how it is built, tested and released goes into `DEVELOPMENT.md`.
- Log at `warning` and above for what a user has to act on; routine operation logs at `debug`.
- Only add a comment when the reader cannot derive it from the code.
- The section *Notify calls* of `docs/how-it-records.md`, with its sections *Failures* and *Tags*, is the target behaviour of every kind of notify call (channel, group, the calls under it, recipients, status), fixed until the maintainer decides otherwise: five rules, the same for each kind, and their example tables. It holds only the target behaviour, never what the code does not meet yet. `tests/test_recording_cases.py` runs every example, `tests/test_recording_combinations.py` every combination of the building blocks of a notify call against the rules; an example the code does not meet yet is an expected failure, its case naming the decision to fix it (`deviation`), a combination is listed under that decision in `tests/recording_deviations.py`, and the fix removes them. A rule or an example changes only for a reason the maintainer decided: the pull request names each changed rule and example under *Recording cases* in its description, with its old and new wording and the decision behind it, and lists the examples it adds separately. A change for one kind of call is compared with the other kinds before it is proposed, and a change to what a notify call records adds an example for a kind of call the tables do not have yet.
- Tests that check what the store reports (events, sensors, panel updates) call `hass.async_block_till_done(wait_background_tasks=True)` after `store.async_flush()`: the reports and, on the first setup of a test, the import from the recorder are background tasks of the entry; a test that then reads the store flushes again.
- The panel uses the theme's CSS variables and the `hass` object only: no colour, font or shadow of its own and no fallback for a variable Home Assistant always sets (only the optional `--ha-card-*` ones get one, as in `ha-card`); the card surface and the controls the views share live in `frontend/src/styles.ts`, no internal `ha-*` components of the Home Assistant frontend apart from `ha-icon` with a fallback; its texts live in `frontend/src/translations/<language>.json` (`en` the source, `de` complete, others may leave keys out and show those in English), which the build gathers on its own.

## Commits, Pull Requests and Releases

- Every change goes through a pull request with a green `ci`, merged by squash; the pull request title becomes the commit subject and its description the commit body. release-please reads `BREAKING CHANGE:`, `BREAKING-CHANGE:`, `Release-As:` and the commit-override markers anywhere in that body, even inside a sentence or code, so the description writes them only when they are meant and otherwise names them in other words ("the breaking-change footer", "the override block"). A merged description that misleads it is fixed by adding a `BEGIN_COMMIT_OVERRIDE` … `END_COMMIT_OVERRIDE` block with the full intended commit message (subject included) and re-running the latest `release` run on `main`, before the release pull request is merged.
- Before a pull request is pushed, run `/code-review`, `/simplify` and `/security-review` on its changes, and check its docs with this repository's skill `user-docs` (`.claude/skills/user-docs/SKILL.md`): every page it changes is written as the skill says, and the skill's steps found and updated every statement the change touches. Work their findings in; the description says what they found and what was left out on purpose. This holds for every pull request, small fixes included. A change to the docs is always written with that skill, not only checked with it afterwards.
- Every pull request brings the docs up to date with its change before it is pushed, so they always describe the current state (apart from the target behaviour of notify calls, which is fixed ahead of the code, see *Conventions*): search `README.md`, `docs/`, `CONTRIBUTING.md`, this file and the templates in `.github/` for every statement the change touches (behaviour, options, events, limits), not only the obvious place, and render the screenshots again for a change users can see (`scripts/screenshots/render.sh`, made-up data extended for it), following the skill `user-docs`. The description names the places checked and changed. Ask the maintainer before changing behaviour the docs describe.
- Conventional Commit subjects: `type(scope): imperative summary`, the summary starting with a lowercase letter, without a final period, at most 50 characters. The scope is required and one of those in `.github/workflows/pr-title.yml`, which checks the title of every pull request (`Conventional PR title`); a new part of the integration adds its scope there. release-please derives the version and the changelog from the subjects: `fix` is a patch, `feat` a minor version, `!` a breaking change.
- `feat`, `fix`, `perf` and `revert` end up in the release notes, so they describe what users notice; changes to CI, tests, tooling or docs use `ci`, `test`, `chore` or `docs`, even when they repair something, with the scope of the part they concern (`test(store): …`, `ci(release): …`), or `docs`, `ci` or `tooling` for the docs besides the README, the CI jobs and the build and lint tools. A revert made with GitHub's button is renamed to `revert(<scope>): …`.
- A pull request that resolves an issue has `Closes #<n>` in its description.
- The pull request of the workflow `crowdin` (branch `l10n/crowdin`) brings only translations from Crowdin: it needs no `/code-review`, `/simplify`, `/security-review` or docs update, only a green `ci`; one that adds a language is titled `feat(i18n): add <language>` by the workflow. Translations of a language on Crowdin are changed there, not in the repository; only a pull request that removes a key or changes its placeholders in English removes that key from their files too, as the tests require, and the next update brings it back translated.
- Branch names contain no `tags/` and do not end in `tags`, or the `hacs` check fails: HACS strips `tags/` from a branch's download address, and a name ending in `tags` puts `tags/` into it as well.
- Do not edit the version in `manifest.json` or `CHANGELOG.md` by hand; release-please does that in its release pull request.
- Before the release pull request is merged, a beta with everything it contains is tagged and tested on a Home Assistant installation (*CI and releases* in `DEVELOPMENT.md`), and `README.md`, `docs/` and the screenshots are compared with everything the release contains (its changelog): every feature is in the README's feature list and explained on its page in `docs/`, and every one users can see is on a screenshot. Close the gaps by pull request first; that each pull request updated the docs does not replace this check.
- Do not add `Co-Authored-By`, AI attribution, or another author identity to commits, pull requests, issue comments or release notes.

## Security

- Never commit secrets, tokens or data from a real Home Assistant installation (notification texts, names, entity IDs).
- Links from notification payloads open only with `http(s)` or as a same-origin path.
