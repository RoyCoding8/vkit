from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import pytest
from helpers import NO_WINDOW, ROOT
from hypothesis import settings
from hypothesis.stateful import RuleBasedStateMachine, initialize, rule

from vkit.core import jobs
from vkit.core.manifest import parse_manifest
from vkit.core.store import Store
from vkit.core.trace import emit_trace
from vkit.runtime.paths import open_project


def _load_module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _resolve_tlc() -> tuple[Any, Path, Path]:
    tlc_env = _load_module("vkit_tlc_env_test", ROOT / "formal" / "checks" / "_tlc_env.py")
    try:
        java = tlc_env.resolve_java()
        jar = tlc_env.resolve_tlc_jar()
    except tlc_env.ToolchainUnavailable as exc:
        pytest.skip(str(exc))
    checker = _load_module("vkit_check_protocol_trace", ROOT / "formal" / "checks" / "check_protocol_trace.py")
    return checker, java, jar


def test_protocol_model_and_stateful_trace_validation(tmp_path: Path) -> None:
    checker, java, jar = _resolve_tlc()
    command = [
        sys.executable,
        str(ROOT / "formal" / "checks" / "check_protocol_trace.py"),
        "--output",
        str(tmp_path / "protocol-trace"),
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
    assert done.returncode == 0, done.stdout + done.stderr
    summary = json.loads(done.stdout)
    assert summary["result"] == "PASS"
    assert summary["clean_models"] == 1
    assert summary["mutants_caught"] == 4
    assert summary["clean_trace_accepted"] is True
    assert summary["mutated_trace_rejected"] is True

    report = json.loads(Path(summary["report"]).read_text(encoding="utf-8"))
    for case in report["tlc_cases"]:
        if case["expected_counterexample"] is None:
            assert case["result"] == "invariants_hold"
            assert case["distinct_states"] > 0
        else:
            assert case["result"] == "counterexample"
            assert case["expected_counterexample"] in case["observed_counterexamples"]

    traces_validated: list[int] = []
    mutated_rejected: list[str] = []

    class VKitProtocolStateMachine(RuleBasedStateMachine):
        def __init__(self) -> None:
            super().__init__()
            self._tmp = tempfile.TemporaryDirectory(prefix="vkit-hyp-")
            self._work = Path(self._tmp.name)
            self._trace_path = self._work / "trace.ndjson"
            self._prev_env = os.environ.get("VKIT_TRACE_LOG")
            os.environ["VKIT_TRACE_LOG"] = str(self._trace_path)
            self._repo = checker.init_trace_fixture_repo(self._work / "repo", slow_barrier=False)
            self._project = open_project(self._repo)
            self._manifest = parse_manifest(self._project)
            self._store = Store.of(self._project)
            self._hook = checker.load_hook_module()
            self._rev = 1
            self._approved = False

        @initialize()
        def start_session(self) -> None:
            self._hook.handle("SessionStart", {"session_id": "hyp-s1"}, str(self._repo))
            emit_trace("gate_check", verdict=checker.gate_verdict(self._project, self._manifest, self._store))

        @rule()
        def accept_check(self) -> None:
            if not self._approved:
                checker.approve_check(self._manifest, self._store, "app-check")
                self._approved = True
                emit_trace("gate_check", verdict=checker.gate_verdict(self._project, self._manifest, self._store))

        @rule()
        def edit_source(self) -> None:
            self._rev += 1
            (self._repo / "app.py").write_text(f"VALUE = {self._rev}\n", encoding="utf-8")
            emit_trace("source_edit", rev=self._rev)
            emit_trace("gate_check", verdict=checker.gate_verdict(self._project, self._manifest, self._store))

        @rule()
        def run_check(self) -> None:
            submitted = jobs.submit(self._project, self._manifest, "app-check", store=self._store)
            jobs.wait(self._store, submitted["run_id"], 30)
            emit_trace("gate_check", verdict=checker.gate_verdict(self._project, self._manifest, self._store))

        @rule()
        def stop_hook(self) -> None:
            self._hook.handle("Stop", {"session_id": "hyp-s1"}, str(self._repo))

        @rule()
        def subagent_stop_bypass(self) -> None:
            self._hook.handle("SubagentStop", {"session_id": "hyp-s1", "stop_hook_active": True}, str(self._repo))

        def teardown(self) -> None:
            try:
                if self._prev_env is None:
                    os.environ.pop("VKIT_TRACE_LOG", None)
                else:
                    os.environ["VKIT_TRACE_LOG"] = self._prev_env
                if self._trace_path.is_file():
                    res = checker.validate_ndjson_trace(
                        self._trace_path, self._work / "tlc-clean", java, jar, expect_valid=True
                    )
                    assert res["accepted"] is True
                    traces_validated.append(res["steps"])
                    if not mutated_rejected:
                        mutated_path = checker.mutate_trace_ndjson(
                            self._trace_path, self._work / "mutated.ndjson"
                        )
                        mut_res = checker.validate_ndjson_trace(
                            mutated_path, self._work / "tlc-mutated", java, jar, expect_valid=False
                        )
                        assert mut_res["accepted"] is False
                        mutated_rejected.append(mut_res["reason"])
            finally:
                self._tmp.cleanup()

    VKitProtocolStateMachine.TestCase.settings = settings(
        max_examples=6,
        stateful_step_count=6,
        deadline=None,
    )
    VKitProtocolStateMachine.TestCase().runTest()
    assert len(traces_validated) >= 6
    assert len(mutated_rejected) == 1
