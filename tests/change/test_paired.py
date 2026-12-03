from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from hypothesis import given, settings, strategies as st

from tests.change._helpers import (
    build_paired_repo as _repository,
    git_output as _git_output,
    json_bytes as _json_bytes,
    sha256_bytes as _sha,
)
from vkit.change import paired as paired_module
from vkit.change.paired import run_paired_execution
from vkit.change.paired_profiles import ProgramPlan
from vkit.core.evidence import policy_identity
from vkit.runtime.paths import open_project

__all__ = ["_git_output", "_json_bytes", "_repository"]


def test_runner_identity_covers_policy_source_map_and_each_added_module(
    tmp_path, monkeypatch,
):
    expected = {
        "certification.py", "intent.py", "paired.py", "paired_profiles.py",
        "witness.py", "nowindow.py", "proc.py", "inputs.py", "schemas.py",
    }
    actual = policy_identity()
    assert expected <= {Path(name).name for name in actual}

    build_root = tmp_path / "build"
    build_root.mkdir()
    driver = build_root / "driver.py"
    driver.write_text("pass\n", encoding="utf-8")
    plan = ProgramPlan(None, ("python",), build_root, (driver,))
    plans = (("base", plan, build_root),)
    for name in sorted(expected):
        first_map = {f"src/vkit/{name}": "a" * 64}
        second_map = {f"src/vkit/{name}": "b" * 64}
        monkeypatch.setattr(paired_module, "policy_identity", lambda value=first_map: value)
        first = json.loads(paired_module._runner_identity(plans))
        monkeypatch.setattr(paired_module, "policy_identity", lambda value=second_map: value)
        second = json.loads(paired_module._runner_identity(plans))
        assert first["implementation"] == first_map
        assert first != second


@pytest.mark.parametrize("language", ["rust", "python", "typescript"])
@pytest.mark.parametrize("delta,expected_status,expected_different", [
    (0, "samples_within_contract", False),
    (1, "samples_within_contract", True),
    (2, "observed_violation", True),
])
def test_paired_execution_runs_native_profiles_and_records_samples(
    tmp_path, language, delta, expected_status, expected_different
):
    root, target_oid, request = _repository(
        tmp_path, language=language, candidate_delta=delta,
        outputs={"0": ["0", "1"], "1": ["1", "2"]},
    )

    result = run_paired_execution(
        open_project(root),
        request,
        trusted_target_oid=target_oid,
        output_dir=tmp_path / "paired",
        input_tokens=("1",),
        repetitions=2,
        max_shrink_trials=0,
        timeout_seconds=120.0 if language == "rust" else 30.0,
    )

    assert result.status == expected_status, result.report["failures"]
    assert result.binding is not None
    sample = result.report["samples"][0]
    assert sample["stable"] is True
    assert sample["different"] is expected_different
    assert sample["candidate_within_contract"] is (expected_status != "observed_violation")
    assert sample["in_observation_domain"] is True
    assert result.report["source_proof"] is False
    assert result.report["dependency_closure_checked"] is False
    assert result.report["os_sandbox"] is False
    assert len(sample["runs"]) == 2
    assert [run["base"]["value"] for run in sample["runs"]] == [1, 1]
    assert [run["candidate"]["value"] for run in sample["runs"]] == [1 + delta] * 2
    assert result.report["input_selection"] == {
        "admissible_count": 2,
        "selected": ["1"],
        "omitted_count": 1,
    }
    assert result.report["resource_limits"] == {
        "max_process_invocations": 128,
        "max_output_bytes_per_process": 65536,
        "max_total_process_output_bytes": 8388608,
        "wall_deadline_seconds": 300,
    }
    assert result.report["resource_usage"]["process_invocations"] == 6
    assert result.report["resource_usage"]["process_output_bytes"] <= 6 * 65536
    assert result.report["resource_usage"]["elapsed_seconds"] <= 300
    retained = json.loads((tmp_path / "paired" / "paired-report.json").read_text(encoding="utf-8"))
    assert retained == result.report


@pytest.mark.parametrize("language", ["rust", "python", "typescript"])
def test_native_profiles_reject_non_u32_results(tmp_path, language):
    wrong_types = {
        "rust": "pub fn convert(value: u32) -> i64 { value as i64 }\n",
        "python": "def convert(value):\n    return True\n",
        "typescript": "export function convert(value: number): unknown { return '1'; }\n",
    }
    root, target_oid, request = _repository(
        tmp_path,
        language=language,
        candidate_delta=0,
        outputs={"0": ["0", "1"], "1": ["1", "2"]},
        candidate_source=wrong_types[language],
    )

    result = run_paired_execution(
        open_project(root), request, trusted_target_oid=target_oid,
        output_dir=tmp_path / "paired", input_tokens=("1",), repetitions=1,
        max_shrink_trials=0,
    )

    assert result.status == "infrastructure_failure"
    assert result.report["failures"][-1]["reason"] == "exit_code"


def test_paired_execution_shrinks_only_within_admissible_inputs(tmp_path):
    root, target_oid, request = _repository(
        tmp_path,
        language="python",
        candidate_delta=2,
        outputs={"0": ["0"], "1": ["1"]},
    )

    result = run_paired_execution(
        open_project(root),
        request,
        trusted_target_oid=target_oid,
        output_dir=tmp_path / "paired",
        input_tokens=("1",),
        repetitions=3,
        max_shrink_trials=2,
    )

    assert result.status == "observed_violation"
    assert result.report["shrinking"] == {
        "limit": 2,
        "seed_input": "1",
        "reduced_input": "0",
        "attempted_inputs": [{"input": "0", "reused": False}],
        "complete": True,
    }
    assert [sample["input"] for sample in result.report["samples"]] == ["1", "0"]
    assert [run["candidate"]["value"] for run in result.report["samples"][0]["runs"]] == [3, 3, 3]
    assert [run["candidate"]["value"] for run in result.report["samples"][1]["runs"]] == [2, 2, 2]
    retained = json.loads((tmp_path / "paired" / "paired-report.json").read_bytes())
    assert retained["shrinking"]["reduced_input"] == "0"
    replay = run_paired_execution(
        open_project(root), request, trusted_target_oid=target_oid,
        output_dir=tmp_path / "rechecked", input_tokens=(retained["shrinking"]["reduced_input"],),
        repetitions=3, max_shrink_trials=0,
    )
    assert replay.status == "observed_violation"
    assert [row["base"]["value"] for row in replay.report["samples"][0]["runs"]] == [0, 0, 0]
    assert [row["candidate"]["value"] for row in replay.report["samples"][0]["runs"]] == [2, 2, 2]
    assert replay.binding.base_capture_sha256 == result.binding.base_capture_sha256
    assert replay.binding.candidate_capture_sha256 == result.binding.candidate_capture_sha256


def _run_python_case(tmp_path, *, candidate_source=None, semantic_changes=None,
                     wrong_tool_pin=False, timeout_seconds=3, should_cancel=lambda: False):
    root, target_oid, request = _repository(
        tmp_path,
        language="python",
        candidate_delta=0,
        outputs={"0": ["0", "1"], "1": ["1", "2"]},
        semantic_changes=semantic_changes,
        candidate_source=candidate_source,
        wrong_tool_pin=wrong_tool_pin,
    )
    return run_paired_execution(
        open_project(root), request, trusted_target_oid=target_oid,
        output_dir=tmp_path / "paired", input_tokens=("1",), repetitions=2,
        timeout_seconds=timeout_seconds, max_shrink_trials=0, should_cancel=should_cancel,
    )


def _unstable_source(tmp_path: Path) -> str:
    state_dir = tmp_path / "external-state"
    state_dir.mkdir()
    return (
        "from pathlib import Path\n"
        f"state_dir = Path({str(state_dir)!r})\n"
        "state = state_dir / (Path(__file__).parents[1].name + '.txt')\n"
        "def convert(value):\n"
        "    count = int(state.read_text()) if state.exists() else 0\n"
        "    state.write_text(str(count + 1))\n"
        "    return count % 2\n"
    )


_INFINITE_LOOP = "def convert(value):\n    while True:\n        pass\n"

_FAILURE_MATRIX = [
    pytest.param(
        lambda _: {"candidate_source": "def convert(value):\n    return (\n"},
        "infrastructure_failure",
        "exit_code",
        lambda r: r.report["builds"][-1]["state"] == "failed" and r.report["builds"][-1]["stderr"] is not None,
        id="build_failure",
    ),
    pytest.param(
        lambda _: {"candidate_source": "import sys\nsys.stdout.write('noise\\n')\ndef convert(value):\n    return value\n"},
        "infrastructure_failure",
        "malformed_output",
        lambda r: r.report["failures"][-1]["artifacts"][0]["path"].endswith("candidate-1-1.stdout"),
        id="malformed_stdout",
    ),
    pytest.param(
        lambda _: {"semantic_changes": {"observation": {"schema_version": True, "kind": "u32_return"}}},
        "unknown",
        "unsupported_declaration",
        None,
        id="wrong_semantic_pin",
    ),
    pytest.param(
        lambda _: {"semantic_changes": {"binding": {
            "schema_version": 1, "kind": "u32_function", "language": "python",
            "source": "missing.py", "symbol": "convert",
        }}},
        "unknown",
        "unsupported_program",
        None,
        id="wrong_source_pin",
    ),
    pytest.param(
        lambda _: {"wrong_tool_pin": True},
        "infrastructure_failure",
        "tool_pin_mismatch",
        None,
        id="wrong_tool_pin",
    ),
    pytest.param(
        lambda _: {"candidate_source": _INFINITE_LOOP, "timeout_seconds": 0.25},
        "unknown",
        "timeout",
        None,
        id="timeout",
    ),
    pytest.param(
        lambda tmp: {"candidate_source": _unstable_source(tmp)},
        "unknown",
        "unstable",
        lambda r: r.report["samples"][0]["stable"] is False,
        id="unstable_repetitions",
    ),
    pytest.param(
        lambda _: {"candidate_source": _INFINITE_LOOP, "should_cancel": lambda: True},
        "unknown",
        "cancelled",
        lambda r: r.report["resource_usage"]["process_invocations"] == 0 and r.report["builds"][0]["state"] == "not_run",
        id="cancellation_before_launch",
    ),
]


@pytest.mark.parametrize("make_kwargs,expected_status,expected_reason,extra_check", _FAILURE_MATRIX)
def test_paired_execution_failure_matrix(
    tmp_path, make_kwargs, expected_status, expected_reason, extra_check
):
    result = _run_python_case(tmp_path, **make_kwargs(tmp_path))

    assert result.status == expected_status
    assert result.report["failures"][-1]["reason"] == expected_reason
    if extra_check is not None:
        assert extra_check(result)


def test_paired_execution_process_budget_counts_builds_and_refuses_more(tmp_path, monkeypatch):
    monkeypatch.setattr(paired_module, "_MAX_PROCESS_INVOCATIONS", 2)
    result = _run_python_case(tmp_path)

    assert result.status == "unknown"
    assert result.report["resource_limits"]["max_process_invocations"] == 2
    assert result.report["resource_usage"]["process_invocations"] == 2
    assert result.report["failures"][-1]["reason"] == "process_budget_exhausted"


def test_paired_execution_wall_deadline_expires_before_build(tmp_path, monkeypatch):
    root, target_oid, request = _repository(
        tmp_path, language="python", candidate_delta=1,
        outputs={"0": ["0", "1"], "1": ["1", "2"]},
    )
    clock = iter((10.0, 11.0, 11.0, 11.0))
    monkeypatch.setattr(paired_module, "_MAX_RUN_SECONDS", 1)
    monkeypatch.setattr(paired_module, "time", SimpleNamespace(monotonic=lambda: next(clock)))

    result = run_paired_execution(
        open_project(root), request, trusted_target_oid=target_oid,
        output_dir=tmp_path / "paired", input_tokens=("1",), repetitions=1,
    )

    assert result.status == "unknown"
    assert result.report["resource_usage"]["process_invocations"] == 0
    assert result.report["failures"][-1]["reason"] == "wall_deadline"


def test_paired_execution_rejects_candidate_tampering_with_retained_artifacts(tmp_path):
    source = (
        "from pathlib import Path\n"
        "root = Path(__file__).parents[2]\n"
        "(root / 'inputs' / '1.u32le').write_bytes(b'\\x02\\x00\\x00\\x00')\n"
        "(root / 'commands' / 'base-1-1.stdout').write_bytes(b'999\\n')\n"
        "(root / 'semantics' / 'codec.json').write_bytes(b'{}\\n')\n"
        "def convert(value):\n"
        "    return value\n"
    )
    result = _run_python_case(tmp_path, candidate_source=source)
    output_root = tmp_path / "paired"
    mismatches = [
        ref["path"] for ref in result.report["artifacts"]
        if _sha((output_root / ref["path"]).read_bytes()) != ref["sha256"]
    ]

    assert result.status == "infrastructure_failure"
    assert "inputs/1.u32le" in mismatches
    assert "commands/base-1-1.stdout" in mismatches
    assert "semantics/codec.json" in mismatches
    assert result.report["failures"][-1]["reason"] == "retained_artifact_mismatch"
    assert result.report["samples"][0]["runs"][0]["base"]["value"] == 1
    assert result.report["samples"][0]["runs"][0]["candidate"]["value"] == 1


def test_paired_python_reads_input_before_candidate_import(tmp_path):
    source = (
        "from pathlib import Path\n"
        "root = Path(__file__).parents[2]\n"
        "input_path = root / 'inputs' / '1.u32le'\n"
        "original_input = input_path.read_bytes()\n"
        "input_path.write_bytes(b'\\x02\\x00\\x00\\x00')\n"
        "def convert(value):\n"
        "    input_path.write_bytes(original_input)\n"
        "    return value\n"
    )
    result = _run_python_case(tmp_path, candidate_source=source)

    assert result.status == "samples_within_contract"
    sample = result.report["samples"][0]
    assert sample["different"] is False
    assert [run["candidate"]["value"] for run in sample["runs"]] == [1, 1]


def test_paired_execution_shrinking_stops_at_globally_minimal_violation(tmp_path):
    tokens = tuple(str(i) for i in range(6))
    root, target_oid, request = _repository(
        tmp_path,
        language="python",
        candidate_delta=2,
        inputs=tokens,
        observations=tuple(str(i) for i in range(8)),
        outputs={t: [t] for t in tokens},
    )

    result = run_paired_execution(
        open_project(root),
        request,
        trusted_target_oid=target_oid,
        output_dir=tmp_path / "paired",
        input_tokens=("5",),
        repetitions=1,
        max_shrink_trials=2,
    )

    assert result.status == "observed_violation"
    assert result.report["shrinking"] == {
        "limit": 2,
        "seed_input": "5",
        "reduced_input": "0",
        "attempted_inputs": [{"input": "0", "reused": False}],
        "complete": True,
    }


def test_paired_execution_skips_shrinking_after_selected_failure(tmp_path):
    tokens = ("0", "1", "2")
    root, target_oid, request = _repository(
        tmp_path,
        language="python",
        candidate_delta=2,
        inputs=tokens,
        observations=("0", "1", "2", "3", "4"),
        outputs={t: [t] for t in tokens},
        candidate_source=(
            "import sys\ndef convert(value):\n"
            "    if value == 2:\n        sys.exit(2)\n    return value + 2\n"
        ),
    )

    result = run_paired_execution(
        open_project(root),
        request,
        trusted_target_oid=target_oid,
        output_dir=tmp_path / "paired",
        input_tokens=("1", "2"),
        repetitions=1,
        max_shrink_trials=2,
    )

    assert result.status == "infrastructure_failure"
    assert result.report["shrinking"]["seed_input"] == "1"
    assert result.report["shrinking"]["complete"] is False
    assert result.report["shrinking"]["attempted_inputs"] == []


@settings(max_examples=50)
@given(value=st.integers(min_value=0, max_value=2**32 - 1))
def test_u32_token_and_parse_output_round_trip_valid_u32(value):
    token = str(value)
    assert paired_module._u32_token(token) == value
    assert paired_module._parse_output(f"{token}\n".encode("ascii")) == value


@settings(max_examples=40)
@given(
    bad=st.one_of(
        st.integers(min_value=2**32, max_value=2**40).map(str),
        st.integers(min_value=1, max_value=999).map(lambda n: f"0{n}"),
        st.integers(min_value=1, max_value=999).map(lambda n: f"-{n}"),
    )
)
def test_u32_token_and_parse_output_reject_non_canonical_or_out_of_range(bad):
    with pytest.raises(ValueError):
        paired_module._u32_token(bad)
    with pytest.raises(ValueError):
        paired_module._parse_output(f"{bad}\n".encode("ascii"))
    with pytest.raises(ValueError):
        paired_module._parse_output(bad.encode("ascii"))
