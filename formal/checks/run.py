"""Unified CLI entrypoint for VKit formal verification checks."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
CHECKS = Path(__file__).resolve().parent


def _suite_specs(out_dir: Path | None) -> dict[str, list[tuple[str, list[str]]]]:
    py = sys.executable
    out_root = out_dir or (ROOT / "tmp" / "formal-run")
    kernel: list[tuple[str, list[str]]] = []
    if (CHECKS / "check_dafny_kernel.py").is_file():
        kernel.append(("dafny_kernel", [py, str(CHECKS / "check_dafny_kernel.py")]))
    kernel.extend([
        ("gate_verdicts", [py, str(CHECKS / "check_gate_verdicts.py")]),
        ("delegation_algebra", [py, str(CHECKS / "check_delegation_algebra.py")]),
        ("kani_classifier", [py, str(CHECKS / "check_kani_classifier.py")]),
        ("verifier_interpreters", [py, str(CHECKS / "check_verifier_interpreters.py")]),
        (
            "finite_decisions",
            [py, str(CHECKS / "check_finite_decisions.py"), "--output", str(out_root / "finite-decisions.json")],
        ),
    ])

    tlc: list[tuple[str, list[str]]] = []
    if (CHECKS / "check_protocol_trace.py").is_file():
        tlc.append((
            "protocol_trace",
            [py, str(CHECKS / "check_protocol_trace.py"), "--output", str(out_root / "protocol-trace")],
        ))
    elif (CHECKS / "check_limb_coordination.py").is_file():
        tlc.append((
            "limb_coordination",
            [py, str(CHECKS / "check_limb_coordination.py"), "--output", str(out_root / "limb-coordination")],
        ))
    if (CHECKS / "check_transition_comparison.py").is_file():
        tlc.append((
            "transition_comparison",
            [py, str(CHECKS / "check_transition_comparison.py"), "--output", str(out_root / "transition-comparison")],
        ))

    e2e: list[tuple[str, list[str]]] = []
    if (CHECKS / "verify_formal.py").is_file():
        e2e.append((
            "verify_formal",
            [py, str(CHECKS / "verify_formal.py"), "--backend", "all", "--output", str(out_root / "e2e")],
        ))

    return {
        "kernel": kernel,
        "tlc": tlc,
        "e2e": e2e,
        "all": [*kernel, *tlc],
    }


def _parse_summary(stdout: str) -> Any:
    text = stdout.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        lines = text.splitlines()
        return lines[-1] if lines else None


def run_suite(suite: str, output: Path | None = None) -> dict[str, Any]:
    specs = _suite_specs(output)
    if suite not in specs:
        raise ValueError(f"unknown suite: {suite}")
    out_root = output or (ROOT / "tmp" / "formal-run")
    out_root.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    src_path = str(ROOT / "src")
    existing_pp = env.get("PYTHONPATH", "")
    if src_path not in existing_pp.split(os.pathsep):
        env["PYTHONPATH"] = f"{src_path}{os.pathsep}{existing_pp}" if existing_pp else src_path

    t_all = time.monotonic()
    cases = []
    all_ok = True
    for name, cmd in specs[suite]:
        t0 = time.monotonic()
        res = subprocess.run(cmd, cwd=ROOT, env=env, text=True, capture_output=True)
        dt = round(time.monotonic() - t0, 3)
        ok = res.returncode == 0
        if not ok:
            all_ok = False
        case: dict[str, Any] = {
            "name": name,
            "ok": ok,
            "returncode": res.returncode,
            "elapsed_seconds": dt,
            "summary": _parse_summary(res.stdout),
        }
        if not ok and res.stderr.strip():
            case["stderr"] = res.stderr.strip()[-1000:]
        cases.append(case)

    report = {
        "schema_version": 2,
        "suite": suite,
        "ok": all_ok,
        "elapsed_seconds": round(time.monotonic() - t_all, 3),
        "cases": cases,
    }
    report_path = out_root / f"report-{suite}.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run VKit formal verification suites.")
    parser.add_argument("--suite", choices=("all", "kernel", "tlc", "e2e"), default="all")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    report = run_suite(args.suite, args.output)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
