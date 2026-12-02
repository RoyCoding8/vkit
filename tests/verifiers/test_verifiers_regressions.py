from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from vkit.core.outcome import Blocked, BlockedReason
from vkit.verifiers import (
    comparator_runner,
    dispatch,
    lean_adapter,
    lean_runner,
    node_adapter,
    property_adapter,
    pytest_adapter,
    static_adapter,
    tlc_adapter,
    tlc_runner,
    tlc_witness,
)
from vkit.verifiers.obligation import PropertyObligation, TheoremObligation
from vkit.verifiers.spec import (
    DomainBounds,
    FingerprintSpec,
    HypothesisSettings,
    LeanCheck,
    LeanProfile,
    ModuleRef,
    NodeTestCheck,
    PinnedRunner,
    PropertyCheck,
    TlcCheck,
    ToolchainRef,
)


def _tlc_check(tmp_path: Path, *, config: str = "Model.cfg", bounds: tuple[tuple[str, int], ...] = ()) -> TlcCheck:
    return TlcCheck(
        id="tlc",
        cwd=tmp_path,
        timeout_seconds=60,
        artifact_name="tlc.json",
        model=ModuleRef("Model", "Model.tla"),
        config=config,
        properties=(PropertyObligation("Inv", bounds),),
        bounds=DomainBounds(bounds),
        fingerprint=FingerprintSpec(True, False, 1),
        toolchain=ToolchainRef("tlc", version="2.18", jar_sha256="a" * 64),
    )


def test_tlc_missing_completion_banner_reports_banner_not_queue(tmp_path: Path):
    (tmp_path / "Model.cfg").write_text("INVARIANT Inv\n", encoding="utf-8")
    report = {
        "version": tlc_adapter.REPORT_VERSION,
        "complete": True,
        "tool": "tlc",
        "tool_version": "TLC2 Version 2.18",
        "model": "Model",
        "model_path": "Model.tla",
        "config": "Model.cfg",
        "jar_sha256": "a" * 64,
        "fingerprint": {"constants_from_config": True, "checksum_states": False, "workers": 1},
        "exit_code": 0,
        "stdout": "5 states generated, 2 distinct states found, 0 states left on queue.\n",
        "stderr": "",
        "trace_json_supported": False,
        "witness_validation": None,
    }
    outcome = tlc_adapter.interpret(json.dumps(report).encode("utf-8"), _tlc_check(tmp_path))
    assert isinstance(outcome, Blocked)
    assert outcome.reason == BlockedReason.INTERNAL_ERROR
    assert "completion banner" in outcome.detail
    assert "left 0 states" not in outcome.detail


def test_tlc_constants_parses_singular_inline_comments_and_no_trailing_newline():
    cfg = (
        "CONSTANT A = 1..3 \\* inline comment\n"
        "(* block comment *)\n"
        "CONSTANTS\n"
        "  B = {x, y}\n"
        "INVARIANT Safe\n"
        "CONSTANT C = 42"
    )
    assert tlc_adapter._constants(cfg) == {"A": 3, "B": 2, "C": 1}


def test_tlc_witness_distinguishes_int_and_bool_in_actions():
    states = [[1, {"x": 1}], [2, {"x": 2}]]
    bad_action = [[1, {"x": True}], {"name": "Next"}, [2, {"x": 2}]]
    doc = {"vars": ["x"], "counterexample": {"state": states, "action": [bad_action]}}
    assert tlc_witness.trace_states(doc) is None

    s1 = [1, {"x": 1}]
    s2 = [2, {"x": True}]
    s3 = [3, {"x": 2}]
    doc2 = {
        "vars": ["x"],
        "counterexample": {
            "state": [s1, s2, s3],
            "action": [
                [s1, {"name": "IntToBool"}, s2],
                [s2, {"name": "BoolToTwo"}, s3],
            ],
        },
    }
    reduced = tlc_witness.without_internal_state(doc2, 2)
    assert reduced is not None
    assert reduced["counterexample"]["action"][0][1] == {"name": "Next"}


def test_lean_unresolved_reports_missing_theorem_named_in_error_message(tmp_path: Path):
    source = tmp_path / "Challenge.lean"
    source.write_text("theorem t1 : True := trivial\n", encoding="utf-8")
    check = LeanCheck(
        id="lean",
        cwd=tmp_path,
        timeout_seconds=60,
        artifact_name="lean.json",
        challenge=ModuleRef("Challenge", "Challenge.lean"),
        theorems=(TheoremObligation("t1", "Challenge"), TheoremObligation("t2", "Challenge")),
        profile=LeanProfile.REVIEWED,
        permitted_axioms=(),
        toolchain=ToolchainRef("lean", version="4.10.0"),
    )
    audit = {
        "name": "audit",
        "exit_code": 1,
        "messages": [
            {"severity": "info", "kind": "", "data": "'Challenge.t1' does not depend on any axioms"},
            {"severity": "error", "kind": "", "data": "unknown identifier 't2'"},
        ],
    }
    assert lean_adapter._unresolved(audit, check) == ("t2",)


def test_lean_source_diagnostics_rejects_boolean_coordinates(tmp_path: Path):
    source = tmp_path / "Challenge.lean"
    source.write_text("theorem t1 : True := trivial\n", encoding="utf-8")
    digest = lean_adapter._digest(source)
    check = LeanCheck(
        id="lean",
        cwd=tmp_path,
        timeout_seconds=60,
        artifact_name="lean.json",
        challenge=ModuleRef("Challenge", "Challenge.lean"),
        theorems=(TheoremObligation("t1", "Challenge"),),
        profile=LeanProfile.REVIEWED,
        permitted_axioms=(),
        toolchain=ToolchainRef("lean", version="4.10.0"),
    )
    report = {
        "version": lean_adapter.REPORT_VERSION,
        "complete": True,
        "tool": "lean",
        "tool_version": "Lean (version 4.10.0)",
        "module": "Challenge",
        "profile": "reviewed_proof_sources",
        "source": str(source),
        "source_sha256": digest,
        "theorems": ["t1"],
        "steps": [
            {
                "name": "build:1",
                "exit_code": 1,
                "messages": [
                    {
                        "severity": "error",
                        "kind": "",
                        "data": "boom",
                        "file": str(source),
                        "line": True,
                        "column": False,
                    }
                ],
            },
            {"name": "audit", "exit_code": 0, "messages": []},
        ],
    }
    diagnostics = lean_adapter.source_diagnostics(
        json.dumps(report).encode("utf-8"),
        check,
        [{"path": "Challenge.lean", "sha256": digest}],
        snapshot_root=tmp_path,
    )
    assert diagnostics == []


def _node_check(tmp_path: Path, required: tuple[str, ...]) -> NodeTestCheck:
    return NodeTestCheck(
        id="node",
        cwd=tmp_path,
        timeout_seconds=60,
        artifact_name="tap.txt",
        required_tests=required,
        runner=PinnedRunner("node", ("--test",)),
        report_format="tap",
        expect_report_version=13,
    )


def test_node_adapter_handles_ellipsis_in_message_and_missing_yaml_block(tmp_path: Path):
    tap_with_ellipsis = (
        "TAP version 13\n"
        "not ok 1 - fails with dots\n"
        "  ---\n"
        "  duration_ms: 1.5\n"
        "  type: 'test'\n"
        "  location: 'a.test.js'\n"
        "  message: \"expected ... to match ...\"\n"
        "  code: ERR_ASSERTION\n"
        "  ...\n"
        "1..1\n"
    ).encode("utf-8")
    result = node_adapter.interpret(tap_with_ellipsis, _node_check(tmp_path, ("a.test.js::fails with dots",)))
    assert isinstance(result, node_adapter.AdapterResult)
    assert len(result.counterexamples) == 1
    assert result.counterexamples[0][1] == "expected ... to match ..."

    tap_missing_block = (
        "TAP version 13\n"
        "ok 1 - no block\n"
        "ok 2 - has block\n"
        "  ---\n"
        "  duration_ms: 1.0\n"
        "  type: 'test'\n"
        "  location: 'b.test.js'\n"
        "  ...\n"
        "1..2\n"
    ).encode("utf-8")
    blocked = node_adapter.interpret(tap_missing_block, _node_check(tmp_path, ("b.test.js::no block",)))
    assert isinstance(blocked, Blocked)
    assert blocked.reason == BlockedReason.ARTIFACT_MALFORMED
    assert "no field block" in blocked.detail


def test_generator_validators_reject_booleans():
    base = {
        "max_examples": 10,
        "stateful_step_count": 0,
        "deadline": 1.0,
        "suppress_health_check": [],
        "database": None,
    }
    assert pytest_adapter._is_generator(base)
    assert not pytest_adapter._is_generator(base | {"max_examples": True})
    assert not pytest_adapter._is_generator(base | {"stateful_step_count": False})
    assert not pytest_adapter._is_generator(base | {"deadline": True})

    cfg = SimpleNamespace(getoption=lambda *_args, **_kw: json.dumps({"max_examples": True}))
    with pytest.raises(property_adapter.SettingsRefused):
        property_adapter.pytest_configure(cfg)


@pytest.mark.parametrize("payload", [b'{"runs": null}', b'{"runs": [123]}', b'{"runs": [{"results": [1]}]}'])
def test_static_adapter_blocks_malformed_sarif_structures(payload: bytes):
    outcome = static_adapter.read(payload)
    assert isinstance(outcome, Blocked)
    assert outcome.reason == BlockedReason.ARTIFACT_MALFORMED


def test_comparator_sandbox_handles_timeout(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(comparator_runner.shutil, "which", lambda _name: "/usr/bin/landrun")

    def raise_timeout(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(cmd=["landrun", "--version"], timeout=30)

    monkeypatch.setattr(comparator_runner.subprocess, "run", raise_timeout)
    assert comparator_runner.sandbox() == "missing"


def test_tlc_replay_candidate_cleans_up_temp_input_on_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    def fail_run(*_args, **_kwargs):
        raise OSError("java missing")

    monkeypatch.setattr(tlc_runner, "_run", fail_run)
    args = SimpleNamespace(java="java", workers=1, model="Model")
    replay_output = tmp_path / "replay.json"
    candidate = {"vars": ["x"], "counterexample": {"state": [[1, {"x": 0}]], "action": []}}
    replayed, reason = tlc_runner._replay_candidate(
        args, tmp_path / "tla2tools.jar", "Model", tmp_path, candidate, replay_output,
        tmp_path / "meta", "Inv", 7,
    )
    assert replayed is None
    assert "java missing" in reason
    assert not (tmp_path / "tlc-replay-input-7.json").exists()


def test_node_reporter_source_and_anchored_selectors(tmp_path: Path):
    assert " # TODO " in node_adapter.REPORTER_SOURCE
    assert ".slice(0, 4096)" in node_adapter.REPORTER_SOURCE

    files, pattern = node_adapter.argv_selectors(("a.test.js::foo", "b.test.js::bar+1"))
    assert files == ("a.test.js", "b.test.js")
    assert pattern == r"^(?:foo|bar\+1)$"

    bad_check = _node_check(tmp_path, ("bare_name_without_file",))
    with pytest.raises(ValueError, match="required_test_absent"):
        dispatch.argv_for(bad_check, tmp_path / "run", None)


def test_property_adapter_enforces_independent_bounds_and_replay_settings(tmp_path: Path):
    check = PropertyCheck(
        id="prop",
        cwd=tmp_path,
        timeout_seconds=60,
        artifact_name="pytest.json",
        required_tests=("t.py::a", "t.py::b"),
        runner=PinnedRunner("pytest", ()),
        report_format="json",
        expect_report_version=1,
        generator=HypothesisSettings(max_examples=50, stateful_step_count=10),
    )
    report = {
        "version": 1,
        "complete": True,
        "exit_code": 0,
        "tests": [
            {
                "nodeid": "t.py::a",
                "outcome": "passed",
                "duration": 0.1,
                "message": "",
                "generator": {
                    "max_examples": 50,
                    "stateful_step_count": 20,
                    "deadline": None,
                    "suppress_health_check": [],
                    "database": None,
                },
            },
            {
                "nodeid": "t.py::b",
                "outcome": "passed",
                "duration": 0.1,
                "message": "",
                "generator": {
                    "max_examples": 100,
                    "stateful_step_count": 4,
                    "deadline": None,
                    "suppress_health_check": [],
                    "database": None,
                },
            },
        ],
    }
    blocked = property_adapter.interpret(json.dumps(report).encode("utf-8"), check)
    assert isinstance(blocked, Blocked)
    assert blocked.detail.startswith("generator_weakened:")

    bad_hc = SimpleNamespace(getoption=lambda *_a, **_kw: json.dumps({
        "max_examples": 10,
        "suppress_health_check": ["not_a_real_check"],
    }))
    with pytest.raises(property_adapter.SettingsRefused, match="unknown Hypothesis HealthCheck"):
        property_adapter.pytest_configure(bad_hc)

    from hypothesis import core, settings

    prev_seed = core.global_force_seed
    db_dir = str(tmp_path / "hyp-db")
    cfg = SimpleNamespace(getoption=lambda *_a, **_kw: json.dumps({
        "max_examples": 25,
        "replay_database": db_dir,
        "replay_seed": 12345,
    }))
    try:
        property_adapter.pytest_configure(cfg)
        assert core.global_force_seed == 12345
        loaded = settings.get_profile(property_adapter.VKIT_PROFILE)
        assert loaded.max_examples == 25
        assert loaded.database is not None
    finally:
        core.global_force_seed = prev_seed


@pytest.mark.parametrize(
    ("overrides", "expected_token"),
    [
        ({"version": 2}, "report_version"),
        ({"challenge_sha256": "0" * 64}, "challenge_altered"),
        ({"exit_code": 1}, "report_malformed"),
    ],
)
def test_lean_comparator_enforces_version_digest_and_exit_code(
    tmp_path: Path, overrides: dict, expected_token: str
):
    digest = "a" * 64
    check = LeanCheck(
        id="lean-comp",
        cwd=tmp_path,
        timeout_seconds=60,
        artifact_name="comp.json",
        challenge=ModuleRef("Challenge", "Challenge.lean"),
        solution=ModuleRef("Solution", "Solution.lean"),
        challenge_sha256=digest,
        theorems=(TheoremObligation("t1", "Challenge"),),
        profile=LeanProfile.UNREVIEWED,
        permitted_axioms=(),
        toolchain=ToolchainRef("lean", version="4.10.0", comparator="comparator"),
    )
    payload = {
        "version": 1,
        "status": "accepted",
        "challenge_sha256": digest,
        "exit_code": 0,
        "sandbox": "landrun",
        **overrides,
    }
    outcome = lean_adapter.interpret(json.dumps(payload).encode("utf-8"), check)
    assert isinstance(outcome, Blocked)
    assert outcome.detail.startswith(f"{expected_token}:")


def test_lean_first_error_blank_data_argv_guard_and_hierarchical_olean(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    assert lean_adapter._first_error([{"exit_code": 1, "messages": [{"severity": "error", "data": "   "}]}]) == "exit 1"

    bad_check = LeanCheck(
        id="lean-unrev",
        cwd=tmp_path,
        timeout_seconds=60,
        artifact_name="comp.json",
        challenge=ModuleRef("Challenge", "Challenge.lean"),
        theorems=(TheoremObligation("t1", "Challenge"),),
        profile=LeanProfile.UNREVIEWED,
        permitted_axioms=(),
        toolchain=ToolchainRef("lean", version="4.10.0"),
    )
    with pytest.raises(ValueError, match="solution module"):
        lean_adapter.argv_for(bad_check, tmp_path / "run", None)

    src = tmp_path / "Bar.lean"
    src.write_text("theorem t1 : True := trivial\n", encoding="utf-8")
    seen_oleans: list[str] = []

    def fake_run(argv, cwd, env=None):
        if "-o" in argv:
            olean_path = Path(argv[argv.index("-o") + 1])
            seen_oleans.append(olean_path.as_posix())
            olean_path.write_bytes(b"olean-bytes")
        return {"argv": list(argv), "exit_code": 0, "stdout": "Lean (version 4.10.0)", "messages": [], "stderr": ""}

    monkeypatch.setattr(lean_runner, "_run", fake_run)
    report_path = tmp_path / "run" / "lean.json"
    lean_runner.main([
        "--lean", "lean",
        "--source", str(src),
        "--module", "Foo.Bar",
        "--theorems", "t1",
        "--profile", "reviewed_proof_sources",
        "--run-dir", str(tmp_path / "run"),
        "--report", str(report_path),
    ])
    assert any(path.endswith("olean-1/Foo/Bar.olean") for path in seen_oleans)
    assert any(path.endswith("olean-2/Foo/Bar.olean") for path in seen_oleans)


def test_tlc_comments_cardinality_truncation_and_pure_config(tmp_path: Path):
    cfg = (
        "\\* line comment with (* unclosed block start\n"
        "CONSTANT A = 5..2\n"
        "CONSTANT B = {x, y}\n"
        "CONSTANT C = {unclosed\n"
        "INVARIANT Inv\n"
    )
    assert tlc_adapter._constants(cfg) == {"A": 0, "B": 2, "C": -1}
    assert tlc_adapter._checked_properties(cfg) == ("Inv",)

    big = "HEAD_BANNER\n" + ("x" * 50000) + "\nModel checking completed. No error has been found.\n"
    truncated = tlc_runner._truncate(big)
    assert len(truncated) <= tlc_runner.OUTPUT_LIMIT
    assert truncated.startswith("HEAD_BANNER\n")
    assert truncated.endswith("Model checking completed. No error has been found.\n")

    valid_cfg = "INVARIANT Inv\n"
    report = {
        "version": tlc_adapter.REPORT_VERSION,
        "complete": True,
        "tool": "tlc",
        "tool_version": "TLC2 Version 2.18",
        "model": "Model",
        "model_path": "Model.tla",
        "config": "Model.cfg",
        "jar_sha256": "a" * 64,
        "fingerprint": {"constants_from_config": True, "checksum_states": False, "workers": 1},
        "source_identity": {
            "model_sha256": "b" * 64,
            "config_sha256": hashlib.sha256(valid_cfg.encode("utf-8")).hexdigest(),
        },
        "exit_code": 0,
        "stdout": (
            "Model checking completed. No error has been found.\n"
            "5 states generated, 2 distinct states found, 0 states left on queue.\n"
        ),
        "stderr": "",
        "trace_json_supported": True,
        "witness_validation": None,
    }
    res = tlc_adapter.interpret(json.dumps(report).encode("utf-8"), _tlc_check(tmp_path), config_text=valid_cfg)
    assert isinstance(res, tlc_adapter.AdapterResult)


def test_dispatch_rejects_duplicate_scenarios_and_static_handles_null_rule_id():
    dup_payload = json.dumps({
        "schema_version": 1,
        "scenarios": [
            {"id": "s1", "result": "PASS", "observation": "ok"},
            {"id": "s1", "result": "FAIL", "observation": "bad"},
        ],
    }).encode("utf-8")
    reading = dispatch.read_scenarios(dup_payload, ("s1",))
    assert reading.problem is not None
    assert reading.problem.reason == BlockedReason.ARTIFACT_MALFORMED
    assert "duplicate scenario" in reading.problem.detail

    sarif = json.dumps({
        "runs": [{"results": [{"ruleId": None, "message": {"text": "warn"}}]}],
    }).encode("utf-8")
    static_reading = static_adapter.read(sarif)
    assert isinstance(static_reading, static_adapter.StaticReading)
    assert static_reading.findings[0].rule == "?"
