# MorpheApp/morphe-patches

***Release Version: [v2.6.0-dev.1](https://github.com/MorpheApp/morphe-patches/releases/tag/v2.6.0-dev.1)***  
***Release Date: December 05, 2026, 10:50:17 UTC***  
<details>
<summary><b><i>Changelog:</i></b></summary>

## [2.6.0-dev.1](https://github.com/MorpheApp/morphe-patches/compare/v2.5.0...v2.6.0-dev.1) (2026-12-05)

### ✨ New Features

* **Reddit - Custom Feeds sidebar row:** Show Custom Feeds as a collapsible section with your custom feeds ([#5808](https://github.com/MorpheApp/morphe-patches/issues/5808)) ([6f1f148](https://github.com/MorpheApp/morphe-patches/commit/6f1f1488aa0ed13398b7c8ac1a245ef833e24f0d))
* **Reddit - Settings:** Add Morphe settings name setting ([#5840](https://github.com/MorpheApp/morphe-patches/issues/5840)) ([37e9e9b](https://github.com/MorpheApp/morphe-patches/commit/37e9e9bb976fd92e0ee7c26ce309be2ce1a1c0f9))
* **Reddit:** Add "Collapsed page headers" patch ([#5804](https://github.com/MorpheApp/morphe-patches/issues/5804)) ([0da578e](https://github.com/MorpheApp/morphe-patches/commit/0da578eddf6eed7c90ab3b2b7680ef324ccae08d))
* **Reddit:** Add `Hide exit hint` patch ([#5841](https://github.com/MorpheApp/morphe-patches/issues/5841)) ([55a0af2](https://github.com/MorpheApp/morphe-patches/commit/55a0af2c24d00abb5e4428d4818ee883cd333332))
* **Reddit:** Add `Volume key navigation` patch ([#5805](https://github.com/MorpheApp/morphe-patches/issues/5805)) ([a0ae101](https://github.com/MorpheApp/morphe-patches/commit/a0ae101755d550392f18ca9ef08d0347b0607cc6))
* **Reddit:** Add option to open posts in a bottom sheet, and open the profile from the top bar profile button over the current tab ([#5803](https://github.com/MorpheApp/morphe-patches/issues/5803)) ([374eeab](https://github.com/MorpheApp/morphe-patches/commit/374eeabfb3e517363b12d58eae608357d0fbfbaf))
* **YouTube - Captions:** Add ASS/SSA support for NekoCap ([#5860](https://github.com/MorpheApp/morphe-patches/issues/5860)) ([aac80a7](https://github.com/MorpheApp/morphe-patches/commit/aac80a74277e086a175e60d77df8c0bb0003ac94))
* **YouTube - Captions:** Improve caption languages, playback, formatting and customization ([#5788](https://github.com/MorpheApp/morphe-patches/issues/5788)) ([bcfc81b](https://github.com/MorpheApp/morphe-patches/commit/bcfc81b99f09b3ad338586303d627542f87c5196))
* **YouTube - Force animations:** Fade and zoom the floating menus in and out when the animations are always on ([57e2559](https://github.com/MorpheApp/morphe-patches/commit/57e255963518dc84dc57817c981676b0e04c2e2e))
* **YouTube - Hide ads:** Hide YouTube Premium promotions in the Shorts player ([935cf8d](https://github.com/MorpheApp/morphe-patches/commit/935cf8d4bcf32a9965a50ad797515b5543a5e67a))
* **YouTube - Hide layout components:** Add unwatched video filter ([#5896](https://github.com/MorpheApp/morphe-patches/issues/5896)) ([8bd9d56](https://github.com/MorpheApp/morphe-patches/commit/8bd9d5683aa27f07339589170e925d5c0c867214))
* **YouTube Music - Remember video quality:** Add "Modern quality menu" setting ([#5843](https://github.com/MorpheApp/morphe-patches/issues/5843)) ([7c8d0cc](https://github.com/MorpheApp/morphe-patches/commit/7c8d0cc068f8581a8d3785312eb6b96ef53d87cd))
* **YouTube Music:** Add `Smart Downloads` patch ([#5782](https://github.com/MorpheApp/morphe-patches/issues/5782)) ([99486f6](https://github.com/MorpheApp/morphe-patches/commit/99486f6959cf18087b8b3ae94ad454303ca95ecb))
* **YouTube Music:** Add option to merge glass miniplayer and navigation bar ([#5893](https://github.com/MorpheApp/morphe-patches/issues/5893)) ([ffed06e](https://github.com/MorpheApp/morphe-patches/commit/ffed06e347844e5b0e20f6d1f27f1c3e07214058))

### 🔧 Improvements

* Reduce the patches file size ([#5826](https://github.com/MorpheApp/morphe-patches/issues/5826)) ([e066373](https://github.com/MorpheApp/morphe-patches/commit/e066373fd97b07f478029c672df402b400c52ff3))

### 🐛 Bug Fixes

* **Reddit - Post side panel:** Full-screen reply editor opens behind the post bottom sheet or side panel ([#5842](https://github.com/MorpheApp/morphe-patches/issues/5842)) ([67ca858](https://github.com/MorpheApp/morphe-patches/commit/67ca8589d0b2d9b17751bef4144f4eab262ec693))
* **Reddit - Tablet grid feed:** Community header does not expand again when scrolling back to the top ([#5810](https://github.com/MorpheApp/morphe-patches/issues/5810)) ([a6cabee](https://github.com/MorpheApp/morphe-patches/commit/a6cabee994f71997c3f7cd99314a0825a2435dab))
* **Reddit:** App crashes opening a community, settings and three-dot menu do not open, glass navigation bar search button disappears and notification badge is cut off ([#5873](https://github.com/MorpheApp/morphe-patches/issues/5873)) ([cd79aac](https://github.com/MorpheApp/morphe-patches/commit/cd79aacffe6664538c3dc33ce88c1db932c3d34d))
* **Spoof video streams:** Try other ways to ask for no ads before the Web and Mobile Web clients play with ads ([76fbd21](https://github.com/MorpheApp/morphe-patches/commit/76fbd211ad9033e24b5528704f9bca78a16d96e3))
* **Spoof video streams:** Web and Mobile Web clients fall back to the next client when the server refuses or ignores the request for no ads ([ce20671](https://github.com/MorpheApp/morphe-patches/commit/ce2067133a80643802347363fe780c6a775ca0a3)), closes [#5865](https://github.com/MorpheApp/morphe-patches/issues/5865)
* **Spoof video streams:** Web client opens another page when the server does not attest a page ([29a3e80](https://github.com/MorpheApp/morphe-patches/commit/29a3e80640d4f9d675299ebe04fec4f13709acf3))
* **YouTube - Captions:** App crashes on Android 8 and 9 when captions are laid out in the miniplayer or with a custom position, and in the caption appearance screen ([a5e10ce](https://github.com/MorpheApp/morphe-patches/commit/a5e10ce784fa4d5b255a4a63d468dcd06bf1d012))
* **YouTube - Custom font:** Apply the custom font to text with font variation settings and text without a typeface ([9d5eb21](https://github.com/MorpheApp/morphe-patches/commit/9d5eb21ca725d9e600a09ce24e0437f2de88c7ca))
* **YouTube - Disable auto feed refresh:** Keep the watch history under the Shorts player with the pane navigator for recommended versions ([#5857](https://github.com/MorpheApp/morphe-patches/issues/5857)) ([4feeed9](https://github.com/MorpheApp/morphe-patches/commit/4feeed966ffdf78baea908c59a60151a0999cbd9))
* **YouTube - Disable layout updates:** Related videos overlay covers the seekbar in fullscreen ([9c0dc81](https://github.com/MorpheApp/morphe-patches/commit/9c0dc817c7f308c180df6b4dfb60213c103780d0))
* **YouTube - Downloads:** Saving a video fails on 21.35, and the audio of a saved Short is not in the video file ([f6e931a](https://github.com/MorpheApp/morphe-patches/commit/f6e931a1f8e552b69fc7492a043931fd7f2df12d))
* **YouTube - Feed card layout:** "Default" gives the cards of a newer A/B test the avatar glow instead of removing their blurred background, as the fade of the stock app ([bd2d775](https://github.com/MorpheApp/morphe-patches/commit/bd2d775481a805f49fbdf65983e46c4e5bc846c8))
* **YouTube - GmsCore support:** Prevent duplicate Cast routes from Google Play services ([#5844](https://github.com/MorpheApp/morphe-patches/issues/5844)) ([dcce991](https://github.com/MorpheApp/morphe-patches/commit/dcce991b9306d0e300cf59918564ad3749f611b7))
* **YouTube - Hide layout components:** Hide the 'Members-only' videos shelf of the channel home tab ([f3b705a](https://github.com/MorpheApp/morphe-patches/commit/f3b705a4e2638043b9bc272b96da1de67db4da44))
* **YouTube - Litho filter:** Filtered feed items sometimes leave a gap twice as tall as the spacing between items ([#5877](https://github.com/MorpheApp/morphe-patches/issues/5877)) ([397dddc](https://github.com/MorpheApp/morphe-patches/commit/397dddc71dd6024e986593c3d3227d7e07e9d1bd))
* **YouTube - Miniplayer:** Progress bar of the minimal miniplayer appears at once instead of fading in when the player is minimized ([d8882a6](https://github.com/MorpheApp/morphe-patches/commit/d8882a6c14807f21c7b6fdd69191c579ea82a7ac))
* **YouTube - Miniplayer:** Video behind the minimal miniplayer follows the finger when the page is touched while the player is still sliding down to it ([ecfbbd7](https://github.com/MorpheApp/morphe-patches/commit/ecfbbd7fdc71975f0d3a3ed2c3b53cddbc523f96))
* **YouTube - Navigation bar:** App crashes at launch when YouTube chooses the toolbar Companion button ([22f688f](https://github.com/MorpheApp/morphe-patches/commit/22f688f081410fa07f0f339c22a042ef936edfd4))
* **YouTube - Navigation bar:** Glass navigation bar skips frames while it slides back in after the search ([c81e5bd](https://github.com/MorpheApp/morphe-patches/commit/c81e5bdbb09b73770a278ad7dcf74ba80a754bf0))
* **YouTube - Settings:** Remove extra space above the section divider ([2a4f579](https://github.com/MorpheApp/morphe-patches/commit/2a4f5799cbf40159220569a272a98e85e7ff453f))
* **YouTube - Shorts action buttons:** Buttons are hidden when the stock action buttons are hidden ([01a086d](https://github.com/MorpheApp/morphe-patches/commit/01a086de4094e644ab505d2bd74fea1145d2b749))
* **YouTube - Shorts action buttons:** Buttons grow or disappear after liking a Short with a like animation ([b45011d](https://github.com/MorpheApp/morphe-patches/commit/b45011d070baf05afbc1c27766261c3318a20ed5))
* **YouTube - Theme:** Previous page shows through the top bar and the tabs bar of a channel page while the channel page opens ([adf3392](https://github.com/MorpheApp/morphe-patches/commit/adf33928408f23cf210fd3cbde92ccf221b9a94d))
* **YouTube Music - Play album songs:** Tracks after the 25th of an album play the first track instead ([#5848](https://github.com/MorpheApp/morphe-patches/issues/5848)) ([a31fa19](https://github.com/MorpheApp/morphe-patches/commit/a31fa19cc3f526b81563dd8148dc557e143d6124))
* **YouTube:** Feed thumbnail like count overlaps the duration on the rows of a playlist ([#5852](https://github.com/MorpheApp/morphe-patches/issues/5852)) ([38f3795](https://github.com/MorpheApp/morphe-patches/commit/38f3795b4fe22702ef002df39c7111dff774ad8c))
* **YouTube:** Search bar is not focused when the app is opened from the Search shortcut ([#5895](https://github.com/MorpheApp/morphe-patches/issues/5895)) ([69a294c](https://github.com/MorpheApp/morphe-patches/commit/69a294c314532d6bc0468a601c05fbed25f9331f))
</details>

# crimera/piko

***Release Version: [v3.12.0-dev.8](https://github.com/crimera/piko/releases/tag/v3.12.0-dev.8)***  
***Release Date: December 05, 2026, 07:59:56 UTC***  
<details>
<summary><b><i>Changelog:</i></b></summary>

## [3.12.0-dev.8](https://github.com/crimera/piko/compare/v3.12.0-dev.7...v3.12.0-dev.8) (2026-12-05)

### 🐛 Bug Fixes

* **Instagram:** Hide suggested accounts in notifications ([738e4c9](https://github.com/crimera/piko/commit/738e4c9148ee4f4d14b98f4c2ce1fae1e4b38f1e))
* **Instagram:** Recognize word boundaries in mixed-script settings searches ([7526295](https://github.com/crimera/piko/commit/7526295d9592289cd6101f845093acf23558c629))
* **Instagram:** Remove the gap left by the hidden story like button ([ad266f0](https://github.com/crimera/piko/commit/ad266f03c41446c7bda0db3595dbfdd8b9e14042))

### ✨ New Features

* **Instagram:** Add Change app icon patch ([61b95e4](https://github.com/crimera/piko/commit/61b95e4d67f5854db5dd93705e76afa737db3810))
* **Instagram:** Add Disable swipe-up quick reactions patch ([17d2639](https://github.com/crimera/piko/commit/17d26393b3b745b1f28aa9a60563c344c558dfa4))
* **Instagram:** Add Following and Favorites as startup tabs ([71d0b57](https://github.com/crimera/piko/commit/71d0b57791ff9efef12c6188397d3b3edc72cbf9))
* **Instagram:** Add Hide Reels comment bar patch ([cab504a](https://github.com/crimera/piko/commit/cab504a3ec73712125e3f5948d57275a05d3bf3e))
* **Instagram:** Add post details and download dates to filename templates ([3e98cba](https://github.com/crimera/piko/commit/3e98cbad5fefdd7e633cf0074841b9fd65fdd8fa))
* **Instagram:** Add recommended flags ([2fd1712](https://github.com/crimera/piko/commit/2fd17123d9436f8f2cba4f0735d42f84b83d794c))
* **Instagram:** Add recommended flags ([e4321e9](https://github.com/crimera/piko/commit/e4321e901bc2c490e171fbfecdec5fcf528de69a))
* **Instagram:** Add recommended flags ([e98aa0f](https://github.com/crimera/piko/commit/e98aa0f38bd285ac3bbc259dcc6fe6621c4fd26a))
* **Instagram:** Add recommended flags ([f724a1e](https://github.com/crimera/piko/commit/f724a1e490ccbecd2243929c7c63fd881f88de1d))
* **Instagram:** Add recommended flags ([adb0809](https://github.com/crimera/piko/commit/adb0809482f6ec658990bae5471a878f0bbfd74a))
* **Instagram:** Add recommended flags ([79f805e](https://github.com/crimera/piko/commit/79f805e4c029dcc8e94920329341be35d25f1bfb))
* **Instagram:** Add recommended flags ([bae3106](https://github.com/crimera/piko/commit/bae310628d486075ccec55bd8c8f71111b5f5264))
* **Instagram:** Add recommended flags ([c611886](https://github.com/crimera/piko/commit/c61188663e3d9d7982f35c3a4a488bcd67a9c17a))
* **Instagram:** Add recommended flags ([673dac8](https://github.com/crimera/piko/commit/673dac8744bf59ead7aef84a6478ac4c61e1d41a))
* **Instagram:** Add recommended HDR flags and filter out flags unavailable in 456 ([b665326](https://github.com/crimera/piko/commit/b6653262a19538ff3568df39e9052a13f0cc1348))
* **Instagram:** Include recommended flags in settings backups ([32f49e1](https://github.com/crimera/piko/commit/32f49e117e5c57507cbd622288b604ee1f901a34))

### 🔧 Improvements

* **Instagram:** Ask for confirmation before deleting fonts ([3d3e9a9](https://github.com/crimera/piko/commit/3d3e9a9112734b2a6d0965471ecc6e9c12e40a89))
* **Instagram:** Clarify when the floating tab bar is unavailable ([6a96dde](https://github.com/crimera/piko/commit/6a96dde70d6fbfe1534bae5b3d52d496470d1f1b))
* **Instagram:** Clear recommended flag overrides when resetting settings ([ba0f232](https://github.com/crimera/piko/commit/ba0f23297426b476b85fb8d495828e47ae23be73))
* **Instagram:** Consolidate settings for suggested accounts and toolbar buttons ([c797750](https://github.com/crimera/piko/commit/c797750ac51ef44d770b07d19e5df4c34a6eb87c))
* **Instagram:** Ignore download button long presses when direct download is disabled ([aae5f3e](https://github.com/crimera/piko/commit/aae5f3e0a098540537bc7b3710cdcf2084d2b7bf))
* **Instagram:** Let users choose where to hide like, share, and repost buttons ([fa7f369](https://github.com/crimera/piko/commit/fa7f369014eb4febad0cc02cb8a3d549c7af9ee5))
* **Instagram:** Open hidden chats from settings and simplify hooks ([61b3bd2](https://github.com/crimera/piko/commit/61b3bd28633c744ae797e7e0d1245ebf85508ca3))
* **Instagram:** Register download button long presses only for direct downloads ([affd488](https://github.com/crimera/piko/commit/affd4887268bed81dbf424cdd61ff8f231bfceb2))
* **Instagram:** Reorganize recommended flag categories ([325b2c9](https://github.com/crimera/piko/commit/325b2c964c1de97b98ad299e4a046ff37cfb7aa7))
* **Instagram:** Stop auto-scrolling at the oldest chat message ([87af43c](https://github.com/crimera/piko/commit/87af43c4aacba3f61eb3218501c93b0ed2734fe1))
</details>

# MorpheApp/morphe-desktop

***Release Version: [v2.6.3](https://github.com/MorpheApp/morphe-desktop/releases/tag/v2.6.3)***  
***Release Date: December 03, 2026, 08:59:34 UTC***  
<details>
<summary><b><i>Changelog:</i></b></summary>

## [2.6.3](https://github.com/MorpheApp/morphe-desktop/compare/v2.6.2...v2.6.3) (2026-12-03)


### Bug Fixes

* Update Patcher dependency ([e4e4f2c](https://github.com/MorpheApp/morphe-desktop/commit/e4e4f2cad7f9da60a61f133c8667d285b450e966))
</details>

# MorpheApp/MicroG-RE

***Release Version: [7.4.0](https://github.com/MorpheApp/MicroG-RE/releases/tag/7.4.0)***  
***Release Date: November 25, 2026, 18:09:06 UTC***  
<details>
<summary><b><i>Changelog:</i></b></summary>

## What's Changed

* fix: Do not call PoToken service that always fails (https://github.com/MorpheApp/MicroG-RE/commit/21cf3f707afe11b3a03da9c7eb09f639cf8b5388)

**Full Changelog**: https://github.com/MorpheApp/MicroG-RE/compare/7.3.3...7.4.0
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

