# Privacy

Everything stays in your Home Assistant. This page lists who sees what, what the panel hides, what the journal stores, and how long.

## Who sees what

| Who | Sees |
|-----|------|
| Administrators | Everything, and everyone's answers to buttons. |
| Everybody else | The notifications sent to them, the bell and spoken announcements, and their own answers to buttons. Telegram chats belong to no Home Assistant user, so only administrators see those. The data and errors of a notification are shown without the webhook IDs of the phones, which the Companion app's own notify action (usually `notify.notify`) uses as its `target`: with one, another user could act as that phone's user. When a newer notification with the same tag replaced or withdrew one of theirs, they see when, but not which automation, script or user sent the newer one, as it may have gone to others only. |

With the option *Access* set to nothing, the panel is for administrators only (see [Configuration](configuration.md)). Archiving changes only your own view; others keep seeing what you archived.

## What the panel hides

The panel shows the values in your `secrets.yaml`, and the texts you name in the [options](configuration.md#hidden-texts), as •••• until someone asks for them on a card; only then does Home Assistant send them to the browser. They stay as they were sent in:

- the database and every backup, until the retention removes the notification, and a [damaged database](#how-long-it-keeps-them) until it is deleted,
- the [events and the query action](automations.md), as automations need them,
- what others keep: the phones, the traces of automations and the recorder.

An administrator can read all of these, and also shows the hidden texts of other people's notifications with a click.

## What it stores

The journal is an SQLite database, `notification_journal.db`, next to `configuration.yaml`, separate from the recorder.

| Stored | What |
|--------|------|
| Per notification | Title, message, the data sent with it (actions, references to images and links, tags), the recipients, the automation, script, user or integration that sent it, the answers to its buttons, and the time. |
| For the statistics | Per quarter hour, how many notifications each origin sent to whom, without any text. |
| Not stored | Images and attachments themselves, only their references: the panel loads them, a picture in a text included, from that address in the browser of whoever looks at the notification. A server outside your home sees that request, also long after the notification was sent. |

An export is a file on the device of whoever made it, with what they may see in the journal. The [sensors](automations.md#sensors) count every notification, and every user can see them.

> [!WARNING]
> The [events](automations.md#events) carry the title and message of each notification, one for an answer also who tapped the button and the text they typed into it, and the recorder stores events like everything else in its database, as it already stores the notify calls with their text. To keep them out, exclude them from the recorder in `configuration.yaml`:
>
> ```yaml
> recorder:
>   exclude:
>     event_types:
>       - notification_journal_recorded
>       - notification_journal_failed
>       - notification_journal_unconfirmed
>       - notification_journal_answered
> ```

## How long it keeps them

| What | Kept |
|------|------|
| Notifications | Old entries are deleted once a day, as *Keep for* and *At most* under *Retention* say. |
| Counts of the statistics | As long as *Keep statistics for (years)* says, also after the notifications are deleted. |
| Backups | The database is part of every Home Assistant backup; while one is created, the journal records nothing new, for 30 minutes at most, and then catches up; see [During a backup](using-the-panel.md#during-a-backup). |
| A damaged database | Set aside as a file of its own, which backups include, and deleted after the time under *Keep for*, counted from that day; see [Troubleshooting](troubleshooting.md#home-assistant-reports-that-the-journals-database-was-damaged). |
| Removing the integration | Deletes the database with it, a damaged one set aside included; setting it up again starts a new journal. |

---

[← How it records](how-it-records.md) · [Documentation](README.md) · [Troubleshooting →](troubleshooting.md)
