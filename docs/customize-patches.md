# Customizing Patches

Here's the [sample env](#sample-env) to help you. Reminder to check if you have [workflow permissions](#workflow-permission).

**Note - If you want to use or will be using `Automated` method to patch, please do not define anything inside `ENVS`. You are free to use `.env` file to do so.**

## Default

If you don't define anything in `.env` file or `ENVS` in GitHub Secrets, these configurations will be used:

- YouTube & YouTube Music apps will be patched
- With latest versions recommended by ReVanced
- Using latest resources provided by ReVanced
- With all patches included except for universal patches

**Note that _MicroG_ won't be released by default and you've to use `EXTRA_FILES` config for that to happen.**

## Configurations

### Global Config

| **Env Name**                                              |                    **Description**                     | **Default**                                                                                              |
| :-------------------------------------------------------- | :----------------------------------------------------: | :------------------------------------------------------------------------------------------------------- |
| [PATCH_APPS](#patch-apps)                                 |                  Apps to patch/build                   | youtube                                                                                                  |
| [EXISTING_DOWNLOADED_APKS ](#existing-downloaded-apks)    |             Already downloaded clean apks              | []                                                                                                       |
| [GITHUB_PAT](#personal-access-token)                      |                GitHub Token to be used                 | None                                                                                                     |
| [GITLAB_PAT](#personal-access-token)                      |                GitLab Token to be used                 | None                                                                                                     |
| [GIT_HOSTS](#git-hosts)                                   |          Self-hosted git hosts and their kind          | None                                                                                                     |
| [PROWL_URL](#prowl-browser-service)                       |             Prowl browser-service endpoint             | http://prowl:8191                                                                                        |
| [PROWL_IMAGE](#prowl-browser-service)                     |              Private Prowl image to pull               | `.prowl-version` without leading `v`                                                                     |
| [PROWL_BUILD_CONTEXT](#prowl-browser-service)             |                 Prowl source fallback                  | the pinned ref in `.prowl-version`                                                                       |
| [PROWL_FONTS_CONTEXT](#prowl-browser-service)             |            Directory containing `fonts.zip`            | None                                                                                                     |
| [APKEEP_DEVICE_NAME\*](#apkeep-device-configuration)      |    Device profile for APKEEP Google Play downloads     | None                                                                                                     |
| [APKEEP_DEVICE_FILE\*](#apkeep-device-configuration)      |        Custom device properties file for APKEEP        | None                                                                                                     |
| DRY_RUN                                                   |                      Do a dry run                      | False                                                                                                    |
| [EXTRA_FILES](#extra-files)                               |      Extra files apk to upload in GitHub upload.       | None                                                                                                     |
| [GLOBAL_CLI_DL\*](#global-resources)                      |        DL for CLI to be used for patching apps.        | Official CLI for the selected backend                                                                    |
| [GLOBAL_PATCHES_DL\*](#global-resources)                  |      DL for Patches to be used for patching apps.      | [ReVanced API patches bundle](https://api.revanced.app/v5/patches.rvp)                                   |
| [GLOBAL_NORMALIZE_PATCH_NAMES\*](#global-resources)       |      Normalize patch names to lowercase dash-form      | True                                                                                                     |
| [GLOBAL_KEYSTORE_BASE64](#global-keystore-file-name)      |              Inline APK signing keystore               | None                                                                                                     |
| [GLOBAL_KEYSTORE_FILE_NAME\*](#global-keystore-file-name) |          Key file to be used for signing apps          | [Builder's own key](https://github.com/IMXEren/rvx-builds/blob/main/apks/revanced.keystore)              |
| [GLOBAL_OLD_KEY\*](#global-keystore-file-name)            |   Whether key was generated with cli v4(new) or not    | False [[Builder's own key (v3)](https://github.com/IMXEren/rvx-builds/blob/main/apks/revanced.keystore)] |
| [GLOBAL_OPTIONS_FILE\*](#global-options-file)             |                Options file to be used                 | [Builder's options.yml](https://github.com/IMXEren/rvx-builds/blob/main/apks/options.yml)                |
| [GLOBAL_ARCHS_TO_BUILD\*](#global-archs-to-build)         |            Arch to keep in the patched apk.            | All                                                                                                      |
| [GLOBAL_CLI_ARGSF\*](#cli-arg-compatibility)              |                  CLI argument profile                  | Auto-detect from patch bundles                                                                           |
| [GLOBAL_CLI_LPARGS\*](#cli-arg-compatibility)             |      Override map for `list-patches` command args      | None                                                                                                     |
| [GLOBAL_CLI_PARGS\*](#cli-arg-compatibility)              |         Override map for `patch` command args          | None                                                                                                     |
| [REDDIT_CLIENT_ID](#reddit-client)                        |         Reddit Client ID to patch reddit apps          | None                                                                                                     |
| [VT_API_KEY](#virus-total)                                |              Virus Total Key to scan APKs              | None                                                                                                     |
| [TELEGRAM_CHAT_ID](#telegram-support)                     |              Receiver in Telegram upload               | None                                                                                                     |
| [TELEGRAM_BOT_TOKEN](#telegram-support)                   |            APKs Sender for Telegram upload             | None                                                                                                     |
| [TELEGRAM_API_ID](#telegram-support)                      |            Used for telegram Authentication            | None                                                                                                     |
| [TELEGRAM_API_HASH](#telegram-support)                    |            Used for telegram Authentication            | None                                                                                                     |
| [APPRISE_URL](#apprise)                                   |                     Apprise URL .                      | None                                                                                                     |
| [APPRISE_NOTIFICATION_TITLE](#apprise)                    |              Apprise Notification Title .              | None                                                                                                     |
| [APPRISE_NOTIFICATION_BODY](#apprise)                     |              Apprise Notification Body .               | None                                                                                                     |
| CLI_TEMP_FOLDER_NAME                                      |     Parent folder for per-app CLI temporary files      | patch-source-temporary-files                                                                             |
| MAX_RESOURCE_WORKERS                                      |       Maximum workers for downloading resources        | 3                                                                                                        |
| MAX_PARALLEL_APPS                                         |     Maximum number of apps to process in parallel      | 4                                                                                                        |
| DISABLE_CACHING                                           | Disable download, APK preparation and resource caching | False                                                                                                    |
| [OBTAINIUM_EXPORT](#obtainium)                            |     Export html of apk sources pointing to GitHub      | False                                                                                                    |
| [OBTAINIUM_GITHUB_TAG](#obtainium)                        |       The release tag to be pointed to on export       | latest                                                                                                   |
| [OBTAINIUM_GH_PRIVATE_EXPORT](#obtainium)                 |        Push Obtainium sources to a private repo        | None                                                                                                     |

`*` - Can be overridden for individual app.

### App Level Config

| Env Name                                                     |                       Description                        | Default                        |
| :----------------------------------------------------------- | :------------------------------------------------------: | :----------------------------- |
| [_APP_NAME_\_CLI_DL](#global-resources)                      |     DL for CLI to be used for patching **APP_NAME**.     | GLOBAL_CLI_DL                  |
| [_APP_NAME_\_PATCHES_DL](#global-resources)                  |   DL for Patches to be used for patching **APP_NAME**.   | GLOBAL_PATCHES_DL              |
| [_APP_NAME_\_KEYSTORE_BASE64](#global-keystore-file-name)    |         App-specific inline APK signing keystore         | GLOBAL_KEYSTORE_BASE64         |
| [_APP_NAME_\_KEYSTORE_FILE_NAME](#global-keystore-file-name) |      Key file to be used for signing **APP_NAME**.       | GLOBAL_KEYSTORE_FILE_NAME      |
| [_APP_NAME_\_OLD_KEY](#global-keystore-file-name)            | Whether key used was generated with cli v4 (new) or not. | GLOBAL_OLD_KEY                 |
| [_APP_NAME_\_OPTIONS_FILE](#global-options-file)             |          Options file to be used **APP_NAME**.           | GLOBAL_OPTIONS_FILE            |
| [_APP_NAME_\_OPTIONS_RAW](#global-options-file)              |     Raw Options (overrides) to be used **APP_NAME**.     | ""                             |
| [_APP_NAME_\_ARCHS_TO_BUILD](#global-archs-to-build)         |        Arch to keep in the patched **APP_NAME**.         | GLOBAL_ARCHS_TO_BUILD          |
| [**APP_NAME**\_CLI_ARGSF](#cli-arg-compatibility)            |          CLI argument profile for **APP_NAME**.          | GLOBAL_CLI_ARGSF               |
| [**APP_NAME**\_CLI_LPARGS](#cli-arg-compatibility)           |     Override map for **APP_NAME** list-patches args.     | GLOBAL_CLI_LPARGS              |
| [**APP_NAME**\_CLI_PARGS](#cli-arg-compatibility)            |        Override map for **APP_NAME** patch args.         | GLOBAL_CLI_PARGS               |
| [_APP_NAME_\_NORMALIZE_PATCH_NAMES](#patch-selection)        |         Normalize patch names for **APP_NAME**.          | GLOBAL_NORMALIZE_PATCH_NAMES   |
| [_APP_NAME_\_PATCH_SELECTION](#patch-selection)              |        Patch base and overrides for **APP_NAME**.        | DEFAULT                        |
| [_APP_NAME_\_VERSION](#app-version)                          |        Version to use for download for patching.         | Recommended by patch resources |
| [_APP_NAME_\_PACKAGE_NAME\*](#any-patch-apps)                |          Package name of the app to be patched           | None                           |
| [_APP_NAME_\_DL_SOURCE\*](#any-patch-apps)                   |     Download source of any of the supported scrapper     | None                           |
| APP_NAME_APKEEP_DEVICE_NAME                                  |         APKEEP device profile for **APP_NAME**.          | APKEEP_DEVICE_NAME             |
| APP_NAME_APKEEP_DEVICE_FILE                                  |     APKEEP device properties file for **APP_NAME**.      | APKEEP_DEVICE_FILE             |
| [_APP_NAME_\_DL\*](#app-dl)                                  |            Direct download Link for clean apk            | None                           |

## Customization

1. **Officially** Supported values for **APP_NAME\*** are listed under `Code` column [here](../../changelogs/auto/apps/README.md#supported-apps).
   <br>Note that the page syncs itself with the usage of `PATCHES_DL` resources in the `.env` file.
   <br>The sources of original APKs are from one of these apkmirror, apkpure, uptodown & apksos sites. I'm not responsible for any damaged caused.
   If you know any better/safe source to download clean. Open a discussion.

   <br>`*` - <a id="any-patch-apps"></a>You can also patch any other app which is **not** supported officially.To do so, you need to provide
   few more inputs to the tool which are mentioned below. These config will override the sources config from the tool.

   ```ini
   <APP_NAME>_DL_SOURCE=<apk-link-to-any-of-the-suppored-scraper-sites>
   <APP_NAME>_PACKAGE_NAME=<package-name-of-the-application>
   ```

   `DL_SOURCE` is optional. Without it the tool looks the package up on APKMIRROR, then UPTODOWN, then APKCUBE,
   then APKPURE, and downloads from the first site that has it.

   You can also provide `DL` to the clean apk instead of providing `DL_SOURCES` as mentioned in this [note](#app-dl).

   ```ini
   <APP_NAME>_DL=<direct-download-apk-link-to-any-site>
   <APP_NAME>_PACKAGE_NAME=<package-name-of-the-application>
   ```

   <br>Supported Scrappers are:
   1. APKMIRROR - Supports downloading any available version
      1. Link Format - `https://www.apkmirror.com/apk/<organisation-name>/app-name/`
      2. Example Link - https://www.apkmirror.com/apk/google-inc/youtube/
      3. A specific version's release page is first looked up through Morphe Manager's download resolver, so
         releases whose page name differs from the link are still found.
   2. UPTODOWN - Supports downloading any available version
      1. Link Format - `https://<app-name>.en.uptodown.com/android`
      2. Example Link - https://spotify.en.uptodown.com/android
   3. APKCUBE - Supports downloading the builds APKCube holds, including the exact build code the patches target
       1. Link Format - `https://apkcube.com/<app-slug>/<package-name>`
       2. Example Link - https://apkcube.com/instagram/com.instagram.android
   4. APKPURE - Supports downloading its 20 newest builds, and older builds whose version code the patches target
       1. Link Format - `https://apkpure.net/-/<package-name>`
       2. Example Link - https://apkpure.net/-/com.google.android.youtube
   5. APKEEP - Downloads using [APKEEP](https://github.com/EFForg/apkeep) from the Google Play provider by default, or from any
      other provider APKEEP supports when written as `apkeep:<provider>`
       1. Link Format - `apkeep` or `apkeep:<provider>`
       2. Example Link - `apkeep`, `apkeep:f-droid`, `apkeep:apk-pure`
       3. For the Google Play provider, you need to provide `APKEEP_EMAIL` and `APKEEP_TOKEN` in [custom GitHub secrets](extras.md#custom-secrets) for authentication. Other providers do not need them.
       4. Google Play does not provide historical app versions, so APKEEP cannot download a specifically requested older version from it.
          APKEEP documents `f-droid` and `apk-pure` as supporting a specific `<APP_NAME>_VERSION`.

   <a id="apkeep-device-configuration"></a>
   **APKEEP Google Play device configuration**

   APKEEP uses its `px_9a` profile by default. Set `APKEEP_DEVICE_NAME` to use another built-in
   [device profile](https://github.com/EFForg/rs-google-play/blob/master/gpapi/device.properties):

   ```ini
   APKEEP_DEVICE_NAME=ad_g3_pro
   ```

   To use a custom device properties file, such as one exported from Aurora Store's spoof manager, place the file in
   the repository and provide its path. Files placed under `apks/` are available to local and container builds:

   ```ini
   APKEEP_DEVICE_FILE=apks/device.properties
   ```

   Both settings can be overridden per app. The app name prefix must match its entry in `PATCH_APPS`:

   ```ini
   YOUTUBE_APKEEP_DEVICE_NAME=ad_g3_pro
   YOUTUBE_APKEEP_DEVICE_FILE=apks/youtube-device.properties
   ```

   These settings correspond to APKEEP's `device` and `device_properties_file` Google Play options, so they only apply
   to the Google Play provider. See the
   [upstream device configuration guide](https://github.com/EFForg/apkeep/blob/master/USAGE-google-play.md#device-configuration)
   for details. When no override is configured, APKEEP also defaults to the `UTC` timezone and `en_US` locale.

   <br>Please verify the source of original APKs yourself with links provided. I'm not responsible for any damage
   caused.If you know any better/safe source to download clean. Open a discussion.

2. By default, script build the latest version mentioned in `patches.json` file.
3. Remember to download the **_Microg_**. Otherwise, you may not be able to open YouTube/YouTube Music.
4. <a id="patch-apps"></a>By default, tool will build only `youtube,youtube_music`. To build other apps supported by patching
   resources.Add the apps you want to build in `.env` file or in `ENVS` in `GitHub secrets` in the format
   ```ini
   PATCH_APPS=<APP_NAME>
   ```
   Example:
   ```ini
   PATCH_APPS=youtube,twitter,reddit
   ```
5. <a id="existing-downloaded-apks"></a>If APKMirror or other apk sources are blocked in your region or script
   somehow is unable to download from apkmirror. You can download apk manually from any source. Place them in
   `/apks` directory and provide environment variable in `.env` file or in `ENVS` in `GitHub secrets` in the format.
   ```ini
    EXISTING_DOWNLOADED_APKS=<Comma,Seperate,App,Name>
   ```
   Example:
   ```ini
    EXISTING_DOWNLOADED_APKS=youtube,youtube_music
   ```
   If you add above. Script will not download the `YouTube` & `YouTube Music` apks from internet and expects an apk in
   `/apks` folder with names `youtube.apk` & `youtube_music.apk` (apk naming format - `<APP_NAME>.apk`) respectively.
   Local split bundles also work with the same app name and their original extension, such as `youtube.apks`.
6. <a id="personal-access-token"></a>If you run script again & again. You might hit GitHub/GitLab API limits.
    In that case you can provide your Personal Access Tokens by adding secrets `GITHUB_PAT` and `GITLAB_PAT` in `[custom GitHub secrets](extras.md#custom-secrets)`.
    `GITHUB_PAT` is sent only to `github.com` and `api.github.com`, and `GITLAB_PAT` only to `gitlab.com`. Tokens for
    other git hosts go in `GIT_HOSTS`. Tokens are sent only over HTTPS and never forwarded to a different origin.

   ```ini
    GIT_HOSTS='{codeberg.org: {token_env: CODEBERG_ORG_PAT}, git.example.com: {kind: forgejo, token_env: GIT_EXAMPLE_COM_PAT}}'
   ```

7. <a id="global-resources"></a>You can provide Direct download to the resource to used for patching apps `.env` file
   or in `ENVS` in `GitHub secrets` in the format -

   ```ini
    GLOBAL_CLI_DL=https://github.com/revanced/revanced-cli
    GLOBAL_PATCHES_DL=https://api.revanced.app/v5/patches.rvp
   ```

   The ReVanced API `.rvp` endpoint is the default patches source because it provides the binary patch bundle directly.
   <a id="git-hosts"></a>Repository URLs on GitHub, GitLab, Codeberg and Gitea are also supported for resources. The tool
   resolves the release through the host's release API and picks the asset matching the resource's file extension.
   A direct file URL is downloaded as written without selecting a release or looking up release notes.
   Release API calls retry rate-limit responses up to three total attempts, respecting `Retry-After` and exhausted
   quota reset headers. Without usable headers, retries wait 60 then 120 seconds. The cooldown is shared by
   workers on the same host and can be cancelled. The wait budget is 180 seconds, not counting time spent
   sending requests. If the server requires a longer wait, the request fails rather than retrying early.
   Ordinary permission failures are not retried.
   For self-hosted instances, `GIT_HOSTS` accepts an inline YAML mapping with optional `kind` and `token_env` per host.
   `token_env` names an environment variable, resolved after YAML parsing. Missing or empty variables fail clearly.
   Literal `token` values also work, but cannot be combined with `token_env` in the same entry.
   The kind can be `github` (GitHub Enterprise),
   `gitlab`, `gitea`, `forgejo` or `codeberg`. Explicit settings override the built-in public hosts, followed by the
   bundled ecosyste.ms registry. Omitting `kind` keeps that lookup, including for token-only entries.
   For an unknown repository host, the builder checks the GitHub Enterprise, GitLab, Gitea and Forgejo APIs
   anonymously. Confirmed results and definitive misses are cached per origin for the run. Temporary
   failures can be retried after a cooldown. Direct file URLs and known unsupported kinds are not probed. Set `kind` explicitly if an instance hides its API or needs a different kind. Codeberg is
   recognized as a built-in host, while self-hosted instances running its software are detected as Forgejo.
   Keys must be exact hosts (or host:port), not wildcards. JSON syntax also works.
   Quoted multiline YAML is supported in `.env` too:

   ```ini
   GIT_HOSTS='
   git.example.com:
     kind: forgejo
     token_env: GIT_EXAMPLE_COM_PAT
   codeberg.org:
     token_env: CODEBERG_ORG_PAT
   '
   ```

   ```ini
    GLOBAL_CLI_DL=https://gitlab.com/example/revanced-cli
    GLOBAL_PATCHES_DL=https://gitlab.com/example/revanced-patches/-/releases/permalink/latest
    YOUTUBE_PATCHES_DL=https://codeberg.org/example/morphe-patches
    GIT_HOSTS='{git.example.com: {kind: gitea}, ghe.example.com: {kind: github}}'
   ```

   Resources downloaded from envs and will be used for patching for any **APP_NAME**.
   Unless provided different resource for the individual app.<br><br>
   Tool also support resource config at app level. You can patch A app with X resources while patching B with Y
   resources.
   This can be done by providing Direct download link for resources for app.<br>
   Example:

   ```ini
    YOUTUBE_CLI_DL=https://github.com/inotia00/revanced-cli
    YOUTUBE_PATCHES_DL=https://github.com/inotia00/revanced-patches/releases/latest
   ```

   With the config tool will try to patch YouTube with resources from inotia00 while other global resource will used
   for patching other apps.<br>
   **Multi-Patching Support**: You can now use multiple patch bundles from different creators for the same app:

   ```ini
    # Comma-separated URLs
    YOUTUBE_PATCHES_DL=https://gitlab.com/revanced/revanced-patches,https://github.com/indrastorm/Dropped-patches
   ```

   All bundles must use the same backend and resolve to distinct files.<br>
   If you have want to provide resource locally in the apks folder. You can specify that by mentioning filename
   prefixed with `local://`.<br>
   _Note_ - The link provided must be direct DLs, unless they are from a supported git host.<br>
   _Note_ - If your patches resource are available on a git host and you want to select latest resource without
    excluding pre-release you can add `latest-prerelease` to the URL.<br>

   Example:
   ```ini
    YOUTUBE_PATCHES_DL=https://github.com/inotia00/revanced-patches/releases/latest-prerelease
   ```
   For above example tool while selecting latest patches will consider pre-releases/beta too.
   For GitLab, `latest` excludes releases whose tag or title contains a separated `dev`, `alpha`, `beta`, `rc`,
   `pre`, `preview`, `snapshot` or `nightly` marker. An explicit API prerelease flag takes precedence when present.
   `latest-prerelease` includes both stable and development releases. Both selectors skip drafts and upcoming
   releases and select by release date. Explicit release tags bypass this channel filtering.
    ```ini
    YOUTUBE_PATCHES_DL=https://github.com/inotia00/revanced-patches/releases/latest
   ```
   For above example tool while selecting latest patches will exclude any pre-release/beta ie. will consider only
    stable releases..<br>

   _Note_ - Some patch sources use **-** seperated names while others use space-separated names.
   Set `GLOBAL_NORMALIZE_PATCH_NAMES=False` to match patch names exactly as they appear in the source.

   <a id="cli-arg-compatibility"></a>CLI argument compatibility profiles and overrides:
   Leave `CLI_ARGSF` unset to choose the profile from the patch bundles. `.rvp` and legacy `.jar` use ReVanced,
   `.mpp` uses Morphe, and `.reseam` uses Reseam. For a release with both ReVanced formats, `.rvp` is preferred.
   Use an exact asset URL to select the legacy `.jar`. An explicit `<APP>_CLI_ARGSF` overrides `GLOBAL_CLI_ARGSF`.
   Set a profile if a release offers formats for multiple backends. An app's bundles must use one backend.
   If none of the bundle filenames has a recognized extension and no profile is set, the builder falls back to ReVanced.
   For an older CLI that needs different arguments, pin it with `CLI_DL` and use the override maps below.
   If neither `<APP>_CLI_DL` nor `GLOBAL_CLI_DL` is set, the builder uses the selected backend's official CLI.
   If you copied an older `.env.example`, remove its `GLOBAL_CLI_DL` line to use the automatic default.

   ```ini
   GLOBAL_CLI_ARGSF=morphe-cli
   GLOBAL_CLI_ARGSF=revanced-cli
   ```

   Built-in profile values:
   - `revanced-cli` (v6-style list-patches requires `-p/--patches`)
   - `morphe-cli` (morphe-style list-patches requires `--patches`)
   - `reseam-cli` (native Reseam CLI with signed `.reseam` bundles)

   Override maps use unordered `KEY=value` pairs in a single string. With current ReVanced and Morphe, use explicit
   `true` or `false` for listing toggles you override. For example, `INDEX=--index=true` enables indices and
   `INDEX=--index=false` disables them. Omit the override to keep the profile default.

   Legacy example for a CLI that uses positional patch bundles and these short flags:

   ```ini
   GLOBAL_CLI_LPARGS="CMD=list-patches INDEX=-i PACKAGES=-p UNIVERSAL=-u VERSIONS=-v OPTIONS=-o PATCHES=__POSITIONAL__ PATCHES_POST="
   GLOBAL_CLI_PARGS="CMD=patch PATCHES=-p PATCHES_POST= ENABLED=-e DISABLED=-d OPTIONS=-O PURGE=--purge KEYSTORE=--keystore KEYSTORE_OLD='--keystore-entry-alias=alias --keystore-entry-password=ReVanced --keystore-password=ReVanced' EXCLUSIVE=--exclusive APK=__POSITIONAL__ OUTPUT=-o FORCE=--force RIP_LIB=--rip-lib"
   ```

   `PATCHES_POST` is an optional companion argument appended after every patch bundle (used by ReVanced v6 with `-b`).
   Java builds ignore `FILTER_PACKAGE_NAME` so the builder can see every patch the CLI may run. Use `PATCH_SELECTION` to select patches.
   `FORCE` is only passed when `<APP_NAME>_VERSION` picks a version other than the recommended one, or when
   the APK version is not listed by the patch bundles. Otherwise the CLI skips patches that do not support the version. Use `EXTRA_FLAGS` for any other flags that should always be passed.
   App-level overrides are also supported and take precedence:

   ```ini
   YOUTUBE_CLI_ARGSF=morphe-cli
   YOUTUBE_CLI_LPARGS="PATCHES=--patches INDEX=--index=true"
   YOUTUBE_CLI_PARGS="PATCHES=-p STRIPLIBS=--striplibs EXTRA_FLAGS='--continue-on-error'"
   ```

   **Reseam example** (select `youtube` in `PATCH_APPS`):

   ```ini
   YOUTUBE_CLI_DL=https://github.com/Reseam/reseam/releases/latest
   YOUTUBE_PATCHES_DL=https://github.com/Reseam/patches/releases/latest
   ```

   No separate bundle signer or keystore settings are required. See [APK signing](#global-keystore-file-name) for custom keys.

   The prebuilt CLI requires an x64 Linux or Windows builder with Java 17 or newer. Outside Docker,
   install Android SDK Build Tools and set `ANDROID_HOME`. For standalone tools, set `APKSIGNER_JAR`
   and put `aapt2` on `PATH`. Set `BCPROV_JAR` for BKS keystores if Bouncy Castle is not installed.

8. <a id="global-keystore-file-name"></a>**APK signing**

   To sign with a keystore supplied entirely through the environment, set these variables locally.
   In GitHub Actions, use individual repository secrets prefixed with `SECRET_`, such as
   `SECRET_GLOBAL_KEYSTORE_BASE64`. Inline signing works with ReVanced, Morphe and Reseam.

   ```ini
   GLOBAL_KEYSTORE_BASE64=<base64-encoded-keystore>
   GLOBAL_KEYSTORE_PASSWORD=<store-password>
   # GLOBAL_KEY_PASSWORD=<entry-password-if-different>
   # GLOBAL_KEYSTORE_ALIAS=<alias-if-needed>
   ```

   Encode an existing PKCS#12, JKS or BKS keystore as base64. On PowerShell, use
   `[Convert]::ToBase64String([IO.File]::ReadAllBytes((Resolve-Path './signing.p12').Path))`.
   Base64 is not encryption. Keep the value and its passwords in secrets, not in Git. The builder
   uses a temporary file for `apksigner` and removes it after signing. It does not need a keystore
   file in the checkout. If the entry password is omitted, it defaults to the store password.
   Do not run the repository's secret export workflow with `ALL` enabled when using signing secrets.

   Use `<APP_NAME>_KEYSTORE_BASE64` and the matching app-prefixed credentials for an app override.
   An app-level source takes precedence over a global source. Set only one of `KEYSTORE_BASE64`
   and `KEYSTORE_FILE_NAME` at each scope. `OLD_KEY` does not apply to inline signing.

   Reseam also uses the password and alias settings above for file-based signing.
   For file-based signing, you can provide your own keystore by
   placing it inside `/apks` folder. And adding the filename of `keystore-file` in `.env` file or in `ENVS` in `GitHub
secrets` in the format -
   ```ini
    GLOBAL_KEYSTORE_FILE_NAME=revanced.keystore
   ```
   Tool also support providing secret key at app level. You can sign A app with X key while signing B with Y
   key.<br>
   Example:
   ```ini
    YOUTUBE_KEYSTORE_FILE_NAME=youtube.keystore
   ```
   Note - If you are using your own keystore and it was generated with cli v4, add
   Example:
   ```ini
    GLOBAL_OLD_KEY=False
   ```
   If you are using different key for different apps. You need to specify at app level.
   ```ini
   YOUTUBE_OLD_KEY=False
   ```
9. <a id="global-options-file"></a>If you don't want to use default `apks/options.yml` file. You can
   provide your own by placing it inside `apks` folder and adding the name of `options-file` in `.env` file
   or in `ENVS` in `GitHub secrets` in the format.

   ```ini
    GLOBAL_OPTIONS_FILE=my_options.yml
   ```

   Tool also supports configuring at app level with file as well as raw options (overrides).<br>

   Example:

   ```ini
    YOUTUBE_OPTIONS_FILE=my_cool_yt_options.yml
    YOUTUBE_OPTIONS_RAW="
    Custom branding:
      App name: YouTube
      Some setting: some value
    "
   ```

   **Options Merging & Precedence** — Options are resolved at three levels, each overriding the previous:

   ```
   Level 1: INI defaults from env vars / [custom GitHub secrets](extras.md#custom-secrets)
   Level 2: YAML file (per-app with merging)
   Level 3: RAW string overrides (highest priority)
   ```

   When an app-specific options file is provided, its contents are **merged** with the global options file instead of replacing it. App-specific options override global options for the same patch/option key, while all non-conflicting global options are preserved.

   **Options Merging Example:**
   If your global `options.yml` defines Theme and SponsorBlock options, and your app-specific `my_cool_yt_options.yml` contains only a custom package name entry, the final merged set will include all three:

   ```
   Global options.yml         App options.yml           Final Merged Options
   ┌─────────────────┐       ┌─────────────────┐       ┌─────────────────┐
   │ Theme           │       │ Change package  │  =>   │ Theme           │
   │ SponsorBlock    │   +   │ name            │       │ SponsorBlock    │
   │ Custom branding │       └─────────────────┘       │ Change package  │
   └─────────────────┘                                 │ name            │
                                                       └─────────────────┘
   ```

   RAW overrides (Level 3) are applied on top of the merged result, giving you fine-grained control without duplicating entire option files.

   In ReVanced and Morphe, enabled patches that share a name and option key in the same CLI scope must use one value for that key.

   Note that this customization isn't available in the `RVX-Builds` tasker project. For now, use the `Universal` option
   for Patch Options to include options.yml entries from all patch resources being used.

10. <a id="global-archs-to-build"></a>You can build only for a particular arch in order to get smaller apk files. This
    can be done with by adding comma separated `ARCHS_TO_BUILD` in `.env` file or `ENVS` in `GitHub secrets` in the
    format.

    ```ini
     GLOABAL_ARCHS_TO_BUILD=arm64-v8a,x86_64
    ```

    Tool also support configuring at app level.<br>

    Example:

    ```ini
     YOUTUBE_ARCHS_TO_BUILD=arm64-v8a,armeabi-v7a
    ```

    _Note_ -
    1. Possible values are: `arm64-v8a`,`armeabi-v7a`,`x86_64`,`x86`.
    2. Make sure the patching resource (CLI) support this feature.

11. <a id="extra-files"></a>If you want to include any extra file (apks only) to the Github upload (releases). Set comma arguments
    in `.env` file or in `ENVS` in `GitHub secrets` in the format -
    ```ini
    EXTRA_FILES=<url>@<appName>.apk
    ```
    Example:
    ```ini
     EXTRA_FILES=https://github.com/inotia00/mMicroG/releases/latest@Mmicrog.apk,https://github.com/inotia00/VancedMicroG/releases/tag/v0.2.27.230755@Vmicrog.apk
    ```
12. <a id="patch-selection"></a>Select patches with `<APP_NAME>_PATCH_SELECTION` in `.env` or `ENVS`:
    ```ini
    YOUTUBE_PATCH_SELECTION=DEFAULT,+clone-app,-dynamic-color
    ```
    The first clause sets the base for **all bundles**: `DEFAULT` selects patches marked enabled
    by their maintainers, `APP` selects every app-specific patch but no universal patches,
    `ALL` selects every listed patch, and `NONE` selects none. Omitting the variable uses
    `DEFAULT`. The remaining comma-separated clauses add (`+`) or remove (`-`) matching patches. When several clauses match, the last one wins. A leading base clause is
    optional, so `+clone-app` also starts from `DEFAULT`.

    For example, `YOUTUBE_PATCH_SELECTION=APP` selects all app-specific patches without
    universal patches. Universal patches usually are not enabled by default, so they need
    `ALL` or an explicit `+patch-name` clause. `NONE,+patch-name` selects only the named patch.

    Within the selected bundles, an unqualified name matches app-specific patches first. If none match,
    it matches universal patches. Use `+app:clone-app` or `-universal:clone-app` to specify the patch
    kind. Add a bundle selector first to combine the two, as in `+2:universal:clone-app`.
    To target one bundle, prefix its 1-based position and a colon after `+` or `-`:
    ```ini
    YOUTUBE_PATCH_SELECTION=DEFAULT,+2:clone-app,-1-3:disable-ads,+^1:some-patch
    ```
    Selectors support `N` (one bundle), `N-M` (inclusive range), `^` (all except the
    selected bundles), and `*` (all bundles). The base clause always applies to the entire app.
    Bundle-scoped base clauses such as `2:DEFAULT` are not supported.

    The old `<APP_NAME>_INCLUDE_PATCH` and `<APP_NAME>_EXCLUDE_PATCH` variables still work
    temporarily. They use `APP` as the base with `+` and `-` overrides. Their use emits a
    deprecation warning.
    If `<APP_NAME>_PATCH_SELECTION` is set, it takes precedence. Migrate old `EXCEPT::`
    allowlists to `NONE,+patch-name`.

    Patch names are normalized to lowercase dash-separated form by default:
    ```
    "Fix /s/ links"                  →  fix-s-links
    "Enable Android debugging"       →  enable-android-debugging
    "Custom Branding Icon (fork)"    →  custom-branding-icon-fork
    "Hide 'premium' banner!"         →  hide-premium-banner
    ```
    Set `GLOBAL_NORMALIZE_PATCH_NAMES=False` or `<APP_NAME>_NORMALIZE_PATCH_NAMES=False`
    to match the source's exact names instead.
13. <a id="app-version"></a>**App version**

    - **Unset or empty:** Use the newest version advertised by the patch bundles that the source
      can provide. If the bundles name no versions, use the source's `latest`.
    - **Exact version:** Request that version. If the APK manifest can be read and reports a
      different version, reject the APK.
    - **`latest`:** Ask the selected source for its newest build without filtering by the patch
      bundles' version list. APKMirror looks for a stable release. Other sources may return
      prereleases. Explicit `latest` is experimental and runs the backend with its version-check override.

    ```ini
    YOUTUBE_VERSION=17.31.36
    TWITTER_VERSION=latest
    ```

    For direct URLs and local APKs, `latest` uses the supplied artifact and reads its version from
    the manifest. It does not look for a newer file elsewhere. Build names and metadata use the
    resolved version when available.
14. <a id="app-dl"></a>If you have your personal source for apk to be downloaded. You can also provide that and tool
    will not scrape links from apk sources. Add `dl` in `.env` file or in `ENVS` in `GitHub secrets` in
    the format -
    ```ini
    <APP_NAME>_DL=<direct-app-download>
    ```
    Example:
    ```ini
    YOUTUBE_DL=https://d.apkpure.com/b/APK/com.google.android.youtube?version=latest
    ```
    Use a direct APK or split archive URL. A concrete version must match the APK manifest when
    that version can be read. Set `<APP_NAME>_VERSION=latest` to accept the version at that URL.
15. <a id="telegram-support"></a>For Telegram Upload.
    1. Set up a telegram channel, send a message to it and forward the message to
       this telegram [bot](https://t.me/username_to_id_bot)
    2. Copy `id` and save it to `TELEGRAM_CHAT_ID`<br>
       <img src="https://i.imgur.com/22UiaWs.png" width="300" style="left"><br>
    3. `TELEGRAM_BOT_TOKEN` - Telegram provides BOT_TOKEN. It works as sender. Open [bot](https://t.me/BotFather) and
       create one copy api key<br>
       <img src="https://i.imgur.com/A6JCyK2.png" width="300" style="left"><br>
    4. `TELEGRAM_API_ID` - Telegram API_ID is provided by telegram [here](https://my.telegram.org/apps)<br>
       <img src="https://i.imgur.com/eha3nnb.png" width="300" style="left"><br>
    5. `TELEGRAM_API_HASH` - Telegram API_HASH is provided by telegram [here](https://my.telegram.org/apps)<br>
       <img src="https://i.imgur.com/7n5k1mp.png" width="300" style="left"><br>
    6. After Everything done successfully a part of the actions secrets of the repository may look like<br>
       <img src="https://i.imgur.com/Cjifz1M.png" width="400">
16. Configuration defined in `ENVS` in `GitHub secrets` will override the configuration in `.env` file. You can use this
    fact to define your normal configurations in `.env` file and sometimes if you want to build something different just
    once, add it in `GitHub secrets`.<br>
    Or you can ignore what I wrote in above configs and always use `GitHub secrets`.<br><br>
    **Note - If you want to use or will be using `Automated` method to patch, please do not define anything inside `ENVS`.**
17. <a id="virus-total"></a>You can scan your built apks files with VirusTotal. For that, Add `VT_API_KEY` in `[custom GitHub secrets](extras.md#custom-secrets)`.
18. <a id="reddit-client"></a>If you want to patch reddit apps using your own Client ID. You can provide your Client ID
    as secret `REDDIT_CLIENT_ID` in `[custom GitHub secrets](extras.md#custom-secrets)`.
19. <a id="apprise"></a>[Apprise](https://github.com/caronc/apprise)<br>
    We also have apprise support to upload built apk anywhere. To use apprise, add below envs in `[custom GitHub secrets](extras.md#custom-secrets)`.
    ```ini
    APPRISE_URL=tgram://bot-token/chat-id
    APPRISE_NOTIFICATION_BODY=What a great Body
    APPRISE_NOTIFICATION_TITLE=What a great title
    ```
20. <a id="sample-env"></a>Sample Envs

    <img src="https://i.imgur.com/FxOtiGs.png" width="600" style="left">

    Here's the [another sample](/.env.example) in file format.<br>
    Lines starting with `#` are comments. Leave `APP_NAME_VERSION` unset to use the patch bundles' recommendation.

21. <a id="workflow-permission"></a>Make your Action has write access. If not click here: https://github.com/OWNER/REPO/settings/actions. In the bottom give read and write access to Actions.

    <img src="https://i.imgur.com/STSv2D3.png" width="400">

    You may also require to [enable scheduled workflows](extras.md#scheduled-workflows) for the first time.

22. <a id="obtainium"></a>[Obtainium](https://github.com/ImranR98/Obtainium)<br>
    We support generating HTML files for Obtainium to scrape and download the latest patched APKs directly from your
    GitHub Releases. Enable this only when you are comfortable exposing a public APK discovery URL for your fork or
    self-hosted setup. Add below envs in `.env` file or in `ENVS` in `GitHub secrets` in the format
    ```ini
    OBTAINIUM_EXPORT=true
    ```
    This will generate an `obtainium_sources/` folder in the `changelogs` branch containing HTML files (e.g., `youtube.html`).
    You can then add the raw GitHub URL of these HTML files to Obtainium as an "HTML" source.
    Example URL: `https://raw.githubusercontent.com/<user>/<repo>/changelogs/obtainium_sources/youtube.html`
    Obtainium's HTML source can use the APK link hash as its release ID, so patch-only updates are detected through
    the generated release asset name without requiring a custom version extraction regex.

    **Optional Configuration**:
    ```ini
    OBTAINIUM_GITHUB_TAG=latest
    ```
    By default, links point to the `latest` release. If you want to link to a specific tag, set this variable.
    > **Warning**: Ensure your CI workflow is configured to release with the exact tag you specify. The default CI uses dynamic timestamp-based tags.

    **Private Export** — Instead of (or in addition to) exporting to the `changelogs` branch, you can configure
    per-app GitHub Releases in a private repository for use with Obtainium's GitHub source:
    ```ini
    OBTAINIUM_GH_PRIVATE_EXPORT=<owner>/<private-repo>
    ```
    > **Setup**: Create a [**repository variable**](https://github.com/USER/REPO/settings/variables/new)
    > named `VAR_OBTAINIUM_GH_PRIVATE_EXPORT` (not a secret) with the value `owner/private-repo-name`.
    > The CI strips the `VAR_` prefix and writes `OBTAINIUM_GH_PRIVATE_EXPORT` to `.env`.

     This requires:
     - A `SECRET_GITHUB_PAT` secret with `repo` scope for creating releases and pushing configs.

     On each build, the CI will:
     1. Create per-app GitHub Releases in the private repo (one tag per app, force-updated each build).
     2. Push JSON configs (`obtainium_sources/json/`) to the `repo` branch of the private repo.
     3. The private repo auto-generates a README table and `combined.json` for bulk import.

     **JSON Configs** — Per-app JSON configs (e.g., `youtube.json`) are generated alongside the
     HTML sources. These configs use Obtainium's GitHub source type with per-app release filtering
     (`filterReleaseTitlesByRegEx`, `apkFilterRegEx`) and a pseudo-version combining the upstream version,
     a per-version build revision (starting at 0), and six characters of `BuildHash`. Add the
     private repo to Obtainium as a GitHub source — Obtainium's built-in authentication handles
     private repo access automatically.

     A `combined.json` aggregates all apps into one file for bulk import.

23. <a id="prowl-browser-service"></a>Prowl browser service

    Browser-backed retries run through the separate Prowl service. Compose supplies the default endpoint:

    ```ini
    PROWL_URL=http://prowl:8191
    ```

    Set `PROWL_URL` to another absolute HTTP or HTTPS origin only when Prowl runs outside the Compose network.

    `scripts/prepare-prowl.sh` pulls the private image tagged with the ref in `.prowl-version` without the version's leading `v` (e.g., `v1.1.0` → `1.1.0`) and tags it as `prowl:local`. If that tag is unavailable, it builds the public source at the same ref. `PROWL_REF` overrides both defaults for a one-off run; override either source explicitly when needed:

    ```ini
    PROWL_IMAGE=ghcr.io/imxeren/prowl:<ref>
    # Or point at a tag, branch, or commit instead of the pinned ref
    PROWL_BUILD_CONTEXT=https://github.com/IMXEren/prowl.git#<ref>
    # PROWL_BUILD_CONTEXT=../prowl
    ```

    Set `PROWL_FONTS_CONTEXT` to a directory containing `fonts.zip` to install the extra Windows font set into that fallback build:

    ```ini
    PROWL_FONTS_CONTEXT=./resources
    ```

    Run `./run.sh`; the resulting `prowl:local` image stays local and is never published by rvx-builds.

    `./run.sh` also loads the latest [uBO Lite](https://github.com/uBlockOrigin/uBOL-home) into Prowl's browser.
    It is downloaded once into the `prowl-extensions` volume. Remove that volume to fetch a newer release.
