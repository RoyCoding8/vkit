"""Compile verified Dafny kernel modules into src/vkit/kernel/_dafny_gen/."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DAFNY_DIR = ROOT / "formal" / "dafny"
OUT_DIR = ROOT / "src" / "vkit" / "kernel" / "_dafny_gen"
DAFNY_MODULES = (
    "VKitGate.dfy",
    "VKitBudgets.dfy",
    "VKitAcceptance.dfy",
    "VKitReceipt.dfy",
    "VKitChange.dfy",
    "VKitKernel.dfy",
)


def _find_dafny() -> str | None:
    env_bin = os.environ.get("VKIT_DAFNY_BIN")
    if env_bin and Path(env_bin).is_file():
        return env_bin
    return shutil.which("dafny")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build VKit's Dafny-compiled Python kernel.")
    parser.add_argument("--verify", action="store_true", help="Run dafny verify before compiling.")
    args = parser.parse_args(argv)

    dafny = _find_dafny()
    if dafny is None:
        print("FAIL: dafny binary not found on PATH or VKIT_DAFNY_BIN", file=sys.stderr)
        return 2

    if args.verify:
        dfy_paths = [str(DAFNY_DIR / name) for name in DAFNY_MODULES]
        verify = subprocess.run([dafny, "verify", *dfy_paths], cwd=ROOT)
        if verify.returncode != 0:
            return verify.returncode

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_prefix = OUT_DIR / "vkit_kernel"
    build = subprocess.run(
        [
            dafny,
            "build",
            "--target:py",
            "--no-verify",
            f"--output:{out_prefix}",
            str(DAFNY_DIR / "VKitKernel.dfy"),
        ],
        cwd=ROOT,
    )
    return build.returncode


if __name__ == "__main__":
    raise SystemExit(main())
