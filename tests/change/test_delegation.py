from __future__ import annotations

from copy import deepcopy

import pytest

from tests.change._helpers import (
    contract_json,
    domain_json,
    parse_finite_contract,
    request_json,
)
from vkit.change.certification import (
    ChangeCertificationRequest,
    ComparisonKind,
    DelegationBasis,
    EntailmentKind,
    IntentRevision,
    NearMiss,
    check_delegation,
    compare_contracts,
    intent_entails_claim,
)
from vkit.core.schemas import SchemaValidationError, validate


def _finite(outputs, *, admissible=("x",), domain_raw=None):
    return parse_finite_contract(
        contract_json(outputs, admissible=admissible, domain_raw=domain_raw)
    )


def _intent(value):
    return IntentRevision("requirements.md#reserve", "Reserve within policy.", value, ())


def _accepted_case():
    accepted_intent = _intent(_finite({"x": ["zero", "one"]}))
    baseline = _finite({"x": ["zero", "one", "two"]})
    assumptions = _finite({"x": ["zero"]})
    claim = _finite({"x": ["zero"]})
    basis = DelegationBasis(accepted_intent.digest, baseline, assumptions)
    return accepted_intent, basis, claim, NearMiss("x", "two")


def test_delegation_accepts_claim_entailed_by_target_assumptions_and_strict_over_baseline():
    accepted_intent, basis, claim, near_miss = _accepted_case()

    assert intent_entails_claim(accepted_intent.contract, claim).kind is EntailmentKind.NOT_ENTAILED
    result = check_delegation(accepted_intent, basis, claim, near_miss)

    assert result.basis is basis
    assert result.claim is claim
    assert result.near_miss == NearMiss("x", "two")
    assert result.strictness_witness == ("x", "one")
    serialized = result.to_json()
    assert serialized["scope"] == "delegation_derivation"
    assert serialized["basis"] == basis.to_json()
    assert serialized["claim"] == claim.to_json()
    assert serialized["basis_sha256"] == basis.digest
    assert serialized["claim_sha256"] == claim.digest


def test_delegation_accepts_claim_when_intent_alone_already_entails_it():
    accepted_intent = _intent(_finite({"x": ["zero"]}))
    baseline = _finite({"x": ["zero", "one"]})
    assumptions = _finite({"x": ["zero", "one"]})
    claim = _finite({"x": ["zero"]})

    result = check_delegation(
        accepted_intent,
        DelegationBasis(accepted_intent.digest, baseline, assumptions),
        claim,
        NearMiss("x", "one"),
    )

    assert result.strictness_witness == ("x", "one")
    assert intent_entails_claim(accepted_intent.contract, claim).kind is EntailmentKind.ENTAILED
    assert compare_contracts(baseline, claim).kind is ComparisonKind.STRENGTHENS


def _case_equivalent_to_baseline():
    accepted_intent = _intent(_finite({"x": ["zero", "one"]}))
    baseline = _finite({"x": ["zero", "one"]})
    return accepted_intent, DelegationBasis(accepted_intent.digest, baseline, baseline), baseline, NearMiss("x", "two")


def _case_excludes_legal_input():
    accepted_intent = _intent(_finite({"x": ["zero"], "y": ["zero"]}, admissible=("x", "y")))
    baseline = _finite({"x": ["zero"], "y": ["zero", "one"]}, admissible=("x", "y"))
    assumptions = _finite({"x": ["zero"], "y": ["zero"]}, admissible=("x", "y"))
    return accepted_intent, DelegationBasis(accepted_intent.digest, baseline, assumptions), _finite({"x": ["zero"]}), NearMiss("x", "one")


def _case_empty_intersection():
    accepted_intent = _intent(_finite({"x": ["zero"]}))
    baseline = _finite({"x": ["zero", "one"]})
    assumptions = _finite({"x": ["one"]})
    return accepted_intent, DelegationBasis(accepted_intent.digest, baseline, assumptions), _finite({"x": ["zero"]}), NearMiss("x", "one")


def _case_near_miss_not_in_baseline():
    accepted_intent = _intent(_finite({"x": ["zero"]}))
    baseline = _finite({"x": ["zero", "one"]})
    assumptions = _finite({"x": ["zero"]})
    return accepted_intent, DelegationBasis(accepted_intent.digest, baseline, assumptions), _finite({"x": ["zero"]}), NearMiss("x", "two")


def _with_override(*, basis_digest=None, claim=None, near_miss=None):
    accepted_intent, basis, default_claim, default_nm = _accepted_case()
    if basis_digest is not None:
        basis = DelegationBasis(basis_digest, basis.baseline, basis.assumptions)
    return accepted_intent, basis, claim or default_claim, near_miss or default_nm


_REJECTION_CASES = [
    pytest.param(_case_equivalent_to_baseline, "strictly strengthen", id="equivalent_to_baseline"),
    pytest.param(lambda: _with_override(claim=_finite({"x": ["two"]})), "do not entail claim", id="not_entailed"),
    pytest.param(_case_excludes_legal_input, "same legal input set", id="excludes_legal_input"),
    pytest.param(
        lambda: _with_override(claim=_finite({"x": ["zero"]}, domain_raw=domain_json(codec_sha256="e" * 64))),
        "different finite domains", id="different_domain",
    ),
    pytest.param(_case_empty_intersection, "empty output intersection", id="empty_intersection"),
    pytest.param(lambda: _with_override(basis_digest="e" * 64), "different accepted intent", id="wrong_intent_digest"),
    pytest.param(lambda: _with_override(near_miss=NearMiss("y", "two")), "input is not legal", id="near_miss_illegal_input"),
    pytest.param(lambda: _with_override(near_miss=NearMiss("x", "unknown")), "outside the observation domain", id="near_miss_out_of_domain"),
    pytest.param(lambda: _with_override(near_miss=NearMiss("x", "zero")), "allowed by the accepted intent", id="near_miss_in_intent_zero"),
    pytest.param(lambda: _with_override(near_miss=NearMiss("x", "one")), "allowed by the accepted intent", id="near_miss_in_intent_one"),
    pytest.param(_case_near_miss_not_in_baseline, "not allowed by the baseline", id="near_miss_not_in_baseline"),
]


@pytest.mark.parametrize("build_case,message", _REJECTION_CASES)
def test_delegation_rejections(build_case, message):
    accepted_intent, basis, claim, near_miss = build_case()

    with pytest.raises(ValueError, match=message):
        check_delegation(accepted_intent, basis, claim, near_miss)


def test_delegation_basis_schema_round_trip_is_canonical_and_closed():
    accepted_intent, basis, _, _ = _accepted_case()
    raw = basis.to_json()

    parsed = DelegationBasis.from_json(raw)

    assert parsed.intent_sha256 == accepted_intent.digest
    assert parsed.to_json() == raw
    assert parsed.digest == basis.digest
    raw_with_extra = deepcopy(raw)
    raw_with_extra["accepted_by"] = "candidate"
    with pytest.raises(SchemaValidationError):
        DelegationBasis.from_json(raw_with_extra)


def test_change_request_optional_delegation_round_trips_without_changing_legacy_identity():
    accepted_intent, basis, claim, near_miss = _accepted_case()
    raw = request_json(claim.to_json(), intent_sha256=accepted_intent.digest)
    legacy = ChangeCertificationRequest.from_json(raw)
    assert legacy.to_json() == raw

    raw["delegation"] = {
        "basis_sha256": basis.digest,
        "near_miss": near_miss.to_json(),
    }
    parsed = ChangeCertificationRequest.from_json(raw)

    assert parsed.delegation is not None
    assert parsed.delegation.to_json() == raw["delegation"]
    assert parsed.to_json() == raw
    raw["delegation"]["candidate_accepted"] = True
    with pytest.raises(SchemaValidationError):
        ChangeCertificationRequest.from_json(raw)


def test_accepted_basis_registry_schema_is_closed_and_uses_digests():
    accepted = {"schema_version": 1, "accepted": ["d" * 64]}

    validate("accepted claim bases", "accepted-claim-bases.v1.json", accepted)

    with pytest.raises(SchemaValidationError):
        validate("accepted claim bases", "accepted-claim-bases.v1.json",
                 {**accepted, "candidate_claim": True})
