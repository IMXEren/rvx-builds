# MorpheApp/morphe-patches

***Release Version: [v2.9.0-dev.1](https://github.com/MorpheApp/morphe-patches/releases/tag/v2.9.0-dev.1)***  
***Release Date: December 26, 2026, 08:37:45 UTC***  
<details>
<summary><b><i>Changelog:</i></b></summary>

## [2.9.0-dev.1](https://github.com/MorpheApp/morphe-patches/compare/v2.8.0...v2.9.0-dev.1) (2026-12-26)

### ✨ New Features

* **Reddit - Change start page:** Add option to open the Latest feed ([#7080](https://github.com/MorpheApp/morphe-patches/issues/7080)) ([70add6e](https://github.com/MorpheApp/morphe-patches/commit/70add6ee07fe395c5aeb9673bbc025c417e094c7))
* **Reddit:** Add `Auto captions` patch ([#6988](https://github.com/MorpheApp/morphe-patches/issues/6988)) ([6ee5630](https://github.com/MorpheApp/morphe-patches/commit/6ee5630ac71e5cc21a5c30dcc7e29faa19b891ce))
* **YouTube - Captions:** Save translated captions with downloaded videos ([#7082](https://github.com/MorpheApp/morphe-patches/issues/7082)) ([0d683cf](https://github.com/MorpheApp/morphe-patches/commit/0d683cf1464202f4a9a1baa1eaf1b49084577bdd))
* **YouTube - DeArrow:** Remove the "Show unblurred thumbnails" setting, thumbnails that YouTube blurs as sensitive content always stay blurred ([3a69292](https://github.com/MorpheApp/morphe-patches/commit/3a69292c874bccafb85be5d49287f315b7ab675c))
* **YouTube - Force animations:** Add "Animate search bar cursor" setting, and draw fewer frames while the cursor of the search bar fades ([ee26db0](https://github.com/MorpheApp/morphe-patches/commit/ee26db04399834fb3dd8817d4c22688ab85fef2e))
* **YouTube - Hide layout components:** Add your own text to the comments carousel and You menu filters ([#6959](https://github.com/MorpheApp/morphe-patches/issues/6959)) ([1d14f0e](https://github.com/MorpheApp/morphe-patches/commit/1d14f0eaabe1a35116bc41014347c77eb6672457))
* **YouTube - Hide Shorts components:** Hide Gemini and direct message top icons ([#7042](https://github.com/MorpheApp/morphe-patches/issues/7042)) ([0617a02](https://github.com/MorpheApp/morphe-patches/commit/0617a0269484b65345467bb67709e7013fcca41f))
* **YouTube - Navigation bar:** Match glass player controls outline ([#6963](https://github.com/MorpheApp/morphe-patches/issues/6963)) ([4a6f733](https://github.com/MorpheApp/morphe-patches/commit/4a6f733b6cf146a8adeaa683a32a87b9a9acf8ad))
* **YouTube - Niconico comments:** Add a color for translated comments ([#6951](https://github.com/MorpheApp/morphe-patches/issues/6951)) ([116cf6d](https://github.com/MorpheApp/morphe-patches/commit/116cf6dcccfa1b78469660a8d169a04c0aebd77c))
* **YouTube - Player:** Tint player icons with the selected theme color ([#7020](https://github.com/MorpheApp/morphe-patches/issues/7020)) ([22a48a7](https://github.com/MorpheApp/morphe-patches/commit/22a48a74e58dd5d9f6ce2f3e8b78fbe0300929a0))
* **YouTube - Series tracker:** Hide and restore individual episodes ([#7029](https://github.com/MorpheApp/morphe-patches/issues/7029)) ([6b712d4](https://github.com/MorpheApp/morphe-patches/commit/6b712d43d29f39add3db813b7296b98724bd3ee3))
* **YouTube / YT Music - Settings:** Combine related switches into lists ([#7091](https://github.com/MorpheApp/morphe-patches/issues/7091)) ([2d85ada](https://github.com/MorpheApp/morphe-patches/commit/2d85ada48afa3a301d9e41432748892571dad6d6))
* **YouTube / YT Music:** Add `Translate comments` patch ([#7044](https://github.com/MorpheApp/morphe-patches/issues/7044)) ([8085451](https://github.com/MorpheApp/morphe-patches/commit/8085451f91b9ed7b8388ac2c3e6b418a72395907))
* **YouTube Music - Miniplayer:** Add option to show progress bar when miniplayer is at top ([#6958](https://github.com/MorpheApp/morphe-patches/issues/6958)) ([fb05bd8](https://github.com/MorpheApp/morphe-patches/commit/fb05bd852b01b68269772bdd9a31c6af4ab0ad12))
* **YouTube Music - Navigation bar:** Add setting to open Home on back before the app is closed ([#7097](https://github.com/MorpheApp/morphe-patches/issues/7097)) ([d23ccbe](https://github.com/MorpheApp/morphe-patches/commit/d23ccbe530691cd490180d85f914d0c4f9c24245))
* **YouTube Music - Navigation bar:** Add Subscriptions button ([#7098](https://github.com/MorpheApp/morphe-patches/issues/7098)) ([5c3f57a](https://github.com/MorpheApp/morphe-patches/commit/5c3f57a7c81d81e5101c08f7b0a3b3e83372f2a8))
* **YouTube Music - Spectrogram:** Add a live spectrogram page ([#7062](https://github.com/MorpheApp/morphe-patches/issues/7062)) ([405b245](https://github.com/MorpheApp/morphe-patches/commit/405b2456fc73355e4eed1efcb20aef116f73da2b))
* **YouTube Music:** Add `Show upload date` patch ([#7018](https://github.com/MorpheApp/morphe-patches/issues/7018)) ([f722055](https://github.com/MorpheApp/morphe-patches/commit/f722055a2b4353b0599a943d3cf1e7b01f2e14c1))
* **YouTube:** Add setting to disable the Litho thread limit ([#7076](https://github.com/MorpheApp/morphe-patches/issues/7076)) ([1927c90](https://github.com/MorpheApp/morphe-patches/commit/1927c9011629480002e7fcd4d1941abbdfe1d7c6))

### 🐛 Bug Fixes

* **YouTube - Captions:** Keep stable blocks centered and reduce interruptions ([#7115](https://github.com/MorpheApp/morphe-patches/issues/7115)) ([c64847c](https://github.com/MorpheApp/morphe-patches/commit/c64847c4f600dba8d5cbe57850a0ae61d48578da))
* **YouTube - Captions:** Use uploaded regional captions for the secondary language ([#7066](https://github.com/MorpheApp/morphe-patches/issues/7066)) ([724822d](https://github.com/MorpheApp/morphe-patches/commit/724822df8038bbdaa8881d99997f641bb177adc9))
* **YouTube - Casting:** YouTube starts in the background when another app plays media ([#7078](https://github.com/MorpheApp/morphe-patches/issues/7078)) ([9973a9d](https://github.com/MorpheApp/morphe-patches/commit/9973a9d7148206ace22449ad1c3bc1af56fb92b9))
* **YouTube - Disable auto feed refresh:** The "You" tab reloads when going back from the history or a playlist, also if nothing was edited ([#7076](https://github.com/MorpheApp/morphe-patches/issues/7076)) ([4ee7549](https://github.com/MorpheApp/morphe-patches/commit/4ee75493db59e3bb8b37db75ad9b9b852ce2a86e))
* **YouTube - Disable auto feed refresh:** The "You" tab, channels and playlists reload when going back to them ([#7076](https://github.com/MorpheApp/morphe-patches/issues/7076)) ([5bafd41](https://github.com/MorpheApp/morphe-patches/commit/5bafd415bf63164b77c32f6909610d809a2651fb))
* **YouTube - Downloads:** Minimal miniplayer has no title and channel while a saved video plays ([997ce73](https://github.com/MorpheApp/morphe-patches/commit/997ce736b82f2d5e4938cf75da079f69802036c7))
* **YouTube - Downloads:** Saved videos played from a saved playlist always start at 0:00 ([#6289](https://github.com/MorpheApp/morphe-patches/issues/6289)) ([5bb60d6](https://github.com/MorpheApp/morphe-patches/commit/5bb60d65c52a54bce068f4cfeee48ef35b49ec5c))
* **YouTube - Feed card layout:** Channel avatar of live channels and collaborations is missing ([#7063](https://github.com/MorpheApp/morphe-patches/issues/7063)) ([7ab82c9](https://github.com/MorpheApp/morphe-patches/commit/7ab82c938fdd2797641a29e5a5c64564555c435d))
* **YouTube - Hide ads:** Episodes of the show pages are hidden ([#7055](https://github.com/MorpheApp/morphe-patches/issues/7055)) ([b99ba8e](https://github.com/MorpheApp/morphe-patches/commit/b99ba8e0b583bb5d1c1c85890517f40a8befda25))
* **YouTube - Hide layout components:** "Hide community posts" ignores the new post cards, and uses the setting of the home feed for the posts loaded behind the player ([#7053](https://github.com/MorpheApp/morphe-patches/issues/7053)) ([9b97d39](https://github.com/MorpheApp/morphe-patches/commit/9b97d397c3b9ad9ccb3d9920b1376347e8413fa1))
* **YouTube - Hide layout components:** Live chat opened in fullscreen stays blank and ignores "Show all live chat messages", log the steps of the live chat ([#6561](https://github.com/MorpheApp/morphe-patches/issues/6561)) ([33ed01f](https://github.com/MorpheApp/morphe-patches/commit/33ed01f24ae7a21c5df50967f5488f7d7d47bc52))
* **YouTube - Hide layout components:** Live chat stays blank and ignores "Show all live chat messages" if the player goes to fullscreen while the chat loads ([#6561](https://github.com/MorpheApp/morphe-patches/issues/6561)) ([8425be1](https://github.com/MorpheApp/morphe-patches/commit/8425be10fbef08a454c3424cb59bb32b72ee4a5f))
* **YouTube - Hide Shorts components:** "Hide Save button" does not hide the save item of the Shorts player menu ([#7106](https://github.com/MorpheApp/morphe-patches/issues/7106)) ([2c0a17c](https://github.com/MorpheApp/morphe-patches/commit/2c0a17cb81e5bfb868cc5f6ebf927b9b7a6c01fa))
* **YouTube - Hold gesture:** Launcher fails to open if all of its actions are enabled ([#7049](https://github.com/MorpheApp/morphe-patches/issues/7049)) ([ba977e9](https://github.com/MorpheApp/morphe-patches/commit/ba977e90aacd25904a4d158e7d6706c5652d183b))
* **YouTube - Liquid glass:** Dark tint of the thumbnail badges and the navigation bar is still visible with the tint set to 0% ([5839367](https://github.com/MorpheApp/morphe-patches/commit/5839367732a2d9208468d26c9975fd0345b64f84))
* **YouTube - Liquid glass:** Glass of the player buttons falls behind the video ([#7077](https://github.com/MorpheApp/morphe-patches/issues/7077)) ([d4e3a0d](https://github.com/MorpheApp/morphe-patches/commit/d4e3a0dadcd3b9836a930eb8570862a54b7b34fa))
* **YouTube - Liquid glass:** System navigation bar cuts off the bottom of the navigation bar in the Shorts player ([#7087](https://github.com/MorpheApp/morphe-patches/issues/7087)) ([929bc5a](https://github.com/MorpheApp/morphe-patches/commit/929bc5aed4471e5f08ca25c4d6afc80fc607b37a))
* **YouTube - Liquid glass:** Tab under the lens does not open if the finger is let go away from the navigation bar ([#7083](https://github.com/MorpheApp/morphe-patches/issues/7083)) ([288a96b](https://github.com/MorpheApp/morphe-patches/commit/288a96bed5fcc2e7fbbc98e0c30cfe099a5ef623))
* **YouTube - Open links externally:** Links open in the web view page of the app instead of the browser ([#7096](https://github.com/MorpheApp/morphe-patches/issues/7096)) ([b6f97fc](https://github.com/MorpheApp/morphe-patches/commit/b6f97fc7630351b7200502e71ef2cd0250efd90d))
* **YouTube - Restore original titles:** Title stays translated if the server sends it with damaged emojis, such as in the notifications ([#7084](https://github.com/MorpheApp/morphe-patches/issues/7084)) ([6f44b7e](https://github.com/MorpheApp/morphe-patches/commit/6f44b7e471c9790899d1e7c4a37d684a44faa881))
* **YouTube - Theme:** Light-mode related video and avatar-glow cards blend into white pages ([#7051](https://github.com/MorpheApp/morphe-patches/issues/7051)) ([5d4af0d](https://github.com/MorpheApp/morphe-patches/commit/5d4af0df8f8b2d1a5be8307e899856e73a9e293d))
* **YouTube Music - Casting:** Next track starts twice on UPnP speakers, and Cast devices keep showing the first track ([#7052](https://github.com/MorpheApp/morphe-patches/issues/7052)) ([0cd07a1](https://github.com/MorpheApp/morphe-patches/commit/0cd07a1ae586666fbc2ea7baf04bfaeea0e2e3e4))
* **YouTube Music - Navigation bar:** Show selected tab indicator in merged glass bar ([#7088](https://github.com/MorpheApp/morphe-patches/issues/7088)) ([a0e04bf](https://github.com/MorpheApp/morphe-patches/commit/a0e04bf7ad1e949d144ce87b89d329364a8d0473))
* **YouTube:** App freezes for seconds when going back from a page whose shelf is still being laid out, such as from the history ([#7076](https://github.com/MorpheApp/morphe-patches/issues/7076)) ([a85de9e](https://github.com/MorpheApp/morphe-patches/commit/a85de9e9f615fe2069e82e1a3bc553e572846e61))
</details>

# MorpheApp/MicroG-RE

***Release Version: [8.0.0](https://github.com/MorpheApp/MicroG-RE/releases/tag/8.0.0)***  
***Release Date: December 25, 2026, 12:18:22 UTC***  
<details>
<summary><b><i>Changelog:</i></b></summary>

## What's Changed
* fix(auth): Trust spoofed Google package metadata in GServices and Phenotype (#423) by @Ravanbro in https://github.com/MorpheApp/MicroG-RE/pull/435
* fix(auth): Do not crash when auth proxy client is dead by @anuraggr in https://github.com/MorpheApp/MicroG-RE/pull/431
* fix(phenotype): Notify changes on MicroG's own provider authority (#429) by @Ravanbro in https://github.com/MorpheApp/MicroG-RE/pull/438
* fix(checkin): Call startForeground before queuing checkin intents by @LisoUseInAIKyrios in https://github.com/MorpheApp/MicroG-RE/pull/439
* fix(maps): Avoid accessing stale annotation layers after style reload by @vi11ain in https://github.com/MorpheApp/MicroG-RE/pull/447
* fix(maps): Render polylines below markers in the Mapbox renderer by @vi11ain in https://github.com/MorpheApp/MicroG-RE/pull/450
* feat(potoken): Add tokens of the Morphe API and local tokens for Morphe apps by @LisoUseInAIKyrios in https://github.com/MorpheApp/MicroG-RE/pull/455
* fix(potokens): Validate the calling package and remove sensitive logs by @tushar80 in https://github.com/MorpheApp/MicroG-RE/pull/442
* fix(phenotype): Avoid long timeouts and wakelocks when Google is unreachable by @Kosakanao in https://github.com/MorpheApp/MicroG-RE/pull/449
* fix(settings): Survive the end of the settings process while reading a setting by @Majkey25 in https://github.com/MorpheApp/MicroG-RE/pull/451
* fix(maps): Draw solid lines when the map also has patterned lines by @tedcook94 in https://github.com/MorpheApp/MicroG-RE/pull/452
* fix: Update installer crash when app is minimized during download by @Ravanbro in https://github.com/MorpheApp/MicroG-RE/pull/459
* fix(maps): Prevent redundant padding updates from resetting camera gestures by @vi11ain in https://github.com/MorpheApp/MicroG-RE/pull/461

## New Contributors
* @Ravanbro made their first contribution in https://github.com/MorpheApp/MicroG-RE/pull/435
* @anuraggr made their first contribution in https://github.com/MorpheApp/MicroG-RE/pull/431
* @vi11ain made their first contribution in https://github.com/MorpheApp/MicroG-RE/pull/447
* @tushar80 made their first contribution in https://github.com/MorpheApp/MicroG-RE/pull/442
* @Majkey25 made their first contribution in https://github.com/MorpheApp/MicroG-RE/pull/451
* @tedcook94 made their first contribution in https://github.com/MorpheApp/MicroG-RE/pull/452

**Full Changelog**: https://github.com/MorpheApp/MicroG-RE/compare/7.6.2...8.0.0
</details>

# MorpheApp/morphe-desktop

***Release Version: [v2.8.0](https://github.com/MorpheApp/morphe-desktop/releases/tag/v2.8.0)***  
***Release Date: December 20, 2026, 13:30:37 UTC***  
<details>
<summary><b><i>Changelog:</i></b></summary>

# [2.8.0](https://github.com/MorpheApp/morphe-desktop/compare/v2.7.0...v2.8.0) (2026-12-20)


### Bug Fixes

* Avoid creating an empty output folder in the command preview ([#495](https://github.com/MorpheApp/morphe-desktop/issues/495)) ([c0e881a](https://github.com/MorpheApp/morphe-desktop/commit/c0e881aac1568aa9144b7d577f4d44999fcc223c))
* Collapse hidden pin space and align patching action buttons ([f054b9c](https://github.com/MorpheApp/morphe-desktop/commit/f054b9ca6e56533099f30202a1766b5c2bd85415))
* Install only for the main user and mention other profiles on signature mismatch ([#496](https://github.com/MorpheApp/morphe-desktop/issues/496)) ([a6d6474](https://github.com/MorpheApp/morphe-desktop/commit/a6d6474c439298c91833fedf97101697350f4062))
* Keep saved universal patch picks from other sources ([ab997e4](https://github.com/MorpheApp/morphe-desktop/commit/ab997e481449cb87a92409289768921d10e56675))
* Make unselected patch source pill outlines visible ([ed55b7f](https://github.com/MorpheApp/morphe-desktop/commit/ed55b7f94751404e68b09539454d6a5b8e14231a))
* Show all enabled patch sources when repatching ([75aecc8](https://github.com/MorpheApp/morphe-desktop/commit/75aecc852e5c6356d97185d55e238bfece4e7851))
* Show renamed apps by their patched name in Your apps ([fe3503a](https://github.com/MorpheApp/morphe-desktop/commit/fe3503a153201cd6d6fe05517c2b9d18bcde9ba4))
* Skip the middle tab when switching tabs ([28a565b](https://github.com/MorpheApp/morphe-desktop/commit/28a565bd1bb6dc906bb0c49276a4cbf75a03757c))
* Stop download progress from flickering between parallel sources ([7575591](https://github.com/MorpheApp/morphe-desktop/commit/7575591eae3d50cba9906a3893dd092697b16b67))
* Stop logging cancelled release lookups as fetch errors ([a3cee5f](https://github.com/MorpheApp/morphe-desktop/commit/a3cee5f5471c74489cc92d26af07b16885992c17))

### Features

* Add patch time and version code tokens to output file names ([#500](https://github.com/MorpheApp/morphe-desktop/issues/500)) ([bb9b7a0](https://github.com/MorpheApp/morphe-desktop/commit/bb9b7a0d08c79126538fd2de82ebdab47e0040a2))
* Redesign settings and the patch result screen ([#479](https://github.com/MorpheApp/morphe-desktop/issues/479)) ([ffb2d5f](https://github.com/MorpheApp/morphe-desktop/commit/ffb2d5f8c816b6aaff53d4c6196a2d1f840406b9))
</details>

# REAndroid/APKEditor

***Release Version: [V1.4.9](https://github.com/REAndroid/APKEditor/releases/tag/V1.4.9)***  
***Release Date: May 19, 2026, 11:25:01 UTC***  
<details>
<summary><b><i>Changelog:</i></b></summary>

## What's Changed
* Fix: Merging issue #228 
* Fix: Smali wide register handling #229 


**Full Changelog**: https://github.com/REAndroid/APKEditor/compare/V1.4.8...V1.4.9</details>

