"""Revanced Patches."""

import contextlib
from typing import Any, ClassVar, Self, cast

from loguru import logger

from src.apks.variant_sorter import Arch
from src.apks.version_selector import LATEST_APK_VERSION
from src.apks.version_sorter import VersionSorter
from src.exceptions import AppNotFoundError
from src.patchers import patcher_for
from src.structs.patches import CompatiblePackage, OptionInfo, PatchInfo
lazy from src.app import APP
lazy from src.config import BuilderConfig


class Patches(object):
    """Revanced Patches."""

    revanced_package_names: ClassVar[dict[str, str]] = {
        "com.reddit.frontpage": "reddit",
        "com.duolingo": "duolingo",
        "com.ss.android.ugc.trill": "tiktok",
        "com.zhiliaoapp.musically": "musically",
        "com.twitter.android": "twitter",
        "de.dwd.warnapp": "warnwetter",
        "com.spotify.music": "spotify",
        "com.awedea.nyx": "nyx-music-player",
        "ginlemon.iconpackstudio": "icon_pack_studio",
        "com.ticktick.task": "ticktick",
        "tv.twitch.android.app": "twitch",
        "co.windyapp.android": "windy",
        "org.totschnig.myexpenses": "my-expenses",
        "com.backdrops.wallpapers": "backdrops",
        "com.ithebk.expensemanager": "expensemanager",
        "net.dinglisch.android.taskerm": "tasker",
        "net.binarymode.android.irplus": "irplus",
        "com.vsco.cam": "vsco",
        "com.zombodroid.MemeGenerator": "meme-generator-free",
        "com.teslacoilsw.launcher": "nova_launcher",
        "eu.faircode.netguard": "netguard",
        "com.instagram.android": "instagram",
        "com.nis.app": "inshorts",
        "pl.solidexplorer2": "solidexplorer",
        "com.adobe.lrmobile": "lightroom",
        "com.facebook.orca": "messenger",
        "com.google.android.apps.recorder": "grecorder",
        "tv.trakt.trakt": "trakt",
        "com.candylink.openvpn": "candyvpn",
        "com.sony.songpal.mdr": "sonyheadphone",
        "io.yuka.android": "yuka",
        "free.reddit.news": "relay",
        "com.rubenmayayo.reddit": "boost",
        "com.andrewshu.android.reddit": "rif",
        "com.laurencedawson.reddit_sync": "sync",
        "ml.docilealligator.infinityforreddit": "infinity",
        "me.ccrama.redditslide": "slide",
        "com.onelouder.baconreader": "bacon",
        "com.google.android.youtube": "youtube",
        "com.google.android.apps.youtube.music": "youtube_music",
        "com.mgoogle.android.gms": "microg",
        "jp.pxv.android": "pixiv",
        "com.strava": "strava",
        "o.o.joey": "joey",
        "com.spotify.lite": "spotify-lite",
        "com.scb.phone": "scbeasy",
        "com.tumblr": "tumblr",
        "com.myfitnesspal.android": "fitnesspal",
        "com.facebook.katana": "facebook",
        "io.syncapps.lemmy_sync": "lemmy-sync",
        "com.xiaomi.wearable": "xiaomi-wearable",
        "com.google.android.apps.photos": "photos",
        "com.amazon.mShop.android.shopping": "amazon",
        "com.bandcamp.android": "bandcamp",
        "com.google.android.apps.magazines": "magazines",
        "com.rarlab.rar": "winrar",
        "com.soundcloud.android": "soundcloud",
        "de.stocard.stocard": "stocard",
        "at.willhaben": "willhaben",
        "ch.protonmail.android": "proton-mail",
        "com.amazon.avod.thirdpartyclient": "prime-video",
        "com.cricbuzz.android": "cricbuzz",
        "com.crunchyroll.crunchyroid": "crunchyroll",
        "com.instagram.barcelona": "threads",
        "com.nousguide.android.orftvthek": "orf-on",
        "com.pandora.android": "pandora",
        "it.ipzs.cieid": "cieid",
        "ml.docilealligator.infinityforreddit.patreon": "infinity-patreon",
        "ml.docilealligator.infinityforreddit.plus": "infinity-plus",
        "de.gmx.mobile.android.mail": "gmx",
        "ch.protonvpn.android": "proton-vpn",
        "com.adobe.photoshopmix": "photoshop-mix",
        "com.disney.disneyplus": "disney-plus-fire-tv",
        "com.ebay.kleinanzeigen": "kleinanzeigen",
        "com.letterboxd.letterboxd": "letterboxd",
        "com.microsoft.office.officelens": "microsoft-lens",
        "com.mobilefootie.wc2010": "fotmob",
        "com.nothing.smartcenter": "nothing-x",
        "com.peacocktv.peacockandroid": "peacock-tv",
        "com.sbs.ondemand.tv": "sbs-android-tv",
        "com.sec.android.app.fm": "samsung-radio",
        "com.viber.voip": "rakuten-viber",
        "at.gv.oe.app": "id-austria",
        "com.microblink.photomath": "photomath",
    }

    @staticmethod
    def get_package_name(app: str) -> str:
        """The function `get_package_name` takes an app name as input and returns the corresponding package name.

        Parameters
        ----------
        app : str
            The `app` parameter is a string that represents the name of an app.

        Returns
        -------
            a string, which is the package name corresponding to the given app name.
        """
        for package, app_name in Patches.revanced_package_names.items():
            if app_name.upper() == app.upper():
                return package
        msg = f"App {app} not supported officially yet. Please provide package name in env to proceed."
        raise AppNotFoundError(msg)

    @staticmethod
    def support_app() -> dict[str, str]:
        """The function returns a dictionary of supported app IDs.

        Returns
        -------
            a dictionary of supported apps.
        """
        return Patches.revanced_package_names

    def _list_patches(self: Self, config: BuilderConfig, app: APP, bundle_name: str) -> list[dict[Any, Any]]:
        patcher = patcher_for(getattr(app, "effective_cli_argsf", ""))
        listing = patcher.list_patches(
            config.temp_folder / app.resource["cli"]["file_name"],
            config.temp_folder / bundle_name,
            app.cli_lp_args,
        )
        if listing.signer and listing.signer not in self.bundle_signers:
            self.bundle_signers.append(listing.signer)
        return listing.patches

    def fetch_patches(self: Self, config: BuilderConfig, app: APP) -> None:
        """The function fetches patches from a JSON file.

        Parameters
        ----------
        config : BuilderConfig
            The `config` parameter is of type `BuilderConfig` and represents the configuration for the
        application.
        app : APP
            The `app` parameter is of type `APP`. It represents an instance of the `APP` class.
        """
        self.patches_dict[app.app_name] = []

        # Handle multiple patch bundles
        if hasattr(app, "patch_bundles") and app.patch_bundles:
            for bundle in app.patch_bundles:
                patches = self._list_patches(config, app, bundle["file_name"])
                self.listed_bundles[bundle["file_name"]] = patches
                self._process_patches([{**p, "bundle_file": bundle["file_name"]} for p in patches], app)
        elif "patches" in app.resource:
            # Fallback to single bundle for backward compatibility
            patches = self._list_patches(config, app, app.resource["patches"]["file_name"])
            self._process_patches(patches, app)

        app.no_of_patches = len(self.patches_dict[app.app_name])

    def _create_option_list(self: Self, options: list[dict[str, Any]] | None) -> list[OptionInfo]:
        """Create a list of option dictionary with the required fields.

        Parameters
        ----------
        options : list[dict[str, Any]] | None
            list of option data, fields are what parsed from `patches_gen`

        Returns
        -------
        list[OptionInfo]
            list of option typed-dicts
        """
        return [OptionInfo(**cast("OptionInfo", opt)) for opt in options] if options else []

    def _get_preferred_version(self: Self, version: str | list[str] | None) -> str:
        """Get the preferred version from a list of versions or a single version.

        Currently, it returns the latest version (for list of versions).
        """
        if isinstance(version, list) and version:
            return max(version, key=VersionSorter.sorting_key)
        if isinstance(version, str) and version:
            return version
        return "all"

    def _create_patch_dict(
        self: Self,
        patch: dict[Any, Any],
        app_name: str,
        version: str | list[str] | None,
    ) -> PatchInfo:
        """Create a patch dictionary with the required fields.

        Parameters
        ----------
        patch : dict[Any, Any]
            The patch data
        app_name : str
            The app name or package name
        version : str | list[str] | None
            The version information

        Returns
        -------
        PatchInfo
            Patch information as a typed-dict
        """
        preferred_version = self._get_preferred_version(version)

        options = self._create_option_list(patch["options"])
        info = PatchInfo(
            name=patch["name"],
            description=patch["description"],
            app=app_name,
            version=preferred_version,
            options=options,
            bundle_file=patch.get("bundle_file"),
            enabled=patch.get("use", False),
        )
        if "cli_ref" in patch:
            info["cli_ref"] = patch["cli_ref"]
        if "cli_index" in patch:
            info["cli_index"] = patch["cli_index"]
        return info

    @staticmethod
    def select_recommended_version(versions: list[str]) -> str:
        """Choose the newest advertised version while retaining its original name."""
        return max(versions, key=VersionSorter.sorting_key)

    @staticmethod
    def get_compatible_versions(app: APP) -> list[str]:
        """Return the patch-compatible versions, newest first by code or version name."""
        return sorted(
            app.compatible_versions,
            key=lambda version: VersionSorter.candidate_key(version, app.compatible_version_codes, app.archs_to_build),
            reverse=True,
        )

    def _is_duplicate_patch(self: Self, patch_name: str, app_name: str) -> bool:
        """Check if patch already exists to avoid duplicates.

        Parameters
        ----------
        patch_name : str
            The name of the patch to check
        app_name : str
            The app name to check in

        Returns
        -------
        bool
            True if patch already exists
        """
        return any(existing["name"] == patch_name for existing in self.patches_dict[app_name])

    def _process_universal_patch(self: Self, patch: dict[Any, Any]) -> None:
        """Process a universal patch (no compatible packages).

        Parameters
        ----------
        patch : dict[Any, Any]
            The patch data
        """
        patch_dict = self._create_patch_dict(patch, "universal", "all")
        self.patches_dict["universal_patch"].append(patch_dict)

    def _process_app_specific_patch(self: Self, patch: dict[Any, Any], app: APP) -> None:
        """Process patches that are specific to certain apps.

        Parameters
        ----------
        patch : dict[Any, Any]
            The patch data
        app : APP
            The app instance
        """
        compatible_packages: list[CompatiblePackage] = patch["compatiblePackages"]
        for compatible_package in compatible_packages:
            package_name = compatible_package["name"]
            versions = compatible_package["versions"]

            if app.package_name == package_name:
                # Capture the union of compatible versions for the version-fallback system.
                app.compatible_versions.update(compatible_package.get("versions") or [])
                for version, abi_codes in compatible_package.get("version_codes", {}).items():
                    merged = app.compatible_version_codes.setdefault(version, {})
                    for arch, codes in abi_codes.items():
                        merged.setdefault(Arch(arch), set()).update(codes)
                patch_dict = self._create_patch_dict(patch, package_name, versions)
                # Do NOT deduplicate by name here.  Bundle-scoped exclude selectors
                # (e.g. ``2:some-patch``) rely on each bundle retaining its own copy
                # tagged with ``bundle_file``.  Dedup would silently discard later
                # copies and break those selectors.
                self.patches_dict[app.app_name].append(patch_dict)

    def _process_patches(self: Self, patches: list[dict[Any, Any]], app: APP) -> None:
        """Process patches from a single bundle and add them to the patches dict.

        Parameters
        ----------
        patches : list[dict[Any, Any]]
            List of patches from a bundle
        app : APP
            The app instance
        """
        for patch in patches:
            packages = patch["compatiblePackages"]
            if not packages or (patch.get("universal") and not any(p["name"] == app.package_name for p in packages)):
                self._process_universal_patch(patch)
            else:
                self._process_app_specific_patch(patch, app)

    def __init__(self: Self, config: BuilderConfig, app: APP) -> None:
        self.patches_dict: dict[str, list[PatchInfo]] = {"universal_patch": []}
        self.bundle_signers: list[str] = []
        self.listed_bundles: dict[str, list[dict[Any, Any]]] = {}
        self.fetch_patches(config, app)

    def get(self: Self, app: str) -> tuple[list[PatchInfo], str]:
        """The function `get` returns all patches and version for a given application.

        Parameters
        ----------
        app : str
            The `app` parameter is a string that represents the name of the application for which you want
        to retrieve patches.

        Returns
        -------
            a tuple containing two elements. The first element is a list of dictionaries representing
        patches for the given app. The second element is a string representing the version of the
        patches.
        """
        patches = self.patches_dict[app]
        version = LATEST_APK_VERSION
        with contextlib.suppress(StopIteration):
            version = next(i["version"] for i in patches if i["version"] != "all")
        return patches, version

    def _is_experimental_version(self: Self, app_version: str, recommended_version: str) -> bool:
        """Check if the app version is experimental (different from recommended).

        Parameters
        ----------
        app_version : str
            The requested app version
        recommended_version : str
            The recommended version from patches

        Returns
        -------
        bool
            True if the version is experimental
        """
        return app_version == LATEST_APK_VERSION or app_version != recommended_version

    def get_app_configs(self: Self, app: APP) -> list[PatchInfo]:
        """The function `get_app_configs` returns configurations for a given app.

        Parameters
        ----------
        app : "APP"
            The "app" parameter is the name of the application for which you want to get the
        configurations.

        Returns
        -------
            the total_patches, which is a list of dictionaries containing information about the patches for
        the given app. Each dictionary in the list contains the keys "Patches", "Version", and
        "Experimental".
        """
        total_patches, recommended_version = self.get(app=app.app_name)
        candidates = self.get_compatible_versions(app)
        if candidates:
            recommended_version = candidates[0]
        experiment = False

        if app.app_version:
            logger.debug("Picked {} version {} from env.", app.app_name, app.app_version)
            experiment = self._is_experimental_version(app.app_version, recommended_version)
            recommended_version = app.app_version

        app.app_version = recommended_version
        app.experiment = experiment
        return total_patches
