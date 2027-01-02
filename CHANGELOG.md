# Changelog

## [0.11.0](https://github.com/kimpenhaus/ha-notification-journal/compare/v0.10.0...v0.11.0) (2027-01-02)


### New

* **diagnostics:** add download and repair messages ([#409](https://github.com/kimpenhaus/ha-notification-journal/issues/409)) ([ec8d3f3](https://github.com/kimpenhaus/ha-notification-journal/commit/ec8d3f3ed93d5c3cda6b88f0ae3119b624f54520))
* **store:** keep what a damaged journal still holds ([#407](https://github.com/kimpenhaus/ha-notification-journal/issues/407)) ([6325caa](https://github.com/kimpenhaus/ha-notification-journal/commit/6325caa53540fd88e09ce91d4d72c1ad0be73785))
* **store:** rebuild a journal with a damaged index ([#406](https://github.com/kimpenhaus/ha-notification-journal/issues/406)) ([ac78dd2](https://github.com/kimpenhaus/ha-notification-journal/commit/ac78dd2cd0a9261f1ec00146103c27ec3353e53f))
* **store:** recover from a damaged database ([#403](https://github.com/kimpenhaus/ha-notification-journal/issues/403)) ([a92dc1e](https://github.com/kimpenhaus/ha-notification-journal/commit/a92dc1ecb3cd98bb75e8f35f32347f250e8c3ad2))


### Fixed

* **deps:** update dependency marked to v18.4.5 ([#394](https://github.com/kimpenhaus/ha-notification-journal/issues/394)) ([eda983f](https://github.com/kimpenhaus/ha-notification-journal/commit/eda983f6ad28552aac3ab07c526bb482ad09c4a6))
* **store:** rebuild more of a damaged journal ([#408](https://github.com/kimpenhaus/ha-notification-journal/issues/408)) ([0e7ffcc](https://github.com/kimpenhaus/ha-notification-journal/commit/0e7ffcc2762e43a0e19c395ce37666bae736ca67))

## [0.10.0](https://github.com/kimpenhaus/ha-notification-journal/compare/v0.9.1...v0.10.0) (2026-12-29)


### New

* **automations:** fire answered and unconfirmed ([#376](https://github.com/kimpenhaus/ha-notification-journal/issues/376)) ([a93a5a5](https://github.com/kimpenhaus/ha-notification-journal/commit/a93a5a56ff66e1b6c2e7c1f4e24f9f354ecd32ff))
* **panel:** hide secrets until clicked ([#379](https://github.com/kimpenhaus/ha-notification-journal/issues/379)) ([08fde7b](https://github.com/kimpenhaus/ha-notification-journal/commit/08fde7b09ddc38e17ebec3af0a947c0d6820f079))
* **panel:** show bell notifications as Markdown ([#371](https://github.com/kimpenhaus/ha-notification-journal/issues/371)) ([e771028](https://github.com/kimpenhaus/ha-notification-journal/commit/e771028333874501cc8e36618e4bcd69738d33db))
* **sources:** match answers by text and tag ([#375](https://github.com/kimpenhaus/ha-notification-journal/issues/375)) ([fff45dd](https://github.com/kimpenhaus/ha-notification-journal/commit/fff45dd39da245fa206ec76ab07bb382c4df7239))


### Fixed

* **panel:** open links with hidden addresses ([#382](https://github.com/kimpenhaus/ha-notification-journal/issues/382)) ([3cdb95e](https://github.com/kimpenhaus/ha-notification-journal/commit/3cdb95ee34c07a8376301d6ee40a644754b6cb25))

## [0.9.1](https://github.com/kimpenhaus/ha-notification-journal/compare/v0.9.0...v0.9.1) (2026-12-25)


### Documentation

* **i18n:** list the languages it speaks ([#355](https://github.com/kimpenhaus/ha-notification-journal/issues/355)) ([1266f34](https://github.com/kimpenhaus/ha-notification-journal/commit/1266f34f34aacef26c1983f0d2b3e11e3a927616))

## [0.9.0](https://github.com/kimpenhaus/ha-notification-journal/compare/v0.8.0...v0.9.0) (2026-12-24)


### New

* **i18n:** add 7 languages ([#219](https://github.com/kimpenhaus/ha-notification-journal/issues/219)) ([a3c4d53](https://github.com/kimpenhaus/ha-notification-journal/commit/a3c4d53b16fa1c3677c78fe065c0914153241792))

## [0.8.0](https://github.com/kimpenhaus/ha-notification-journal/compare/v0.7.0...v0.8.0) (2026-12-18)


### ⚠ BREAKING CHANGES

* **store:** rename partly failed to mixed ([#256](https://github.com/kimpenhaus/ha-notification-journal/issues/256))

### New

* **deps:** require home assistant 2026.12 ([#253](https://github.com/kimpenhaus/ha-notification-journal/issues/253)) ([5e7c736](https://github.com/kimpenhaus/ha-notification-journal/commit/5e7c7369c40c21bc2f55548653b9751ee0ed6a9e))
* **failures:** mark timed-out pushes unconfirmed ([#201](https://github.com/kimpenhaus/ha-notification-journal/issues/201)) ([214a181](https://github.com/kimpenhaus/ha-notification-journal/commit/214a181c73c165015074caf9051fcc8ce284f3b0))
* **i18n:** add Italian ([ab1a9b4](https://github.com/kimpenhaus/ha-notification-journal/commit/ab1a9b46c69fa5cfa2afbd5e6d65b3e3c671ffe6))
* **panel:** show device states and link tags ([#267](https://github.com/kimpenhaus/ha-notification-journal/issues/267)) ([c7fe264](https://github.com/kimpenhaus/ha-notification-journal/commit/c7fe264bb89a2796bbbad9eaf8252d3c9be0ab6e)), refs [#246](https://github.com/kimpenhaus/ha-notification-journal/issues/246) [#207](https://github.com/kimpenhaus/ha-notification-journal/issues/207) [#247](https://github.com/kimpenhaus/ha-notification-journal/issues/247)
* **panel:** show each status as an icon ([#257](https://github.com/kimpenhaus/ha-notification-journal/issues/257)) ([627bf8a](https://github.com/kimpenhaus/ha-notification-journal/commit/627bf8a6f3d92b5ee05be8c22ea708502d829bf5))
* **store:** rename partly failed to mixed ([#256](https://github.com/kimpenhaus/ha-notification-journal/issues/256)) ([b0f8122](https://github.com/kimpenhaus/ha-notification-journal/commit/b0f8122fd35d1fba4514e5b12deff4b61518b362))


### Fixed

* **failures:** never raise into a notify call ([#298](https://github.com/kimpenhaus/ha-notification-journal/issues/298)) ([0f273a1](https://github.com/kimpenhaus/ha-notification-journal/commit/0f273a13a9abb03420d4be9bc4be3bfa69648ce3))
* **origin:** credit the automation that sent it ([#172](https://github.com/kimpenhaus/ha-notification-journal/issues/172)) ([d35ef9d](https://github.com/kimpenhaus/ha-notification-journal/commit/d35ef9d7169a9285ee25a0c12f4e2b22a8898807))
* **origin:** name automations without an id ([#270](https://github.com/kimpenhaus/ha-notification-journal/issues/270)) ([fc2f8eb](https://github.com/kimpenhaus/ha-notification-journal/commit/fc2f8ebdd8f3629fa3ae04e9c57307c8d270553c))
* **panel:** follow an archive in every window ([#301](https://github.com/kimpenhaus/ha-notification-journal/issues/301)) ([e074b76](https://github.com/kimpenhaus/ha-notification-journal/commit/e074b7686db48d3c9ea46f6b37d193c2bdb8c330))
* **panel:** hide phone webhook IDs from users ([#251](https://github.com/kimpenhaus/ha-notification-journal/issues/251)) ([9efb7d4](https://github.com/kimpenhaus/ha-notification-journal/commit/9efb7d47f6443739b0f17467c75d95faa22f159a))
* **panel:** list a group's recipients under it ([#305](https://github.com/kimpenhaus/ha-notification-journal/issues/305)) ([fa9c1fe](https://github.com/kimpenhaus/ha-notification-journal/commit/fa9c1fe152c08bbd998ef919089965a8349915b5))
* **panel:** say once what ended a tagged card ([#295](https://github.com/kimpenhaus/ha-notification-journal/issues/295)) ([a2a158a](https://github.com/kimpenhaus/ha-notification-journal/commit/a2a158a803e38c4f9e1a0684f58cdd268e9f2ca0))
* **panel:** stop reloading a day counted wrong ([#294](https://github.com/kimpenhaus/ha-notification-journal/issues/294)) ([f82ac95](https://github.com/kimpenhaus/ha-notification-journal/commit/f82ac95c100c29b21948c2c9cc7ff21d491017c4))
* **sources:** act on each phone a tag reaches ([#264](https://github.com/kimpenhaus/ha-notification-journal/issues/264)) ([8cbeae5](https://github.com/kimpenhaus/ha-notification-journal/commit/8cbeae55b4182960d316d34fee728833ef723b11))
* **sources:** fail named entities that are absent ([#261](https://github.com/kimpenhaus/ha-notification-journal/issues/261)) ([41095a3](https://github.com/kimpenhaus/ha-notification-journal/commit/41095a386e5601ef26b021dcd4b5c7209e346836))
* **sources:** leave out only excluded targets ([#226](https://github.com/kimpenhaus/ha-notification-journal/issues/226)) ([89846ff](https://github.com/kimpenhaus/ha-notification-journal/commit/89846ffaf0bbf78d56bd5959d7b2a77851530fba))
* **sources:** match calls that arrive after they ran ([#184](https://github.com/kimpenhaus/ha-notification-journal/issues/184)) ([023dc44](https://github.com/kimpenhaus/ha-notification-journal/commit/023dc44d6e8e4c556d907533fa1ac79c76a727dc))
* **sources:** match each group member call once ([#222](https://github.com/kimpenhaus/ha-notification-journal/issues/222)) ([072556c](https://github.com/kimpenhaus/ha-notification-journal/commit/072556c05b676903ae4814b7fc24ddd0602c1cf3)), refs [#204](https://github.com/kimpenhaus/ha-notification-journal/issues/204)
* **sources:** read targets as home assistant does ([#260](https://github.com/kimpenhaus/ha-notification-journal/issues/260)) ([94cdb11](https://github.com/kimpenhaus/ha-notification-journal/commit/94cdb11569ac74e72c6accbe176415d23f743b5e))
* **sources:** record every call a notify group makes ([#262](https://github.com/kimpenhaus/ha-notification-journal/issues/262)) ([026e9b2](https://github.com/kimpenhaus/ha-notification-journal/commit/026e9b2b1e571ecf2ebf008497a156997e3f5493))
* **sources:** record notify.notify for every phone ([#220](https://github.com/kimpenhaus/ha-notification-journal/issues/220)) ([874b36e](https://github.com/kimpenhaus/ha-notification-journal/commit/874b36e89085f8fd6ddbe9314c3aa9fd95a23d31)), refs [#203](https://github.com/kimpenhaus/ha-notification-journal/issues/203)
* **sources:** skip single speakers and chats ([#309](https://github.com/kimpenhaus/ha-notification-journal/issues/309)) ([e95c694](https://github.com/kimpenhaus/ha-notification-journal/commit/e95c69415cbad5a495f130fe625463c213d82193))
* **statistics:** say they count per quarter hour ([#300](https://github.com/kimpenhaus/ha-notification-journal/issues/300)) ([1e351b8](https://github.com/kimpenhaus/ha-notification-journal/commit/1e351b89d6fddb6089b8cd23c2ff0cf4bf70d271))
* **store:** give each device its own state ([#258](https://github.com/kimpenhaus/ha-notification-journal/issues/258)) ([856072d](https://github.com/kimpenhaus/ha-notification-journal/commit/856072d03d8ed0eda1f57ecdfe6e704af78a0d2d))
* **store:** harden the pause during a backup ([#277](https://github.com/kimpenhaus/ha-notification-journal/issues/277)) ([054a773](https://github.com/kimpenhaus/ha-notification-journal/commit/054a773d308960f41af473570c0660bbe1ee55ff))
* **store:** hide who ended a user's notification ([#297](https://github.com/kimpenhaus/ha-notification-journal/issues/297)) ([264ad6f](https://github.com/kimpenhaus/ha-notification-journal/commit/264ad6f99c562d9e3d7e573092c74180e93451e2))
* **store:** keep what a later tag call ended ([#274](https://github.com/kimpenhaus/ha-notification-journal/issues/274)) ([a836ab5](https://github.com/kimpenhaus/ha-notification-journal/commit/a836ab5e88b38e72f6a0aff8bf71cfcd71ac5600))
* **store:** name origins as the user sees them ([#289](https://github.com/kimpenhaus/ha-notification-journal/issues/289)) ([acc1eac](https://github.com/kimpenhaus/ha-notification-journal/commit/acc1eac31b3faece89dfdd5d0bb7a644b873e7bb))
* **store:** read during a backup ([#276](https://github.com/kimpenhaus/ha-notification-journal/issues/276)) ([494816b](https://github.com/kimpenhaus/ha-notification-journal/commit/494816b927d5f10e6d6fca362b6bed0085e0cdaf))

## [0.7.0](https://github.com/kimpenhaus/ha-notification-journal/compare/v0.6.0...v0.7.0) (2026-11-29)


### New

* **i18n:** welcome translations into any language ([#166](https://github.com/kimpenhaus/ha-notification-journal/issues/166)) ([d50d61f](https://github.com/kimpenhaus/ha-notification-journal/commit/d50d61fe95100d1607bf0f6612209fcdf68c3d31))
* **panel:** ask once before sending again ([#164](https://github.com/kimpenhaus/ha-notification-journal/issues/164)) ([2bd9bf2](https://github.com/kimpenhaus/ha-notification-journal/commit/2bd9bf211b08113350e0865a416f86cec997819a))
* **panel:** frame title and text on each card ([#168](https://github.com/kimpenhaus/ha-notification-journal/issues/168)) ([62dc3ba](https://github.com/kimpenhaus/ha-notification-journal/commit/62dc3baceff6ce8846d10e946d7482812f02bf6a))
* **panel:** gather actions in a toolbar menu ([#157](https://github.com/kimpenhaus/ha-notification-journal/issues/157)) ([a803f4e](https://github.com/kimpenhaus/ha-notification-journal/commit/a803f4eea655c2c983a5f0e0869369f0a99e276b))
* **panel:** open the docs from the menu ([#162](https://github.com/kimpenhaus/ha-notification-journal/issues/162)) ([a5da8f6](https://github.com/kimpenhaus/ha-notification-journal/commit/a5da8f666afee39896398e782948634fabcfbb2d))
* **panel:** put the message first on each card ([#155](https://github.com/kimpenhaus/ha-notification-journal/issues/155)) ([54b6c5d](https://github.com/kimpenhaus/ha-notification-journal/commit/54b6c5d84b70734d319db5793ee88f12620187cd))
* **panel:** rework the send to dialog ([#159](https://github.com/kimpenhaus/ha-notification-journal/issues/159)) ([8730f47](https://github.com/kimpenhaus/ha-notification-journal/commit/8730f4727d7541ea9447280511c541877d4945a0))
* **panel:** select a whole day at once ([#160](https://github.com/kimpenhaus/ha-notification-journal/issues/160)) ([6ddf58e](https://github.com/kimpenhaus/ha-notification-journal/commit/6ddf58e959990ce96bb858efb782510eb6483de3))
* **panel:** send again with one button per card ([#158](https://github.com/kimpenhaus/ha-notification-journal/issues/158)) ([c6bdf7e](https://github.com/kimpenhaus/ha-notification-journal/commit/c6bdf7e22d9df4b68efd16cecfc725c5a63dbc65))
* **panel:** set the message apart on each card ([#167](https://github.com/kimpenhaus/ha-notification-journal/issues/167)) ([3eff27c](https://github.com/kimpenhaus/ha-notification-journal/commit/3eff27c2eea21de35dba8c486af07d3412e55c1d))
* **statistics:** lead with the period ([#161](https://github.com/kimpenhaus/ha-notification-journal/issues/161)) ([f0c161a](https://github.com/kimpenhaus/ha-notification-journal/commit/f0c161adb1730d0fee0d950e6a884cd13d894fca))

## [0.6.0](https://github.com/kimpenhaus/ha-notification-journal/compare/v0.5.0...v0.6.0) (2026-11-21)


### New

* **panel:** export the journal as csv or json ([#125](https://github.com/kimpenhaus/ha-notification-journal/issues/125)) ([e51fc68](https://github.com/kimpenhaus/ha-notification-journal/commit/e51fc68262bba46a9e5853a70c93b899c15faec6))
* **panel:** send any notification to any target ([#129](https://github.com/kimpenhaus/ha-notification-journal/issues/129)) ([5fbef9c](https://github.com/kimpenhaus/ha-notification-journal/commit/5fbef9c5ed32ee32e245dacdc8e3ad5271bec7f0))


### Fixed

* **panel:** list each phone once in send to ([#130](https://github.com/kimpenhaus/ha-notification-journal/issues/130)) ([b496fb0](https://github.com/kimpenhaus/ha-notification-journal/commit/b496fb09ab4f1e29fa4600e85cdc4e55d96b8afe))
* **panel:** separate csv as the number format expects ([#128](https://github.com/kimpenhaus/ha-notification-journal/issues/128)) ([92199ad](https://github.com/kimpenhaus/ha-notification-journal/commit/92199ad16b554a365571f7001dd07984cbbbebce))

## [0.5.0](https://github.com/kimpenhaus/ha-notification-journal/compare/v0.4.0...v0.5.0) (2026-11-21)


### New

* **automations:** add events, query and sensors ([#112](https://github.com/kimpenhaus/ha-notification-journal/issues/112)) ([0da7d53](https://github.com/kimpenhaus/ha-notification-journal/commit/0da7d534c562867d2457264cd790d4a527e07608))
* **sources:** mark notifications replaced by tag ([#107](https://github.com/kimpenhaus/ha-notification-journal/issues/107)) ([6d33a15](https://github.com/kimpenhaus/ha-notification-journal/commit/6d33a155ef084506bcf2b90dfd3635a2c61a0eb5))
* **sources:** skip commands to the companion app ([#109](https://github.com/kimpenhaus/ha-notification-journal/issues/109)) ([3a15f47](https://github.com/kimpenhaus/ha-notification-journal/commit/3a15f4714b8939dafb04c376a745fc85fbaf7d17))


### Fixed

* **store:** report live changes during an import ([#115](https://github.com/kimpenhaus/ha-notification-journal/issues/115)) ([def0890](https://github.com/kimpenhaus/ha-notification-journal/commit/def08906549b42665278bfb34f5b852b42a29d5e))

## [0.4.0](https://github.com/kimpenhaus/ha-notification-journal/compare/v0.3.1...v0.4.0) (2026-11-19)


### Features

* **failures:** read raised errors from traces ([#87](https://github.com/kimpenhaus/ha-notification-journal/issues/87)) ([ec05fa4](https://github.com/kimpenhaus/ha-notification-journal/commit/ec05fa4a4550d63ed63642f7133ddefd6b19da31))
* record notifications that failed to send ([#86](https://github.com/kimpenhaus/ha-notification-journal/issues/86)) ([ff1c2df](https://github.com/kimpenhaus/ha-notification-journal/commit/ff1c2dfa4d8408117c74e54c993886ca5f20d10b))
* send a failed notification again ([#90](https://github.com/kimpenhaus/ha-notification-journal/issues/90)) ([2af0470](https://github.com/kimpenhaus/ha-notification-journal/commit/2af0470ba0515c7aac434b265579fec48044629c))
* **statistics:** count and show failed ones ([#88](https://github.com/kimpenhaus/ha-notification-journal/issues/88)) ([0a24c29](https://github.com/kimpenhaus/ha-notification-journal/commit/0a24c29449418c75287426ef7146149c4e38a59a))


### Bug Fixes

* **panel:** catch up after the connection returns ([#93](https://github.com/kimpenhaus/ha-notification-journal/issues/93)) ([a65c843](https://github.com/kimpenhaus/ha-notification-journal/commit/a65c8432561e944d07ef0bb9b7574aeca8b3c4a4))
* **tests:** wait for the notify group before calling it ([#81](https://github.com/kimpenhaus/ha-notification-journal/issues/81)) ([139fc6c](https://github.com/kimpenhaus/ha-notification-journal/commit/139fc6cf8710180d47c7076c61deee1588b8c668))

## [0.3.1](https://github.com/kimpenhaus/ha-notification-journal/compare/v0.3.0...v0.3.1) (2026-11-17)


### Miscellaneous Chores

* release 0.3.1 ([#76](https://github.com/kimpenhaus/ha-notification-journal/issues/76)) ([53e665a](https://github.com/kimpenhaus/ha-notification-journal/commit/53e665a3c2fca2073d11849437eff4515db70ce6))

## [0.3.0](https://github.com/kimpenhaus/ha-notification-journal/compare/v0.2.0...v0.3.0) (2026-11-16)


### Features

* list every day of the timeline, load a day when it opens ([#66](https://github.com/kimpenhaus/ha-notification-journal/issues/66)) ([1383f2f](https://github.com/kimpenhaus/ha-notification-journal/commit/1383f2fa5363d3d5dd579a2c9f5b455f0d9f5513))
* open an image in an overlay ([#64](https://github.com/kimpenhaus/ha-notification-journal/issues/64)) ([208887b](https://github.com/kimpenhaus/ha-notification-journal/commit/208887b94d002194d2aabd5f2a35af3628c80f25))
* open the timeline with only the newest day expanded ([#62](https://github.com/kimpenhaus/ha-notification-journal/issues/62)) ([01c3885](https://github.com/kimpenhaus/ha-notification-journal/commit/01c38855550f9d08ca81b5b59344f37b34f5df8e))
* show the media and the tag of a notification ([#60](https://github.com/kimpenhaus/ha-notification-journal/issues/60)) ([5cc9e43](https://github.com/kimpenhaus/ha-notification-journal/commit/5cc9e43108e16c45fc5869b6cb5243dc32e8eb52))

## [0.2.0](https://github.com/kimpenhaus/ha-notification-journal/compare/v0.1.0...v0.2.0) (2026-11-16)


### Features

* import past notifications from the recorder ([#54](https://github.com/kimpenhaus/ha-notification-journal/issues/54)) ([f81e055](https://github.com/kimpenhaus/ha-notification-journal/commit/f81e05530e80d1d7b46b7baa1298f363a4fa104c))
* name the integration that sent a notification ([#35](https://github.com/kimpenhaus/ha-notification-journal/issues/35)) ([3f01578](https://github.com/kimpenhaus/ha-notification-journal/commit/3f01578870553c74bf7a3e4be52a5df90ab21853))
* show answers to notification buttons ([#37](https://github.com/kimpenhaus/ha-notification-journal/issues/37)) ([58a603a](https://github.com/kimpenhaus/ha-notification-journal/commit/58a603ad22ab440847f917947d17a973236b9269))
* statistics in the panel ([#51](https://github.com/kimpenhaus/ha-notification-journal/issues/51)) ([90489ef](https://github.com/kimpenhaus/ha-notification-journal/commit/90489efeaba8d62d877b01f3f1185e905ef3c582))
* **store:** remove old database copies ([#46](https://github.com/kimpenhaus/ha-notification-journal/issues/46)) ([c837bfc](https://github.com/kimpenhaus/ha-notification-journal/commit/c837bfc8de524f123b39e03dee3057735b83a1e7))


### Bug Fixes

* **panel:** use only home assistant theme values ([#48](https://github.com/kimpenhaus/ha-notification-journal/issues/48)) ([6ad20a8](https://github.com/kimpenhaus/ha-notification-journal/commit/6ad20a8cd71ed969f24c04dbf87db0eea6d9ee5f))
* show the current name of an origin ([#50](https://github.com/kimpenhaus/ha-notification-journal/issues/50)) ([ec383c8](https://github.com/kimpenhaus/ha-notification-journal/commit/ec383c8362b3c17069e7dc7fdb91eb4804bacb56))


### Reverts

* use absolute urls for images and links ([#40](https://github.com/kimpenhaus/ha-notification-journal/issues/40)) ([79a2657](https://github.com/kimpenhaus/ha-notification-journal/commit/79a2657deafe5711546f978c8c3d620579940d57))

## 0.1.0 (2026-11-14)

The first release of Notification Journal: a journal of every notification your Home Assistant sends, in a sidebar panel.

### Features

* Records notify actions without changing a single automation: the Companion app, notify entities, and notify groups, resolved into the people and devices they reach
* Records Home Assistant's own notifications under the bell, with when and by whom they were dismissed or replaced
* Records spoken announcements with text (`tts.speak`, `assist_satellite.announce`) and messages of the Telegram bot
* Shows the automation or script behind every notification, with a link to the exact trace of that run, or the user who sent it by hand
* Sidebar panel with a timeline by day or a view grouped by automation, full-text search, filters, live updates and an archive per person
* Every person sees the notifications sent to them, administrators see all
* Options for sources, exclusions, retention, access and the sidebar entry; English and German
