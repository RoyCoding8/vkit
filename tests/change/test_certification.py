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
    EntailmentKind,
    compare_contracts,
    intent_entails_claim,
)
from vkit.core.schemas import SchemaValidationError


def _domain(**changes):
    return domain_json(**{
        "binding": "ledger::reserve",
        "inputs": ("empty", "available"),
        "observations": ("rejected", "reserved", "unchanged"),
        **changes,
    })


def _contract(admissible=("available",), outputs=None, domain_raw=None):
    if outputs is None:
        outputs = {"available": ["reserved", "unchanged"]}
    return contract_json(
        outputs,
        admissible=admissible,
        domain_raw=domain_raw or _domain(),
    )


def _request(contract_raw=None):
    return request_json(contract_raw or _contract())


def test_compare_contracts_smoke():
    narrow = parse_finite_contract(_contract(outputs={"available": ["reserved"]}))
    broad = parse_finite_contract(_contract(outputs={"available": ["reserved", "unchanged"]}))
    reordered = parse_finite_contract(_contract(outputs={"available": ["unchanged", "reserved"]}))

    strengthens = compare_contracts(broad, narrow)
    assert strengthens.kind is ComparisonKind.STRENGTHENS
    assert strengthens.old_to_new.precondition_included is True
    assert strengthens.old_to_new.postcondition_included is True
    assert strengthens.new_to_old.postcondition_included is False
    assert strengthens.new_to_old.output_witness == ("available", "unchanged")
    assert compare_contracts(narrow, broad).kind is ComparisonKind.WEAKENS
    assert compare_contracts(broad, reordered).kind is ComparisonKind.EQUIVALENT
    assert narrow.domain.digest == parse_finite_contract(
        _contract(domain_raw=_domain(inputs=["available", "empty"],
                                     observations=["unchanged", "reserved", "rejected"]))
    ).domain.digest
    assert compare_contracts(
        broad, parse_finite_contract(_contract(domain_raw=_domain(codec_sha256="e" * 64)))
    ).kind is ComparisonKind.UNKNOWN


def test_intent_entails_claim_smoke():
    narrow = parse_finite_contract(_contract(outputs={"available": ["reserved"]}))
    broad = parse_finite_contract(_contract(outputs={"available": ["reserved", "unchanged"]}))

    assert intent_entails_claim(narrow, broad).kind is EntailmentKind.ENTAILED
    rejected = intent_entails_claim(broad, narrow)
    assert rejected.kind is EntailmentKind.NOT_ENTAILED
    assert rejected.inputs_included is True
    assert rejected.outputs_included is False
    assert rejected.output_witness == ("available", "unchanged")
    assert intent_entails_claim(
        broad, parse_finite_contract(_contract(domain_raw=_domain(codec_sha256="e" * 64)))
    ).kind is EntailmentKind.UNKNOWN


def test_change_request_parser_keeps_claimed_intent_digest_untrusted():
    parsed = ChangeCertificationRequest.from_json(_request())

    assert parsed.base_oid == "1" * 40
    assert parsed.candidate_oid == "2" * 40
    assert parsed.declared_intent_sha256 == "d" * 64
    assert parsed.claim.admissible_inputs == ("available",)


def test_parser_rejects_incomplete_output_rows():
    raw = _request(contract_raw=_contract(outputs={}))

    with pytest.raises(ValueError, match="exactly one row"):
        ChangeCertificationRequest.from_json(raw)


@pytest.mark.parametrize("kind", ["verus_source", "expression", "unknown"])
def test_parser_rejects_unsupported_claim_discriminants(kind):
    raw = _request()
    raw["claim"]["kind"] = kind

    with pytest.raises(SchemaValidationError):
        ChangeCertificationRequest.from_json(raw)


@pytest.mark.parametrize("field,value", [
    ("base_oid", "HEAD"),
    ("candidate_oid", "a" * 39),
])
def test_parser_requires_full_git_object_identities(field, value):
    raw = _request()
    raw[field] = value

    with pytest.raises(SchemaValidationError):
        ChangeCertificationRequest.from_json(raw)


def test_parser_rejects_mixed_git_object_formats():
    raw = _request()
    raw["candidate_oid"] = "2" * 64

    with pytest.raises(ValueError, match="same object format"):
        ChangeCertificationRequest.from_json(raw)


@pytest.mark.parametrize("field,value", [
    ("intent_sha256", "d" * 64 + "\n"),
    ("base_oid", "1" * 40 + "\n"),
    ("candidate_oid", "2" * 64 + "\n"),
])
def test_parser_rejects_trailing_newline_in_fixed_length_identity(field, value):
    raw = _request()
    raw[field] = value

    with pytest.raises(SchemaValidationError):
        ChangeCertificationRequest.from_json(raw)


def test_parser_rejects_output_tokens_outside_domain_universe():
    raw = _request(contract_raw=_contract(outputs={"available": ["not-a-token"]}))

    with pytest.raises(ValueError, match="outside the domain"):
        ChangeCertificationRequest.from_json(raw)


def test_parser_rejects_duplicate_rows_and_duplicate_tokens():
    raw = _request()
    raw["claim"]["contract"]["allowed_outputs"].append(
        deepcopy(raw["claim"]["contract"]["allowed_outputs"][0])
    )

    with pytest.raises(ValueError, match="duplicate input rows"):
        ChangeCertificationRequest.from_json(raw)
