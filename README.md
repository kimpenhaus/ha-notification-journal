<p align="center">
  <img src="docs/icon.svg" alt="" width="96">
</p>

<h1 align="center">Notification Journal</h1>

<p align="center">
  <b>Every notification your home sends, in one journal.</b><br>
  A Home Assistant integration that records what was sent, to whom, by which automation or script, and when, and shows it in a sidebar panel.
</p>

<p align="center">
  <a href="https://github.com/kimpenhaus/ha-notification-journal/releases"><img src="https://img.shields.io/github/v/release/kimpenhaus/ha-notification-journal" alt="Latest release"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2026.12%2B-41BDF5?logo=homeassistant&amp;logoColor=white" alt="Home Assistant 2026.12 or newer">
  <a href="https://github.com/kimpenhaus/ha-notification-journal/blob/main/LICENSE"><img src="https://img.shields.io/github/license/kimpenhaus/ha-notification-journal" alt="License"></a>
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=kimpenhaus&repository=ha-notification-journal&category=integration"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open this repository in the Marketplace of your Home Assistant."></a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: light)" srcset="docs/screenshots/hero-default-light.png">
    <img src="docs/screenshots/hero-default-dark.png" alt="Notification Journal on a computer and a phone" width="720">
  </picture>
</p>

Home Assistant forgets a notification the moment it is sent. Notification Journal records it as it goes out, without changing your automations, and keeps it searchable.

## Features

<table>
  <tr>
    <td width="50%"><picture><source media="(prefers-color-scheme: light)" srcset="docs/screenshots/timeline-default-light.png"><img src="docs/screenshots/timeline-default-dark.png" alt="The timeline with notifications, pictures and answers" width="400"></picture></td>
    <td width="50%"><h3>See everything your home sends</h3>Notify actions and the Companion app, Home Assistant's notifications under the bell, spoken announcements and Telegram, without changing a single automation and starting with what the recorder still holds. In a timeline or by automation, with pictures, videos and tables, whom each one reached and the automation or script that sent it.<br><br><a href="https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/how-it-records.md">How it records →</a></td>
  </tr>
  <tr>
    <td width="50%"><h3>Know what happened next</h3>Each status at a glance and on every device, pushes the push server did not confirm included; which button was tapped and by whom, what failed on which device and why, and which notification replaced another by its tag, one click away.<br><br><a href="https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/using-the-panel.md#what-a-card-shows">What a card shows →</a></td>
    <td width="50%"><picture><source media="(prefers-color-scheme: light)" srcset="docs/screenshots/failed-default-light.png"><img src="docs/screenshots/failed-default-dark.png" alt="A notification that failed for one member of a group" width="400"></picture></td>
  </tr>
  <tr>
    <td width="50%"><picture><source media="(prefers-color-scheme: light)" srcset="docs/screenshots/send-default-light.png"><img src="docs/screenshots/send-default-dark.png" alt="Sending a notification again to a notify group and a speaker" width="400"></picture></td>
    <td width="50%"><h3>Act on it</h3>Send a notification again to the same recipients, or to others: a phone, a notify group, a speaker or a voice satellite. Search, filter, archive and export.<br><br><a href="https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/sending-again.md">Sending again →</a></td>
  </tr>
  <tr>
    <td width="50%"><h3>See the patterns</h3>Who notifies how much and when, by day, week, month or year, compared with the period before.<br><br><a href="https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/statistics.md">Statistics →</a></td>
    <td width="50%"><picture><source media="(prefers-color-scheme: light)" srcset="docs/screenshots/statistics-default-light.png"><img src="docs/screenshots/statistics-default-dark.png" alt="Statistics by origin, weekday and hour" width="400"></picture></td>
  </tr>
  <tr>
    <td width="50%"><h3>Use it in automations</h3>Events for every notification recorded, failed, unconfirmed or answered, a query action and sensors.<br><br><a href="https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/automations.md">Automations →</a></td>
    <td width="50%"><h3>Private and local</h3>Administrators see everything, everybody else what was sent to them; codes and passwords show only on a click. It all stays in your Home Assistant: a damaged database is rebuilt from what can still be read, repair messages tell you when something is wrong, and the diagnostics hold none of your texts. Live while the panel is open, and in <a href="https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/using-the-panel.md#languages">ten languages</a>.<br><br><a href="https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/privacy.md">Privacy →</a></td>
  </tr>
</table>

## Installation

Notification Journal needs Home Assistant 2026.12 or newer.

1. Open it in the Marketplace with the button above, or go to *Settings → Marketplace* and search for *Notification Journal*.
2. *Install*: the setup opens right away, no restart needed.
3. Open *Notification Journal* in the sidebar.

More in [Getting started](https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/getting-started.md).

## Documentation

| I want to … | Read |
|-------------|------|
| install it and choose what it records | [Getting started](https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/getting-started.md), [Configuration](https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/configuration.md) |
| find, filter, archive or export notifications | [Using the panel](https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/using-the-panel.md) |
| send a notification again | [Sending again](https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/sending-again.md) |
| see who notifies how much | [Statistics](https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/statistics.md) |
| react to notifications in automations | [Automations](https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/automations.md) |
| know exactly what is recorded and stored | [How it records](https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/how-it-records.md), [Privacy](https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/privacy.md) |
| find out why something is missing or looks wrong | [Troubleshooting](https://github.com/kimpenhaus/ha-notification-journal/blob/main/docs/troubleshooting.md) |

## Contributing

Questions and help with setup are welcome in the [discussions](https://github.com/kimpenhaus/ha-notification-journal/discussions/categories/q-a), bug reports and ideas as [issues](https://github.com/kimpenhaus/ha-notification-journal/issues); how to propose a change: [CONTRIBUTING.md](https://github.com/kimpenhaus/ha-notification-journal/blob/main/CONTRIBUTING.md). [Translations into your language](https://github.com/kimpenhaus/ha-notification-journal/blob/main/CONTRIBUTING.md#translations) are welcome too, no code needed. How the integration is built, tested and released: [DEVELOPMENT.md](https://github.com/kimpenhaus/ha-notification-journal/blob/main/DEVELOPMENT.md).

## How this project was made

This project was written with substantial help from AI, under my direction: I decide what it does, review the changes and run it in my own home every day. If you would rather not use software made this way, I respect that, and this project is probably not for you.

## License

[MIT](https://github.com/kimpenhaus/ha-notification-journal/blob/main/LICENSE)
