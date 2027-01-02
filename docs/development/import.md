# Import from the recorder

What a new database gets from the recorder (`importer.py`), on first setup or in place of a [damaged one](database.md#damage) that could not be rebuilt. What users see: [Import from the recorder](../how-it-records.md#import-from-the-recorder).

- **When**: once, when opening the store creates the database, after Home Assistant has started (`async_at_started`), so the entities an old call named exist again. `import_before` in the entry marks the time before the sources started; an import cut short deletes what it imported and starts over.
- **What**: the recorder's `call_service` events of the recorded domains, the answers, and the run events of the same contexts, read-only (`recorder.session_scope`). The query finds calls by their compact JSON and uses `UNION ALL`, so each part uses an index in SQLite, MariaDB and PostgreSQL.
- **How**: in order of time through the same listeners, as live. The origin comes from the recorded context (`origin.replayed_origins`), marked `imported`; integrations and trace links cannot be recovered.
- **Reports**: none one by one (`store.async_batch()`); one `reload` at the end.
- **Not imported**: the bell, which mostly has no event.

> [!WARNING]
> The recorder's tables are not Home Assistant's API. If they change, the import logs a warning and the journal starts empty.

Removing the integration deletes the database, its WAL and SHM files, the migration copies, damaged databases set aside and a rebuilt one not in place yet (`store.remove_database`), so a new setup imports again.

---

[← Origin](origin.md) · [Development](../../DEVELOPMENT.md) · [Recording tests →](recording-tests.md)
