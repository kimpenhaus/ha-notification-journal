# Recording cases

What the journal records for each kind of notify call. `tests/test_recording_cases.py` runs every row of the tables below and fails when the journal records something else, when a row has no case there or a case no row. The tables are the agreed behaviour: a row changes only for a reason the maintainer decided, in the same pull request as the code and named in its description, so a rule cannot change unnoticed or for one kind of call while it stays for another.

## The setup

Every case starts from the same made-up home:

- Anna and Ben, each with a person and a phone with the Companion app: the actions `notify.mobile_app_anna` and `notify.mobile_app_ben`, and the app's own `notify.notify`, which reaches both phones.
- Legacy notify groups: `family` (both phones), `kids` (Ben's phone), `house` (`family` and `kids`, so it reaches Ben's phone twice) and `everyone` (`notify.notify`).
- Notify entities `notify.kitchen_display`, `notify.hall_display` and `notify.tv`, and the group entity `notify.displays` over the two displays, which calls `notify.send_message` for its members in its own context. The test fires these calls as events instead of setting up Home Assistant's notify group entity, so the entities cannot fail here; their failures are tested in `tests/test_traces.py`.

Each row gives the records the call leaves, oldest first and separated by a slash in each column: their number, their status (`Status` in `models.py`), their channel, their `group`, their member calls (*failed* or *unconfirmed* behind a call with that error) and their recipients. Member calls and recipients are listed in alphabetical order; – stands for none.

## Calls

| Case | Call | Records | Status | Channel | group | Member calls | Recipients |
|------|------|---------|--------|---------|-------|--------------|------------|
| N1 | `notify.mobile_app_anna` | 1 | sent | notify.mobile_app_anna | – | – | person.anna |
| N2 | `notify.send_message` to `notify.tv` | 1 | sent | notify.tv | – | – | notify.tv |
| N3 | `notify.send_message` to `notify.kitchen_display` and `notify.tv` | 1 | sent | notify.kitchen_display, notify.tv | – | – | notify.kitchen_display, notify.tv |
| N4 | `notify.family` | 1 | sent | notify.family | notify.family | notify.mobile_app_anna, notify.mobile_app_ben | person.anna, person.ben |
| N5 | `notify.house`: a nested group that reaches Ben's phone twice | 1 | sent | notify.house | notify.house | notify.family, notify.kids, notify.mobile_app_anna, notify.mobile_app_ben, notify.mobile_app_ben | person.anna, person.ben |
| N6 | `notify.send_message` to the group entity `notify.displays` | 1 | sent | notify.displays | notify.displays | notify.hall_display, notify.kitchen_display | notify.hall_display, notify.kitchen_display |
| N7 | `notify.send_message` to `notify.displays` and `notify.tv` | 1 | sent | notify.displays, notify.tv | – | – | notify.hall_display, notify.kitchen_display, notify.tv |
| N8 | `notify.notify` | 1 | sent | notify.notify | notify.notify | notify.mobile_app_anna, notify.mobile_app_ben | person.anna, person.ben |
| N9 | `notify.notify` with `target` Ben's phone | 1 | sent | notify.notify | notify.notify | notify.mobile_app_ben | person.ben |
| N10 | `notify.everyone`: a group with `notify.notify` as its member | 1 | sent | notify.everyone | notify.everyone | notify.notify | notify.notify |
| N11 | `notify.family`, then `notify.mobile_app_anna` with the same text | 2 | sent / sent | notify.family / notify.mobile_app_anna | notify.family / – | notify.mobile_app_anna, notify.mobile_app_ben / – | person.anna, person.ben / person.anna |

## Excluded actions and entities

| Case | Call, and what is excluded | Records | Status | Channel | group | Member calls | Recipients |
|------|----------------------------|---------|--------|---------|-------|--------------|------------|
| X1 | `notify.family`, Ben's phone excluded | 1 | sent | notify.family | notify.family | notify.mobile_app_anna | person.anna |
| X2 | `notify.family`, both phones excluded | 0 | – | – | – | – | – |
| X3 | `notify.family`, the group excluded | 0 | – | – | – | – | – |
| X4 | `notify.notify`, Ben's phone excluded | 1 | sent | notify.notify | notify.notify | notify.mobile_app_anna | person.anna |
| X5 | `notify.notify`, both phones excluded | 0 | – | – | – | – | – |
| X6 | `notify.send_message` to `notify.displays`, `notify.hall_display` excluded | 1 | sent | notify.displays | notify.displays | notify.kitchen_display | notify.kitchen_display |
| X7 | `notify.send_message` to `notify.kitchen_display` and `notify.tv`, `notify.tv` excluded | 1 | sent | notify.kitchen_display, notify.tv | – | – | notify.kitchen_display |
| X8 | `notify.house`, the inner group `notify.kids` excluded | 1 | sent | notify.house | notify.house | notify.family, notify.mobile_app_anna, notify.mobile_app_ben | person.anna, person.ben |
| X9 | `notify.house`, Ben's phone excluded, so `notify.kids` reaches no one recorded | 1 | sent | notify.house | notify.house | notify.family, notify.mobile_app_anna | person.anna |
| X10 | `notify.notify`, `notify.notify` excluded | 0 | – | – | – | – | – |
| X11 | `notify.send_message` to `notify.displays`, both displays excluded | 0 | – | – | – | – | – |
| X12 | `notify.send_message` to `notify.displays` and `notify.tv`, `notify.hall_display` excluded | 1 | sent | notify.displays, notify.tv | – | – | notify.kitchen_display, notify.tv |

## Failures

The Companion app logs an error or a timeout for the phone it could not reach.

| Case | Call, and what fails | Records | Status | Channel | group | Member calls | Recipients |
|------|----------------------|---------|--------|---------|-------|--------------|------------|
| F1 | `notify.mobile_app_ben`, an error | 1 | failed | notify.mobile_app_ben | – | – | person.ben |
| F2 | `notify.family`, an error for Ben's phone | 1 | partial | notify.family | notify.family | notify.mobile_app_anna, notify.mobile_app_ben (failed) | person.anna, person.ben |
| F3 | `notify.family`, an error for both phones | 1 | failed | notify.family | notify.family | notify.mobile_app_anna (failed), notify.mobile_app_ben (failed) | person.anna, person.ben |
| F4 | `notify.notify`, an error for Ben's phone | 1 | partial | notify.notify | notify.notify | notify.mobile_app_anna, notify.mobile_app_ben (failed) | person.anna, person.ben |
| F5 | `notify.family`, a timeout for Ben's phone | 1 | unconfirmed | notify.family | notify.family | notify.mobile_app_anna, notify.mobile_app_ben (unconfirmed) | person.anna, person.ben |
| F6 | `notify.family`, an error for Anna's phone and a timeout for Ben's | 1 | partial | notify.family | notify.family | notify.mobile_app_anna (failed), notify.mobile_app_ben (unconfirmed) | person.anna, person.ben |

## Tags

Every call carries the Companion app's tag `door`.

| Case | Calls | Records | Status | Channel | group | Member calls | Recipients |
|------|-------|---------|--------|---------|-------|--------------|------------|
| T1 | `notify.family`, then `notify.mobile_app_anna` | 2 | sent / sent | notify.family / notify.mobile_app_anna | notify.family / – | notify.mobile_app_anna, notify.mobile_app_ben / – | person.anna, person.ben / person.anna |
| T2 | `notify.family` twice | 2 | replaced / sent | notify.family / notify.family | notify.family / notify.family | notify.mobile_app_anna, notify.mobile_app_ben / notify.mobile_app_anna, notify.mobile_app_ben | person.anna, person.ben / person.anna, person.ben |
| T3 | `notify.notify`, then `notify.family` | 2 | replaced / sent | notify.notify / notify.family | notify.notify / notify.family | notify.mobile_app_anna, notify.mobile_app_ben / notify.mobile_app_anna, notify.mobile_app_ben | person.anna, person.ben / person.anna, person.ben |
| T4 | `notify.family`, then `clear_notification` through `notify.notify` | 1 | withdrawn | notify.family | notify.family | notify.mobile_app_anna, notify.mobile_app_ben | person.anna, person.ben |
| T5 | `clear_notification` through `notify.family`, nothing sent before | 0 | – | – | – | – | – |
