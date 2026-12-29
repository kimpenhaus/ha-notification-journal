# Panel

The sidebar panel in `frontend/`. What users see: [Using the panel](../using-the-panel.md).

## Build and serving

TypeScript with [Lit](https://lit.dev), bundled by esbuild into `custom_components/notification_journal/frontend/panel.js`, which is not committed. The integration serves it with `Cache-Control: no-cache`, so a new panel loads without a restart. It is registered with `frontend.async_register_built_in_panel`, because `panel_custom` cannot hide it from the sidebar.

It uses only the theme's CSS variables, the `hass` object and `ha-icon` with a fallback, so it does not break when other frontend components change.

## Texts

`frontend/src/translations/<language>.json`, gathered by `translations.mjs` as `translations:all`, so a new language needs no code. `localize.ts` falls back from `de-CH` to `de`, and to English for a missing text. The sidebar title is the integration's `config.step.user.title`.

## Behaviour worth knowing

- **Export** pages through `list`, 200 at a time, and builds the file in the browser (`export.ts`), so it needs no command and no large message. CSV uses semicolons where the user's number format has a decimal comma, a byte order mark, and an apostrophe before formula-like cells.
- **Subscription** resubscribes on its own after each reconnect, because the frontend's resubscribe loses one the server refuses while starting; it then reloads what it shows.
- **Hidden texts** are fields to click (`veil.ts`). Markdown is read with a placeholder for each, so it looks the same masked and shown; those of an address stand beside its link or picture. Shown texts are kept beside the masked record, by its identity (`_revealed`), so any change to the record hides them again.
- **Media** (`media.ts`) load only addresses `address.safeUrl` accepts; paths on Home Assistant are signed first (`auth/sign_path`), as the browser sends no login for images and videos. A video's first frame needs `#t=0.1` for Safari.

## Markdown

The panel shows Home Assistant's own notifications (`persistent_notification`) as Markdown, as Home Assistant does (`markdown.ts`).

- **Parser**: `marked` with Home Assistant's options (`gfm`, `breaks`). Only its lexer runs; Lit templates draw the tokens.
- **No HTML** from a notification reaches the page, so there is no sanitizer: a few tags (`STYLES`, `SECTION_TAG`) are drawn without their attributes, the others stay text.
- **Images** in a text are never signed, unlike media, as the text may come from outside. Those of Home Assistant that need a login are not loaded, also under another address such as its IP (`address.isPublic`), as it counts the request as a failed login.

## Send to

The dialog *Send to …* (`send.ts`) shows what `targets` lists by these rules. `tests/test_send.py` checks the server's (1–6, 11), `frontend/test/send.test.ts` the panel's.

1. Keys: `notify_action <service>`, `notify_entity <entity_id>`, `speak <entity_id>`, `announce <entity_id>`.
2. A phone's notify entity counts as its Companion app action (`send._entity_keys`).
3. A legacy group's member `action: x` is the action `x`; a member `send_message` is its entities; the Companion app's own action is the phones it reaches (`send._Keys.member`).
4. A notify group entity's members are entities.
5. The Companion app's own action (`broadcast`) has no members and no key; the panel hides it.
6. A member that is no target is left out; a group is never its own member.
7. Every target has its own section; a group lists its members below it, theirs below them, and a branch ends where a group repeats.
8. A row says what it receives where that differs from its section's.
9. The search shows a found target with the groups above it, a found group with all below it, and every chosen target.
10. A chosen group ticks and disables what it reaches (`_reached`); unchoosing it frees what no other chosen group reaches.
11. *Original* (`send._original`) starts from every channel the record reached, leaves out what a group among them reaches, and counts the Companion app's own action as the phones it reached, so a phone added since is not marked.

## Tests

Vitest in happy-dom (`frontend/test/`) covers the modules with logic: `address.ts`, `markdown.ts`, `media.ts`, `format.ts`, `localize.ts`, `export.ts`, `util.ts`, and parts of `panel.ts`, `record.ts` and `send.ts`. The rest is seen in the screenshots and tested on an installation before a release.

## Icon

`docs/icon.svg` is the source; `brand/` holds only what `hassfest` allows. Render the PNGs with:

```sh
magick -background none -density 192 docs/icon.svg -resize 256x256 custom_components/notification_journal/brand/icon.png
magick -background none -density 384 docs/icon.svg -resize 512x512 custom_components/notification_journal/brand/icon@2x.png
```

The sidebar icon is `notification_journal:bell-stack` from `frontend/src/iconset.ts`.

## Screenshots

Rendered from made-up data with a mock Home Assistant in headless Chromium (`scripts/screenshots/`); how to add one is in the skill `user-docs`. The clock is fixed to Saturday, 21 November 2026, 16:40 UTC. Each picture has a light and a dark file, and a new look gets a new name, as browsers cache the old one. A changed `social-preview-default-dark.png` is uploaded by hand under *Settings → General → Social preview*.

The camera snapshots are CC0 photos from Wikimedia Commons, cropped to 16:9 and given a camera overlay and a detection box with ImageMagick:

| File | Source |
|------|--------|
| `garden-fox.jpg` | [Red fox in yard, Charlton MA](https://commons.wikimedia.org/wiki/File:Red_fox_in_yard,_Charlton_MA_2025-12-26.jpg), Peter Cooper Jr. |
| `garden-hedgehog.jpg` | [Hedgehog on unkempt lawn](https://commons.wikimedia.org/wiki/File:Hedgehog_on_unkempt_lawn.jpg), Frogner Natur |
| `street-car.jpg` | [House in Wildwood New Jersey with car parked in front](https://commons.wikimedia.org/wiki/File:House_in_Wildwood_New_Jersey_with_car_parked_in_front.jpg), Tomwsulcer |

---

[← API](api.md) · [Development](../../DEVELOPMENT.md) · [CI and releases →](ci-and-releases.md)
