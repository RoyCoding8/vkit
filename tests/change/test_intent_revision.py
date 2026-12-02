from __future__ import annotations

import hashlib
import json

import pytest

from helpers import git
from tests.change._helpers import (
    SEMANTIC_ROLES,
    build_intent_repo,
    contract_json,
    domain_json,
    git_commit,
    git_output,
    intent_revision_json,
    request_json,
)
from vkit.change.certification import ChangeCertificationRequest, IntentRevision
from vkit.change.intent import preflight_change_request
from vkit.core.schemas import SchemaValidationError
from vkit.runtime.paths import open_project


def _sample_revision() -> dict:
    hashes = {role: hashlib.sha256(role.encode()).hexdigest() for role in SEMANTIC_ROLES}
    dom = domain_json(
        binding="example::choose",
        inputs=("x", "y"),
        observations=("allow", "deny", "other"),
        codec_sha256=hashes["codec"],
        observation_sha256=hashes["observation"],
        environment_sha256=hashes["environment"],
    )
    ctr = contract_json({"x": ["allow", "deny"]}, admissible=("x",), domain_raw=dom)
    return intent_revision_json(
        ctr,
        source="requirements.md#choice",
        statement="Either allow or deny is legal.",
        binding_sha256=hashes["binding"],
        artifact_prefix="verification/semantics/",
    )


def test_intent_revision_round_trip_normalizes_contract_sets():
    raw = _sample_revision()
    raw["contract"]["domain"]["inputs"].reverse()
    raw["contract"]["domain"]["observations"].reverse()

    intent = IntentRevision.from_json(raw)

    assert intent.requirement_source == "requirements.md#choice"
    assert intent.requirement_statement == "Either allow or deny is legal."
    assert intent.to_json()["contract"]["domain"]["inputs"] == ["x", "y"]
    assert intent.digest == IntentRevision.from_json(intent.to_json()).digest


@pytest.mark.parametrize("role", ["codec", "observation", "environment"])
def test_intent_revision_requires_domain_artifact_hash_coupling(role):
    raw = _sample_revision()
    raw["artifacts"][role]["sha256"] = "0" * 64

    with pytest.raises(ValueError, match="artifact hashes"):
        IntentRevision.from_json(raw)


def test_intent_revision_rejects_unknown_fields():
    raw = _sample_revision()
    raw["accepted"] = True

    with pytest.raises(SchemaValidationError):
        IntentRevision.from_json(raw)


def test_change_request_json_projection_preserves_semantic_request():
    intent = IntentRevision.from_json(_sample_revision())
    raw = request_json(intent.contract.to_json(), intent_sha256=intent.digest)

    request = ChangeCertificationRequest.from_json(raw)

    assert request.to_json() == raw


@pytest.mark.parametrize("record", ["accepted-list", "current-revision"])
@pytest.mark.parametrize("operation", ["edit", "delete"])
def test_preflight_rejects_candidate_intent_authority_drift(tmp_path, record, operation):
    root, target_oid, request, _, revision_path = build_intent_repo(tmp_path)
    path = root / ("verification/change-intents/accepted.v1.json" if record == "accepted-list" else revision_path)
    if operation == "delete":
        path.unlink()
    else:
        modified = json.loads(path.read_bytes())
        if record == "accepted-list":
            modified["accepted"].append("0" * 64)
        else:
            modified["requirement"]["statement"] = "Candidate changed the accepted requirement."
        path.write_text(json.dumps(modified), encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "change candidate intent authority")
    request["candidate_oid"] = git_output(root, "rev-parse", "HEAD")

    with pytest.raises(ValueError, match="candidate .* differs from trusted target"):
        preflight_change_request(open_project(root), request, trusted_target_oid=target_oid)


def test_preflight_allows_unaccepted_intent_proposal_without_granting_authority(tmp_path):
    root, target_oid, request, raw, _ = build_intent_repo(tmp_path)
    proposal_raw = json.loads(json.dumps(raw))
    proposal_raw["requirement"]["statement"] = "Proposed replacement requirement."
    proposal = IntentRevision.from_json(proposal_raw)
    proposal_path = root / f"verification/change-intents/{proposal.digest}.v1.json"
    proposal_path.write_text(json.dumps(proposal.to_json()), encoding="utf-8")
    request["candidate_oid"] = git_commit(root, "propose an unaccepted intent")

    bound = preflight_change_request(open_project(root), request, trusted_target_oid=target_oid)

    assert bound.intent.digest == request["intent_sha256"]
    assert bound.intent.digest != proposal.digest
    assert bound.to_json()["candidate_behavior_checked"] is False
