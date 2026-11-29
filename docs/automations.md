# Automations

Notification Journal gives automations an event for every notification recorded and one for every failure, an action that returns the journal's notifications as response data, and sensors with today's notifications and failures.

## Events

- `notification_journal_recorded`: a notification was recorded.
- `notification_journal_failed`: a notification, or a member of its group, failed; fired again for each further member that fails.

Both carry `id`, `time`, `source`, `channel`, `group`, `title`, `message` (for `message: TTS` the spoken text), `recipients` (`id` and `name` of each), `origin` (`key` and current `name`), `status`, `tag`, `error` and `failed_calls` (`channel` and `error` of each member that failed). Nothing is fired for what the first setup imports from the recorder; a notification sent while it imports fires as usual.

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

## Query

`notification_journal.query` returns the notifications that match its filters as response data: `text`, `channel`, `origin` (an automation or script, `integration.<domain>`, `user`, `system` or `unknown`), `status` (`failed` or `answered`), `tag`, `since`, `until`, `limit` (at most 200) and `newest_first`. The response holds `records`, each as the panel shows it, and `total`, the number of all matches. An automation gets every notification; a user who is no administrator, running a script by hand for example, only what the panel shows them. The archive is a view of the panel, so archived notifications are included.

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

*Notifications today* and *Failed today* count the notifications since local midnight, from the statistics; failed counts those that failed in whole or in part. Both start again at zero at midnight (state class *total* with its reset then), so the long-term statistics sum them up per day.
