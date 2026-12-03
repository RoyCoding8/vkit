from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal

from vkit.core.inputs import canonical_digest
from vkit.core.schemas import validate
from vkit.kernel import (
    assess_difference_status,
    check_delegation_kernel,
    classify_difference,
    compare_contracts_kernel,
    intent_entails_claim_kernel,
)

_SCHEMA = "change-certification.v1.json"
_INTENT_REVISION_SCHEMA = "intent-revision.v1.json"
_DIFFERENCE_POLICY_SCHEMA = "finite-differences.v1.json"
_DELEGATION_BASIS_SCHEMA = "delegation-basis.v1.json"


class ComparisonKind(StrEnum):
    EQUIVALENT = "equivalent"
    STRENGTHENS = "strengthens"
    WEAKENS = "weakens"
    INCOMPARABLE = "incomparable"
    VACUOUS = "vacuous"
    UNKNOWN = "unknown"


class EntailmentKind(StrEnum):
    ENTAILED = "entailed"
    NOT_ENTAILED = "not_entailed"
    VACUOUS = "vacuous"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class FiniteDomain:
    binding: str
    inputs: tuple[str, ...]
    observations: tuple[str, ...]
    codec_sha256: str
    observation_sha256: str
    environment_sha256: str

    def to_json(self) -> dict[str, Any]:
        return {"binding": self.binding, "inputs": sorted(self.inputs),
                "observations": sorted(self.observations), "codec_sha256": self.codec_sha256,
                "observation_sha256": self.observation_sha256,
                "environment_sha256": self.environment_sha256}

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_json())


@dataclass(frozen=True)
class OutputRow:
    input: str
    outputs: tuple[str, ...]


@dataclass(frozen=True)
class FiniteContract:
    domain: FiniteDomain
    admissible_inputs: tuple[str, ...]
    rows: tuple[OutputRow, ...]

    def to_json(self) -> dict[str, Any]:
        return {"domain": self.domain.to_json(),
                "admissible_inputs": sorted(self.admissible_inputs),
                "allowed_outputs": [
                    {"input": row.input, "outputs": sorted(row.outputs)}
                    for row in sorted(self.rows, key=lambda row: row.input)]}

    def outputs_for(self, input_token: str) -> frozenset[str]:
        for row in self.rows:
            if row.input == input_token:
                return frozenset(row.outputs)
        return frozenset()

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_json())


@dataclass(frozen=True)
class NearMiss:
    input: str
    output: str

    def to_json(self) -> dict[str, str]:
        return {"input": self.input, "output": self.output}


@dataclass(frozen=True)
class DelegationRequest:
    basis_sha256: str
    near_miss: NearMiss

    def to_json(self) -> dict[str, Any]:
        return {"basis_sha256": self.basis_sha256,
                "near_miss": self.near_miss.to_json()}


@dataclass(frozen=True)
class DelegationBasis:
    intent_sha256: str
    baseline: FiniteContract
    assumptions: FiniteContract

    @classmethod
    def from_json(cls, raw: Any) -> DelegationBasis:
        validate("delegation basis", _DELEGATION_BASIS_SCHEMA, raw)
        if type(raw["schema_version"]) is not int or raw["schema_version"] != 1:
            raise ValueError("delegation basis schema_version must be integer 1")
        return cls(raw["intent_sha256"],
                   _finite_contract_from_validated_json(raw["baseline"]),
                   _finite_contract_from_validated_json(raw["assumptions"]))

    def to_json(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "policy": "finite_strengthening_v1",
            "scope": "restricted_captured_rust_kani_model",
            "intent_sha256": self.intent_sha256,
            "baseline": self.baseline.to_json(),
            "assumptions": self.assumptions.to_json(),
        }

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_json())


@dataclass(frozen=True)
class DelegationDerivation:
    basis: DelegationBasis
    claim: FiniteContract
    near_miss: NearMiss
    strictness_witness: tuple[str, str]

    def to_json(self) -> dict[str, Any]:
        return {
            "scope": "delegation_derivation",
            "basis_sha256": self.basis.digest,
            "basis": self.basis.to_json(),
            "claim_sha256": self.claim.digest,
            "claim": self.claim.to_json(),
            "near_miss": self.near_miss.to_json(),
            "strictness_witness": {
                "input": self.strictness_witness[0],
                "output": self.strictness_witness[1],
            },
        }


@dataclass(frozen=True)
class SemanticArtifact:
    role: Literal["binding", "codec", "observation", "environment"]
    path: str
    sha256: str

    def to_json(self) -> dict[str, str]:
        return {"path": self.path, "sha256": self.sha256}


@dataclass(frozen=True)
class IntentRevision:
    requirement_source: str
    requirement_statement: str
    contract: FiniteContract
    artifacts: tuple[SemanticArtifact, ...]

    @classmethod
    def from_json(cls, raw: Any) -> IntentRevision:
        validate("intent revision", _INTENT_REVISION_SCHEMA, raw)
        contract = _finite_contract_from_validated_json(raw["contract"])
        artifacts = tuple(
            SemanticArtifact(role, raw["artifacts"][role]["path"],
                             raw["artifacts"][role]["sha256"])
            for role in ("binding", "codec", "observation", "environment")
        )
        by_role = {artifact.role: artifact for artifact in artifacts}
        domain = contract.domain
        if (by_role["codec"].sha256 != domain.codec_sha256
                or by_role["observation"].sha256 != domain.observation_sha256
                or by_role["environment"].sha256 != domain.environment_sha256):
            raise ValueError("semantic artifact hashes must match the finite domain")
        return cls(raw["requirement"]["source"], raw["requirement"]["statement"],
                   contract, artifacts)

    def to_json(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "requirement": {"source": self.requirement_source,
                            "statement": self.requirement_statement},
            "contract": self.contract.to_json(),
            "artifacts": {artifact.role: artifact.to_json()
                          for artifact in self.artifacts},
        }

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_json())


@dataclass(frozen=True)
class DifferenceGuard:
    id: str
    requirements: tuple[OutputRow, ...]

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "requirements": [
                {"input": row.input, "outputs": sorted(row.outputs)}
                for row in sorted(self.requirements, key=lambda item: item.input)
            ],
        }


@dataclass(frozen=True)
class DifferencePolicy:
    intent_sha256: str
    guards: tuple[DifferenceGuard, ...]

    @classmethod
    def from_json(cls, raw: Any, *, intent: IntentRevision) -> DifferencePolicy:
        validate("finite difference policy", _DIFFERENCE_POLICY_SCHEMA, raw)
        if type(raw["schema_version"]) is not int or raw["schema_version"] != 1:
            raise ValueError("finite difference policy schema_version must be integer 1")
        if raw["intent_sha256"] != intent.digest:
            raise ValueError("finite difference policy names a different intent revision")

        contract = intent.contract
        admissible = set(contract.admissible_inputs)
        guards = []
        guard_ids = set()
        intersections: dict[str, set[str]] = {}
        for raw_guard in raw["guards"]:
            guard_id = raw_guard["id"]
            if guard_id in guard_ids:
                raise ValueError(f"duplicate difference guard id: {guard_id}")
            guard_ids.add(guard_id)
            rows = tuple(
                OutputRow(item["input"], tuple(item["outputs"]))
                for item in raw_guard["requirements"]
            )
            row_inputs = [row.input for row in rows]
            if len(set(row_inputs)) != len(row_inputs):
                raise ValueError(f"difference guard {guard_id!r} contains duplicate input rows")
            for row in rows:
                if row.input not in admissible:
                    raise ValueError(
                        f"difference guard {guard_id!r} expands the accepted input domain"
                    )
                standing_outputs = contract.outputs_for(row.input)
                if not set(row.outputs) <= standing_outputs:
                    raise ValueError(
                        f"difference guard {guard_id!r} weakens standing target intent for {row.input!r}"
                    )
                guard_outputs = set(row.outputs)
                previous = intersections.get(row.input)
                intersection = guard_outputs if previous is None else previous & guard_outputs
                if not intersection:
                    raise ValueError(
                        f"overlapping difference guards conflict for {row.input!r}"
                    )
                intersections[row.input] = intersection
            guards.append(DifferenceGuard(guard_id, rows))
        return cls(raw["intent_sha256"], tuple(sorted(guards, key=lambda guard: guard.id)))

    def to_json(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "kind": "finite_differences",
            "intent_sha256": self.intent_sha256,
            "guards": [guard.to_json() for guard in sorted(self.guards, key=lambda item: item.id)],
        }

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_json())


@dataclass(frozen=True)
class PairedObservation:
    input: str
    base_values: tuple[str, ...]
    candidate_values: tuple[str, ...]
    failure: str | None = None
    selected: bool = True


DifferenceKind = Literal[
    "preserved",
    "guarded_requirement_met",
    "standing_intent_repair",
    "violation",
    "unknown",
]
DifferenceStatus = Literal["observed_conformance", "observed_violation", "unknown"]


@dataclass(frozen=True)
class InputDifference:
    input: str
    kind: DifferenceKind
    guard_ids: tuple[str, ...]
    base_output: str | None
    candidate_output: str | None
    reason: str

    def to_json(self) -> dict[str, Any]:
        return {
            "input": self.input,
            "kind": self.kind,
            "guard_ids": list(self.guard_ids),
            "base_output": self.base_output,
            "candidate_output": self.candidate_output,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class DifferenceAssessment:
    status: DifferenceStatus
    coverage_complete: bool
    findings: tuple[InputDifference, ...]
    missing_inputs: tuple[str, ...]

    def to_json(self) -> dict[str, Any]:
        return {
            "scope": "finite_paired_observations",
            "source_proof": False,
            "approval_authority": False,
            "status": self.status,
            "coverage_complete": self.coverage_complete,
            "findings": [finding.to_json() for finding in self.findings],
            "missing_inputs": list(self.missing_inputs),
        }


@dataclass(frozen=True)
class ChangeCertificationRequest:
    base_oid: str
    candidate_oid: str
    declared_intent_sha256: str
    claim: FiniteContract
    delegation: DelegationRequest | None = None

    @classmethod
    def from_json(cls, raw: Any) -> ChangeCertificationRequest:
        validate("change certification request", _SCHEMA, raw)
        if len(raw["base_oid"]) != len(raw["candidate_oid"]):
            raise ValueError("base and candidate Git object IDs must use the same object format")
        claim = raw["claim"]
        delegation = None
        if "delegation" in raw:
            item = raw["delegation"]
            near_miss = item["near_miss"]
            delegation = DelegationRequest(
                item["basis_sha256"], NearMiss(near_miss["input"], near_miss["output"])
            )
        return cls(raw["base_oid"], raw["candidate_oid"], raw["intent_sha256"],
                   _finite_contract_from_validated_json(claim["contract"]), delegation)

    def to_json(self) -> dict[str, Any]:
        result = {"schema_version": 1, "base_oid": self.base_oid,
                  "candidate_oid": self.candidate_oid,
                  "intent_sha256": self.declared_intent_sha256,
                  "claim": {"kind": "finite_contract", "contract": self.claim.to_json()}}
        if self.delegation is not None:
            result["delegation"] = self.delegation.to_json()
        return result


@dataclass(frozen=True)
class RefinementCheck:
    precondition_included: bool
    postcondition_included: bool
    input_witness: str | None
    output_witness: tuple[str, str] | None

    @property
    def holds(self) -> bool:
        return self.precondition_included and self.postcondition_included


@dataclass(frozen=True)
class ContractComparison:
    kind: ComparisonKind
    old_to_new: RefinementCheck | None
    new_to_old: RefinementCheck | None


@dataclass(frozen=True)
class IntentEntailment:
    kind: EntailmentKind
    inputs_included: bool | None
    outputs_included: bool | None
    input_witness: str | None
    output_witness: tuple[str, str] | None


def _validate_contract(domain: FiniteDomain, inputs: tuple[str, ...],
                       rows: tuple[OutputRow, ...]) -> None:
    if len(set(inputs)) != len(inputs):
        raise ValueError("admissible_inputs contains duplicate tokens")
    if not set(inputs) <= set(domain.inputs):
        raise ValueError("admissible_inputs contains a token outside the domain")
    row_inputs = tuple(row.input for row in rows)
    if len(set(row_inputs)) != len(row_inputs):
        raise ValueError("allowed_outputs contains duplicate input rows")
    if set(row_inputs) != set(inputs):
        raise ValueError("allowed_outputs must have exactly one row for every admissible input")
    for row in rows:
        if not row.outputs:
            raise ValueError(f"allowed_outputs for {row.input!r} must be nonempty")
        if len(set(row.outputs)) != len(row.outputs):
            raise ValueError(f"allowed_outputs for {row.input!r} contains duplicate tokens")
        if not set(row.outputs) <= set(domain.observations):
            raise ValueError(f"allowed_outputs for {row.input!r} contains a token outside the domain")


def _finite_domain_from_validated_json(raw: dict[str, Any]) -> FiniteDomain:
    return FiniteDomain(raw["binding"], tuple(raw["inputs"]), tuple(raw["observations"]),
                        raw["codec_sha256"], raw["observation_sha256"],
                        raw["environment_sha256"])


def _finite_contract_from_validated_json(raw: dict[str, Any]) -> FiniteContract:
    domain = _finite_domain_from_validated_json(raw["domain"])
    inputs = tuple(raw["admissible_inputs"])
    rows = tuple(OutputRow(row["input"], tuple(row["outputs"]))
                 for row in raw["allowed_outputs"])
    _validate_contract(domain, inputs, rows)
    return FiniteContract(domain, inputs, rows)


def _outputs_map(contract: FiniteContract) -> dict[str, tuple[str, ...]]:
    return {row.input: row.outputs for row in contract.rows}


def _to_refinement(
    raw: tuple[bool, bool, str | None, tuple[str, str] | None] | None,
) -> RefinementCheck | None:
    if raw is None:
        return None
    return RefinementCheck(raw[0], raw[1], raw[2], raw[3])


def compare_contracts(old: FiniteContract, new: FiniteContract) -> ContractComparison:
    """An empty legal set makes comparison inconclusive.

    Directional checks remain available for inspection.
    """
    kind, old_to_new, new_to_old = compare_contracts_kernel(
        old.domain.digest,
        old.admissible_inputs,
        _outputs_map(old),
        new.domain.digest,
        new.admissible_inputs,
        _outputs_map(new),
    )
    return ContractComparison(
        ComparisonKind(kind),
        _to_refinement(old_to_new),
        _to_refinement(new_to_old),
    )


def intent_entails_claim(intent: FiniteContract, claim: FiniteContract) -> IntentEntailment:
    kind, inputs_included, outputs_included, input_witness, output_witness = (
        intent_entails_claim_kernel(
            intent.domain.digest,
            intent.admissible_inputs,
            _outputs_map(intent),
            claim.domain.digest,
            claim.admissible_inputs,
            _outputs_map(claim),
        )
    )
    return IntentEntailment(
        EntailmentKind(kind),
        inputs_included,
        outputs_included,
        input_witness,
        output_witness,
    )


_DELEGATION_MESSAGES = {
    "different_intent": "delegation basis names a different accepted intent",
    "different_domains": "delegation contracts use different finite domains",
    "empty_legal_inputs": "delegation requires a nonempty legal input set",
    "different_legal_inputs": "delegation contracts must preserve the same legal input set",
    "not_strict_strengthening": "claim must strictly strengthen the baseline without changing legal inputs",
    "missing_strictness_witness": "strict strengthening has no output witness",
    "near_miss_input_illegal": "near-miss input is not legal",
    "near_miss_output_outside_domain": "near-miss output is outside the observation domain",
    "near_miss_output_not_in_baseline": "near-miss output is not allowed by the baseline",
    "near_miss_output_in_intent": "near-miss output is allowed by the accepted intent",
    "near_miss_output_in_claim": "near-miss output is allowed by the proposed claim",
}


def check_delegation(
    intent: IntentRevision,
    basis: DelegationBasis,
    claim: FiniteContract,
    near_miss: NearMiss,
) -> DelegationDerivation:
    """Check that target-accepted assumptions authorize a strict claim refinement."""
    ok, error_code, detail_input, detail_output = check_delegation_kernel(
        intent_digest=intent.digest,
        basis_intent_digest=basis.intent_sha256,
        intent_domain_digest=intent.contract.domain.digest,
        intent_inputs=intent.contract.admissible_inputs,
        intent_outputs=_outputs_map(intent.contract),
        baseline_domain_digest=basis.baseline.domain.digest,
        baseline_inputs=basis.baseline.admissible_inputs,
        baseline_outputs=_outputs_map(basis.baseline),
        assumptions_domain_digest=basis.assumptions.domain.digest,
        assumptions_inputs=basis.assumptions.admissible_inputs,
        assumptions_outputs=_outputs_map(basis.assumptions),
        claim_domain_digest=claim.domain.digest,
        claim_inputs=claim.admissible_inputs,
        claim_outputs=_outputs_map(claim),
        domain_observations=intent.contract.domain.observations,
        near_miss_input=near_miss.input,
        near_miss_output=near_miss.output,
    )
    if not ok:
        if error_code == "empty_intersection":
            raise ValueError(
                f"intent and assumptions have an empty output intersection for {detail_input!r}"
            )
        if error_code == "not_entailed":
            if detail_output:
                raise ValueError(
                    f"accepted intent and assumptions do not entail claim: "
                    f"{detail_output!r} remains allowed for {detail_input!r}"
                )
            raise ValueError("accepted intent and assumptions do not entail claim")
        raise ValueError(_DELEGATION_MESSAGES[error_code])
    return DelegationDerivation(basis, claim, near_miss, (detail_input, detail_output))


def assess_differences(
    intent: IntentRevision,
    policy: DifferencePolicy,
    observations: tuple[PairedObservation, ...],
    *,
    repetitions: int,
) -> DifferenceAssessment:
    """Check finite paired observations against target requirements and guards."""
    if policy.intent_sha256 != intent.digest:
        raise ValueError("difference policy does not match the target intent revision")
    if type(repetitions) is not int or repetitions < 1:
        raise ValueError("repetitions must be a positive integer")

    contract = intent.contract
    admissible = tuple(sorted(contract.admissible_inputs))
    admitted = set(admissible)
    by_input: dict[str, list[PairedObservation]] = {}
    for observation in observations:
        if observation.input in admitted:
            by_input.setdefault(observation.input, []).append(observation)

    guards_by_input: dict[str, list[tuple[str, frozenset[str]]]] = {}
    for guard in policy.guards:
        for row in guard.requirements:
            guards_by_input.setdefault(row.input, []).append(
                (guard.id, frozenset(row.outputs))
            )

    findings = []
    missing = []
    observation_model = set(contract.domain.observations)
    for token in admissible:
        guard_requirements = guards_by_input.get(token, [])
        guard_ids = tuple(sorted(guard_id for guard_id, _ in guard_requirements))
        standing_outputs = contract.outputs_for(token)
        rows = by_input.get(token, [])
        selected_rows = [row for row in rows if row.selected]
        nonselected_rows = [row for row in rows if not row.selected]

        if len(selected_rows) != 1:
            reason = "missing_observation" if not selected_rows else "duplicate_observations"
            missing.append(token)
            findings.append(InputDifference(token, "unknown", guard_ids, None, None, reason))

        observations_to_check = [*selected_rows, *nonselected_rows]
        for observation in observations_to_check:
            base_output = None
            candidate_output = None
            reason = None
            if observation.failure is not None:
                reason = observation.failure or "paired_execution_failed"
            elif (len(observation.base_values) != repetitions
                  or len(observation.candidate_values) != repetitions):
                reason = "wrong_repetition_count"
            elif len(set(observation.base_values)) != 1:
                reason = "unstable_base_observations"
            elif len(set(observation.candidate_values)) != 1:
                reason = "unstable_candidate_observations"
            else:
                base_output = observation.base_values[0]
                candidate_output = observation.candidate_values[0]
                if (base_output not in observation_model
                        or candidate_output not in observation_model):
                    reason = "out_of_model_observation"

            is_sole_selected = observation.selected and len(selected_rows) == 1
            if reason is not None:
                if is_sole_selected:
                    missing.append(token)
                if is_sole_selected or not observation.selected:
                    findings.append(InputDifference(
                        token, "unknown", guard_ids, base_output, candidate_output, reason
                    ))
                continue

            finding = _classify_difference(
                token,
                base_output,
                candidate_output,
                standing_outputs,
                guard_requirements,
                guard_ids,
            )
            if is_sole_selected or finding.kind == "violation":
                findings.append(finding)

    coverage_complete = bool(admissible) and not missing
    status: DifferenceStatus = assess_difference_status(
        len(admissible), len(missing), [finding.kind for finding in findings]
    )  # type: ignore[assignment]
    return DifferenceAssessment(status, coverage_complete, tuple(findings), tuple(missing))


def _classify_difference(
    token: str,
    base_output: str,
    candidate_output: str,
    standing_outputs: frozenset[str],
    guard_requirements: list[tuple[str, frozenset[str]]],
    guard_ids: tuple[str, ...],
) -> InputDifference:
    permitted = (
        frozenset.intersection(*(outputs for _, outputs in guard_requirements))
        if guard_requirements
        else frozenset()
    )
    kind: DifferenceKind = classify_difference(
        base_output,
        candidate_output,
        standing_outputs,
        has_guards=bool(guard_requirements),
        guard_intersection=permitted,
    )  # type: ignore[assignment]
    if kind == "guarded_requirement_met":
        return InputDifference(
            token, kind, guard_ids, base_output, candidate_output,
            "candidate meets the intersected guard requirements",
        )
    if kind == "preserved":
        return InputDifference(
            token, kind, (), base_output, candidate_output,
            "base and candidate observations are equal",
        )
    if kind == "standing_intent_repair":
        return InputDifference(
            token, kind, (), base_output, candidate_output,
            "candidate repairs a base result that violates standing target intent",
        )
    if candidate_output not in standing_outputs:
        return InputDifference(
            token, kind, guard_ids, base_output, candidate_output,
            "candidate violates standing target intent",
        )
    if guard_requirements:
        return InputDifference(
            token, kind, guard_ids, base_output, candidate_output,
            "candidate violates an overlapping guard requirement",
        )
    return InputDifference(
        token, kind, (), base_output, candidate_output,
        "unguarded difference is not a standing-intent repair",
    )
