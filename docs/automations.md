# Automations

Notification Journal gives your automations three things:

| What | For |
|------|-----|
| [Events](#events) | Reacting to every notification recorded, and to every failure. |
| [Query](#query) | Reading the journal's notifications as response data. |
| [Sensors](#sensors) | Today's notifications and failures, as numbers. |

> [!NOTE]
> While Home Assistant creates a [backup](using-the-panel.md#during-a-backup), the action `notification_journal.query` returns what the journal held when the backup started; the events and the sensors catch up on what happened meanwhile once the backup is done, after 30 minutes at the latest.

## Events

| Event | Fired when |
|-------|------------|
| `notification_journal_recorded` | A notification was recorded. |
| `notification_journal_failed` | A notification, or a member of its group, failed; fired again for each further member that fails. Not for a push the push server did not confirm in time (*unconfirmed*). |

Both carry:

| Field | Holds |
|-------|-------|
| `id`, `time` | The notification's ID and when it was sent. |
| `source`, `channel`, `group` | The [source](how-it-records.md#sources) it was recorded from, the action or entity it was sent to, and the notify group it went through (empty when it went to none). |
| `title`, `message` | Its text; for `message: TTS` the spoken text. |
| `recipients` | `id` and `name` of each. |
| `origin` | `key` and current `name` of what sent it. |
| `status`, `tag` | Its status, one of `sent`, `failed`, `mixed` (its devices are in different states, *By device* in the panel), `unconfirmed`, `replaced`, `withdrawn` and `dismissed`, and its tag. |
| `error`, `failed_calls` | The error, and `channel` and `error` of each device that failed, a member of its group or a notify entity of a call to several; devices that went unconfirmed are left out. |

> [!NOTE]
> Nothing is fired for what the first setup imports from the recorder; a notification sent while it imports fires as usual.

Send a failed notification another way:

```yaml
triggers:
  - trigger: event
    event_type: notification_journal_failed
actions:
  - action: persistent_notification.create
    data:
      title: "Not delivered: {{ trigger.event.data.title or 'Notification' }}"
      message: "{{ trigger.event.data.message }}"
```

> [!TIP]
> The recorder stores these events with their text. [Privacy](privacy.md#what-it-stores) shows how to keep them out.

## Query

`notification_journal.query` returns the notifications that match its filters as [response data](https://www.home-assistant.io/docs/scripts/perform-actions/):

| Field | Filters by |
|-------|------------|
| `text` | Full text. |
| `channel` | The channel it went to. |
| `origin` | An automation or script, `integration.<domain>`, `user`, `system` or `unknown`. |
| `status` | `failed` (in whole or in part), `unconfirmed` or `answered`. |
| `tag` | The tag. |
| `since`, `until` | The period. |
| `limit` | The number of notifications returned, at most 200. |
| `newest_first` | The order. |

The response holds `records`, each as the panel shows it, and `total`, the number of all matches.

> [!NOTE]
> An automation gets every notification; a user who is no administrator, running a script by hand for example, only what the panel shows them. The archive is a view of the panel, so archived notifications are included.

A summary of yesterday, with `total` for the counts (`records` holds at most `limit` notifications):

```yaml
actions:
  - action: notification_journal.query
    data:
      since: "{{ today_at() - timedelta(days=1) }}"
      until: "{{ today_at() }}"
      limit: 1
    response_variable: sent
  - action: notification_journal.query
    data:
      since: "{{ today_at() - timedelta(days=1) }}"
      until: "{{ today_at() }}"
      status: failed
      limit: 1
    response_variable: failed
  - action: notify.notify
    data:
      message: "{{ sent.total }} notifications yesterday, {{ failed.total }} of them failed."
```

## Sensors

| Sensor | Counts since local midnight |
|--------|-----------------------------|
| *Notifications today* | Every notification. |
| *Failed today* | The notifications that failed in whole or in part; unconfirmed ones do not count. |

Both count from the [statistics](statistics.md) and start again at zero at midnight (state class *total* with its reset then), so the long-term statistics sum them up per day.

---

[← Statistics](statistics.md) · [Documentation](README.md) · [How it records →](how-it-records.md)
