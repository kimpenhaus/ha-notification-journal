---
name: dev-docs
description: Write and update Notification Journal's developer documentation (DEVELOPMENT.md and docs/development/*.md). Use for every change to how the integration works inside (sources, failures, tags, origin, import, database, API, panel internals, tests, CI, releases), before a pull request is pushed.
---

# Developer docs

## Who reads it

Developers and agents who change this repository. They read Python, TypeScript and Home Assistant's code, and they look up one mechanism at a time: why the code does what it does, what it relies on in Home Assistant, which test guards it.

- These pages are a map: what happens where, and why. The details live in the code: a page names the module, function or constant and does not repeat what its docstring or name says (a window's length, a limit's value, every branch of a condition).
- Write what the code cannot say: the reason, the Home Assistant behaviour it relies on or works around, how modules work together, the test that guards it, and what lives outside the code (settings, secrets, attributions).
- Name code as code: `module.function`, `Class.method`, `CONSTANT`, paths from the repository root, in parentheses after the statement they belong to.
- Keep it short: a page stays under about 700 words, all pages together under about 5,000. A page that grows says less, not more: move the detail into the docstring it belongs to.
- What users see belongs to the user docs (skill `user-docs`): link the page instead of repeating it. The target behaviour of notify calls is fixed in [`docs/how-it-records.md`](../../../docs/how-it-records.md#notify-calls): these pages say how the code meets it and never restate its rules.
- English, as everything in the repository; made-up names in examples.

## Where what goes

| Page | Holds |
|------|-------|
| `DEVELOPMENT.md` | The entry: commands, the pages below, issues and discussions, the history of the name. |
| `docs/development/recording.md` | The sources and what each reads: notify targets, calls to several targets, notify groups and their member calls, *Do not record*, the Companion app's own action, answers, the bell, Telegram, speech. |
| `docs/development/failures-and-status.md` | How a call fails or stays unconfirmed: push and group log lines, raised errors, traces, runs without a trace; the status of a group, answers and what a notification counts as. |
| `docs/development/tags.md` | The Companion app's tags: replaced and withdrawn, `clear_notification`, commands, failed pushes that reopen. |
| `docs/development/origin.md` | Which automation, script, user or integration made a call, and the names shown. |
| `docs/development/import.md` | The import from the recorder. |
| `docs/development/recording-tests.md` | The recording cases and combinations, and the made-up home they run in. |
| `docs/development/database.md` | The database file, backups, migrations, the data model and the statistics tables. |
| `docs/development/api.md` | The WebSocket commands, the query action, the events, the sensors and the diagnostics. |
| `docs/development/panel.md` | The panel: build, theme, texts, export, subscription, media, *Send to …*, icon, screenshots. |
| `docs/development/ci-and-releases.md` | CI, Renovate, HACS, Crowdin, issues, releases and betas. |

A new mechanism goes on the page of its part; a new page is added to this table and to the table *Pages* of `DEVELOPMENT.md`, and gets its place in the footers.

## Page layout

- **A lead**: one or two sentences under the title say what the page covers.
- **One mechanism per section**, its heading the name a reader searches for. A section that grows past a screen splits.
- **Short sentences**: one fact each, at most about 25 words; a paragraph at most three sentences.
- **Tables for anything parallel**: sources, targets, constants, migrations, commands, workflows, building blocks. The first column is the name the reader looks for.
- **Lists for cases and order**, not chains of "else".
- **No history** unless the code keeps it: a migration step, a Home Assistant version the code works around.
- **A footer** links the page before, the entry and the page after, in the order of the table above:

  ```markdown
  ---

  [← Recording](recording.md) · [Development](../../DEVELOPMENT.md) · [Tags →](tags.md)
  ```

## For every change

1. **Find every statement it touches**: search `DEVELOPMENT.md`, `docs/development/`, `AGENTS.md`, `CONTRIBUTING.md`, `.github/` and the docstrings of `tests/` for the module, function, constant, event or option, by its code name and in words (`rg -n "recent_calls|PUSH_WINDOW" DEVELOPMENT.md docs/development AGENTS.md tests`).
2. **Update the text** on the page it belongs to (table above), in the layout above.
3. **Draw the data model again** when a table of a new database or a field of a record changes (`tests/test_data_model.py` requires it), and render its pictures (`scripts/screenshots/render.sh data-model`, with the built panel).
4. **Check**: `python3 scripts/check_docs.py` (also run by the tests): links and anchors resolve, every picture has both variants. Then `git diff --check`.
5. **Name the places** checked and changed in the pull request description.
