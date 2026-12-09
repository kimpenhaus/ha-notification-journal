# Getting started

Install Notification Journal from the Marketplace and set it up once: from then on, the panel in the sidebar fills with every notification your home sends.

> [!IMPORTANT]
> Notification Journal needs Home Assistant 2026.12 or newer.

## Installation

[![Open this repository in the Marketplace of your Home Assistant.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=kimpenhaus&repository=ha-notification-journal&category=integration)

1. Open *Settings → Marketplace* and search for *Notification Journal*.
2. Select *Install*: the setup opens right away, no restart needed.
3. Finish the setup: the panel *Notification Journal* appears in the sidebar.

> [!TIP]
> If you closed the setup, start it again under *Settings → Devices & services → Add integration → Notification Journal*:
>
> [![Add Notification Journal to your Home Assistant.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=notification_journal)

## The first setup

The panel starts with what the recorder still holds from before the setup and records everything new, without changing your automations:

| When | What it records |
|------|-----------------|
| On first setup | What Home Assistant's recorder still holds (10 days by default): notify calls, spoken announcements, Telegram messages and the answers to buttons. |
| From then on | Notify actions, Home Assistant's own notifications under the bell, spoken announcements and Telegram; [How it records](how-it-records.md) lists what each source covers. |

> [!NOTE]
> The automation or script that sent an imported notification comes from the recorded context. A notification an integration sent shows as unknown, and the bell's notifications from before are not in the recorder.

On a computer and on a phone:

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/hero-default-light.png">
  <img src="screenshots/hero-default-dark.png" alt="Notification Journal on a computer and a phone" width="720">
</picture>

## Who sees what

| Who | Sees |
|-----|------|
| Administrators | Everything. |
| Everybody else | The notifications sent to them, the bell and spoken announcements, without the webhook IDs of the phones (see [Privacy](privacy.md#who-sees-what)). Telegram chats belong to no Home Assistant user, so only administrators see those. |

The option *Access* can hide the panel from users without administrator rights; see [Configuration](configuration.md) and [Privacy](privacy.md).

## Next steps

| I want to … | Read |
|-------------|------|
| find, filter, archive and export notifications | [Using the panel](using-the-panel.md) |
| choose the sources and how long the journal keeps them | [Configuration](configuration.md) |
| react to notifications that were recorded or failed | [Automations](automations.md) |

---

[Documentation](README.md) · [Configuration →](configuration.md)
