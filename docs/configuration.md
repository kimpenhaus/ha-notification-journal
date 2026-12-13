# Configuration

The options are under *Settings → Devices & services → Notification Journal → Configure*:

[![Open Notification Journal in your Home Assistant.](https://my.home-assistant.io/badges/integration.svg)](https://my.home-assistant.io/redirect/integration/?domain=notification_journal)

> [!TIP]
> Changes apply when saved, without a restart.

## Sources

What the journal records. A source turned off records nothing more; what is recorded stays.

| Option | Default | Records |
|--------|---------|---------|
| *Notifications* | on | Notify actions. |
| *Home Assistant's notifications* | on | The notifications under the bell. |
| *Speech announcements* | on | Spoken announcements with text on media players and voice satellites. |
| *Telegram* | on | Messages, captioned photos, videos and files, and polls sent with the Telegram bot's actions. |
| *Do not record* | none | Channels left out of the journal, from any source: a notify action or entity, a media player, a voice satellite. A call to a group or to several targets is recorded without them, as long as something else is left; see [Skipped channels](how-it-records.md#skipped-channels) and [Spoken announcements and Telegram](how-it-records.md#spoken-announcements-and-telegram). |

## Retention

How long the journal keeps what it recorded; see [How long it keeps them](privacy.md#how-long-it-keeps-them).

| Option | Default | Keeps |
|--------|---------|-------|
| *Keep for* | 90 days | Notifications this long. |
| *At most* | 100,000 entries | No more than this many notifications. |
| *Keep statistics for (years)* | 2 years | The counts per quarter hour of the [statistics](statistics.md), in whole calendar years: at least two, and never shorter than the notifications. |

## Access

*Users without administrator rights see* their own notifications and the bell (the default), or nothing: the panel is then for administrators only.

## Sidebar

| Option | Default | Does |
|--------|---------|------|
| *Show in the sidebar* | on | When off, the panel is hidden from the sidebar and stays reachable under `/notification-journal`. |
| *Title* | empty | The panel's name in the sidebar; empty shows the name in Home Assistant's language. |
| *Icon* | empty | The panel's icon in the sidebar; empty shows the integration's icon, the bell on the stack. |

---

[← Getting started](getting-started.md) · [Documentation](README.md) · [Using the panel →](using-the-panel.md)
