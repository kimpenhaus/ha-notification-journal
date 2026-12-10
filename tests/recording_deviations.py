"""What the journal does not meet yet of what notify calls record, by the decision on issue #230 that fixes it: the
examples of tests/test_recording_cases.py name it, and the combinations of tests/test_recording_combinations.py are
listed under it by the building blocks they contain (the parts of their name). The fix removes it."""

CLEAR_IN_MIXED_GROUP = (
    "issue #230, decision 28 (fix): clear_notification through a notify group is recorded only with what gets it as"
    " text"
)
TAG_PER_PHONE = (
    "issue #230, decision 29 (fix): a tag replaces and withdraws on each phone, the card is Mixed while another"
    " device still shows it; tests/home.py `ending` then shows a call that was replaced or withdrawn"
)
TAG_LAST = (
    "issue #230, decision 31 (fix): each phone shows what happened last: a tag replaces or withdraws every earlier"
    " notification the phone still shows, not one whose push failed there, not where the newer call failed, also"
    " through a skipped channel"
)

# The tag pairs whose first notification went to a group (its calls get marked) and shares a phone with the second
# call: Alex's phone with any skip, otherwise only Sam's phone, which counts when it is not skipped itself and the
# first notification is recorded with it; and those whose first push to Sam's phone failed and whose second call
# reaches both phones, so that it replaces the first on Alex's phone only.
_REACH_ALEX = ["notify.alarm", "notify.everyone", "notify.family", "notify.house", "notify.mobile_app_alex"]
_REACH_ALEX += ["notify.notify", "notify.staff"]
_REACH_SAM = ["notify.everyone", "notify.family", "notify.house", "notify.kids", "notify.mobile_app_sam"]
_REACH_SAM += ["notify.notify", "notify.notify to Sam"]
_GROUPS = {"notify.alarm", "notify.everyone", "notify.family", "notify.house", "notify.kids", "notify.notify"}
_GROUPS |= {"notify.notify to Sam", "notify.staff"}
_GROUPS_TO_BOTH = ["notify.everyone", "notify.family", "notify.notify"]
"""The groups that reach each phone once."""
_FAILED_FIRST = [
    (f"{first}, tag", then, "Sam's phone fails first")
    for first in _GROUPS_TO_BOTH
    for second in _GROUPS_TO_BOTH
    for then in (f"then {second}, tag", f"clear_notification via {second}")
]
_TAG_PER_PHONE = (
    [
        (f"{first}, tag", then)
        for first in _REACH_ALEX
        if first in _GROUPS
        for second in _REACH_ALEX
        for then in (f"then {second}, tag", f"clear_notification via {second}")
    ]
    + [
        (f"{first}, tag", then, skip)
        for skip in ("nothing skipped", "notify.kids skipped")
        for first in _REACH_SAM
        if first in _GROUPS and not (first == "notify.kids" and skip == "notify.kids skipped")
        for second in _REACH_SAM
        if not (first in _REACH_ALEX and second in _REACH_ALEX)
        for then in (f"then {second}, tag", f"clear_notification via {second}")
    ]
    + _FAILED_FIRST
)

DEVIATIONS: dict[str, list[tuple[str, ...]]] = {
    CLEAR_IN_MIXED_GROUP: [
        ("clear_notification via notify.staff",),
    ],
    TAG_PER_PHONE: _TAG_PER_PHONE,
    TAG_LAST: [
        *_FAILED_FIRST,
        ("Sam's phone fails then", "clear_notification via notify.everyone"),
        ("Sam's phone fails then", "clear_notification via notify.family"),
        ("Sam's phone fails then", "clear_notification via notify.kids"),
        ("Sam's phone fails then", "clear_notification via notify.mobile_app_sam"),
        ("Sam's phone fails then", "clear_notification via notify.notify"),
        ("Sam's phone fails then", "clear_notification via notify.notify to Sam"),
        # notify.everyone first: of the later calls to Sam's phone alone, only a new notification already passes.
        *[
            ("Sam's phone fails then", "notify.everyone, tag", then)
            for then in (
                "clear_notification via notify.mobile_app_sam",
                "clear_notification via notify.notify to Sam",
                "clear_notification via notify.kids",
                "then notify.notify, tag",
                "clear_notification via notify.notify",
                "then notify.family, tag",
                "clear_notification via notify.family",
                "then notify.everyone, tag",
                "clear_notification via notify.everyone",
            )
        ],
        ("Sam's phone fails then", "notify.kids, tag"),
        ("Sam's phone fails then", "notify.mobile_app_sam, tag"),
        ("Sam's phone fails then", "notify.notify to Sam, tag"),
        ("Sam's phone fails then", "then notify.everyone, tag"),
        ("Sam's phone fails then", "then notify.family, tag"),
        ("Sam's phone fails then", "then notify.notify, tag"),
        ("clear_notification via notify.kids", "notify.everyone, tag", "notify.kids skipped"),
        ("clear_notification via notify.kids", "notify.family, tag", "notify.kids skipped"),
        ("clear_notification via notify.kids", "notify.house, tag", "notify.kids skipped"),
        ("clear_notification via notify.kids", "notify.kids skipped", "notify.mobile_app_sam, tag"),
        ("clear_notification via notify.kids", "notify.kids skipped", "notify.notify to Sam, tag"),
        ("clear_notification via notify.kids", "notify.kids skipped", "notify.notify, tag"),
        ("notify.everyone, tag", "notify.kids skipped", "then notify.kids, tag"),
        ("notify.family, tag", "notify.kids skipped", "then notify.kids, tag"),
        ("notify.house, tag", "notify.kids skipped", "then notify.kids, tag"),
        ("notify.kids skipped", "notify.mobile_app_sam, tag", "then notify.kids, tag"),
        ("notify.kids skipped", "notify.notify to Sam, tag", "then notify.kids, tag"),
        ("notify.kids skipped", "notify.notify, tag", "then notify.kids, tag"),
    ],
}
