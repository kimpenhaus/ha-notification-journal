# Privacy

## Who sees what

Administrators see everything; everybody else sees the notifications sent to them, the bell and spoken announcements. Telegram chats belong to no Home Assistant user, so only administrators see those. With the option *Access* set to nothing, the panel is for administrators only (see [Configuration](configuration.md)). Everyone sees their own answers to buttons; administrators see all. Archiving changes only your own view; others keep seeing what you archived.

## What it stores

Everything stays in your Home Assistant. The journal is an SQLite database, `notification_journal.db`, next to `configuration.yaml`, separate from the recorder. It holds per notification: title, message, the data sent with it (actions, references to images and links, tags), the recipients, the automation, script, user or integration that sent it, the answers to its buttons, and the time. Images and attachments themselves are not copied, only their references; the panel loads a preview from that address in the browser of whoever looks at it. For the statistics it also counts per hour how many notifications each origin sent to whom, without any text. An export is a file on the device of whoever made it, with what they may see in the journal.

The [events](automations.md#events) carry the title and message of each notification, and the recorder stores events like everything else in its database, as it already stores the notify calls with their text; to keep them out, add `notification_journal_recorded` and `notification_journal_failed` to the recorder's `exclude: event_types:`. The [sensors](automations.md#sensors) count every notification, and every user can see them.

## How long it keeps them

Old entries are deleted once a day (*Retention*); the hourly counts stay as long as *Keep statistics for* says, also after the notifications are deleted. The database is part of every Home Assistant backup; recording pauses while a backup is taken. Removing the integration deletes the database with it; setting it up again starts a new journal.
