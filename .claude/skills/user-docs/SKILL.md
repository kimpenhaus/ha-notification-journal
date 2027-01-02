---
name: user-docs
description: Write and update Notification Journal's user documentation (README.md and docs/*.md) and render its screenshots. Use for every change users can see or use (panel, options, statuses, events, query, sensors, limits, texts), before a pull request is pushed, and for the documentation check before a release.
---

# User docs

Notification Journal is a custom **integration** for Home Assistant, installed from the Marketplace (*Settings → Marketplace*, built into Home Assistant since 2026.11). Never call it an add-on or app: in Home Assistant those are containers run by the Supervisor.

## Who reads it

People who run Home Assistant at home and installed the integration, or consider it. They know Home Assistant: automations, scripts, actions, notify, the Companion app, the sidebar, *Settings*. They are no developers of this project.

- Explain what they see and do, never how the code does it; internals go to `DEVELOPMENT.md` and `docs/development/` (skill `dev-docs`).
- Use Home Assistant's own words: *action* (not service), *integration*, *Companion app*, *notify group*, *trace*, *recorder*, *the bell* for persistent notifications. Link Home Assistant's docs (`https://www.home-assistant.io/…`) instead of explaining its concepts.
- Write paths as Home Assistant shows them, in italics with arrows: *Settings → Devices & services → Notification Journal → Configure*. Offer a My Home Assistant badge where one exists (`https://my.home-assistant.io/redirect/…`).
- YAML examples use Home Assistant's current syntax (`triggers:`, `actions:`, `action:`), are complete enough to paste, and use made-up names.
- Name the panel's controls with their English text from `frontend/src/translations/en.json`, and the options with theirs from `strings.json`, in italics: *Send again*, *Send to …*, *Keep for*. The statuses are *Sent*, *Open*, *Dismissed*, *Replaced*, *Withdrawn*, *Failed*, *By device*, *Unconfirmed*, *Answered*.
- English only, as everything in the repository; the panel itself speaks English, German and every language approved on Crowdin.
- Home Assistant installations differ: no names, entity IDs or addresses of a real home, also not in examples.

## Where what goes

| Page | Holds |
|------|-------|
| `README.md` | Landing page, also shown by the Marketplace. Layout: a centred head (icon, name, one-line promise, badges for release, Home Assistant version and licence, the My Home Assistant button), the hero picture, one paragraph on why; *Features* as a two-column `<table>` of five or six groups, each a heading, two or three sentences naming its features and a link `… →` to its page, beside the screenshot that shows it (alternating sides); *Installation* in three steps; *Documentation* as a table *I want to … → page*; then *Contributing*, *How this project was made* (wanted by the maintainer, stays), *License*. Every feature appears in one group; no details or edge cases. |
| `docs/README.md` | The index of the user docs. |
| `docs/getting-started.md` | Installation, the first setup and its import from the recorder, who sees what in short. |
| `docs/configuration.md` | Every option with its default. |
| `docs/using-the-panel.md` | Views, what a card shows, statuses, search and filters, archive, export, languages, during a backup. |
| `docs/sending-again.md` | *Send again*, *Send to …* and what each target receives. |
| `docs/statistics.md` | The statistics view. |
| `docs/automations.md` | Events, the query action, the sensors, with examples. |
| `docs/how-it-records.md` | Reference: sources, the rules every notify call is recorded by with their examples, import, failures, tags, what it cannot know and what it does not record. Edge cases live here. The rules and examples are the fixed target behaviour that `tests/test_recording_cases.py` runs: they change only for a reason the maintainer decided (`AGENTS.md`). |
| `docs/privacy.md` | Who sees what, what is stored, what the diagnostics hold, how long. |
| `docs/troubleshooting.md` | Questions users ask, each answered in short with a link to the page that explains it. |
| `DEVELOPMENT.md`, `docs/development/` | For developers, written with the skill `dev-docs`; not part of this skill except where they describe the screenshots. |

A new feature gets a mention in its group of the README's features and its explanation on the page it belongs to; keep each group to two or three sentences, and regroup rather than add a seventh; a new page is added to `docs/README.md` and the README's *Documentation*. A rule users trip over gets a question in `troubleshooting.md`.

## Page layout

Readers scan for the one thing they look for; a page in `docs/` is built so they find it without reading it top to bottom:

- **A lead**: one or two sentences under the title say what the page covers and, for a feature, who can use it.
- **Tables for anything parallel**: options with their default, statuses, fields, controls with what they do, recipients with what they receive, causes with what to check. The first column is the name the reader looks for, in italics for a control or option, as code for a field or action.
- **Numbered steps** for what users do in order, one action per step, naming the control they choose.
- **GitHub alerts** for what a reader must not miss, one point each and never several in a row: `> [!IMPORTANT]` for a requirement or a rule that changes what happens, `> [!WARNING]` for a setting that silently loses data or privacy, `> [!NOTE]` for a limit or exception, `> [!TIP]` for a shortcut or a related page. Rules with exceptions that build on each other stay a list.
- **Pictures where they explain**: right after the steps or the table they show, with a sentence above saying what to look at; not stacked at the end of a page.
- **Short sections**: a section that grows past a screen gets a table or splits; prose only for what ties the tables together.
- **A footer** links the page before, the index and the page after, in the order of `docs/README.md`; a new page goes into that chain:

  ```markdown
  ---

  [← Configuration](configuration.md) · [Documentation](README.md) · [Sending again →](sending-again.md)
  ```

`docs/README.md` lists the pages as tables *Page | What you find there* under *Get started*, *Use it* and *Reference*.

## Links

- The README links every file with its absolute address, `https://github.com/kimpenhaus/ha-notification-journal/blob/main/<path>#<anchor>`, so the links also work where the Marketplace shows it; `scripts/check_docs.py` enforces it. Its pictures stay relative (`docs/screenshots/…`).
- Pages in `docs/` link each other relatively (`sending-again.md#send-again`).
- An anchor is the heading as GitHub makes it: lower case, punctuation dropped, spaces to `-` (*Send to …* → `#send-to-`). Renaming a heading breaks its links: search for the old anchor.

## For every change

1. **Find every statement it touches**: search `README.md`, `docs/*.md`, `CONTRIBUTING.md`, `AGENTS.md` and `.github/` for the option, event, status, control or limit, with its English and its code name (`rg -n "Keep for|retention_days" README.md docs CONTRIBUTING.md AGENTS.md .github`). Ask the maintainer before changing behaviour the docs describe.
2. **Update the text** where it belongs (table above), the README's feature line included.
3. **Update the screenshots** when users can see the change (below).
4. **Check**: `python3 scripts/check_docs.py` (also run by the tests): links and anchors resolve, every screenshot is shown somewhere, every picture has alt text and both variants. Then `git diff --check`.
5. **Name the places** checked and changed in the pull request description.

## Screenshots

The screenshots in `docs/screenshots/` are rendered from made-up data with a mock Home Assistant in headless Chromium; `docs/development/panel.md` describes the pipeline. Never take them from a real installation.

| File | Role |
|------|------|
| `scripts/screenshots/readme-data.js` | The made-up household (Alex and Sam): records, targets, statistics. Extend it for a new feature; keep it believable and free of real data. |
| `scripts/screenshots/readme.html` | Mock `hass` with the variables of Home Assistant's default theme, light and dark; answers the panel's websocket calls from the data. |
| `scripts/screenshots/shots.mjs` | The list: `shots`, each the panel in one state (viewport, the clicks that bring it there in `actions`, extra `query` for `readme.html`, such as `extra=<name>` for a record of `extra` only this shot shows, where it ends in `bottom`), and `pictures`, each a layout of `frame.html` with one or two shots or a `page` of its own, named `<name>-<mode>.png` in `docs/screenshots/`, the mode `light` or `dark`. |
| `scripts/screenshots/render.mjs` | Renders the pictures from the list, both themes, quantised to a palette. Its clock is fixed to Saturday, 21 November 2026, 16:40 UTC. |
| `scripts/screenshots/frame.html` | The layouts `window`, `hero` (computer and phone) and `social` (1280 × 640, rendered at twice that size so it stays sharp). |
| `scripts/screenshots/data-model.html` | The data model in `docs/development/database.md`, not a user doc: a view for each picture `data-model-<view>-default`, its `page` in `shots.mjs`. |

To add or change one:

1. Add the data it needs to `readme-data.js`.
2. Add or change the shot and its picture in `shots.mjs`; the picture is named `<view>-default`. A new look gets a new name, because browsers keep showing a cached picture under an old one.
3. Build the panel and render, Docker needed: `cd frontend && npm ci && npm run build && cd .. && scripts/screenshots/render.sh <name>…`. A name selects the pictures and shots it starts, and every picture built from a selected shot is rendered with it (`render.sh timeline` → the timeline, the hero and the social preview); without names it renders all. It fails on any console error of the panel.
4. Look at every picture that changed, light and dark (open the PNG), as a reader would: the state is the one the text describes, nothing is cut in half, no real data. Keep the files small: `frame()` quantises them; compare sizes with `git diff --stat`. Rendering again gives slightly different bytes for the same picture: commit only the pictures whose content changed, and `git restore` the others.
5. Show it on its page in both variants:

   ```html
   <picture>
     <source media="(prefers-color-scheme: light)" srcset="screenshots/<view>-default-light.png">
     <img src="screenshots/<view>-default-dark.png" alt="<what it shows>" width="720">
   </picture>
   ```

   with a sentence above it saying what to look at. In the README the path starts with `docs/screenshots/`; in its feature table the picture stands alone in its cell with `width="400"`.
6. A changed `social-preview-default-dark.png` is uploaded by hand under *Settings → General → Social preview* on GitHub; say so in the pull request.

Render again for every change users can see: the panel's look, a new control, a renamed text in English.

## Before a release

Compare the release pull request's changelog with the docs: every feature is named in the README's features and explained on its page, every one users can see is on a screenshot, and nothing describes what the release changed or removed. *Languages* in `docs/using-the-panel.md` names every language in `frontend/src/translations/`, and the README's features give their number: the pull requests from Crowdin update no docs. Close the gaps by pull request before the release pull request is merged.
