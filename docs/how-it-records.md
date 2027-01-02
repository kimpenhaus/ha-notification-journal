# How it records

Notification Journal records what your home sends as it goes out, without changing a single automation. This page is the reference for what it records from each source, by which rules it records a notify call, and how it follows what happens to a notification afterwards.

## Sources

| Source | What it records |
|--------|-----------------|
| **Notify actions** | The Companion app, notify groups, notify entities and every other notify integration; what the Companion app speaks on Android (`message: TTS`) with the spoken text. Each call is recorded by the rules under [Notify calls](#notify-calls). |
| **The bell** | Home Assistant's own notifications under the bell in the sidebar (discovered devices, failed logins, `persistent_notification.create`), including when and by whom they were dismissed. |
| **Spoken announcements** | Announcements with text: `tts.speak` on media players and `assist_satellite.announce` on voice satellites; see [Spoken announcements and Telegram](#spoken-announcements-and-telegram). |
| **Telegram** | Messages, captioned photos, videos and files, and polls sent with the Telegram bot's own actions, named after the chats; see [Spoken announcements and Telegram](#spoken-announcements-and-telegram). |

Each source can be turned off in the [configuration](configuration.md); *Do not record* skips single channels of any source.

## Notify calls

Every notify call is recorded by the same five rules, whatever kind of call it is: a phone's action, a notify group, the Companion app's `notify.notify`, or `notify.send_message` to notify entities, areas or a group entity.

| Rule | What it says |
|------|--------------|
| [Recipients](#recipients) | The recipients are who and what the call went to. A notify entity it names that is unavailable counts too. |
| [Groups](#groups) | Under a group are all the calls it made, down to the devices, also those of a group in it, `notify.notify` included. |
| [Skipped channels](#skipped-channels) | What *Do not record* skips is left out. A call is recorded unless no device of it is left. |
| [Failures](#failures) | Each device shows how its call ended: *sent*, *failed* when an error was reported for it, or *unconfirmed* when its push server answered too late, so it probably got it. A device of whoever tapped a button of the notification is *answered*, unless it failed there. |
| [Tags](#tags) | A newer notification or `clear_notification` with the same tag replaces or withdraws the earlier ones on each phone it reached. It acts only where it arrived, and only on what the phone still shows: an earlier push that failed stays *failed*. |

A call makes one notification, on the card with its **channel** (the action, or the notify entities the call lists, an old-style group's notify entities, or those its area, label or other target selects), its **group** when it went to one notify group, `notify.notify` or a notify group entity alone, the **calls under the group**, its **recipients**, and its **status**.

Each **device** of the notification (a phone, a notify entity, or another notify service such as a pager) has its own state: how its call ended, what a tag did on it later, or *answered* when it belongs to whoever tapped a button of the notification and did not fail. It is marked at the device's call under the group, *(failed)* for example, and without a group at the recipient; a device reached twice has the best of its calls' states, *sent* before *unconfirmed* before *failed*, and each call keeps its own mark. A tag acts on the device by that state. The status is the state the devices share:

| The devices | Status |
|-------------|--------|
| all in the same state | That state: *Sent*, *Unconfirmed*, *Failed*, *Replaced* or *Withdrawn*. |
| in different states | *By device*; each device shows its own. |
| a button was tapped | *Answered* when no device is *failed* or *unconfirmed*, else *By device*; the devices of whoever tapped it are *answered*, unless they failed. |

A notification with a *failed* device counts as failed, also when its status is *By device*: see [Failures](#failures).

The examples below assume this made-up home:

- Alex and Sam, each with a person and a phone with the Companion app: `notify.mobile_app_alex` and `notify.mobile_app_sam`, the phones' notify entities `notify.alex_phone` and `notify.sam_phone`, and the app's own `notify.notify`, which reaches both phones.
- Notify groups (the [group integration](https://www.home-assistant.io/integrations/group/#notify-groups)): `notify.family` (both phones), `notify.kids` (Sam's phone), `notify.house` (`notify.family` and `notify.kids`, so it reaches Sam's phone twice), `notify.everyone` (`notify.notify`) and `notify.staff` (Alex's phone and `notify.pager`, the action of a pager integration).
- Notify entities `notify.kitchen_display`, `notify.hall_display` and `notify.tv`, all three in the area *Downstairs*, and the notify group entity `notify.displays` over the two displays.

In the examples, each row is one call: *Reaches* is what Home Assistant sends it to, the columns after it what the card of its notification shows. A row that starts with *then* is a later call of the same example.

### Recipients

The recipients are who and what the call was sent to, as Home Assistant resolves its targets: a phone with the Companion app counts as its person (as the phone when no person has it), through its action or its notify entity; any other notify entity or action counts as itself, and a group as what it reaches. A notify entity can be named in a list or in a text separated by commas, in any case; `entity_id: all` is every notify entity that is available.

A notify entity the call names that is unavailable or does not exist did not get it: Home Assistant leaves it out with only a warning, and the journal records it as a device that *failed*. The call names an entity when it lists it, or lists a group that has it as a member: an old-style group (`group.…`) or a notify group entity. An area, floor, label, Home Assistant device or `entity_id: all` selects entities instead, and selects only those that are available. These are no recipients and not in the channel: what an `exclude` block leaves out, an unavailable entity its area, floor, label, Home Assistant device or `entity_id: all` would include, and the members of an old-style group that are no notify entities.

| Call | Reaches | Channel | Under the group | Recipients | Status |
|------|---------|---------|-----------------|------------|--------|
| `notify.mobile_app_alex` | Alex's phone | `notify.mobile_app_alex` | – | Alex | *Sent* |
| `notify.send_message` to `notify.tv` | the TV | `notify.tv` | – | `notify.tv` | *Sent* |
| `notify.send_message` to `notify.kitchen_display` and `notify.tv` | the kitchen display, the TV | `notify.kitchen_display, notify.tv` | – | `notify.kitchen_display`, `notify.tv` | *Sent* |
| `notify.send_message` to `notify.alex_phone` and `notify.sam_phone` | Alex's phone, Sam's phone | `notify.alex_phone, notify.sam_phone` | – | Alex, Sam | *Sent* |
| `notify.send_message` to the area *Downstairs*, `exclude` `notify.tv` | the kitchen display, the hall display | `notify.hall_display, notify.kitchen_display` | – | `notify.hall_display`, `notify.kitchen_display` | *Sent* |
| `notify.send_message` to `notify.kitchen_display` and `notify.tv`, the TV unavailable | the kitchen display | `notify.kitchen_display, notify.tv` | – | `notify.kitchen_display`, `notify.tv` (failed) | *By device* |
| `notify.send_message` to `notify.tv`, the TV unavailable | nothing | `notify.tv` | – | `notify.tv` (failed) | *Failed* |
| `notify.send_message` to the area *Downstairs*, the TV unavailable | the kitchen display, the hall display | `notify.hall_display, notify.kitchen_display` | – | `notify.hall_display`, `notify.kitchen_display` | *Sent* |

### Groups

A call to one notify group is one notification, with the group as its channel and its group. Under the group are the calls it made to its members, each as often as the group made it, also those of the groups in it, so you see which devices it reached; the examples list them by name. What a group adds to a member's call counts for that member: its `target`, its tag.

The Companion app's `notify.notify` counts as a group of the phones it reaches: every phone, or those its `target` names. As a member of a notify group, its calls are under that group like those of any other group in it. A notify group entity among several targets of one `notify.send_message` adds its members to the recipients, without calls of its own under it.

| Call | Reaches | Channel | Under the group | Recipients | Status |
|------|---------|---------|-----------------|------------|--------|
| `notify.family` | Alex's phone, Sam's phone | `notify.family` | `notify.mobile_app_alex`, `notify.mobile_app_sam` | Alex, Sam | *Sent* |
| `notify.house` | Alex's phone once, Sam's phone twice (through `notify.family` and `notify.kids`) | `notify.house` | `notify.family`, `notify.kids`, `notify.mobile_app_alex`, `notify.mobile_app_sam`, `notify.mobile_app_sam` | Alex, Sam | *Sent* |
| `notify.notify` | Alex's phone, Sam's phone | `notify.notify` | `notify.mobile_app_alex`, `notify.mobile_app_sam` | Alex, Sam | *Sent* |
| `notify.notify` with `target` Sam's phone | Sam's phone | `notify.notify` | `notify.mobile_app_sam` | Sam | *Sent* |
| `notify.everyone` | Alex's phone, Sam's phone (through `notify.notify`) | `notify.everyone` | `notify.mobile_app_alex`, `notify.mobile_app_sam`, `notify.notify` | Alex, Sam | *Sent* |
| `notify.send_message` to `notify.displays` | the kitchen display, the hall display | `notify.displays` | `notify.hall_display`, `notify.kitchen_display` | `notify.hall_display`, `notify.kitchen_display` | *Sent* |
| `notify.send_message` to `notify.displays` and `notify.tv` | the kitchen display, the hall display, the TV | `notify.displays, notify.tv` | – | `notify.hall_display`, `notify.kitchen_display`, `notify.tv` | *Sent* |
| `notify.family` with the text *Dinner*, each call a notification of its own | Alex's phone, Sam's phone | `notify.family` | `notify.mobile_app_alex`, `notify.mobile_app_sam` | Alex, Sam | *Sent* |
| then `notify.mobile_app_alex` with the same text | Alex's phone | `notify.mobile_app_alex` | – | Alex | *Sent* |

### Skipped channels

An action or notify entity listed under *Do not record* in the [configuration](configuration.md) is left out of the notification, and so is what the call reaches only through it: it is no recipient and no call under the group, though the card's channel still names it. A call is not recorded when no device of it is left; a named notify entity that is unavailable is one, as under [Recipients](#recipients).

A command to the Companion app, such as `clear_notification` with a tag, is no notification for the phones it reaches: it is recorded only with the other services that get it as text, such as a pager in a notify group, and not at all without them. `clear_notification` without a tag is no command and recorded like any other text.

| Call | Skipped | Reaches | Channel | Under the group | Recipients | Status |
|------|---------|---------|---------|-----------------|------------|--------|
| `notify.family` | Sam's phone | Alex's phone, Sam's phone | `notify.family` | `notify.mobile_app_alex` | Alex | *Sent* |
| `notify.family` | both phones | Alex's phone, Sam's phone | not recorded | – | – | – |
| `notify.family` | the group | Alex's phone, Sam's phone | not recorded | – | – | – |
| `notify.house` | Sam's phone, so `notify.kids` reaches no one left | Alex's phone once, Sam's phone twice | `notify.house` | `notify.family`, `notify.mobile_app_alex` | Alex | *Sent* |
| `notify.send_message` to `notify.kitchen_display` and `notify.tv` | `notify.tv` | the kitchen display, the TV | `notify.kitchen_display, notify.tv` | – | `notify.kitchen_display` | *Sent* |
| `notify.send_message` to `notify.kitchen_display` and `notify.tv`, the TV unavailable | the kitchen display | the kitchen display | `notify.kitchen_display, notify.tv` | – | `notify.tv` (failed) | *Failed* |

## Failures

Each device shows how its call ended, and the notification's status follows from them as under [Notify calls](#notify-calls). A notification with a *failed* device counts as failed: it fires `notification_journal_failed` and counts in *Failed today* and the statistics' *Failed*. An *unconfirmed* device does not. A button tapped on the notification makes the devices of whoever tapped it *answered*, unless it failed there; the others keep their own states. Its card is *Answered*, or *By device* while another device is *failed* or *unconfirmed*, and a *failed* one still counts. Where the error comes from:

| Where it fails | The error comes from |
|----------------|----------------------|
| An action in an automation or script | The action that raised it, as the automation's or script's trace shows; each notification gets the error of its own step, also when a `repeat` or `parallel` sends the same text several times. An automation without `id` keeps no trace: there the error comes from its run when the error ends it, as Home Assistant logs it. |
| A push of the Companion app | What the Companion app logs when a push fails (push server unreachable, an error from it, rate limit), as it does not raise an error then; also when it sends the push through its push server because the phone did not acknowledge a [local push](https://companion.home-assistant.io/docs/notifications/notification-local/). When `notify.notify` cannot reach a phone at all (it has local push only and is not connected, or the app is just registering again), the error goes to that phone. |
| A member of a notify group | What the group logs for the member that failed. |
| A notify entity the call names that is unavailable or does not exist | The journal itself: Home Assistant leaves it out with only a warning, see [Recipients](#recipients). |
| An action called without waiting for it, as the [alert integration](https://www.home-assistant.io/integrations/alert/) does | What Home Assistant logs for the call that failed. |
| An action called from the developer tools, a dashboard or the REST API | For an error the action raises, nowhere: it goes back only to whoever called it, and it leaves no trace to read. What the Companion app or a notify group logs counts as above. |

> [!WARNING]
> Failed pushes of the Companion app and failed members of a notify group are read from what they log at *warning* and above, errors in an automation without `id` from what it logs at *error*. With their log level set higher (`logger:` in `configuration.yaml`), they stay *sent*.

The Companion app waits 10 seconds for its push server to answer. When the answer comes later, it reports a timeout (its action and `notify.notify` log it, a phone's notify entity raises it), although the push server may have passed the push on and the phone shown it. Such a device is *unconfirmed*, with a note in place of the error.

One call to several notify entities, or to a notify group entity, raises only the first error, so whether the others failed too is unknown, even when the error's text names one of them: each of them is then *failed*, or *unconfirmed* when that error is the timeout. A named entity that was unavailable stays *failed*.

In these examples, each call fails as its second column says; an error a call raises is read from the automation it runs in:

| Call | What fails | Channel | Under the group | Recipients | Status |
|------|------------|---------|-----------------|------------|--------|
| `notify.mobile_app_sam` | an error | `notify.mobile_app_sam` | – | Sam (failed) | *Failed* |
| `notify.family` | an error for Sam's phone | `notify.family` | `notify.mobile_app_alex`, `notify.mobile_app_sam` (failed) | Alex, Sam | *By device* |
| `notify.family` | an error for both phones | `notify.family` | `notify.mobile_app_alex` (failed), `notify.mobile_app_sam` (failed) | Alex, Sam | *Failed* |
| `notify.notify` | an error for Sam's phone | `notify.notify` | `notify.mobile_app_alex`, `notify.mobile_app_sam` (failed) | Alex, Sam | *By device* |
| `notify.everyone` | an error for Sam's phone | `notify.everyone` | `notify.mobile_app_alex`, `notify.mobile_app_sam` (failed), `notify.notify` | Alex, Sam | *By device* |
| `notify.house` | an error for Sam's phone through `notify.kids` | `notify.house` | `notify.family`, `notify.kids`, `notify.mobile_app_alex`, `notify.mobile_app_sam`, `notify.mobile_app_sam` (failed) | Alex, Sam | *Sent* |
| `notify.family` | a timeout for Sam's phone | `notify.family` | `notify.mobile_app_alex`, `notify.mobile_app_sam` (unconfirmed) | Alex, Sam | *By device* |
| `notify.family` | a timeout for both phones | `notify.family` | `notify.mobile_app_alex` (unconfirmed), `notify.mobile_app_sam` (unconfirmed) | Alex, Sam | *Unconfirmed* |
| `notify.family` | an error for Alex's phone, a timeout for Sam's | `notify.family` | `notify.mobile_app_alex` (failed), `notify.mobile_app_sam` (unconfirmed) | Alex, Sam | *By device* |
| `notify.send_message` to `notify.sam_phone` | a timeout | `notify.sam_phone` | – | Sam (unconfirmed) | *Unconfirmed* |
| `notify.send_message` to `notify.sam_phone` in an automation without `id` | an error | `notify.sam_phone` | – | Sam (failed) | *Failed* |
| `notify.send_message` to `notify.alex_phone` and `notify.sam_phone` | a timeout for Sam's phone | `notify.alex_phone, notify.sam_phone` | – | Alex (unconfirmed), Sam (unconfirmed) | *Unconfirmed* |
| `notify.send_message` to `notify.kitchen_display` and `notify.tv` | an error for the TV | `notify.kitchen_display, notify.tv` | – | `notify.kitchen_display` (failed), `notify.tv` (failed) | *Failed* |
| `notify.send_message` to `notify.displays` | an error for the kitchen display | `notify.displays` | `notify.hall_display` (failed), `notify.kitchen_display` (failed) | `notify.hall_display`, `notify.kitchen_display` | *Failed* |
| `notify.send_message` to `notify.displays` | the kitchen display unavailable | `notify.displays` | `notify.hall_display`, `notify.kitchen_display` (failed) | `notify.hall_display`, `notify.kitchen_display` | *By device* |

In these examples, the notification has a button, and Alex taps it after the call; the second column says what else happens to the call:

| Call | What happens | Channel | Under the group | Recipients | Status |
|------|--------------|---------|-----------------|------------|--------|
| `notify.mobile_app_alex` | Alex taps the button | `notify.mobile_app_alex` | – | Alex (answered) | *Answered* |
| `notify.family` | Alex taps the button | `notify.family` | `notify.mobile_app_alex` (answered), `notify.mobile_app_sam` | Alex, Sam | *Answered* |
| `notify.family` | a timeout for Alex's phone, Alex taps the button | `notify.family` | `notify.mobile_app_alex` (answered), `notify.mobile_app_sam` | Alex, Sam | *Answered* |
| `notify.family` | an error for Alex's phone, Alex taps the button | `notify.family` | `notify.mobile_app_alex` (failed), `notify.mobile_app_sam` | Alex, Sam | *By device* |
| `notify.family` | an error for Sam's phone, Alex taps the button | `notify.family` | `notify.mobile_app_alex` (answered), `notify.mobile_app_sam` (failed) | Alex, Sam | *By device* |
| `notify.family` | a timeout for Sam's phone, Alex taps the button | `notify.family` | `notify.mobile_app_alex` (answered), `notify.mobile_app_sam` (unconfirmed) | Alex, Sam | *By device* |
| `notify.notify` | an error for Sam's phone, Alex taps the button | `notify.notify` | `notify.mobile_app_alex` (answered), `notify.mobile_app_sam` (failed) | Alex, Sam | *By device* |

## Tags

The Companion app replaces a notification on a phone with a newer one of the same `tag`, and `message: clear_notification` with a `tag` removes it. The journal follows that on each phone:

| On the phones | In the journal |
|---------------|----------------|
| A newer notification with the same tag replaces it | It is *replaced* on that phone, with the time and the automation, script or user that sent the newer one. The newer one links to each notification it replaced. Each update of a [live activity](https://companion.home-assistant.io/docs/notifications/live-activities/) replaces the one before in the same way. |
| `clear_notification` with its tag removes it | It is *withdrawn* on that phone, with the time and who sent the command. The command itself is recorded only as under [Skipped channels](#skipped-channels). |

A click on the tag of a card shows every notification with that tag, so you can follow what replaced what. The rules in detail:

- A tag acts on each phone the newer notification or the command reached, also through a group or a channel *Do not record* skips; a tag a notify group adds for one member acts on that member's phones.
- On each of them it replaces or withdraws every earlier notification with that tag the phone still shows: one that is *sent* or *unconfirmed* there. One that is *failed* there was never shown and stays *failed*, so the notification still counts as failed.
- It does not act on a phone the newer notification or the command failed for, as that phone still shows the earlier one. A push that timed out counts, as it probably arrived.
- Each call counts for what happened when it was made, also when its error is reported later: a newer call that failed replaced nothing, and a phone the earlier call failed for stays *failed*.
- Other notify services, such as the pager, show no tags: they keep their state, so a notification that also reached one is *By device* once its phones are replaced.
- An answered notification stays *Answered*; a tag still acts on its phones like on any other, and the newer notification links to it.
- While the first setup imports from the recorder, a notification sent live with a tag cannot replace the older ones the import has not reached yet; those stay *sent*. When the import then replaces on another phone a notification the live one already replaced, a push of the live one that fails later may leave it replaced on its own phone.

Every call in these examples carries the tag `door`. Each row is one call, with what the phones show after it and, for each notification of the example, the state of each of its devices, which give its status:

| Calls | Alex's phone shows | Sam's phone shows | First notification | Second notification |
|-------|--------------------|-------------------|--------------------|---------------------|
| `notify.family` with *Door open* | *Door open* | *Door open* | Alex, Sam: *Sent* | – |
| then `notify.mobile_app_alex` with *Door closed* | *Door closed* | *Door open* | Alex: *Replaced*, Sam: *Sent* | Alex: *Sent* |
| `notify.family` with *Door open* | *Door open* | *Door open* | Alex, Sam: *Sent* | – |
| then `notify.family` with *Door closed* | *Door closed* | *Door closed* | Alex, Sam: *Replaced* | Alex, Sam: *Sent* |
| `notify.notify` with *Door open* | *Door open* | *Door open* | Alex, Sam: *Sent* | – |
| then `notify.family` with *Door closed* | *Door closed* | *Door closed* | Alex, Sam: *Replaced* | Alex, Sam: *Sent* |
| `notify.family` with *Door open*, Sam's phone skipped | *Door open* | *Door open* | Alex: *Sent* | – |
| then `notify.mobile_app_alex` with *Door closed* | *Door closed* | *Door open* | Alex: *Replaced* | Alex: *Sent* |
| `notify.mobile_app_sam` with *Door open*, `notify.kids` skipped | nothing | *Door open* | Sam: *Sent* | – |
| then `notify.kids` with *Door closed* | nothing | *Door closed* | Sam: *Replaced* | not recorded |
| `notify.family` with *Door open* | *Door open* | *Door open* | Alex, Sam: *Sent* | – |
| then `notify.family` with *Door closed*, an error for Sam's phone | *Door closed* | *Door open* | Alex: *Replaced*, Sam: *Sent* | Alex: *Sent*, Sam: *Failed* |
| then `clear_notification` through `notify.mobile_app_sam` | *Door closed* | nothing | Alex: *Replaced*, Sam: *Withdrawn* | Alex: *Sent*, Sam: *Failed* |
| `notify.family` with *Door open*, an error for Sam's phone | *Door open* | nothing | Alex: *Sent*, Sam: *Failed* | – |
| then `notify.family` with *Door closed* | *Door closed* | *Door closed* | Alex: *Replaced*, Sam: *Failed* | Alex, Sam: *Sent* |
| `notify.family` with *Door open*, a timeout for Sam's phone | *Door open* | *Door open* | Alex: *Sent*, Sam: *Unconfirmed* | – |
| then `notify.mobile_app_sam` with *Door closed* | *Door open* | *Door closed* | Alex: *Sent*, Sam: *Replaced* | Sam: *Sent* |
| `notify.staff` with *Door open* | *Door open* | nothing | Alex, `notify.pager`: *Sent* | – |
| then `notify.mobile_app_alex` with *Door closed* | *Door closed* | nothing | Alex: *Replaced*, `notify.pager`: *Sent* | Alex: *Sent* |
| `notify.family` with *Door open* | *Door open* | *Door open* | Alex, Sam: *Sent* | – |
| then `clear_notification` through `notify.notify` | nothing | nothing | Alex, Sam: *Withdrawn* | not recorded |
| `notify.mobile_app_alex` with *Door open* | *Door open* | nothing | Alex: *Sent* | – |
| then `clear_notification` through `notify.mobile_app_alex` | nothing | nothing | Alex: *Withdrawn* | not recorded |
| then `notify.mobile_app_alex` with *Door open* | *Door open* | nothing | Alex: *Withdrawn* | Alex: *Sent* |
| `notify.family` with *Door open* | *Door open* | *Door open* | Alex, Sam: *Sent* | – |
| then `clear_notification` through `notify.staff` | nothing | *Door open* | Alex: *Withdrawn*, Sam: *Sent* | `notify.pager`: *Sent* |
| `notify.family` with *Door open* | *Door open* | *Door open* | Alex, Sam: *Sent* | – |
| then `notify.mobile_app_alex` with *Door closed* | *Door closed* | *Door open* | Alex: *Replaced*, Sam: *Sent* | Alex: *Sent* |
| then `clear_notification` through `notify.mobile_app_sam` | *Door closed* | nothing | Alex: *Replaced*, Sam: *Withdrawn* | Alex: *Sent* |
| `clear_notification` through `notify.family`, nothing sent before | nothing | nothing | not recorded | – |

The error of a call may be reported only after the next call with the same tag reached the same phone. Until then the call counts as shown there; once its error is reported, it replaced nothing there: what the phone still showed was replaced or withdrawn instead by the next call that replaces or withdraws there. Its notification, if it is recorded, links to it, and to the failed one only where it replaced or withdrew that one on another phone. A call that ends nothing on the phone, such as `message: TTS`, does not count. Every call in these examples carries the tag `door`; the last row of each example is the error arriving:

| Calls | Alex's phone shows | First notification | Second notification | Third notification |
|-------|--------------------|--------------------|---------------------|--------------------|
| `notify.mobile_app_alex` with *Door open* | *Door open* | Alex: *Sent* | – | – |
| then `notify.mobile_app_alex` with *Door closed*, its error reported later | *Door open* | Alex: *Replaced* | Alex: *Sent* | – |
| then `notify.mobile_app_alex` with *Door locked* | *Door locked* | Alex: *Replaced* | Alex: *Replaced* | Alex: *Sent* |
| then the error of *Door closed* is reported | *Door locked* | Alex: *Replaced* | Alex: *Failed* | Alex: *Sent* |
| `notify.mobile_app_alex` with *Door open* | *Door open* | Alex: *Sent* | – | – |
| then `notify.mobile_app_alex` with *Door closed*, its error reported later | *Door open* | Alex: *Replaced* | Alex: *Sent* | – |
| then `clear_notification` through `notify.mobile_app_alex` | nothing | Alex: *Replaced* | Alex: *Withdrawn* | not recorded |
| then the error of *Door closed* is reported | nothing | Alex: *Withdrawn* | Alex: *Failed* | not recorded |
| `notify.mobile_app_alex` with *Door open* | *Door open* | Alex: *Sent* | – | – |
| then `notify.mobile_app_alex` with *Door closed*, its error reported later | *Door open* | Alex: *Replaced* | Alex: *Sent* | – |
| then `notify.mobile_app_alex` with `message: TTS` | *Door open* | Alex: *Replaced* | Alex: *Sent* | Alex: *Sent* |
| then the error of *Door closed* is reported | *Door open* | Alex: *Sent* | Alex: *Failed* | Alex: *Sent* |

The same through a group, where only the push to Sam's phone fails:

| Calls | Alex's phone shows | Sam's phone shows | First notification | Second notification | Third notification |
|-------|--------------------|-------------------|--------------------|---------------------|--------------------|
| `notify.family` with *Door open* | *Door open* | *Door open* | Alex, Sam: *Sent* | – | – |
| then `notify.family` with *Door closed*, its error for Sam's phone reported later | *Door closed* | *Door open* | Alex, Sam: *Replaced* | Alex, Sam: *Sent* | – |
| then `notify.family` with *Door locked* | *Door locked* | *Door locked* | Alex, Sam: *Replaced* | Alex, Sam: *Replaced* | Alex, Sam: *Sent* |
| then the error of *Door closed* is reported | *Door locked* | *Door locked* | Alex, Sam: *Replaced* | Alex: *Replaced*, Sam: *Failed* | Alex, Sam: *Sent* |

## Answers

An answer is a button tapped on a phone with the Companion app. It belongs to one of the notifications sent before it that have a button with the same `action`. When several have one, what the phone sends back decides:

| Phone | What it sends back |
|-------|--------------------|
| Android | The `action`, the tag and the text of the notification. |
| iPhone and iPad | Only the `action`, not the tag or the text. |

1. An answer from Android never goes to a notification that has both another tag and another text. When it comes without a tag, every tag is another one.
2. Of the others, one with the same text comes first, then one with the same tag, then one without a tag, then one that reached whoever tapped the button.
3. Of those left, it is the latest.

> [!TIP]
> Give each notification an `action` of its own, as the [Companion app's docs](https://companion.home-assistant.io/docs/notifications/actionable-notifications/) recommend: then every answer finds its notification, also from an iPhone.

In these examples, every notification has a button with the same `action`:

| Calls | First notification | Second notification |
|-------|--------------------|---------------------|
| `notify.mobile_app_alex` with *Door open*, tag `door` | Alex: *Sent* | – |
| then `notify.mobile_app_alex` with *Window open*, tag `window` | Alex: *Sent* | Alex: *Sent* |
| then Alex taps the button of *Door open* on Android | Alex: *Answered* | Alex: *Sent* |
| `notify.mobile_app_alex` with *Door open* | Alex: *Sent* | – |
| then `notify.mobile_app_alex` with *Window open* | Alex: *Sent* | Alex: *Sent* |
| then Alex taps the button of *Door open* on Android | Alex: *Answered* | Alex: *Sent* |
| `notify.mobile_app_alex` with *Door open* | Alex: *Sent* | – |
| then `notify.mobile_app_alex` with *Window open* | Alex: *Sent* | Alex: *Sent* |
| then Alex taps the button of *Door open* on an iPhone | Alex: *Sent* | Alex: *Answered* |
| `notify.mobile_app_alex` with *Door open*, tag `door` | Alex: *Sent* | – |
| then `notify.mobile_app_sam` with *Door open*, tag `door` | Alex: *Sent* | Sam: *Sent* |
| then Alex taps the button of *Door open* on Android | Alex: *Answered* | Sam: *Sent* |

## Spoken announcements and Telegram

A spoken announcement goes to every speaker it reaches: the media players of `tts.speak`, also through a speaker group, and the voice satellites of `assist_satellite.announce`, also through an area or a label. A Telegram message goes to every chat it names, by its notify entity or its chat ID, or to the bot's first chat when it names none. Each of them is a recipient; the channel is the action.

*Do not record* leaves out a speaker, satellite or chat (by its notify entity) as it does a notify action: it is no recipient, and neither is what the call reaches only through a skipped speaker group. A call is not recorded when nothing of it is left.

The examples assume the media players `media_player.kitchen` and `media_player.living_room` and the speaker group `media_player.downstairs` over both, the voice satellites `assist_satellite.hall` and `assist_satellite.office` in the area *Upstairs*, and a Telegram bot with Alex's and Sam's chats, whose notify entities are `notify.telegram_alex` and `notify.telegram_sam`:

| Call | Skipped | Reaches | Channel | Recipients | Status |
|------|---------|---------|---------|------------|--------|
| `tts.speak` on `media_player.kitchen` and `media_player.living_room` | the living room | the kitchen, the living room | `tts.speak` | `media_player.kitchen` | *Sent* |
| `tts.speak` on `media_player.downstairs` | the living room | the kitchen, the living room | `tts.speak` | `media_player.kitchen` | *Sent* |
| `tts.speak` on `media_player.downstairs` | the group | the kitchen, the living room | not recorded | – | – |
| `tts.speak` on `media_player.kitchen` | the kitchen | the kitchen | not recorded | – | – |
| `assist_satellite.announce` on `assist_satellite.hall` and `assist_satellite.office` | the office | the hall, the office | `assist_satellite.announce` | `assist_satellite.hall` | *Sent* |
| `assist_satellite.announce` on the area *Upstairs* | the office | the hall, the office | `assist_satellite.announce` | `assist_satellite.hall` | *Sent* |
| `telegram_bot.send_message` to `notify.telegram_alex` and `notify.telegram_sam` | Sam's chat | Alex's chat, Sam's chat | `telegram_bot.send_message` | `notify.telegram_alex` | *Sent* |
| `telegram_bot.send_message` to the chat IDs of Alex and Sam | Sam's chat | Alex's chat, Sam's chat | `telegram_bot.send_message` | `notify.telegram_alex` | *Sent* |
| `telegram_bot.send_message` to `notify.telegram_sam` | Sam's chat | Sam's chat | not recorded | – | – |

## Import from the recorder

On first setup it imports what Home Assistant's [recorder](https://www.home-assistant.io/integrations/recorder/) still holds (10 days by default): notify calls, spoken announcements, Telegram messages and the answers to buttons. It does so again when it had to start a new journal after a [damaged database](troubleshooting.md#home-assistant-reports-that-the-journals-database-was-damaged).

> [!NOTE]
> The automation or script that sent them comes from the recorded context. A notification an integration sent shows as unknown, and the bell's notifications from before are not in the recorder.

## What it cannot know

Some of what happens to a notification never reaches Home Assistant, or reaches it in a way that does not say which notification it was. There the journal records what it can see:

| What happens | What the journal shows |
|--------------|------------------------|
| A notify entity is sent a tag, buttons or other data | Nothing of it: notify entities take only a title and a message, so a tag acts only through the phone's action. |
| One call to several notify entities fails for some of them | Each of them *failed*, or *unconfirmed* when the error is a timeout, with the first error: Home Assistant reports only that one. |
| An automation's or script's trace is gone before its run ended (it ran more often than its traces are kept) | *Sent*: the error was only in that trace. |
| A run is stopped while its notify call runs (`mode: restart`, `script.turn_off`) | *Sent*: whether it went out is unknown. |
| A step of an automation without `id` raises an error and the run goes on (`continue_on_error: true`) | *Sent*, unless a later error ends the run: Home Assistant keeps no trace of such an automation, and when it logs the step's error, the error is not in the run yet. |
| A notify group of the group integration (`notify.<group>`), called by an integration or from a dashboard, and an integration sending the same text to one of its members at the same moment | Either call to that member may be the one under the group, the other a notification of its own: neither the group's calls nor the integration's say which call they belong to. Called by an automation or script, the group keeps its own calls. |
| A user who may not control a notify entity calls `notify.send_message` on it | *Sent*, or *failed* with the error in an automation: Home Assistant refuses the call after it was announced. |
| `notify.notify` gets a `target` that names no phone | The phones its other targets name, each *failed* in an automation: Home Assistant stops at the target it does not know and raises one error for the whole call. |
| Two phones whose names give the same action (`Alex Phone` and `Alex-Phone`) | `notify.notify` reaches both, the journal lists the one the action belongs to. |
| A critical notification on iOS, then a newer one or `clear_notification` with its tag | *Replaced* or *withdrawn*, although iOS keeps a critical notification and clears only the latest of a tag. |
| The Companion app reports a failed push only in its log, which does not say which call it was, and the call it belongs to cannot be told from its run (it was dispatched after it ran) | The failure goes to the latest call to that phone in the 15 seconds before. With several calls to it in that time, a later one may get it, a `clear_notification` included, which then counts as not arrived there, while the notification whose push failed stays *sent*. |
| A button is tapped on an iPhone, and several notifications have one with the same `action` | The latest of them that reached the user is *answered*: iOS does not send back which one it was, see [Answers](#answers). |
| The phone removes a notification by itself: after its `timeout`, when it is tapped (unless `sticky`), snoozed or swiped away, or the app is removed | Its status stays as it was. |
| Another notify integration set up without a name provides `notify.notify` instead of the Companion app | That integration's action; only when the journal cannot tell which one provides it, the Companion app's phones. |
| A command to the Companion app with a value it does not accept, which the phone then shows as a notification | Nothing: commands are not recorded. |
| An action that does not exist, such as the action of a phone that was renamed | Nothing: Home Assistant rejects the call before it runs. |

## What it does not record

| Sent | Not recorded |
|------|--------------|
| Outside Home Assistant | Notifications sent outside Home Assistant, such as directly by an app or a cloud service. |
| Other ways of speaking | `media_player.play_media` with `announce`, `assist_satellite.start_conversation` and `ask_question`, the older `tts.*_say` actions, and spoken announcements without text (a sound only). |
| Commands to the Companion app | `clear_badge`, `request_location_update`, `remove_channel`, `update_widgets`, the `command_…` and `kiosk_…` commands and the like, and `clear_notification` with a tag (see [Tags](#tags)). A command to a group that also reaches another service is recorded, as that service gets it as text. |
| Telegram | Photos, videos and files without a caption, locations, stickers, media groups, and edits of messages already sent. |
| Before the setup | Anything beyond what the recorder still held then, and the bell's notifications from before. |

---

[← Automations](automations.md) · [Documentation](README.md) · [Privacy →](privacy.md)
