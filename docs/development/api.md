# API

The WebSocket commands the panel uses (`websocket_api.py`), what automations get (`automations.py`, `sensor.py`), and the diagnostics. How users use them: [Automations](../automations.md).

## Who sees what

Administrators see everything. Other users see what reached their person, also through a group, plus the bell and announcements, or nothing when the option says so (`scope_of`). They get only their own answers, and for notify records no `status_by` or `ended_by`, as the newer call may have reached others only.

## Hidden texts

`list`, `get` and `subscribe` mask the values in `secrets.yaml` and the texts of the options (`hidden.HiddenTexts`, `websocket_api._hide`); a record's `hidden` says whether it had any.

- **Read once**, in `async_setup_entry`, as reading the file blocks, and kept in `hass.data`: a subscription outlives a reload. Open panels load their list again after every reload, as other texts may be hidden.
- **Revealed** texts come between two marks (`hidden.REVEALED`), so the panel knows which part to draw as a field.
- **Addresses stay shown** when they only name a server (`hidden._is_server`), or the panel could not load the pictures there.
- **`tag` and `action` stay** (`hidden.IDENTIFIERS`): the panel filters by the one and finds the answered button by the other. `source_ref` and the recipients stay as well.
- **Links** are masked also in a revealed record, as they show other notifications.
- **Events and the query action** use `event_data` and `serialize`, which mask nothing; the errors that sending returns are masked.

## Commands

| Command | Returns |
|---------|---------|
| `notification_journal/list` | A page of records and the total, by the filters in `websocket_api.FILTERS`; `days: true` adds the days with their counts |
| `notification_journal/get` | One record with its data, calls and `trace_path`; `reveal: true` sends its hidden texts, marked |
| `notification_journal/facets` | The origins for the origin filter |
| `notification_journal/statistics` | The counts of a day, week, month or year ([Database](database.md#statistics)) |
| `notification_journal/subscribe` | `added`, `updated`, `removed`, `reload`, and `archived` / `restored` for the caller's own windows |
| `notification_journal/archive` | Archives or restores up to 200 records for the caller |
| `notification_journal/resend` | Administrators only: sends a notify notification again |
| `notification_journal/targets` | Administrators only: what a notification can be sent to |
| `notification_journal/send` | Administrators only: sends a notification to chosen targets |
| `notification_journal/delete` | Administrators only: deletes one record for everyone; not used by the panel |

A record carries the states of its calls and devices as stored (`Call.state`, `device_states`), so the panel shows them without working them out. `list` and `get` add `links` to the notifications it replaced and that replaced it, within the caller's view (`NotificationRecord.may_link`); `subscribe` sends records without them.

## Sending again

- **`resend`** sends a failed notification to the members that failed, an unconfirmed one to those that went unconfirmed, any other as it was. Legacy actions get the data the groups on the way added (`recipients.member_defaults`).
- **`targets`** lists notify entities, legacy actions, TTS services, media players and satellites, with each group's `members` and, for a record, its `original` targets ([Panel](panel.md#send-to)).
- **`send`** calls `notify.send_message`, the legacy action, `tts.speak` or `assist_satellite.announce` with title and message; the Companion app also gets the data when the notification went through it.

Each call runs at once in its own context, registered in `sources.sending_again`, so it is never taken for a member call and its record gets `resent_from`. A call that raises fails its record; a push timeout leaves it unconfirmed.

## The query action

`notification_journal.query` (`SupportsResponse.ONLY`) takes the filters of `list` and returns records as the panel gets them. The caller's user goes through `scope_of`: an automation sees everything, a user what the panel shows them. The archive is left out.

## Events and sensors

`_publish` in `__init__.py` fires the event `EVENTS` names for a change the store reports, with `automations.event_data`. The store passes the answer along, as another may have come before the record is read. The import fires nothing.

*Notifications today* and *Failed today* come from a `DataUpdateCoordinator` (`today.py`) without interval: it reads after each reported change and at midnight. Its first read in `async_setup_entry` makes a failing read retry the setup.

## Diagnostics

`diagnostics.py` returns counts and states for a bug report. The file is posted in public: an option or field that may hold a text, a name or an entity ID goes in only as a number or as set or not, and a source or status a damaged database made up as `other`. Home Assistant's frontend offers the download only for a loaded entry. `tests/test_diagnostics.py` looks for the texts of a made-up home in the download.

---

[← Database](database.md) · [Development](../../DEVELOPMENT.md) · [Panel →](panel.md)
