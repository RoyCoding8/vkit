"""Verify Dafny kernel proofs and Python codegen freshness."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DAFNY_DIR = ROOT / "formal" / "dafny"
BUILT_GEN = ROOT / "src" / "vkit" / "kernel" / "_dafny_gen" / "vkit_kernel-py"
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


def _collect_tree(root: Path) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    if not root.is_dir():
        return files
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        files[path.relative_to(root).as_posix()] = path.read_bytes()
    return files


def main() -> int:
    dafny = _find_dafny()
    if dafny is None:
        print("FAIL: dafny binary not found on PATH or VKIT_DAFNY_BIN", file=sys.stderr)
        return 2

    dfy_paths = [str(DAFNY_DIR / name) for name in DAFNY_MODULES]
    t0 = time.monotonic()
    verify = subprocess.run(
        [dafny, "verify", *dfy_paths],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    verify_s = time.monotonic() - t0
    if verify.returncode != 0:
        if verify.stdout:
            print(verify.stdout, end="", file=sys.stderr)
        if verify.stderr:
            print(verify.stderr, end="", file=sys.stderr)
        print(f"FAIL: dafny verify failed ({verify_s:.2f}s)", file=sys.stderr)
        return 1

    with tempfile.TemporaryDirectory() as tmp:
        out_prefix = Path(tmp) / "vkit_kernel"
        t1 = time.monotonic()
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
            capture_output=True,
            text=True,
            timeout=120,
        )
        build_s = time.monotonic() - t1
        if build.returncode != 0:
            if build.stdout:
                print(build.stdout, end="", file=sys.stderr)
            if build.stderr:
                print(build.stderr, end="", file=sys.stderr)
            print(f"FAIL: dafny build failed ({build_s:.2f}s)", file=sys.stderr)
            return 1

        fresh = _collect_tree(Path(tmp) / "vkit_kernel-py")
        if not fresh:
            print("FAIL: dafny build produced no Python files", file=sys.stderr)
            return 1

        built = _collect_tree(BUILT_GEN)
        if built:
            missing = sorted(set(fresh) - set(built))
            extra = sorted(set(built) - set(fresh))
            mismatched = sorted(
                name for name in set(fresh) & set(built) if fresh[name] != built[name]
            )
            if missing or extra or mismatched:
                if missing:
                    print(f"FAIL: missing generated files: {missing}", file=sys.stderr)
                if extra:
                    print(f"FAIL: extra generated files: {extra}", file=sys.stderr)
                if mismatched:
                    print(f"FAIL: byte mismatch in generated files: {mismatched}", file=sys.stderr)
                return 1
            sync_note = f"{len(fresh)} built files byte-identical"
        else:
            sync_note = f"{len(fresh)} files compiled cleanly"

    summary = verify.stdout.strip().splitlines()[-1] if verify.stdout.strip() else "verified"
    print(f"PASS: {summary} ({verify_s:.2f}s), {sync_note} ({build_s:.2f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
