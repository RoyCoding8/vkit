from __future__ import annotations

from copy import deepcopy

import pytest

from tests.change._helpers import contract_json, domain_json, make_intent_revision
from vkit.change.certification import (
    DifferencePolicy,
    PairedObservation,
    assess_differences,
)
from vkit.core.schemas import SchemaValidationError


def _intent(*, admissible=("x", "y"), outputs=None, domain_inputs=None):
    if outputs is None:
        outputs = {token: ["good", "other"] for token in admissible}
    domain_inputs = domain_inputs or tuple(sorted(set(admissible) | {"extra"}))
    dom = domain_json(
        binding="example::convert",
        inputs=domain_inputs,
        observations=("bad", "good", "other"),
    )
    ctr = contract_json(outputs, admissible=admissible, domain_raw=dom)
    return make_intent_revision(
        ctr,
        source="requirements.md#convert",
        statement="Return one of the listed values for each input.",
    )


def _guard(guard_id, requirements):
    return {
        "id": guard_id,
        "requirements": [
            {"input": token, "outputs": values}
            for token, values in requirements.items()
        ],
    }


def _policy(intent, guards=()):
    return DifferencePolicy.from_json(
        {
            "schema_version": 1,
            "kind": "finite_differences",
            "intent_sha256": intent.digest,
            "guards": list(guards),
        },
        intent=intent,
    )


def _observations(intent, values=None, repetitions=2):
    if values is None:
        values = {token: ("good", "good") for token in intent.contract.admissible_inputs}
    return tuple(
        PairedObservation(token, (base,) * repetitions, (candidate,) * repetitions)
        for token, (base, candidate) in values.items()
    )


def test_policy_digest_and_json_are_canonical_across_guard_order():
    intent = _intent()
    first = _policy(intent, (
        _guard("z-case", {"y": ["other", "good"]}),
        _guard("a-case", {"x": ["other", "good"]}),
    ))
    reordered = _policy(intent, (
        _guard("a-case", {"x": ["good", "other"]}),
        _guard("z-case", {"y": ["good", "other"]}),
    ))

    assert first.digest == reordered.digest
    assert first.to_json() == {
        "schema_version": 1,
        "kind": "finite_differences",
        "intent_sha256": intent.digest,
        "guards": [
            {"id": "a-case", "requirements": [{"input": "x", "outputs": ["good", "other"]}]},
            {"id": "z-case", "requirements": [{"input": "y", "outputs": ["good", "other"]}]},
        ],
    }


def test_policy_rejects_wrong_intent_boolean_version_and_extra_fields():
    intent = _intent()
    raw = {
        "schema_version": 1,
        "kind": "finite_differences",
        "intent_sha256": intent.digest,
        "guards": [],
    }

    wrong_intent = deepcopy(raw)
    wrong_intent["intent_sha256"] = "e" * 64
    with pytest.raises(ValueError, match="different intent"):
        DifferencePolicy.from_json(wrong_intent, intent=intent)

    boolean_version = deepcopy(raw)
    boolean_version["schema_version"] = True
    with pytest.raises((SchemaValidationError, ValueError)):
        DifferencePolicy.from_json(boolean_version, intent=intent)

    extra_field = {**raw, "authority": True}
    with pytest.raises(SchemaValidationError):
        DifferencePolicy.from_json(extra_field, intent=intent)


def test_policy_rejects_duplicate_ids_rows_and_tokens():
    intent = _intent()
    duplicate_ids = [
        _guard("same", {"x": ["good"]}),
        _guard("same", {"y": ["good"]}),
    ]
    with pytest.raises(ValueError, match="duplicate difference guard id"):
        _policy(intent, duplicate_ids)

    duplicate_rows = [
        {
            "id": "row-case",
            "requirements": [
                {"input": "x", "outputs": ["good"]},
                {"input": "x", "outputs": ["other"]},
            ],
        }
    ]
    with pytest.raises(ValueError, match="duplicate input rows"):
        _policy(intent, duplicate_rows)

    duplicate_outputs = [_guard("token-case", {"x": ["good", "good"]})]
    with pytest.raises(SchemaValidationError):
        _policy(intent, duplicate_outputs)


def test_policy_rejects_guard_id_with_final_newline():
    intent = _intent()

    with pytest.raises(SchemaValidationError):
        _policy(intent, [_guard("zero\n", {"x": ["good"]})])


def test_policy_guards_cannot_expand_domain_or_weaken_standing_outputs():
    intent = _intent()

    with pytest.raises(ValueError, match="expands the accepted input domain"):
        _policy(intent, [_guard("outside", {"extra": ["good"]})])

    with pytest.raises(ValueError, match="weakens standing target intent"):
        _policy(intent, [_guard("weak", {"x": ["bad"]})])


def test_compatible_overlapping_guards_intersect_their_requirements():
    intent = _intent(outputs={"x": ["good", "other"], "y": ["good"]})
    policy = _policy(intent, (
        _guard("first", {"x": ["good", "other"]}),
        _guard("second", {"x": ["other"]}),
    ))

    allowed = assess_differences(
        intent, policy,
        _observations(intent, {"x": ("good", "other"), "y": ("good", "good")}),
        repetitions=2,
    )
    rejected = assess_differences(
        intent, policy,
        _observations(intent, {"x": ("good", "good"), "y": ("good", "good")}),
        repetitions=2,
    )

    assert allowed.status == "observed_conformance"
    assert allowed.findings[0].kind == "guarded_requirement_met"
    assert allowed.findings[0].guard_ids == ("first", "second")
    assert rejected.status == "observed_violation"
    assert rejected.findings[0].reason == "candidate violates an overlapping guard requirement"


def test_assessment_serialization_marks_finite_observation_scope_and_no_authority():
    intent = _intent(admissible=("x",))
    result = assess_differences(
        intent, _policy(intent), _observations(intent), repetitions=2
    )

    assert result.to_json() == {
        "scope": "finite_paired_observations",
        "source_proof": False,
        "approval_authority": False,
        "status": "observed_conformance",
        "coverage_complete": True,
        "findings": [{
            "input": "x",
            "kind": "preserved",
            "guard_ids": [],
            "base_output": "good",
            "candidate_output": "good",
            "reason": "base and candidate observations are equal",
        }],
        "missing_inputs": [],
    }


@pytest.mark.parametrize("repetitions", [0, -1, True, 1.5])
def test_assessment_requires_positive_integer_repetitions(repetitions):
    intent = _intent(admissible=("x",))

    with pytest.raises(ValueError, match="positive integer"):
        assess_differences(intent, _policy(intent), (), repetitions=repetitions)
