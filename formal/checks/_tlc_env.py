from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Mapping

ROOT = Path(__file__).resolve().parents[2]
EXPECTED_JAR_DIGEST = ROOT / "examples" / "formal-ci" / "tla2tools.sha256"

if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from vkit.runtime.nowindow import hidden_window  # noqa: E402

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_VERSION = re.compile(r"Version\s+([0-9]+(?:\.[0-9]+)+)")

__all__ = [
    "EXPECTED_JAR_DIGEST",
    "ROOT",
    "ToolchainUnavailable",
    "expected_tlc_sha256",
    "hidden_window",
    "resolve_java",
    "resolve_tlc_jar",
    "sha256_file",
    "tlc_version",
]


class ToolchainUnavailable(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def expected_tlc_sha256() -> str:
    return EXPECTED_JAR_DIGEST.read_text(encoding="ascii").strip()


def resolve_java(
    java_arg: Path | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> Path:
    env_map = os.environ if env is None else env
    executable = "java.exe" if os.name == "nt" else "java"
    path_env = env_map.get("PATH")
    if java_arg is not None:
        configured = java_arg.expanduser()
        located = shutil.which(str(configured), path=path_env)
        java = (
            configured.resolve()
            if configured.is_file()
            else (Path(located).resolve() if located else None)
        )
    else:
        java_home = env_map.get("JAVA_HOME")
        home_candidate = Path(java_home) / "bin" / executable if java_home else None
        located = shutil.which("java", path=path_env) or (
            shutil.which("java.exe", path=path_env) if os.name == "nt" else None
        )
        java = (
            home_candidate.resolve()
            if home_candidate and home_candidate.is_file()
            else (Path(located).resolve() if located else None)
        )
    if java is None or not java.is_file():
        raise ToolchainUnavailable("Java is unavailable; set JAVA_HOME or pass --java")
    return java


def resolve_tlc_jar(
    jar_arg: Path | None = None,
    *,
    env: Mapping[str, str] | None = None,
    verify_sha256: bool = True,
) -> Path:
    env_map = os.environ if env is None else env
    raw_env = env_map.get("VKIT_TLA2TOOLS_JAR", "").strip()
    configured = jar_arg or (Path(raw_env) if raw_env else None)
    if configured is None:
        raise ToolchainUnavailable(
            "TLC jar is unavailable; set VKIT_TLA2TOOLS_JAR or pass --jar"
        )
    jar = configured.expanduser().resolve()
    if not jar.is_file():
        raise ToolchainUnavailable(f"TLC jar does not exist: {jar}")
    if verify_sha256:
        expected = expected_tlc_sha256()
        observed = sha256_file(jar)
        if observed != expected:
            raise RuntimeError(
                f"TLC jar SHA-256 mismatch: expected {expected}, observed {observed}"
            )
    return jar


def tlc_version(java: Path, jar: Path) -> str:
    done = subprocess.run(
        [str(java), "-cp", str(jar), "tlc2.TLC", "-help"],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        **hidden_window(),
    )
    text = _ANSI.sub("", (done.stdout or "") + "\n" + (done.stderr or ""))
    match = _VERSION.search(text)
    if match is None:
        raise RuntimeError(f"could not determine TLC version from {jar}")
    return match.group(1)
