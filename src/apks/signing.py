"""Final app signing, independent of the patch CLI."""

import os
import subprocess
from base64 import b64decode
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

from src.apks.tools import find_sdk_tool
from src.exceptions import PatchingFailedError
from src.signals import get_process_cancel_token
from src.structs.secret import SecretStr

if TYPE_CHECKING:
    from collections.abc import Iterator

    from environs import Env

DEBIAN_APKSIGNER = Path("/usr/share/java/apksigner.jar")
DEBIAN_BCPROV = Path("/usr/share/java/bcprov.jar")
# This password unlocks the public keystore shipped with the builder.
LEGACY_PASSWORD = "ReVanced"  # noqa: S105
DEFAULT_KEYSTORE = "revanced.keystore"
KEYSTORE_BASE64 = "KEYSTORE_BASE64"
KEYSTORE_FILE_NAME = "KEYSTORE_FILE_NAME"
KEYSTORE_PASSWORD = "KEYSTORE_PASSWORD"  # noqa: S105
KEY_PASSWORD = "KEY_PASSWORD"  # noqa: S105


@dataclass(frozen=True, slots=True)
class InlineKeystore:
    """Base64 keystore and the name of its setting for diagnostics."""

    value: SecretStr
    setting: str


@dataclass(frozen=True, slots=True)
class SigningKey:
    """Keystore and credentials for the final APK certificate."""

    source: Path | InlineKeystore
    store_password: SecretStr | None = None
    key_password: SecretStr | None = None
    alias: str = ""

    @property
    def inline(self) -> bool:
        """Whether the builder must handle final signing itself."""
        return isinstance(self.source, InlineKeystore)


def _configured_source(env: Env, prefix: str, root: Path) -> Path | InlineKeystore | None:
    setting = f"{prefix}_{KEYSTORE_BASE64}"
    file_setting = f"{prefix}_{KEYSTORE_FILE_NAME}"
    encoded = env.str(setting, "")
    name = env.str(file_setting, "")
    if encoded and name:
        msg = f"Set only one of {setting} and {file_setting}."
        raise PatchingFailedError(msg)
    if encoded:
        return InlineKeystore(SecretStr(encoded), setting)
    return root / name if name else None


def signing_key_from_env(env: Env, app_name: str, root: Path) -> SigningKey:
    """Resolve the app's source before the global source, regardless of source type."""
    prefix = app_name.upper()
    source = _configured_source(env, prefix, root) or _configured_source(env, "GLOBAL", root)
    store = env.str(f"{prefix}_{KEYSTORE_PASSWORD}", env.str(f"GLOBAL_{KEYSTORE_PASSWORD}", None))
    key = env.str(f"{prefix}_{KEY_PASSWORD}", env.str(f"GLOBAL_{KEY_PASSWORD}", None))
    alias = env.str(f"{prefix}_KEYSTORE_ALIAS", env.str("GLOBAL_KEYSTORE_ALIAS", ""))
    return SigningKey(
        source or root / DEFAULT_KEYSTORE,
        SecretStr(store) if store is not None else None,
        SecretStr(key) if key is not None else None,
        alias,
    )


def signing_subprocess_env() -> dict[str, str]:
    """Keep configured keystores and passwords out of the patch CLI environment."""
    suffixes = (f"_{KEYSTORE_BASE64}", f"_{KEYSTORE_PASSWORD}", f"_{KEY_PASSWORD}")
    return {name: value for name, value in os.environ.items() if not name.upper().endswith(suffixes)}


@contextmanager
def _keystore_path(source: Path | InlineKeystore) -> Iterator[Path]:
    if isinstance(source, Path):
        yield source
        return
    try:
        data = b64decode("".join(source.value.get_secret_value().split()), validate=True)
        if not data:
            raise ValueError
    except ValueError:
        msg = f"{source.setting} must contain a non-empty base64 keystore."
        raise PatchingFailedError(msg) from None
    with TemporaryDirectory(prefix="rvx-keystore-") as directory:
        path = Path(directory) / "signing.keystore"
        path.write_bytes(data)
        yield path


def _apksigner_jar() -> Path:
    jar: Path | None
    if configured := os.environ.get("APKSIGNER_JAR"):
        jar = Path(configured)
    elif DEBIAN_APKSIGNER.is_file():
        jar = DEBIAN_APKSIGNER
    else:
        jar = find_sdk_tool("lib/apksigner.jar")
    if jar is None or not jar.is_file():
        msg = "Install Android build-tools or set APKSIGNER_JAR to apksigner.jar."
        raise PatchingFailedError(msg)
    return jar.resolve()


def _signer(path: Path, key: SigningKey) -> tuple[list[str], dict[str, str]]:
    if not path.is_file():
        msg = f"App signing keystore not found: {path}"
        raise PatchingFailedError(msg)
    with path.open("rb") as stream:
        bks = stream.read(4) in {b"\0\0\0\1", b"\0\0\0\2"}
    jar = _apksigner_jar()
    command = ["java", "-jar", str(jar), "sign"]
    if bks:
        bcprov = Path(os.environ.get("BCPROV_JAR", str(DEBIAN_BCPROV)))
        if not bcprov.is_file():
            msg = "BKS app signing requires Bouncy Castle. Set BCPROV_JAR to bcprov.jar."
            raise PatchingFailedError(msg)
        command = [
            "java",
            "-cp",
            os.pathsep.join((str(jar), str(bcprov.resolve()))),
            "com.android.apksigner.ApkSignerTool",
            "sign",
            "--provider-class",
            "org.bouncycastle.jce.provider.BouncyCastleProvider",
            "--ks-type",
            "BKS",
        ]
    default_password = "" if key.inline else LEGACY_PASSWORD
    password = key.store_password.get_secret_value() if key.store_password is not None else default_password
    entry_password = key.key_password.get_secret_value() if key.key_password is not None else password
    env = signing_subprocess_env()
    env.update(RVX_SIGN_STORE_PASSWORD=password, RVX_SIGN_KEY_PASSWORD=entry_password)
    command.extend(
        [
            "--ks",
            str(path),
            "--ks-pass",
            "env:RVX_SIGN_STORE_PASSWORD",
            "--key-pass",
            "env:RVX_SIGN_KEY_PASSWORD",
        ],
    )
    if key.alias:
        command.extend(["--ks-key-alias", key.alias])
    return command, env


def sign_apk(source: Path, output: Path, key: SigningKey) -> None:
    """Publish the APK only after applying the final signature."""
    staged = source.with_name("signed.apk")
    token = get_process_cancel_token()
    try:
        with _keystore_path(key.source) as path:
            command, env = _signer(path, key)
            token.raise_if_cancelled()
            subprocess.run([*command, "--out", str(staged), str(source)], env=env, check=True)
        token.raise_if_cancelled()
        staged.replace(output)
    except (OSError, subprocess.CalledProcessError) as exc:
        msg = f"Failed to sign {output.name}: {exc}"
        raise PatchingFailedError(msg) from exc
