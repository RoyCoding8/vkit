from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from helpers import NO_WINDOW

ROOT = Path(__file__).resolve().parents[2]


def test_cross_limb_coordination_models_and_python_conformance(tmp_path: Path) -> None:
    command = [
        sys.executable,
        str(ROOT / "formal" / "checks" / "check_limb_coordination.py"),
        "--output",
        str(tmp_path / "limb-coordination"),
    ]
    done = subprocess.run(
        command,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=240,
        check=False,
        **NO_WINDOW,
    )
    unavailable = (
        "Java is unavailable; set JAVA_HOME or pass --java",
        "TLC jar is unavailable; set VKIT_TLA2TOOLS_JAR or pass --jar",
    )
    if done.returncode and any(message in done.stderr for message in unavailable):
        pytest.skip("Java or the pinned TLC jar is not configured")
    assert done.returncode == 0, done.stdout + done.stderr
    summary = json.loads(done.stdout)
    assert summary["result"] == "PASS"
    assert summary["clean_models"] == 2
    assert summary["mutants_caught"] == 8
    assert summary["conformance_replays"] == {
        "store_runner_lifecycle": "PASS",
        "agent_stop_hook_protocol": "PASS",
    }
    report = json.loads(Path(summary["report"]).read_text(encoding="utf-8"))
    for case in report["tlc_cases"]:
        if case["expected_counterexample"] is None:
            assert case["result"] == "invariants_hold"
            assert case["distinct_states"] > 0
        else:
            assert case["result"] == "counterexample"
            assert case["expected_counterexample"] in case["observed_counterexamples"]
