"""Revanced Parser."""

import re
import threading
from functools import partial
from pathlib import Path
from subprocess import PIPE, STDOUT, Popen
from time import perf_counter
from typing import Any, Self

from loguru import logger
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from src._bundle_selector import PatchBase, PatchScope, normalize_patch_name, parse_selector
from src.apks.abi import read_apk_abis
from src.apks.signing import sign_apk, signing_subprocess_env
from src.cli_args import append_cli_argument, is_arg_enabled
from src.exceptions import PatchingFailedError
from src.patchers import DEFAULT_CLI_PROFILE, patcher_for
from src.signals import get_process_cancel_token
from src.structs.patches import LoadedOption, LoadedPatchOption, PatchInfo
from src.structs.secret import SecretStr
from src.utils import possible_archs
lazy from src.app import APP
lazy from src.config import BuilderConfig
lazy from src.patches import Patches

type _NameScope = tuple[str | None, str]


class Parser(object):
    """Revanced Parser."""

    def __init__(self: Self, patcher: Patches, config: BuilderConfig) -> None:
        # list[str] -> list of args for the patch
        # str -> patch name
        self._PATCHES: list[str | list[str]] = []
        self._BUNDLE_PATCHES: dict[str | None, list[str | list[str]]] = {}
        self._EXCLUDED: list[str] = []
        self._bundle_index_map: dict[str, int] = {}
        self._option_secrets: set[str] = set()
        self.patcher = patcher
        self.config = config
        # We initialize with default patch argument templates and update them per app profile when needed.
        self._backend = patcher_for(DEFAULT_CLI_PROFILE)
        self._patch_args: dict[str, list[str]] = dict(self._backend.patch_args)
        # These cached templates keep include/exclude logic simple and profile-aware.
        self._options_arg: list[str] = self._patch_args["OPTIONS"]
        self._enable_arg: list[str] = self._patch_args["ENABLED"]
        self._disable_arg: list[str] = self._patch_args["DISABLED"]

    def _remember_option_secrets(self: Self, value: object) -> None:
        if isinstance(value, str):
            self._option_secrets.update(filter(None, value.splitlines()))
        elif isinstance(value, list):
            for item in value:
                self._remember_option_secrets(item)

    def _resolve_option_env(self: Self, value: str) -> tuple[bool, SecretStr | None]:
        """Resolve an option's environment reference without changing literals."""
        if not value.startswith("$__") or not value.endswith("__"):
            return False, None
        key = value[3:-2]
        logger.info("[OPTIONS] Getting option value from env var: '{}'", key)
        raw = self.config.env.str(key, None)
        if raw is None:
            logger.warning("[OPTIONS] Option env var '{}' is not set.", key)
            return True, None
        self._remember_option_secrets(raw)
        return True, SecretStr(raw)

    def _configure_patch_args(self: Self, app: APP) -> None:
        """Load per-app patch argument templates before constructing commands."""
        self._backend = patcher_for(getattr(app, "effective_cli_argsf", DEFAULT_CLI_PROFILE))
        # We copy app-resolved mapping so local mutations never alter APP-level configuration.
        self._patch_args = dict(app.cli_p_args)
        # These templates are reused in multiple methods and must match the current app profile.
        self._options_arg = self._patch_args["OPTIONS"]
        self._enable_arg = self._patch_args["ENABLED"]
        self._disable_arg = self._patch_args["DISABLED"]

    def include(self: Self, patch: PatchInfo, option_args: list[str], *, index: int | None = None) -> None:
        """Enable a patch and attach its formatted options."""
        enabled = self._enable_arg if index is None else self._index_arg("ENABLED_INDEX", patch)
        reference = patch.get("cli_ref", patch["name"]) if index is None else str(index)
        items: list[str | list[str]] = [enabled, reference]
        for argument in option_args:
            items.extend([self._options_arg, argument])
        self._PATCHES[:0] = items
        if (bundle := patch.get("bundle_file")) is not None:
            self._BUNDLE_PATCHES.setdefault(bundle, [])[:0] = items

    def _option_arguments(
        self: Self,
        patches: list[PatchInfo],
        options_list: list[LoadedPatchOption],
    ) -> list[str]:
        patch = patches[0]
        configured = self.fetch_patch_options(patch["name"], options_list)
        if configured is None:
            return []
        names: dict[str, set[str]] = {}
        for member in patches:
            for declared in member["options"]:
                for alias in (declared["key"], declared["name"]):
                    names.setdefault(alias, set()).add(declared["key"])
        values: dict[str, list[str]] = {}
        reference = patch.get("cli_ref", patch["name"])
        for option in configured["options"]:
            keys = names.get(option["key"])
            if not keys:
                logger.warning("No option key {} for patch {}.", option["key"], patch["name"])
                continue
            for key in sorted(keys):
                args = self._backend.option_values(reference, key, option.get("value"), self._resolve_option_env)
                if values.setdefault(key, args) != args:
                    msg = f"Conflicting values for option {key!r} on patch {patch['name']!r}."
                    raise PatchingFailedError(msg)
        return [argument for args in values.values() for argument in args]

    def exclude(self: Self, patch: PatchInfo, *, index: int | None = None) -> None:
        """The `exclude` function adds a given patch to the list of excluded patches.

        Parameters
        ----------
        patch : PatchInfo
            The patch dict to be excluded.
        """
        bundle_id = patch.get("bundle_file")
        disabled = self._disable_arg if index is None else self._index_arg("DISABLED_INDEX", patch)
        reference = patch.get("cli_ref", patch["name"]) if index is None else str(index)
        self._PATCHES.extend([disabled, reference])
        if bundle_id is not None:
            self._BUNDLE_PATCHES.setdefault(bundle_id, []).extend([disabled, reference])

    def _index_arg(self: Self, key: str, patch: PatchInfo) -> list[str]:
        flags = self._patch_args.get(key, [])
        if not is_arg_enabled(flags):
            msg = f"Cannot distinguish patches named {patch['name']!r} without {key}."
            raise PatchingFailedError(msg)
        return flags

    def get_excluded_patches(self: Self) -> list[str]:
        """The function `get_excluded_patches` is a getter method that returns a list of excluded patches.

        Returns
        -------
            The method is returning a list of excluded patches.
        """
        return self._EXCLUDED

    def get_all_patches(self: Self) -> list[str | list[str]]:
        """The function "get_all_patches" is a getter method that returns the list of all patches.

        Returns
        -------
            The method is returning a list of all patches in the format
            `["-e"], patch1, ["-e", "--some-flag"], patch2, ["-d"], patch2]`
        """
        return self._PATCHES

    def invert_patch(self: Self, name: str) -> bool:
        """The function `invert_patch` takes a name as input, it toggles the status of the patch.

        Parameters
        ----------
        name : str
            The `name` parameter is a string that represents the name of a patch.

        Returns
        -------
            a boolean value. It returns True if the patch name is found in the list of patches and
        successfully inverted, and False if the patch name is not found in the list.
        """
        try:
            name = name.lower().replace(" ", "-")
            indices = [i for i in range(len(self._PATCHES)) if self._PATCHES[i] == name]
            for patch_index in indices:
                if self._PATCHES[patch_index - 1] == self._enable_arg:
                    self._PATCHES[patch_index - 1] = self._disable_arg
                else:
                    self._PATCHES[patch_index - 1] = self._enable_arg
        except ValueError:
            return False
        else:
            return True

    def fetch_patch_options(self: Self, name: str, options_list: list[LoadedPatchOption]) -> LoadedPatchOption | None:
        """The function `fetch_patch_options` finds patch options for the patch.

        Parameters
        ----------
        name : str
            Then `name` parameter is a string that represents the name of the patch.
        options_list : list[LoadedOption]
            Then `options_list` parameter is a list of dictionary that represents the options for all patches.
        """
        return next(
            filter(lambda obj: obj.get("patchName") == name, options_list),
            None,
        )

    def _load_options_from_ymlstr(self: Self, yaml_content: str) -> list[LoadedPatchOption]:
        """Load options from a YAML string.

        Parameters
        ----------
        yaml_content : str
            The YAML content as a string

        Returns
        -------
        list[LoadedPatchOption]
            List of patch options from the YAML content
        """
        yaml = YAML()
        options_yaml: dict[str, dict[str, Any]] = yaml.load(yaml_content)
        options: list[LoadedPatchOption] = []
        for patch_name, patch_options in options_yaml.items():
            options_list: list[LoadedOption] = []
            for option_key, option_value in patch_options.items():
                options_list.append(LoadedOption(key=option_key, value=option_value))
            if len(options_list) > 0:
                options.append(
                    LoadedPatchOption(
                        patchName=patch_name,
                        options=options_list,
                    ),
                )
        return options

    def _load_options_from_file(self: Self, file_name: str) -> list[LoadedPatchOption]:
        """Load options from a single file.

        Parameters
        ----------
        file_name : str
            The options file name

        Returns
        -------
        list[LoadedPatchOption]
            List of patch options from the file
        """
        try:
            with self.config.temp_folder.joinpath(file_name).open() as file:
                yaml_content = file.read()
                return self._load_options_from_ymlstr(yaml_content)
        except FileNotFoundError as e:
            logger.warning(str(e))
            return []

    def _merge_options(
        self: Self,
        base_options: list[LoadedPatchOption],
        override_options: list[LoadedPatchOption],
    ) -> list[LoadedPatchOption]:
        """Merge base with overridden options.

        App-specific options override global options for the same patch name.

        Parameters
        ----------
        base_options : list[LoadedPatchOption]
            Options from the base options file
        override_options : list[LoadedPatchOption]
            Options from the override options file

        Returns
        -------
        list[LoadedPatchOption]
            Merged options list
        """
        # Create a dict keyed by patchName for easy lookup and merging
        merged: dict[str, LoadedPatchOption] = {}

        # Add base options first
        for opt in base_options:
            patch_name = opt.get("patchName")
            if patch_name:
                merged[patch_name] = opt

        # Override/add with app-specific options
        for opt in override_options:
            patch_name = opt.get("patchName")
            if patch_name:
                merged[patch_name] = opt

        return list(merged.values())

    def _load_patch_options(self: Self, app: APP) -> list[LoadedPatchOption]:
        """Load patch options from file.

        Loads global options first, then merges app-specific options on top.
        App-specific options override global options for the same patch name.

        Parameters
        ----------
        app : APP
            The app instance

        Returns
        -------
        list[LoadedPatchOption]
            List of patch options
        """
        # Load global options first
        global_options = self._load_options_from_file(self.config.global_options_file)

        # If app uses a different options file, load and merge it
        if app.options_file != self.config.global_options_file:
            logger.info(f"Loading app-specific options from {app.options_file} and merging with global options")
            app_options = self._load_options_from_file(app.options_file)
            global_options = self._merge_options(global_options, app_options)

        raw = app.options_raw.get_secret_value()
        if raw.strip():
            try:
                inline_options = self._load_options_from_ymlstr(raw)
            except (YAMLError, AttributeError) as exc:
                msg = f"Invalid YAML patch options in {app.app_name.upper()}_OPTIONS_RAW ({type(exc).__name__})."
                raise PatchingFailedError(msg) from None
            for entry in inline_options:
                for option in entry["options"]:
                    self._remember_option_secrets(option.get("value"))
            global_options = self._merge_options(global_options, inline_options)

        return global_options or []

    def _get_bundle_index(self: Self, patch: PatchInfo) -> int | None:
        """Resolve the 1-indexed bundle position for a patch's source bundle."""
        bundle_file = patch.get("bundle_file")
        if bundle_file and bundle_file in self._bundle_index_map:
            return self._bundle_index_map[bundle_file]
        return None

    def _selection(self: Self, patches: list[PatchInfo], app: APP) -> list[bool]:
        """Apply overrides in order, preferring app matches inside each selector's bundle scope."""
        scopes = [PatchScope.UNIVERSAL if patch["app"] == "universal" else PatchScope.APP for patch in patches]
        names = [patch["name"] for patch in patches]
        if app.normalize_patch_names:
            names = [normalize_patch_name(name) for name in names]
        bundles = [self._get_bundle_index(patch) for patch in patches]
        base = app.selection_base
        selected = [
            base == PatchBase.ALL
            or (base == PatchBase.APP and scope == PatchScope.APP)
            or (base == PatchBase.DEFAULT and patch.get("enabled", False))
            for patch, scope in zip(patches, scopes, strict=True)
        ]
        for enable, entry in app.selection_overrides:
            selector = parse_selector(entry)
            matches = [
                i for i, (name, bundle) in enumerate(zip(names, bundles, strict=True)) if selector.matches(name, bundle)
            ]
            scope = selector.scope
            if scope is None:
                scope = PatchScope.APP if any(scopes[i] == PatchScope.APP for i in matches) else PatchScope.UNIVERSAL
            for i in matches:
                if scopes[i] == scope:
                    selected[i] = enable
        return selected

    def _process_patches(
        self: Self,
        patches: list[PatchInfo],
        app: APP,
        options_list: list[LoadedPatchOption],
    ) -> None:
        """Use indices when opposite decisions would share a CLI name selector."""
        selected = self._selection(patches, app)
        if self.config.ci_test:
            # Match the normal command order, where enables are prepended.
            first = next((i for i in reversed(range(len(selected))) if selected[i]), None)
            selected = [i == first for i in range(len(selected))]
            if first is not None:
                logger.info("CI test will enable only {}.", patches[first]["name"])
        keys = [self._backend.selection_key(patch["name"], patch.get("bundle_file")) for patch in patches]
        states: dict[_NameScope, set[bool]] = {}
        for key, enabled in zip(keys, selected, strict=True):
            if key is not None:
                states.setdefault(key, set()).add(enabled)
        options, indexed_options = self._selection_options(patches, app, selected, options_list)
        conflicts = {key for key, values in states.items() if len(values) > 1} | indexed_options
        offsets = self._index_offsets(app) if conflicts else {}
        for patch, key, enabled, option_args in zip(patches, keys, selected, options, strict=True):
            index = None
            if key in conflicts:
                index = patch.get("cli_index")
                if index is None:
                    msg = f"The CLI did not list an index for ambiguous patch {patch['name']!r}."
                    raise PatchingFailedError(msg)
                index += offsets.get(patch.get("bundle_file") or "", 0)
            if enabled:
                self.include(patch, option_args, index=index)
            else:
                self.exclude(patch, index=index)

    def _selection_options(
        self: Self,
        patches: list[PatchInfo],
        app: APP,
        selected: list[bool],
        options_list: list[LoadedPatchOption],
    ) -> tuple[list[list[str]], set[_NameScope]]:
        if not options_list:
            return [[]] * len(patches), set()
        groups: dict[_NameScope, list[PatchInfo]] = {}
        option_keys = [self._backend.option_key(patch["name"], patch.get("bundle_file")) for patch in patches]
        for patch, option_key, enabled in zip(patches, option_keys, selected, strict=True):
            if enabled and option_key is not None:
                groups.setdefault(option_key, []).append(patch)
        # Java CLIs store options by display name even when the enable uses an index.
        arguments = {key: self._option_arguments(group, options_list) for key, group in groups.items()}
        configured = {key for key, args in arguments.items() if args}
        index_keys = self._backend.indexed_option_keys
        indexed = index_keys(self.patcher.listed_bundles, configured) if index_keys and configured else set()
        result = [
            [] if not enabled else arguments[key] if key is not None else self._option_arguments([patch], options_list)
            for patch, key, enabled in zip(patches, option_keys, selected, strict=True)
        ]
        return result, indexed

    def _index_offsets(self: Self, app: APP) -> dict[str, int]:
        backend_offsets = self._backend.index_offsets
        if backend_offsets is None or len(app.patch_bundles) <= 1:
            return {}
        root = self.config.temp_folder
        bundles = {root / name: rows for name, rows in self.patcher.listed_bundles.items()}
        cli = root / app.resource["cli"]["file_name"]
        return backend_offsets(cli, bundles, app.cli_lp_args)

    def include_exclude_patch(
        self: Self,
        app: APP,
        patches: list[PatchInfo],
        patches_dict: dict[str, list[PatchInfo]],
    ) -> None:
        """The function `include_exclude_patch` includes and excludes patches for a given app."""
        # We configure patch argument templates before include/exclude so generated flags match current CLI profile.
        self._configure_patch_args(app)
        # Start fresh per-app bundle tracking - repopulated by include()/exclude() during processing below
        self._BUNDLE_PATCHES.clear()
        self._PATCHES.clear()
        self._option_secrets.clear()
        # Build bundle_file → 1-indexed map for per-bundle exclude matching
        self._bundle_index_map = {}
        for idx, bundle in enumerate(app.patch_bundles):
            self._bundle_index_map[bundle["file_name"]] = idx + 1
        options_list = self._load_patch_options(app)

        self._process_patches([*patches, *patches_dict["universal_patch"]], app, options_list)

    def _build_base_args(self: Self, app: APP) -> list[str]:
        """Build the launcher and input arguments for the selected CLI."""
        cli_path = self.config.temp_folder / app.resource["cli"]["file_name"]
        apk_path = str(self.config.temp_folder / app.download_file_name)
        args = self._backend.launcher(cli_path)
        append_cli_argument(args, self._patch_args["CMD"])
        # APK argument can be positional or flagged depending on configured profile.
        append_cli_argument(args, self._patch_args["APK"], [apk_path])
        return args

    def _add_patch_bundles(self: Self, args: list[str], app: APP) -> None:
        """Add patch bundle arguments to the command."""
        if hasattr(app, "patch_bundles") and app.patch_bundles:
            # Multiple bundles are appended one-by-one and keep profile-specific flag formatting.
            for bundle in app.patch_bundles:
                bundle_path = str(self.config.temp_folder.joinpath(bundle["file_name"]))
                append_cli_argument(args, self._patch_args["PATCHES"], [bundle_path])
                # Some CLI families require a companion flag per patches file group (e.g., v6 `-b` bypass verification).
                append_cli_argument(args, self._patch_args["PATCHES_POST"])
        else:
            # Single bundle fallback stays compatible with older resource metadata.
            bundle_path = str(self.config.temp_folder.joinpath(app.resource["patches"]["file_name"]))
            append_cli_argument(args, self._patch_args["PATCHES"], [bundle_path])
            # Some CLI families require a companion flag per patches file group (e.g., v6 `-b` bypass verification).
            append_cli_argument(args, self._patch_args["PATCHES_POST"])

    def _add_output_and_keystore_args(self: Self, args: list[str], app: APP, output_path: Path) -> None:
        """Pass the final keystore only to backends that use it directly."""
        append_cli_argument(args, self._patch_args["OUTPUT"], [str(output_path)])
        args.extend(self._backend.bundle_signer_args(getattr(self.patcher, "bundle_signers", [])))
        keystore = app.signing_key.source
        if isinstance(keystore, Path):
            args.extend(self._backend.keystore_args(keystore, self._patch_args, old_key=app.old_key))
        else:
            args.extend(self._backend.intermediate_signing_args(output_path))
        # Force user-chosen experimental versions and versions the bundles do not list.
        # Otherwise the CLI must skip incompatible patches.
        unlisted = bool(app.compatible_versions) and app.get_effective_version() not in app.compatible_versions
        if app.experiment or (unlisted and self._backend.force_unlisted):
            append_cli_argument(args, self._patch_args["FORCE"])

    def _add_architecture_args(self: Self, args: list[str], app: APP) -> None:
        """Add the selected backend's ABI arguments."""
        args.extend(self._backend.architecture_args(app.target_abis, possible_archs, self._patch_args))

    def _add_temporary_files_args(self: Self, args: list[str], app: APP) -> None:
        """Add an isolated temporary-files directory for CLIs that expose one."""
        # Morphe defaults to a shared temp path, so configured profiles pass a per-app directory for parallel builds.
        append_cli_argument(
            args,
            self._patch_args["TEMPORARY_FILES_PATH"],
            [app.get_cli_temporary_files_path(self.config)],
        )

    def _emit_patches(self: Self, args: list[str], items: list[str | list[str]]) -> None:
        """Append patch entries (enable/disable/option flags + names) to the arg list."""
        for item in items:
            if isinstance(item, list):
                args.extend(item)
            else:
                args.append(item)

    def patch_app(self: Self, app: APP) -> None:
        """Run the backend and publish its final APK."""
        self._configure_patch_args(app)
        root = self.config.temp_folder
        output = root / app.get_output_file_name()
        with self._backend.patch_output(
            root / app.download_file_name,
            output,
            root / self.config.apk_editor,
            partial(sign_apk, key=app.signing_key),
            builder_signing=app.signing_key.inline,
        ) as target:
            self._patch_app(app, target)
        if app.target_abis and output.is_file():
            self._check_output_abis(output, app.target_abis)

    @staticmethod
    def _check_output_abis(output: Path, target_abis: list[str]) -> None:
        """Remove an APK that cannot run on any requested ABI before it can be published."""
        found = read_apk_abis(output)
        if found is None:
            output.unlink()
            msg = f"Patched output {output.name} is not a valid APK archive"
            raise PatchingFailedError(msg)
        if found and found.isdisjoint(target_abis):
            output.unlink()
            msg = f"Patched APK {output.name} has ABIs {sorted(found)} but requires one of {target_abis}"
            raise PatchingFailedError(msg)

    def _patch_app(self: Self, app: APP, output_file_path: Path) -> None:
        """Run the selected patch CLI."""
        args = self._build_base_args(app)

        if self.config.ci_test:
            append_cli_argument(args, self._patch_args["EXCLUSIVE"])

        has_multiple_bundles = hasattr(app, "patch_bundles") and len(app.patch_bundles) > 1

        if has_multiple_bundles and self._BUNDLE_PATCHES:
            # Emit interleaved: -p bundle1 -e p1 -e p2 ... -p bundle2 -e p3 -e p4 ...
            # so the Morphe CLI (which scopes -e/-d to the preceding -p) receives correct grouping.
            for bundle in app.patch_bundles:
                bundle_path = str(self.config.temp_folder.joinpath(bundle["file_name"]))
                append_cli_argument(args, self._patch_args["PATCHES"], [bundle_path])
                append_cli_argument(args, self._patch_args["PATCHES_POST"])
                self._emit_patches(args, self._BUNDLE_PATCHES.get(bundle["file_name"], []))
        else:
            # Single bundle or no per-bundle tracking - original behavior
            self._add_patch_bundles(args, app)
            if self._PATCHES:
                self._emit_patches(args, self._PATCHES)

        self._add_output_and_keystore_args(args, app, output_file_path)

        self._add_architecture_args(args, app)
        self._add_temporary_files_args(args, app)
        # Purge behavior remains enabled by default and can be remapped per CLI profile.
        append_cli_argument(args, self._patch_args["PURGE"])
        # Continue-on-error is profile-controlled because Morphe supports it but ReVanced may reject unknown flags.
        append_cli_argument(args, self._patch_args["CONTINUE_ON_ERROR"])
        append_cli_argument(args, self._patch_args["BYTECODE_MODE"])
        append_cli_argument(args, self._patch_args["EXTRA_FLAGS"])

        if output_file_path.exists():
            # Removing the target first prevents a stale APK from masking a failed patch command.
            output_file_path.unlink()

        start = perf_counter()
        return_code = self._run_patch_cli(args, app.app_name)
        if return_code != 0:
            output_was_written = output_file_path.is_file() and output_file_path.stat().st_size > 0
            if self._patch_args["CONTINUE_ON_ERROR"] and output_was_written and self._backend.accepts_partial_output:
                logger.warning(
                    "Patch CLI exited with code {} for {}. Continuing because {} was produced.",
                    return_code,
                    app.app_name,
                    output_file_path.name,
                )
                return
            msg = f"Patch CLI exited with code {return_code} for {app.app_name}."
            raise PatchingFailedError(msg)
        logger.info("Patching completed for {} in {:.2f} seconds.", app.app_name, perf_counter() - start)

    def _run_patch_cli(self: Self, command: list[str], app_name: str) -> int:
        logger.debug("Running patch CLI {} for {}", Path(command[0]).name, app_name)
        secrets = sorted(self._option_secrets, key=len, reverse=True)
        redact = re.compile("|".join(map(re.escape, secrets))) if secrets else None
        cancel_token = get_process_cancel_token()
        process_done = threading.Event()
        output = None
        try:
            # stderr is merged into stdout so CLI failures are visible in the existing build log stream.
            try:
                process = Popen(command, stdout=PIPE, stderr=STDOUT, env=signing_subprocess_env())
            except OSError as exc:
                msg = f"Could not start the patch CLI for {app_name}: {exc.strerror or type(exc).__name__}"
                raise PatchingFailedError(msg) from None
            cancel_token.wait_for_event_in_daemon(
                completed=process_done,
                name=f"patch-cli-cancel-{process.pid}",
                on_cancel=cancel_token.terminate_process,
                args=(process,),
            )
            output = process.stdout
            if not output:
                msg = "Failed to send request for patching."
                raise PatchingFailedError(msg)
            for line in output:
                message = line.decode(errors="replace").rstrip("\r\n")
                logger.debug("{}", redact.sub("[redacted]", message) if redact else message)
            # A non-zero CLI exit means the APK was not patched even if the command produced log output.
            return_code = process.wait()
        finally:
            process_done.set()
            if output:
                output.close()
        cancel_token.raise_if_cancelled()
        return return_code
