## What and why



Closes #

## Checks

- [ ] `scripts/install-test-requirements.sh && ruff check . && ruff format --check . && mypy && python3 -m pytest` pass
- [ ] The panel checks, builds and passes its unit tests (`cd frontend && npm ci && npm run check && npm run build && npm test`), if it changed
- [ ] Texts in `strings.json` and its translations `en` and `de`, and in `frontend/src/translations/` (`en` and `de`), if any changed; a key removed or with other placeholders in English is also removed from the other languages' files, which come from Crowdin
- [ ] `git diff --check` is clean
- [ ] `README.md`, the pages in `docs/`, `CONTRIBUTING.md`, `AGENTS.md`, the `.github/` templates and the screenshots match the change; the places checked are named above
- [ ] The title follows the rules in [CONTRIBUTING.md](https://github.com/kimpenhaus/ha-notification-journal/blob/main/CONTRIBUTING.md#pull-requests): it becomes the commit message and the changelog entry
- [ ] No personal data in code, tests or screenshots
