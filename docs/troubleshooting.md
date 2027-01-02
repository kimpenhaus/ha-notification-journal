# Troubleshooting

Answers to common questions, each with a link to where it is explained in full.

> [!TIP]
> For anything else, ask in the [discussions](https://github.com/kimpenhaus/ha-notification-journal/discussions/categories/q-a), or [report a bug](#reporting-a-bug).

## A notification is missing

| Possible cause | What to check |
|----------------|---------------|
| **It was sent another way.** | Notifications sent outside Home Assistant, by an action the journal does not cover, or as a command to the Companion app are not recorded; see [What it does not record](how-it-records.md#what-it-does-not-record). |
| **Its source or channel is turned off.** | A source turned off in the [configuration](configuration.md) records nothing more, and *Do not record* skips the channels listed there. |
| **It is older than the integration.** | Anything sent before the setup is only there as far as the recorder still held it then; see [Import from the recorder](how-it-records.md#import-from-the-recorder). |
| **The database was damaged.** | A rebuilt or new journal may lack notifications; see [Home Assistant reports that the journal's database was damaged](#home-assistant-reports-that-the-journals-database-was-damaged). |
| **It was deleted.** | Old entries are deleted once a day: those older than *Keep for*, and the oldest beyond *At most*; see [Privacy](privacy.md#how-long-it-keeps-them). |
| **It is not yours to see.** | Users without administrator rights see only the notifications sent to them, the bell and spoken announcements, and no Telegram chats; see [Who sees what](privacy.md#who-sees-what). |
| **It is archived.** | Archived notifications are in the panel's tab *Archive*; see [Archive](using-the-panel.md#archive). |
| **A backup is running.** | While Home Assistant creates a backup, the panel shows what the journal held when the backup started; what is sent meanwhile shows once the backup is done, after 30 minutes at the latest; see [During a backup](using-the-panel.md#during-a-backup). |

## *Archive …* or *Restore …* does nothing

While Home Assistant creates a backup, *Archive …* and *Restore …* take effect only once it is done, after 30 minutes at the latest; until then the cards stay where they are, still selected. See [During a backup](using-the-panel.md#during-a-backup).

## A push to a phone failed, but the card says *Sent*

The Companion app does not report delivery, so *sent* is as far as Home Assistant knows. Failed pushes are read from what the Companion app logs at *warning* and above; with its log level set higher (`logger:` in `configuration.yaml`), they stay *sent*. See [Failures](how-it-records.md#failures).

## The card says *Unconfirmed*, but the notification arrived

The Companion app's push server answered later than the 10 seconds the Companion app waits, so Home Assistant could not tell whether the push went out. It often has: *unconfirmed* only means that nobody confirmed it. *Send again* asks before it sends, as the phone may show the notification twice. See [Failures](how-it-records.md#failures).

## An action failed, but the card shows no error

An action called from the developer tools, a dashboard or the REST API that raises gives its error only back to whoever called it and leaves no trace to read, so the journal cannot see it. Inside an automation or script, the error comes from the trace; an automation without `id` keeps none, so an error its run goes on after (`continue_on_error: true`) is seen only when a later error ends the run. See [Failures](how-it-records.md#failures).

## The automation has no link to its trace

Home Assistant keeps traces only of automations with an `id`. Automations made in the editor have one; a YAML automation gets one with a line `id:` and a value unique among your automations, such as `id: front_door_open`. Without it, the card still names the automation, and an error that ends its run still fails the notification; see [Failures](how-it-records.md#failures).

## The wrong notification shows as *Answered*

Several notifications have a button with the same `action`, and an iPhone does not send back which of them was tapped, so the latest one gets the answer. Give each notification an `action` of its own. See [Answers](how-it-records.md#answers).

## The notification is gone from the phone, but the card still says *Sent*

The phone removes a notification by itself, after its `timeout`, when it is tapped, snoozed or swiped away, without telling Home Assistant, so the journal keeps its status. Only a newer notification with the same tag or `clear_notification` changes it; see [What it cannot know](how-it-records.md#what-it-cannot-know).

## A notification is still *Sent* although a newer one replaced it on the phone

The journal follows a tag only on the Companion app's phones, and only where the newer notification arrived: a phone the newer call failed for still shows the earlier one. Other notify services show no tags and keep their state, so a notification that also reached one is *By device* once its phones are replaced. See [Tags](how-it-records.md#tags) for every rule.

## *Send to …* does not list `notify.notify`

The Companion app's own action sends to every phone, so the dialog lists the phones instead: pick them, or a notify group that sends to it, which shows them below it. See [Groups](sending-again.md#groups).

## A part of a text shows as ••••

It is a value in your `secrets.yaml` or matches one of the texts under *Also hide*. A click on the dots shows it. When a common word is hidden, because it is also a user name in `secrets.yaml` for example, turn off *Hide the values in secrets.yaml* and name the texts to hide yourself; see [Hidden texts](configuration.md#hidden-texts).

## A picture shows only once the hidden text is shown

Its address holds a hidden text, such as the password of a camera. See [Hidden texts](using-the-panel.md#hidden-texts).

## The origin shows as unknown

What the journal imported from the recorder shows as unknown when an integration sent it; see [Import from the recorder](how-it-records.md#import-from-the-recorder).

## Home Assistant reports that the journal's database was damaged

A power cut or a failing disk or SD card can damage the database. The journal checks it at every start and reports damage under *Settings → System → Repairs*. The damaged file stays next to `configuration.yaml`, as `notification_journal.db.damaged-` with the date and time. It is deleted after the time under *Keep for*, and you can delete it earlier.

The report says what became of the journal:

- **Damaged and rebuilt**: the rebuilt journal holds the notifications, the archive and the statistics, as far as they could still be read. The log says what is missing.
- **Damaged**: none of the notifications could be read, and a new journal was started.

When a new journal was started:

| What | Where it is now |
|------|-----------------|
| **The latest notifications** | In the new journal, as far as the recorder still holds them; see [Import from the recorder](how-it-records.md#import-from-the-recorder). |
| **Older notifications, the archive and the earlier statistics** | Missing in the new journal. A Home Assistant backup from before the damage still has them. |

The journal looks for damage only when it starts. When the log says *Could not store a notification* with *malformed*, restart Home Assistant or reload the integration.

> [!TIP]
> When it happens again, check the disk or SD card.

## The integration does not start: the database cannot be used

*Settings → System → Repairs* names the error, and the message goes away once the journal starts.

Another program locks `notification_journal.db`, the disk is full or cannot be read, or Home Assistant is not allowed to write the file. The journal leaves the file as it is, and usually Home Assistant tries again by itself. Replacing a damaged database needs as much free space as the file is large. Close the other program, free some space or correct the permissions; if the journal does not come back, reload the integration.

When the message says that the database is from a newer version, install the version of Notification Journal you had before, or a newer one.

## Home Assistant reports that the journal cannot read something any more

The journal reads some things that Home Assistant offers no official way to, and an update can change them. It still records, but without what the message names:

| The journal cannot … | What you may notice |
|----------------------|---------------------|
| **read the traces** | The origin is missing, or a failed notification shows as *Sent*. |
| **read the notify groups and phones** | The members of a group or the people behind the phones are missing, and these people may not see the notification in their journal. |
| **tell unconfirmed pushes from failed ones** | A push the push server did not confirm shows as *Failed* instead of *Unconfirmed*. |

Update Notification Journal. If the message stays, [report it](#reporting-a-bug).

## The panel is not in the sidebar

The option *Show in the sidebar* may be off; the panel stays reachable under `/notification-journal`. For users without administrator rights, *Access* may be set to nothing. See [Configuration](configuration.md).

## Reporting a bug

1. Go to *Settings → Devices & services → Notification Journal*.
2. Open the menu *⋮* of the entry and choose *Download diagnostics*.
3. Open a [bug report](https://github.com/kimpenhaus/ha-notification-journal/issues/new?template=bug_report.yml) and drop the file into *Diagnostics*.

The file holds no texts, names or entity IDs of your notifications; [Privacy](privacy.md#what-the-diagnostics-hold) lists what it does hold.

> [!NOTE]
> Home Assistant offers the download only while the journal runs. When it does not start, paste the message from *Settings → System → Repairs* into *Diagnostics* instead.

---

[← Privacy](privacy.md) · [Documentation](README.md)
