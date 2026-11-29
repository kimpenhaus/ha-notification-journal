# Statistics

The chart button in the panel's toolbar opens the statistics: who notifies how much and when, by day, week, month or year. The period shown is the heading; the arrows beside it go to the one before or after.

- *Notifications*: the total, with its change against the period before.
- *Answered*: the share of answered notifications with buttons, also as a bar.
- *At night (22–7)*: notifications between 10 pm and 7 am.
- *Bursts*: quarter hours with five or more from one origin.
- *Failed*: failed notifications, with their change against the period before: green when there were fewer, red when more.
- *History*: the notifications by origin over the period.
- *When*: a heatmap of weekday and hour.
- *Who*: a ranking of origins.

A bar or an origin opens its notifications. The statistics outlast the retention of the notifications: they keep hourly counts as long as *Keep statistics for* says (see [Configuration](configuration.md)).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="screenshots/statistics-nordic-dark.png">
  <img src="screenshots/statistics-nordic-light.png" alt="Statistics" width="720">
</picture>

For automations, the sensors *Notifications today* and *Failed today* count from the same statistics; see [Sensors](automations.md#sensors).
