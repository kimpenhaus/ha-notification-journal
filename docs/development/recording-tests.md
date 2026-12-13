# Recording tests

The tests that hold the code to the target behaviour in [How it records](../how-it-records.md#notify-calls).

Both run in a made-up home (`tests/home.py`) with Home Assistant's own notify, groups and target resolution. Stand-ins replace the Companion app, a pager integration, the notify entities, an old-style group, the speakers and the Telegram bot.

| Test | Checks |
|------|--------|
| `tests/test_recording_cases.py` | Every example table of the page |
| `tests/test_recording_combinations.py` | Every combination of the building blocks of a notify call (issue #230): calls, *Do not record*, unavailable entities, failures, tags |

In the combinations, `_reach` follows the call down to the devices and `_expected` applies the rules to that. A combination is named by its building blocks (`notify.family | no error | Sam's phone skipped`).

## Deviations

What the code does not meet yet is an expected failure. An example names its decision in `deviation`; a combination is listed by its building blocks under its decision in `tests/recording_deviations.py`. The fix removes the entry; a listed combination that passes fails the test.

---

[← Import from the recorder](import.md) · [Development](../../DEVELOPMENT.md) · [Database →](database.md)
