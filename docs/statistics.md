# Statistics

The chart button in the panel's toolbar opens the statistics: who notifies how much and when, by day, week, month or year. The period shown is the heading; the arrows beside it go to the one before or after.

## What it shows

| Tile | Shows |
|------|-------|
| *Notifications* | The total, with its change against the period before. |
| *Answered* | The share of answered notifications with buttons, also as a bar. |
| *At night (22–7)* | Notifications between 10 pm and 7 am. |
| *Bursts* | Quarter hours with five or more from one origin. |
| *Failed* | Notifications that failed in whole or in part, with their change against the period before: green when there were fewer, red when more. Unconfirmed ones do not count. |
| *History* | The notifications by origin over the period. |
| *When* | A heatmap of weekday and hour. |
| *Who* | A ranking of origins. |

A bar or an origin opens its notifications. A week, with the bar of one day pointed at:

<picture>
  <source media="(prefers-color-scheme: light)" srcset="screenshots/statistics-default-light.png">
  <img src="screenshots/statistics-default-dark.png" alt="Statistics" width="720">
</picture>

> [!NOTE]
> The statistics outlast the retention of the notifications: they keep their counts per quarter hour as long as *Keep statistics for (years)* says (see [Configuration](configuration.md)).

For automations, the sensors *Notifications today* and *Failed today* count from the same statistics; see [Sensors](automations.md#sensors).

---

[← Sending again](sending-again.md) · [Documentation](README.md) · [Automations →](automations.md)
