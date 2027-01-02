# Development

How Notification Journal is built, tested and released. Users read the [user docs](docs/README.md); these pages follow the skill `dev-docs` in `.claude/skills/`.

## Commands

| Task | Command |
|------|---------|
| Install tools | `python3 -m pip install -r requirements-dev.txt` |
| Lint | `ruff check . && ruff format --check .` |
| Type check | `mypy` |
| Tests | `scripts/install-test-requirements.sh && python3 -m pytest` (`minimum`: the oldest Home Assistant in `hacs.json`) |
| Coverage | `python3 -m pytest --cov --cov-report=term --cov-report=html`, then `htmlcov/index.html` |
| Panel | `cd frontend && npm ci && npm run check && npm run build && npm run coverage`; `npm test` runs the unit tests alone, coverage goes to `frontend/coverage/index.html`, `npm run format` formats |
| Docs check (also run by the tests) | `python3 scripts/check_docs.py` |
| Screenshots | `scripts/screenshots/render.sh [<name>…]`, after building the panel |

A test that checks events, sensors or panel updates calls `hass.async_block_till_done(wait_background_tasks=True)` after `store.async_flush()`: the store reports in background tasks of the entry, and the first setup imports in one.

## Pages

| Page | Covers |
|------|--------|
| [Recording](docs/development/recording.md) | Sources, notify targets and groups, *Do not record* |
| [Failures and status](docs/development/failures-and-status.md) | Failed and unconfirmed calls, the status of a notification |
| [Tags](docs/development/tags.md) | Replaced and withdrawn notifications |
| [Origin](docs/development/origin.md) | Which run, user or integration made a call |
| [Import from the recorder](docs/development/import.md) | The import into a new database |
| [Recording tests](docs/development/recording-tests.md) | Cases, combinations, deviations |
| [Database](docs/development/database.md) | File, backups, migrations, data model, statistics |
| [API](docs/development/api.md) | WebSocket commands, query action, events, sensors, diagnostics |
| [Panel](docs/development/panel.md) | Build, texts, *Send to …*, icon, screenshots |
| [CI and releases](docs/development/ci-and-releases.md) | CI, Renovate, HACS, Crowdin, issues, releases, betas |

## Issues and discussions

Bugs and ideas use the issue forms in `.github/ISSUE_TEMPLATE/`; questions go to the discussions, whose Q&A form is `.github/DISCUSSION_TEMPLATE/q-a.yml`. Its file name is the category's slug: renaming the category detaches the form and breaks the links in the issue chooser, `README.md`, `CONTRIBUTING.md` and `docs/troubleshooting.md`.

The integration was called `notification_history` until its first release, as that domain is taken in the HACS catalogue.
