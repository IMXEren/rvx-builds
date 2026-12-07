"""Final app signing, independent of the patch CLI."""

import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from src.apks.tools import find_sdk_tool
from src.exceptions import PatchingFailedError
from src.signals import get_process_cancel_token

DEBIAN_APKSIGNER = Path("/usr/share/java/apksigner.jar")
DEBIAN_BCPROV = Path("/usr/share/java/bcprov.jar")
# This password unlocks the public keystore shipped with the builder.
LEGACY_PASSWORD = "ReVanced"  # noqa: S105


@dataclass(frozen=True, slots=True)
class SigningKey:
    """Keystore and credentials for the final APK certificate."""

    path: Path
    store_password: str | None = field(default=None, repr=False)
    key_password: str | None = field(default=None, repr=False)
    alias: str = ""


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


def _signer(key: SigningKey) -> tuple[list[str], dict[str, str]]:
    if not key.path.is_file():
        msg = f"App signing keystore not found: {key.path}"
        raise PatchingFailedError(msg)
    with key.path.open("rb") as stream:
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
    password = key.store_password if key.store_password is not None else LEGACY_PASSWORD
    env = {
        **os.environ,
        "RVX_SIGN_STORE_PASSWORD": password,
        "RVX_SIGN_KEY_PASSWORD": key.key_password if key.key_password is not None else password,
    }
    command.extend(
        [
            "--ks",
            str(key.path),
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
        command, env = _signer(key)
        token.raise_if_cancelled()
        subprocess.run([*command, "--out", str(staged), str(source)], env=env, check=True)
        token.raise_if_cancelled()
        staged.replace(output)
    except (OSError, subprocess.CalledProcessError) as exc:
        msg = f"Failed to sign {output.name}: {exc}"
        raise PatchingFailedError(msg) from exc
