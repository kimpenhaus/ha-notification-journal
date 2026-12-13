# Tags

How a call with the Companion app's tag ends earlier notifications, and how a failed push gives them back. The target behaviour is in [Tags](../how-it-records.md#tags).

## Ending

A call with `data.tag` that reaches a Companion app (`recipients.companion_channels`; notify entities take no data) ends the earlier records with that tag on each phone it reaches, also through a skipped channel, but not on a skipped phone. A notification makes them *replaced*, `clear_notification` *withdrawn*; a phone whose push failed stays *failed*. A tag a legacy group adds counts too (`NotifySource._tags`).

- `store.TagClose` runs after the newer record is stored; the newer record lists what it ended in `replaces`.
- Only records sent before the call change, since the import may replay older calls meanwhile.
- The lookup uses the index on the tag; a query must spell it as `TAG_OF_ROW` does.

## Calls that are no notification

`clear_notification` and commands (`COMMANDS`, `command_*`, `kiosk_*`) become no record, unless they also reach a channel that gets them as text; then only those channels are recorded (`_text_recipients`, `SentCall.command_only`). `message: TTS` is recorded and shows `data.tts_text` (`NotificationRecord.spoken_text`).

## A push that fails afterwards

Each call counts for what happened when it was made. `SentCall.closes` and `_GroupCall.closes` keep what it ended; when its push fails later on a phone, `store.reopen_tagged` gives those records back their state there. A timeout counts as arrived.

The store keeps each `TagClose` in memory for `END_WINDOW` (`NotificationStore._ends`). When a later tag acted on that phone meanwhile, the first later call that did not fail there ends the reopened records instead (`store._later_end`).

---

[← Failures and status](failures-and-status.md) · [Development](../../DEVELOPMENT.md) · [Origin →](origin.md)
