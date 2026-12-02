from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from helpers import git
from tests.change._helpers import (
    build_paired_repo as _repository,
    git_commit as _commit,
    json_bytes as _json_bytes,
)
from vkit.change import analysis as change_analysis_module
from vkit.change.analysis import run_change_analysis
from vkit.change.certification import IntentRevision, assess_differences
from vkit.change.intent import _prepare_change_request
from vkit.core.inputs import canonical_digest
from vkit.core.schemas import SchemaValidationError, validate
from vkit.runtime.paths import open_project


def _policy(intent_sha256: str, outputs: tuple[str, ...] = ("1",)) -> dict:
    return {
        "schema_version": 1,
        "kind": "finite_differences",
        "intent_sha256": intent_sha256,
        "guards": [{
            "id": "zero-case",
            "requirements": [{"input": "0", "outputs": outputs}],
        }],
    }


def _candidate_commit(
    root: Path,
    base_oid: str,
    source: str,
    policy_bytes: bytes | None = None,
    policy_path: str | None = None,
) -> str:
    git(root, "checkout", "--detach", base_oid)
    (root / "candidate.py").write_text(source, encoding="utf-8")
    paths = ["candidate.py"]
    if policy_bytes is not None and policy_path is not None:
        retained_policy = root / policy_path
        retained_policy.parent.mkdir(parents=True, exist_ok=True)
        retained_policy.write_bytes(policy_bytes)
        paths.append(policy_path)
    return _commit(root, "candidate for analysis", *paths)


def _with_target_policy(
    root: Path,
    target_oid: str,
    request: dict,
    policy_raw: dict,
    *,
    candidate_source: str,
    candidate_policy_bytes: bytes | None = None,
) -> tuple[str, dict]:
    git(root, "checkout", "--detach", target_oid)
    path = root / "verification/change-intents/differences" / f"{request['intent_sha256']}.v1.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_json_bytes(policy_raw))
    policy_target = _commit(root, "target protects finite differences", str(path.relative_to(root)))
    candidate = _candidate_commit(
        root, policy_target, candidate_source, policy_bytes=candidate_policy_bytes
    )
    updated = dict(request)
    updated["base_oid"] = policy_target
    updated["candidate_oid"] = candidate
    return policy_target, updated


def _run(
    tmp_path,
    *,
    candidate_source: str,
    outputs: dict[str, list[str]] | None = None,
    policy: dict | None = None,
    input_tokens: tuple[str, ...] = ("0", "1"),
    repetitions: int = 2,
    max_shrink_trials: int = 0,
    claim_outputs: dict[str, list[str]] | None = None,
    timeout_seconds: float = 10,
    semantic_changes: dict[str, object] | None = None,
):
    root, target_oid, request = _repository(
        tmp_path,
        language="python",
        candidate_delta=0,
        outputs=outputs or {"0": ["0", "1"], "1": ["1", "2"]},
        semantic_changes=semantic_changes,
    )
    if policy is not None:
        target_oid, request = _with_target_policy(
            root,
            target_oid,
            request,
            _policy(request["intent_sha256"], policy),
            candidate_source=candidate_source,
        )
    else:
        request = dict(request)
        request["candidate_oid"] = _candidate_commit(root, target_oid, candidate_source)
    if claim_outputs is not None:
        request = json.loads(json.dumps(request))
        request["claim"]["contract"]["allowed_outputs"] = [
            {"input": token, "outputs": values}
            for token, values in sorted(claim_outputs.items())
        ]
    result = run_change_analysis(
        open_project(root),
        request,
        trusted_target_oid=target_oid,
        output_dir=tmp_path / "analysis",
        input_tokens=input_tokens,
        repetitions=repetitions,
        timeout_seconds=timeout_seconds,
        max_shrink_trials=max_shrink_trials,
    )
    return root, target_oid, request, result


def _weaker_claim_repository(tmp_path):
    root, target_oid, request = _repository(
        tmp_path,
        language="python",
        candidate_delta=0,
        outputs={"0": ["0", "1"], "1": ["1", "2"]},
    )
    git(root, "checkout", "--detach", target_oid)
    accepted_path = root / "verification/change-intents/accepted.v1.json"
    raw_path = root / "verification/change-intents" / f"{request['intent_sha256']}.v1.json"
    raw = json.loads(raw_path.read_bytes())
    raw["contract"]["admissible_inputs"] = ["0"]
    raw["contract"]["allowed_outputs"] = [
        row for row in raw["contract"]["allowed_outputs"] if row["input"] == "0"
    ]
    revision = IntentRevision.from_json(raw)
    raw_path = root / "verification/change-intents" / f"{revision.digest}.v1.json"
    raw_path.write_bytes(_json_bytes(revision.to_json()))
    accepted_path.write_bytes(_json_bytes({"schema_version": 1, "accepted": [revision.digest]}))
    trusted_target = _commit(
        root, "target narrows admissible intent inputs",
        str(raw_path.relative_to(root)), str(accepted_path.relative_to(root)),
    )
    candidate = _candidate_commit(root, trusted_target, "def convert(value):\n    return value\n")
    request["base_oid"] = trusted_target
    request["candidate_oid"] = candidate
    request["intent_sha256"] = revision.digest
    claim = revision.contract.to_json()
    claim["admissible_inputs"] = ["0", "1"]
    claim["allowed_outputs"].append({"input": "1", "outputs": ["1", "2"]})
    request["claim"]["contract"] = claim
    return root, trusted_target, request


def test_guarded_change_and_unguarded_equality_use_target_policy(tmp_path):
    root, target_oid, request, result = _run(
        tmp_path,
        candidate_source="def convert(value):\n    return 1 if value == 0 else value\n",
        policy=["1"],
    )

    assert result.report["status"] == "observed_conformance"
    assert result.report["scope"] == "sampled_change_analysis"
    assert result.report["source_proof"] is False
    assert result.report["approval_authority"] is False
    assert result.policy_identity["default"] is False
    assert result.policy_identity["target_tree_oid"] == result.bound.target_tree_oid
    policy_artifact = tmp_path / "analysis" / "policy" / "difference-policy.json"
    assert hashlib.sha256(policy_artifact.read_bytes()).hexdigest() == result.policy_identity["raw_sha256"]
    assert result.report["policy"]["artifact"]["path"] == "policy/difference-policy.json"
    assert result.assessment.to_json()["findings"] == [
        {
            "input": "0",
            "kind": "guarded_requirement_met",
            "guard_ids": ["zero-case"],
            "base_output": "0",
            "candidate_output": "1",
            "reason": "candidate meets the intersected guard requirements",
        },
        {
            "input": "1",
            "kind": "preserved",
            "guard_ids": [],
            "base_output": "1",
            "candidate_output": "1",
            "reason": "base and candidate observations are equal",
        },
    ]
    retained = json.loads((tmp_path / "analysis" / "change-analysis.json").read_bytes())
    assert retained == result.report
    assert request["base_oid"] == target_oid
    assert result.report["paired_report"]["sha256"] == hashlib.sha256(
        (tmp_path / "analysis" / "paired-report.json").read_bytes()
    ).hexdigest()


def test_weaker_claim_flags_do_not_hide_standing_intent_violation(tmp_path):
    _, _, _, result = _run(
        tmp_path,
        candidate_source="def convert(value):\n    return 1 if value == 0 else value\n",
        outputs={"0": ["0"], "1": ["1", "2"]},
        input_tokens=("0",),
        claim_outputs={"0": ["0", "1"], "1": ["1", "2"]},
    )

    paired_sample = result.paired_execution.report["samples"][0]
    assert paired_sample["candidate_within_contract"] is True
    assert result.assessment.status == "observed_violation"
    assert result.assessment.findings[0].reason == "candidate violates standing target intent"


_UNKNOWN_RUN_CASES = [
    pytest.param(
        {"candidate_source": "def convert(value):\n    return value\n", "input_tokens": ("1",), "repetitions": 1},
        lambda r: r.assessment.missing_inputs == ("0",),
        id="partial_subset",
    ),
    pytest.param(
        {
            "candidate_source": "import time\ndef convert(value):\n    time.sleep(0.1)\n    return value\n",
            "input_tokens": ("0",),
            "repetitions": 1,
            "timeout_seconds": 0.001,
        },
        lambda r: r.paired_execution.status in {"unknown", "infrastructure_failure"},
        id="timeout",
    ),
    pytest.param(
        {
            "candidate_source": (
                "import os\ndef convert(value):\n    os.write(1, b'2\\n')\n"
                "    raise RuntimeError('after direct stdout write')\n"
            ),
            "input_tokens": ("1",),
            "repetitions": 1,
        },
        lambda r: r.paired_execution.status == "infrastructure_failure" and any(
            f.input == "1" and f.kind == "unknown" and f.reason == "incomplete_output"
            for f in r.assessment.findings
        ),
        id="failed_stdout_alone",
    ),
    pytest.param(
        {"candidate_source": "def convert(value):\n    return True\n", "input_tokens": ("0",), "repetitions": 1},
        lambda r: r.paired_execution.status == "infrastructure_failure" and r.report["status"] == "unknown",
        id="infrastructure_failure",
    ),
    pytest.param(
        {
            "candidate_source": "def convert(value):\n    return value\n",
            "input_tokens": ("0",),
            "repetitions": 1,
            "semantic_changes": {"codec": {"schema_version": 1, "kind": "unsupported_codec"}},
        },
        lambda r: (
            r.paired_execution.status == "unknown"
            and r.paired_execution.binding is None
            and r.report["status"] == "unknown"
        ),
        id="unsupported_semantic",
    ),
]


@pytest.mark.parametrize("run_kwargs,extra_check", _UNKNOWN_RUN_CASES)
def test_analysis_error_and_incomplete_statuses_remain_unknown(tmp_path, run_kwargs, extra_check):
    _, _, _, result = _run(tmp_path, **run_kwargs)

    assert result.assessment.status == "unknown"
    assert extra_check(result)


def test_default_selection_uses_accepted_intent_domain_and_explicit_extra_fails_early(tmp_path):
    root, target_oid, request = _weaker_claim_repository(tmp_path / "default")
    result = run_change_analysis(
        open_project(root), request, trusted_target_oid=target_oid,
        output_dir=tmp_path / "default-analysis", repetitions=1,
    )
    assert result.paired_execution.report["input_selection"]["selected"] == ["0"]
    assert result.paired_execution.report["input_selection"]["admissible_count"] == 2
    assert result.assessment.coverage_complete is True
    assert result.assessment.status == "observed_conformance"
    assert result.policy_identity["default"] is True
    retained_policy = json.loads(
        (tmp_path / "default-analysis" / "policy" / "difference-policy.json").read_bytes()
    )
    assert retained_policy["guards"] == []
    assert result.policy_identity["artifact"]["sha256"] == result.policy_identity["raw_sha256"]

    root, target_oid, request = _weaker_claim_repository(tmp_path / "explicit")
    with pytest.raises(ValueError, match="accepted intent domain"):
        run_change_analysis(
            open_project(root), request, trusted_target_oid=target_oid,
            output_dir=tmp_path / "explicit-analysis", input_tokens=("1",), repetitions=1,
        )
    assert not (tmp_path / "explicit-analysis").exists()


def test_known_violation_survives_a_later_timeout(tmp_path):
    _, _, _, result = _run(
        tmp_path,
        candidate_source=(
            "import time\n"
            "def convert(value):\n"
            "    if value == 1:\n"
            "        time.sleep(2)\n"
            "    return 1 if value == 0 else value\n"
        ),
        outputs={"0": ["0", "1"], "1": ["1", "2"]},
        input_tokens=("0", "1"),
        repetitions=1,
        timeout_seconds=0.5,
    )

    assert result.paired_execution.status == "unknown"
    assert result.assessment.status == "observed_violation"
    assert result.assessment.findings[0].reason == "unguarded difference is not a standing-intent repair"


def test_failed_process_stdout_does_not_erase_earlier_known_violation(tmp_path):
    _, _, _, result = _run(
        tmp_path,
        candidate_source=(
            "import os\n"
            "def convert(value):\n"
            "    if value == 0:\n"
            "        return 1\n"
            "    os.write(1, b'2\\n')\n"
            "    raise RuntimeError('after direct stdout write')\n"
        ),
        outputs={"0": ["0", "1"], "1": ["1", "2"]},
        input_tokens=("0", "1"),
        repetitions=2,
    )

    assert result.paired_execution.status == "infrastructure_failure"
    assert result.assessment.status == "observed_violation"
    assert result.assessment.findings[0].input == "0"
    assert result.assessment.findings[0].kind == "violation"
    failed_output = result.paired_execution.report["samples"][1]["runs"][0]["candidate"]
    assert failed_output["outcome"] == "incomplete"
    assert failed_output["value"] is None
    assert failed_output["stdout"] is not None


@pytest.mark.parametrize("drift", ["deleted", "newline"])
def test_candidate_must_preserve_target_policy_bytes(tmp_path, drift):
    root, target_oid, request = _repository(
        tmp_path,
        language="python",
        candidate_delta=0,
        outputs={"0": ["0", "1"], "1": ["1", "2"]},
    )
    target_policy = _policy(request["intent_sha256"])
    path = root / "verification/change-intents/differences" / f"{request['intent_sha256']}.v1.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = _json_bytes(target_policy)
    path.write_bytes(raw)
    target_oid = _commit(root, "target policy", str(path.relative_to(root)))
    git(root, "checkout", "--detach", target_oid)
    if drift == "deleted":
        path.unlink()
        git(root, "add", "-u", str(path.relative_to(root)))
    else:
        path.write_bytes(raw + b"\n")
        git(root, "add", str(path.relative_to(root)))
    (root / "candidate.py").write_text("def convert(value):\n    return value\n", encoding="utf-8")
    request["base_oid"] = target_oid
    request["candidate_oid"] = _commit(root, "candidate drifts from target policy", "candidate.py")

    with pytest.raises(ValueError, match="candidate difference policy differs"):
        run_change_analysis(
            open_project(root), request, trusted_target_oid=target_oid,
            output_dir=tmp_path / "analysis", input_tokens=("0",), repetitions=1,
        )
    assert not (tmp_path / "analysis").exists()


def test_candidate_cannot_add_policy_when_target_uses_default(tmp_path):
    root, target_oid, request = _repository(
        tmp_path,
        language="python",
        candidate_delta=0,
        outputs={"0": ["0", "1"], "1": ["1", "2"]},
    )
    added = _json_bytes(_policy(request["intent_sha256"]))
    request["candidate_oid"] = _candidate_commit(
        root,
        request["candidate_oid"],
        "def convert(value):\n    return 1\n",
        added,
        f"verification/change-intents/differences/{request['intent_sha256']}.v1.json",
    )

    with pytest.raises(ValueError, match="candidate adds a difference policy"):
        run_change_analysis(
            open_project(root), request, trusted_target_oid=target_oid,
            output_dir=tmp_path / "analysis", input_tokens=("0",), repetitions=1,
        )
    assert not (tmp_path / "analysis").exists()


def test_partial_selected_coverage_is_not_filled_by_shrink_sample(tmp_path):
    _, _, _, result = _run(
        tmp_path,
        candidate_source="def convert(value):\n    return 3 if value == 1 else value\n",
        outputs={"0": ["0"], "1": ["1", "2"]},
        input_tokens=("1",),
        repetitions=2,
        max_shrink_trials=1,
    )

    assert [sample["purpose"] for sample in result.paired_execution.report["samples"]] == [
        "selected", "shrink"
    ]
    assert result.assessment.status == "observed_violation"
    assert result.assessment.coverage_complete is False
    assert result.assessment.missing_inputs == ("0",)


def test_analysis_schema_binds_status_and_policy_path(tmp_path):
    _, _, _, result = _run(
        tmp_path,
        candidate_source="def convert(value):\n    return value\n",
        input_tokens=("0", "1"),
        repetitions=1,
    )

    mismatched_status = copy.deepcopy(result.report)
    mismatched_status["assessment"]["status"] = "unknown"
    with pytest.raises(SchemaValidationError):
        validate("change analysis report", change_analysis_module._ANALYSIS_SCHEMA, mismatched_status)

    escaped_policy_path = copy.deepcopy(result.report)
    escaped_policy_path["policy"]["path"] = "../../outside.json"
    with pytest.raises(SchemaValidationError):
        validate("change analysis report", change_analysis_module._ANALYSIS_SCHEMA, escaped_policy_path)


@pytest.fixture(scope="module")
def guarded_analysis_fixture(tmp_path_factory):
    base_dir = tmp_path_factory.mktemp("guarded_analysis")
    root, target_oid, request, result = _run(
        base_dir,
        candidate_source="def convert(value):\n    return 1 if value == 0 else value\n",
        policy=["1"],
        input_tokens=("0", "1"),
    )
    bound, target, _ = _prepare_change_request(
        open_project(root), request, trusted_target_oid=target_oid
    )
    analysis_dir = base_dir / "analysis"
    raw_report = (analysis_dir / "paired-report.json").read_bytes()
    return analysis_dir, raw_report, bound, target, result


def test_report_import_ignores_forged_claim_flags(guarded_analysis_fixture):
    analysis_dir, raw_report, bound, target, result = guarded_analysis_fixture
    report = json.loads(raw_report)
    report["samples"][0]["candidate_within_contract"] = False
    observations = change_analysis_module._report_observations(
        analysis_dir,
        _json_bytes(report),
        bound=bound,
        target=target,
        expected_binding=result.paired_execution.binding,
        expected_selected=("0", "1"),
        repetitions=2,
    )
    assert assess_differences(
        bound.intent, result.policy, observations, repetitions=2
    ).status == "observed_conformance"


def _mutate_wrong_live_binding(report, result):
    valid_wrong = result.paired_execution.binding.to_json()
    valid_wrong["runner_identity_sha256"] = "0" * 64
    valid_wrong["binding_sha256"] = canonical_digest(
        {k: v for k, v in valid_wrong.items() if k != "binding_sha256"}
    )
    report["binding"] = valid_wrong


def _mutate_duplicate_sample(report, _result):
    extra = copy.deepcopy(report["samples"][0])
    extra["purpose"] = "shrink"
    report["samples"].append(extra)


_REPORT_TAMPER_CASES = [
    pytest.param(
        lambda rep, _: rep["identities"].__setitem__("runner", rep["identities"]["runtime"]),
        None, False, ValueError, "runner identity differs", id="swapped_runner_identity",
    ),
    pytest.param(
        None, SimpleNamespace(to_json=lambda: {"forged": True}), False,
        (ValueError, SchemaValidationError), None, id="wrong_expected_binding",
    ),
    pytest.param(
        lambda rep, _: rep["samples"][0]["runs"][0]["base"].__setitem__("value", 99),
        None, False, ValueError, "differs from retained stdout", id="forged_stdout_value",
    ),
    pytest.param(
        None, None, True, ValueError, "retained artifacts changed", id="tampered_input_artifact",
    ),
    pytest.param(
        _mutate_wrong_live_binding, None, False, ValueError, "live execution binding",
        id="mismatched_live_binding",
    ),
    pytest.param(
        lambda rep, _: rep["source"].__setitem__("candidate_oid", "0" * 40),
        None, False, ValueError, "source identities", id="mismatched_source_oid",
    ),
    pytest.param(
        _mutate_duplicate_sample, None, False, ValueError, "repeats input",
        id="duplicate_input_sample",
    ),
]


@pytest.mark.parametrize("mutate,override_binding,tamper_input,exc_type,match", _REPORT_TAMPER_CASES)
def test_report_import_rejects_tampering(
    guarded_analysis_fixture, mutate, override_binding, tamper_input, exc_type, match
):
    analysis_dir, raw_report, bound, target, result = guarded_analysis_fixture
    report = json.loads(raw_report)
    if mutate is not None:
        mutate(report, result)
    input_path = analysis_dir / "inputs" / "0.u32le"
    original_input = input_path.read_bytes() if tamper_input else None
    try:
        if tamper_input:
            input_path.write_bytes((1).to_bytes(4, "little"))
        with pytest.raises(exc_type, match=match):
            change_analysis_module._report_observations(
                analysis_dir,
                _json_bytes(report),
                bound=bound,
                target=target,
                expected_binding=override_binding or result.paired_execution.binding,
                expected_selected=("0", "1"),
                repetitions=2,
            )
    finally:
        if original_input is not None:
            input_path.write_bytes(original_input)


def test_public_analysis_rejects_stale_retained_report(tmp_path, monkeypatch):
    original = change_analysis_module._run_prepared_paired_execution

    def stale_report(*args, **kwargs):
        execution = original(*args, **kwargs)
        path = Path(kwargs["output_dir"]) / "paired-report.json"
        report = json.loads(path.read_bytes())
        _mutate_duplicate_sample(report, None)
        path.write_bytes(_json_bytes(report))
        return execution

    monkeypatch.setattr(change_analysis_module, "_run_prepared_paired_execution", stale_report)
    root, target_oid, request = _repository(
        tmp_path, language="python", candidate_delta=0,
        outputs={"0": ["0", "1"], "1": ["1", "2"]},
    )
    request["candidate_oid"] = _candidate_commit(
        root, request["candidate_oid"], "def convert(value):\n    return value\n"
    )

    with pytest.raises(ValueError, match="differs from its live result"):
        run_change_analysis(
            open_project(root), request, trusted_target_oid=target_oid,
            output_dir=tmp_path / "analysis", input_tokens=("0",), repetitions=1,
        )
    assert not (tmp_path / "analysis" / "change-analysis.json").exists()


@pytest.mark.parametrize("artifact", ["paired-report.json", "change-analysis.json"])
def test_candidate_cannot_precreate_analysis_reports(tmp_path, artifact):
    root, target_oid, request = _repository(
        tmp_path, language="python", candidate_delta=0,
        outputs={"0": ["0", "1"], "1": ["1", "2"]},
    )
    candidate_source = (
        "from pathlib import Path\n"
        "root = Path(__file__).parents[2]\n"
        f"(root / {artifact!r}).write_bytes(b'candidate')\n"
        "def convert(value):\n"
        "    return value\n"
    )
    request["candidate_oid"] = _candidate_commit(root, request["candidate_oid"], candidate_source)

    with pytest.raises(FileExistsError):
        run_change_analysis(
            open_project(root), request, trusted_target_oid=target_oid,
            output_dir=tmp_path / "analysis", input_tokens=("0",), repetitions=1,
        )
    assert (tmp_path / "analysis" / artifact).read_bytes() == b"candidate"
