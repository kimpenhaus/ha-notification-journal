# Getting started

## Installation

Notification Journal needs Home Assistant 2026.11 or newer and is installed from the Marketplace:

[![Open this repository in the Marketplace of your Home Assistant.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=kimpenhaus&repository=ha-notification-journal&category=integration)

1. *Settings → Marketplace*, search for *Notification Journal*.
2. *Install*: the setup opens right away, no restart needed.

If you closed the setup, start it again under *Settings → Devices & services → Add integration → Notification Journal*:

[![Add Notification Journal to your Home Assistant.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=notification_journal)

## The first setup

The panel *Notification Journal* appears in the sidebar. On first setup it imports what Home Assistant's recorder still holds (10 days by default): notify calls, spoken announcements, Telegram messages and the answers to buttons. The automation or script that sent them comes from the recorded context; a notification an integration sent shows as unknown, and the bell's notifications from before are not in the recorder.

From then on it records without changing your automations: notify actions, Home Assistant's own notifications under the bell, spoken announcements and Telegram; [How it records](how-it-records.md) lists what each source covers.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/hero-nordic-dark.png">
  <img src="screenshots/hero-nordic-light.png" alt="Notification Journal on a computer and a phone" width="720">
</picture>

## Who sees what

Administrators see everything; everybody else sees the notifications sent to them, the bell and spoken announcements. Telegram chats belong to no Home Assistant user, so only administrators see those. The option *Access* can hide the panel from users without administrator rights; see [Configuration](configuration.md) and [Privacy](privacy.md).

## Next steps

- [Using the panel](using-the-panel.md): find, filter, archive and export notifications.
- [Configuration](configuration.md): choose the sources and how long the journal keeps them.
- [Automations](automations.md): react to notifications that were recorded or failed.
