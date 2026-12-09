"""What the journal does not meet yet of what notify calls record, by the decision on issue #230 that fixes it: the
examples of tests/test_recording_cases.py name it, and the combinations of tests/test_recording_combinations.py are
listed under it by the building blocks they contain (the parts of their name). The fix removes it."""

EXCLUDE = "issue #230, decision 1 (fix): leave out what an exclude block excludes"
ALL = "issue #230, decision 2 (fix): entity_id all is every available notify entity"
NONE = "issue #230, decision 3 (fix): entity_id none is not recorded"
UNAVAILABLE = "issue #230, decision 4 (fix): leave out a target that is unavailable or does not exist"
OLD_GROUP = "issue #230, decision 5 (fix): an old-style group is the notify entities among its members"
TEXT_TARGET = "issue #230, decision 6 (fix): read entity_id as Home Assistant does: a text with commas, any case"
NOTIFY_IN_GROUP = "issue #230, decision 7 (fix): resolve notify.notify under a group into its phones"
SEND_MESSAGE_IN_GROUP = "issue #230, decision 8 (fix): a group member send_message is a call of the group"
TAG_FROM_GROUP = "issue #230, decision 11 (fix): a tag a group adds for a member counts"
MEMBER_ERROR = "issue #230, decision 14 (fix): read what a notify group logs for a member that failed"
CLEAR_IN_MIXED_GROUP = (
    "issue #230, decision 28 (fix): clear_notification through a notify group is recorded only with what gets it as"
    " text"
)
TAG_PER_PHONE = (
    "issue #230, decision 29 (fix): a tag replaces and withdraws on each phone, the card keeps its status while one"
    " still shows it; tests/home.py `ending` then shows a call that was replaced or withdrawn"
)

# The tag pairs whose first notification went to a group (its calls get marked) and shares a phone with the second
# call: Alex's phone with either skip, otherwise only Sam's phone, which counts only when nothing is skipped.
_REACH_ALEX = ["notify.alarm", "notify.everyone", "notify.family", "notify.house", "notify.mobile_app_alex"]
_REACH_ALEX += ["notify.notify", "notify.staff"]
_REACH_SAM = ["notify.everyone", "notify.family", "notify.house", "notify.kids", "notify.mobile_app_sam"]
_REACH_SAM += ["notify.notify", "notify.notify to Sam"]
_GROUPS = {"notify.alarm", "notify.everyone", "notify.family", "notify.house", "notify.kids", "notify.notify"}
_GROUPS |= {"notify.notify to Sam", "notify.staff"}
_TAG_PER_PHONE = [
    (f"{first}, tag", then)
    for first in _REACH_ALEX
    if first in _GROUPS
    for second in _REACH_ALEX
    for then in (f"then {second}, tag", f"clear_notification via {second}")
] + [
    (f"{first}, tag", then, "nothing skipped")
    for first in _REACH_SAM
    if first in _GROUPS
    for second in _REACH_SAM
    if not (first in _REACH_ALEX and second in _REACH_ALEX)
    for then in (f"then {second}, tag", f"clear_notification via {second}")
]

DEVIATIONS: dict[str, list[tuple[str, ...]]] = {
    EXCLUDE: [
        ("send_message to the area Downstairs, exclude notify.tv",),
    ],
    ALL: [
        ("send_message to all",),
        ("send_message to all, exclude the label Screens",),
    ],
    NONE: [
        ("send_message to none",),
    ],
    UNAVAILABLE: [
        ("notify.tv unavailable", "send_message to 'notify.kitchen_display, NOTIFY.TV'"),
        ("notify.tv unavailable", "send_message to all"),
        ("notify.tv unavailable", "send_message to all, exclude the label Screens"),
        ("notify.tv unavailable", "send_message to group.screens"),
        ("notify.tv unavailable", "send_message to none"),
        ("notify.tv unavailable", "send_message to notify.displays and notify.tv"),
        ("notify.tv unavailable", "send_message to notify.everywhere"),
        ("notify.tv unavailable", "send_message to notify.kitchen_display and notify.missing"),
        ("notify.tv unavailable", "send_message to notify.kitchen_display and notify.tv"),
        ("notify.tv unavailable", "send_message to notify.tv"),
        ("notify.tv unavailable", "send_message to the area Downstairs"),
        ("notify.tv unavailable", "send_message to the area Downstairs and notify.displays"),
        ("notify.tv unavailable", "send_message to the area Downstairs, exclude notify.tv"),
        ("notify.tv unavailable", "send_message to the device TV set"),
        ("notify.tv unavailable", "send_message to the floor Ground floor"),
        ("notify.tv unavailable", "send_message to the label Screens"),
        ("send_message to notify.kitchen_display and notify.missing",),
    ],
    OLD_GROUP: [
        ("send_message to group.screens",),
    ],
    TEXT_TARGET: [
        ("send_message to 'notify.kitchen_display, NOTIFY.TV'",),
    ],
    NOTIFY_IN_GROUP: [
        ("clear_notification via notify.everyone",),
        ("notify.everyone", "Alex's phone skipped"),
        ("notify.everyone", "Sam's phone skipped"),
        ("notify.everyone", "both displays skipped"),
        ("notify.everyone", "both phones skipped"),
        ("notify.everyone", "nothing skipped"),
        ("notify.everyone", "notify.displays skipped"),
        ("notify.everyone", "notify.everywhere skipped"),
        ("notify.everyone", "notify.family skipped"),
        ("notify.everyone", "notify.kids skipped"),
        ("notify.everyone", "notify.tv skipped"),
        ("notify.everyone", "the hall display skipped"),
        ("notify.everyone", "the pager skipped"),
        ("notify.everyone, tag",),
        ("then notify.everyone, tag",),
    ],
    SEND_MESSAGE_IN_GROUP: [
        ("notify.lounge",),
    ],
    TAG_FROM_GROUP: [
        ("clear_notification via notify.alarm",),
        ("notify.alarm, tag", "clear_notification via notify.alarm"),
        ("notify.alarm, tag", "clear_notification via notify.everyone"),
        ("notify.alarm, tag", "clear_notification via notify.family"),
        ("notify.alarm, tag", "clear_notification via notify.house"),
        ("notify.alarm, tag", "clear_notification via notify.mobile_app_alex"),
        ("notify.alarm, tag", "clear_notification via notify.notify"),
        ("notify.alarm, tag", "clear_notification via notify.staff"),
        ("notify.alarm, tag", "then notify.alarm, tag"),
        ("notify.alarm, tag", "then notify.everyone, tag"),
        ("notify.alarm, tag", "then notify.family, tag"),
        ("notify.alarm, tag", "then notify.house, tag"),
        ("notify.alarm, tag", "then notify.mobile_app_alex, tag"),
        ("notify.alarm, tag", "then notify.notify, tag"),
        ("notify.alarm, tag", "then notify.staff, tag"),
        ("notify.everyone, tag", "then notify.alarm, tag"),
        ("notify.family, tag", "then notify.alarm, tag", "Sam's phone skipped"),
        ("notify.house, tag", "then notify.alarm, tag", "Sam's phone skipped"),
        ("notify.mobile_app_alex, tag", "then notify.alarm, tag"),
        ("notify.notify, tag", "then notify.alarm, tag", "Sam's phone skipped"),
        ("notify.staff, tag", "then notify.alarm, tag"),
    ],
    MEMBER_ERROR: [
        ("notify.staff", "the pager fails"),
    ],
    CLEAR_IN_MIXED_GROUP: [
        ("clear_notification via notify.staff",),
    ],
    TAG_PER_PHONE: _TAG_PER_PHONE,
}
