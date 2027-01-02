# Automations

Notification Journal gives your automations three things:

| What | For |
|------|-----|
| [Events](#events) | Reacting to every notification recorded, failed, unconfirmed or answered. |
| [Query](#query) | Reading the journal's notifications as response data. |
| [Sensors](#sensors) | Today's notifications and failures, as numbers. |

> [!NOTE]
> While Home Assistant creates a [backup](using-the-panel.md#during-a-backup), the action `notification_journal.query` returns what the journal held when the backup started; the events and the sensors catch up on what happened meanwhile once the backup is done, after 30 minutes at the latest.

## Events

| Event | Fired when |
|-------|------------|
| `notification_journal_recorded` | A notification was recorded. |
| `notification_journal_failed` | A notification, or a member of its group, failed; fired again for each further member that fails. Not for an unconfirmed push. |
| `notification_journal_unconfirmed` | The Companion app's push server did not confirm a push within 10 seconds, so it may have arrived or not (*unconfirmed*); fired again for each further device. Not once its user answered or a newer notification with its tag replaced it. |
| `notification_journal_answered` | Someone tapped a button of a notification in the Companion app; fired for every tap. |

All carry:

| Field | Holds |
|-------|-------|
| `id`, `time` | The notification's ID and when it was sent. |
| `source`, `channel`, `group` | The [source](how-it-records.md#sources) it was recorded from, the action or entity it was sent to, and the notify group it went through (empty when it went to none). |
| `title`, `message` | Its text; for `message: TTS` the spoken text. |
| `recipients` | `id` and `name` of each. |
| `origin` | `key` and current `name` of what sent it. |
| `status`, `tag` | Its status, one of `sent`, `failed`, `mixed` (its devices are in different states, *By device* in the panel), `unconfirmed`, `replaced`, `withdrawn` and `dismissed`, and its tag. |
| `error`, `failed_calls` | The error, and `channel` and `error` of each device that failed, a member of its group or a notify entity of a call to several. |
| `unconfirmed_calls` | The same for each device that went unconfirmed, without those whose user answered. |
| `answer` | Only in `notification_journal_answered`: the button's `action` and `title`, the `reply_text` typed into it, the `person` who tapped it (`id` and `name`, empty when the user has no person), and the `time`. |

Both lists name every device in that state when the event fires, not only the latest one.

Titles, messages and answers are as they were sent, also what the panel [hides](using-the-panel.md#hidden-texts).

> [!NOTE]
> Nothing is fired for what is imported from the recorder, on first setup or when a damaged database made the journal start anew; a notification sent while it imports fires as usual.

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

Speak an alarm at home when its push went unconfirmed:

```yaml
triggers:
  - trigger: event
    event_type: notification_journal_unconfirmed
    event_data:
      tag: water_leak
actions:
  - action: tts.speak
    target:
      entity_id: tts.home
    data:
      media_player_entity_id: media_player.kitchen
      message: "{{ trigger.event.data.message }}"
```

> [!WARNING]
> A push sent because another one failed or stayed unconfirmed can do so too and start the automation again. Use another way than a push, or limit the trigger to a tag the second notification does not have.

Tell Sam when nobody answered an alarm within ten minutes. An answer to any notification with the tag counts, because a repeated alarm replaces the first one on the phone. Give the alarm's button an `action` no other notification uses, so an answer from an iPhone counts for the alarm; see [Answers](how-it-records.md#answers):

```yaml
mode: single
max_exceeded: silent
triggers:
  - trigger: event
    event_type: notification_journal_recorded
    event_data:
      tag: water_leak
actions:
  - wait_for_trigger:
      - trigger: event
        event_type: notification_journal_answered
        event_data:
          tag: water_leak
    timeout: "00:10:00"
  - if: "{{ wait.trigger is none }}"
    then:
      - action: notify.mobile_app_sam
        data:
          title: "Nobody answered"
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
