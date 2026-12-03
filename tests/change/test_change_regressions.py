from __future__ import annotations

import hashlib
import os
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from vkit.change import analysis, claim_acceptance, intent, paired, service
from vkit.change.certification import ChangeCertificationRequest, IntentRevision
from vkit.change.methods import ChangeMethodPlan, KaniMethod
from vkit.core.inputs import CapturedFile, CapturedSource
from vkit.rust.kani_toolchain import KaniToolchain


def _captured(commit: str, files: list[CapturedFile]) -> CapturedSource:
    ordered = tuple(sorted(files, key=lambda item: item.path))
    return CapturedSource(
        kind="git_commit",
        commit=commit,
        tree="b" * 40,
        parents=(),
        object_format="sha1",
        files=ordered,
    )


def _file(path: str, content: bytes, mode: str = "100644") -> CapturedFile:
    return CapturedFile(
        path=path,
        mode=mode,
        blob_oid="c" * 40,
        raw_sha256=hashlib.sha256(content).hexdigest(),
        content=content,
    )


def test_intent_rejects_semantic_artifact_mode_change():
    artifacts = {}
    base_files = []
    cand_files = []
    for role in ("binding", "codec", "observation", "environment"):
        content = f'{{"role":"{role}"}}\n'.encode("utf-8")
        path = f"verification/semantics/{role}.json"
        artifacts[role] = {"path": path, "sha256": hashlib.sha256(content).hexdigest()}
        base_files.append(_file(path, content, mode="100644"))
        cand_files.append(_file(path, content, mode="100755" if role == "binding" else "100644"))

    revision_raw = {
        "schema_version": 1,
        "requirement": {"source": "req.md#1", "statement": "x -> allow"},
        "contract": {
            "domain": {
                "binding": "example::f",
                "inputs": ["1"],
                "observations": ["1"],
                **{f"{role}_sha256": artifacts[role]["sha256"] for role in ("codec", "observation", "environment")},
            },
            "admissible_inputs": ["1"],
            "allowed_outputs": [{"input": "1", "outputs": ["1"]}],
        },
        "artifacts": artifacts,
    }
    revision = IntentRevision.from_json(revision_raw)
    rev_path = f"verification/change-intents/{revision.digest}.v1.json"
    rev_bytes = paired._json_bytes(revision.to_json())
    acc_bytes = paired._json_bytes({"schema_version": 1, "accepted": [revision.digest]})
    for container in (base_files, cand_files):
        container.append(_file(rev_path, rev_bytes))
        container.append(_file("verification/change-intents/accepted.v1.json", acc_bytes))

    base = _captured("1" * 40, base_files)
    cand = _captured("2" * 40, cand_files)
    request = ChangeCertificationRequest.from_json({
        "schema_version": 1,
        "base_oid": "1" * 40,
        "candidate_oid": "2" * 40,
        "intent_sha256": revision.digest,
        "claim": {"kind": "finite_contract", "contract": deepcopy(revision_raw["contract"])},
    })
    with pytest.raises(ValueError, match="candidate binding artifact differs"):
        intent._bind_captured_policy(request, base, cand)


def test_paired_write_artifact_rejects_symlink_parent(tmp_path: Path):
    if os.name == "nt":
        pytest.skip("POSIX symlink test")
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "run"
    root.mkdir()
    (root / "linked").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="link"):
        paired._write_artifact(root, "linked/out.txt", b"data", "text/plain")
    assert not (outside / "out.txt").exists()


def test_paired_source_matches_skips_posix_mode_on_nt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    f = tmp_path / "script.sh"
    f.write_bytes(b"echo hi\n")
    f.chmod(0o644)
    src = _captured("1" * 40, [_file("script.sh", b"echo hi\n", mode="100755")])
    if os.name != "nt":
        assert not paired._source_matches(src, tmp_path)
    monkeypatch.setattr(paired.os, "name", "nt")
    assert paired._source_matches(src, tmp_path)


def test_analysis_passes_intent_admissible_inputs_as_shrink_domain(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    seen: dict[str, object] = {}

    def fake_paired(*args, **kwargs):
        seen["shrink_domain"] = kwargs.get("shrink_domain")
        raise RuntimeError("stop-after-capture")

    monkeypatch.setattr(analysis, "_run_prepared_paired_execution", fake_paired)
    monkeypatch.setattr(
        analysis, "_policy_for_captures",
        lambda *_a: (object(), {"default": True}, b"{}"),
    )
    bound = SimpleNamespace(
        intent=SimpleNamespace(contract=SimpleNamespace(admissible_inputs=("2", "4"))),
        request=SimpleNamespace(claim=SimpleNamespace(admissible_inputs=("1", "2", "3", "4"))),
    )
    with pytest.raises(RuntimeError, match="stop-after-capture"):
        analysis._run_prepared_change_analysis(
            bound, _captured("1" * 40, []), _captured("2" * 40, []),
            output_dir=tmp_path / "out",
            input_tokens=("4",),
        )
    assert seen["shrink_domain"] == ("2", "4")


def test_claim_acceptance_rejects_dangling_cancel_link_and_symlink_change_output(tmp_path: Path):
    if os.name == "nt":
        pytest.skip("POSIX symlink test")
    base = _captured("1" * 40, [])
    cand = _captured("2" * 40, [])
    record = {
        "state": "done",
        "verification": {
            "change_certification": {
                "status": "model_verified",
                "stopped": None,
                "delegated_claim": {"status": "accepted"},
            }
        },
    }
    (tmp_path / "change-output").mkdir()
    (tmp_path / "cancel").symlink_to(tmp_path / "nonexistent-target")
    with pytest.raises(ValueError, match="cancelled, incomplete or stale"):
        claim_acceptance.validate_claim_acceptance(record, tmp_path, base, cand)

    other = tmp_path / "dir2"
    other.mkdir()
    (other / "change-output").symlink_to(tmp_path / "outside-target")
    record_unpub = {"state": "done", "verification": {"change_certification": {"delegated_claim": {"status": "unknown"}}}}
    with pytest.raises(ValueError, match="unpublished claim acceptance"):
        claim_acceptance.validate_claim_acceptance(record_unpub, other, base, cand)


def test_service_preserves_refuted_delegated_claim_when_cancelled_late(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    cancel_state = {"flag": False}
    bound = SimpleNamespace(
        digest="a" * 64,
        intent=SimpleNamespace(digest="b" * 64, requirement_source="req", requirement_statement="stmt"),
        delegation=object(),
    )
    base = SimpleNamespace(digest="c" * 64)
    cand = SimpleNamespace(digest="d" * 64)
    toolchain = KaniToolchain(
        kani_root=tmp_path / "kani",
        rustup_home=tmp_path / "rustup",
        cargo_home=tmp_path / "cargo",
        kani_manifest_sha256="1" * 64,
        rust_manifest_sha256="2" * 64,
        rustup_sha256="3" * 64,
    )
    methods = ChangeMethodPlan(steps=(KaniMethod(toolchain=toolchain, timeout_seconds=10.0),))

    def fake_prepare(_b, _base, _cand):
        return object()

    def fake_run_kani(_prog, *, toolchain, output_dir: Path, timeout_seconds, should_cancel):
        output_dir.mkdir(parents=True, exist_ok=True)
        rp = output_dir / "report.json"
        rp.write_bytes(b"{}")
        return SimpleNamespace(
            kind="verified",
            reason="ok",
            report_path=rp,
            report_sha256=hashlib.sha256(b"{}").hexdigest(),
        )

    def fake_claim_program(_b, _base, _cand, *, purpose):
        return SimpleNamespace(purpose=purpose)

    def fake_run_claim(_prog, *, toolchain, output_dir: Path, timeout_seconds, should_cancel):
        cancel_state["flag"] = True
        return SimpleNamespace(kind="proof_rejected", reason="claim_failed")

    import vkit.rust.kani_execution as kani_exec
    import vkit.rust.rust_relational as rust_rel

    monkeypatch.setattr(service, "_prepare_captured_rust_relational", fake_prepare)
    monkeypatch.setattr(service, "run_kani_relational", fake_run_kani)
    monkeypatch.setattr(rust_rel, "prepare_rust_claim_program", fake_claim_program)
    monkeypatch.setattr(kani_exec, "run_kani_claim", fake_run_claim)

    report = service.run_change_methods(
        bound, base, cand, methods, output_dir=tmp_path / "out",
        should_cancel=lambda: cancel_state["flag"],
    )
    assert report["delegated_claim"]["status"] == "refuted"
    assert report["status"] == "model_verified"
    assert report["stopped"] is None
