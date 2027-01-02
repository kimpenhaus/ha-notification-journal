# Database

The journal's own database: file, backups, damage, migrations, data model and statistics (`store.py`, `statistics.py`).

## The file

`notification_journal.db` next to `configuration.yaml`: SQLite with FTS5, WAL mode and `synchronous = NORMAL`, as the recorder uses. One worker thread writes, so writes keep their order; outside a backup, reads run there too, after the writes before them.

## During a backup

The worker writes the WAL into the file and then holds every write until the backup is done, at most `BACKUP_PAUSE_LIMIT` (`_pause`). Reads meanwhile use a read-only connection in a thread of their own (`_read_only`), so the panel, the sensors and the query action see the journal as the backup started.

- Recording and status changes are queued; archiving, `delete`, answers, the purge and the import wait.
- *Send again* and *Send to …* send right away.
- A pause replaced by a newer one cannot end it (`_end_pause`).
- No pause starts once `async_close` has begun: the post-backup skips an entry being unloaded and would never end it.
- `async_close` closes the read-only connection first, so the main one writes the WAL back.

## Damage

Setup runs `PRAGMA integrity_check` before it opens the database (`store.set_aside_damaged`): SQLite opens a file with damaged pages without an error.

| Found | What happens |
|-------|--------------|
| `DAMAGED` or a failed check, also after the whole file could be read | The file, its WAL and SHM become `notification_journal.db.damaged-<time>` |
| … and any notification can be read, or there was none | A database rebuilt from the tables, without what cannot be read, takes its place (`store._rebuild`) |
| … and none can be read | A new database is created and the import runs again |
| A newer version's database | Left alone, the setup fails |
| `UNAVAILABLE`, such as locked, or an `OSError`, such as too little free space to rebuild | Left alone, Home Assistant tries again (`ConfigEntryNotReady`) |
| An error of a migration, or any other of SQLite's, as for a file format it does not know | Left alone, the setup fails: the file may be sound, and each try of a migration would copy it again |

- Behind a damaged page of `notifications`, the rows are read one by one, by the rowids in the indexes and those a scan from the end finds (`store._notifications`).
- The rebuilt file is `notification_journal.db.rebuilt` until it takes its place; after a crash in between, the next setup puts it there.
- The repair issue is persistent, as the damage is seen only once; Home Assistant's own step confirms it.
- The purge removes the file after the retention, by the time in its name.

`tests/test_damaged_database.py` damages real files.

## Migrations

`SCHEMA` is the state of a new database. A change raises `SCHEMA_VERSION` and adds a step to `MIGRATIONS`, with a test in `tests/test_migrations.py`. A new column of `notifications` goes at the end, and its default into `ADDED_COLUMNS`, for rebuilding an older database. Before migrating, the store copies the database to `notification_journal.db.bak-v<version>`; it keeps the latest copy for `MIGRATION_COPY_DAYS`, as each copy weighs as much as the journal in every backup. A database of a newer version is left alone and the setup fails.

| Version | Step |
|---------|------|
| 5 | `origin_key`, the counts filled a quarter hour at a time (`_fill_counts`) |
| 6 | Failed counts; `resent_from` |
| 7 | Index on the tag |
| 8 | `unconfirmed`, earlier timeouts marked so (`_mark_unconfirmed`) |
| 9 | Status `partial` renamed `mixed` (`FAILED_ROW_ANY_VERSION`) |
| 10 | `counts_as`, groups derived anew (`_derive_from_devices`) |
| 11 | `replaces` |

## Data model

A notification is one row of `notifications`; who sees it, who archived it, its search words and its counts live in tables of their own. Its JSON columns are written from the dataclasses in `models.py`:

<picture>
  <source media="(prefers-color-scheme: light)" srcset="../screenshots/data-model-tables-default-light.png">
  <img src="../screenshots/data-model-tables-default-dark.png" alt="The tables of the database: notifications with its columns grouped by what they hold, and the tables for who sees it, the archive, the search and the counts" width="900">
</picture>

<picture>
  <source media="(prefers-color-scheme: light)" srcset="../screenshots/data-model-record-default-light.png">
  <img src="../screenshots/data-model-record-default-dark.png" alt="A notification record with its recipients, origin, answers and calls, each call with the group that made it" width="900">
</picture>

A notification to the notify group `everyone`, which sends to the Companion app's own action, which sends to each phone:

<picture>
  <source media="(prefers-color-scheme: light)" srcset="../screenshots/data-model-example-default-light.png">
  <img src="../screenshots/data-model-example-default-dark.png" alt="A notification to the notify group notify.everyone with its flat list of three calls: notify.notify under the group, Alex's and Sam's phone under notify.notify; Sam's call failed, so the notification is mixed" width="900">
</picture>

The drawing is `scripts/screenshots/data-model.html`, rendered with `render.sh data-model`. `tests/test_data_model.py` fails when a table or record class has no card, or a card does not name exactly its columns or fields.

## Statistics

`notification_counts` holds one row per quarter hour, origin and view, without texts; every change to a notification moves its counts (`store._recount`), while deleting, archiving and purging leave them alone.

- **Quarter hours**, because every time zone is a whole number of them from UTC.
- **Views**: `""` for administrators, `*` for the bell and announcements, or a user id; a user's statistics add `*`, so a notification for everyone counts once.
- **Bursts** (five or more per origin and quarter hour) are found when reading, so they are right for every view.
- **The purge** keeps whole calendar years, at least two, so a year can be compared with the one before.

`statistics.period` builds the period in the caller's time zone; the comparison covers as much of the period before as has passed of this one (`comparable`). `tests/test_statistics.py` checks that filling and counting agree.

---

[← Recording tests](recording-tests.md) · [Development](../../DEVELOPMENT.md) · [API →](api.md)
