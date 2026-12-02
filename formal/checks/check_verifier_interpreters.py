"""Exhaustive real-code formal checker for Lean 4, TLC, Property, and Node report interpreters.

Enumerates finite abstract report states and runs the real pure-core interpreters
(`lean_adapter.interpret`, `tlc_adapter.interpret`, `property_adapter.interpret`,
and `node_adapter.interpret`) against independent specification oracles and explicit
safety invariants, then proves the checker catches deliberate negative-control mutants.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import tempfile
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Callable

from vkit.core.outcome import Blocked, BlockedReason
from vkit.verifiers import lean_adapter, node_adapter, property_adapter, tlc_adapter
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

LEAN_VERSION = "4.16.0"
LEAN_MODULE = "ProofChallenge"
LEAN_THEOREM = "main_theorem"
LEAN_PERMITTED_AXIOMS = ("propext", "Classical.choice", "Quot.sound")
LEAN_OLEAN_DIGEST = "1" * 64
LEAN_OLEAN_DIGEST_ALT = "2" * 64
LEAN_WRONG_DIGEST = "0" * 64

TLC_VERSION = "2.19"
TLC_JAR_SHA256 = "a" * 64
TLC_MODEL_MODULE = "SpecModel"
TLC_MODEL_PATH = "SpecModel.tla"
TLC_CONFIG_PATH = "SpecModel.cfg"
TLC_PROPERTY = "TypeOK"
TLC_BOUND_NAME = "N"
TLC_BOUND_VALUE = 2

PROP_TEST_ID = "tests/test_prop.py::test_invariant"
PROP_PINNED_EXAMPLES = 50

NODE_FILE = "suite.test.js"
NODE_NAME = "handles input"
NODE_TEST_ID = f"{NODE_FILE}::{NODE_NAME}"


class OutcomeKind(StrEnum):
    PASS = "PASS"
    FAIL_WITNESS = "FAIL_WITNESS"
    BLOCKED = "BLOCKED"


class DigestState(StrEnum):
    MATCH = "match"
    EMPTY = "empty"
    MISMATCH = "mismatch"


class RecheckState(StrEnum):
    MATCH = "match"
    MISSING = "missing"
    EXIT_NONZERO = "exit_nonzero"
    DIGEST_MISMATCH = "digest_mismatch"


class TheoremResolution(StrEnum):
    RESOLVED = "resolved"
    MISSING_ERROR = "missing_error"
    UNREPORTED = "unreported"
    AUDIT_NONZERO = "audit_nonzero"


class AxiomProfile(StrEnum):
    NONE = "none"
    PERMITTED = "permitted"
    SORRY = "sorry"
    UNAPPROVED = "unapproved"
    CUSTOM = "custom"
    SORRY_AND_CUSTOM = "sorry_and_custom"


class ComparatorStatus(StrEnum):
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    CHALLENGE_CHANGED = "challenge_changed"
    UNKNOWN = "unknown"


class TlcSummaryState(StrEnum):
    ABSENT = "absent"
    QUEUE_ZERO = "queue_zero"
    QUEUE_NONZERO = "queue_nonzero"


class TlcPropertyState(StrEnum):
    ALL_SATISFIED = "all_satisfied"
    MISSING_IN_CONFIG = "missing_in_config"
    VIOLATED_VALIDATED = "violated_validated"
    VIOLATED_UNVALIDATED = "violated_unvalidated"
    VIOLATED_INCOMPLETE_WITNESS = "violated_incomplete_witness"


class TlcBoundsState(StrEnum):
    MATCH = "match"
    MISMATCH = "mismatch"


@dataclass(frozen=True)
class ExpectedOutcome:
    kind: OutcomeKind
    reason: BlockedReason | None = None
    token: str | None = None


@dataclass(frozen=True)
class LeanAbstractState:
    digest_state: DigestState
    build1_exit: int
    build1_sorry_msg: bool
    recheck_state: RecheckState
    theorem_resolution: TheoremResolution
    axiom_profile: AxiomProfile


@dataclass(frozen=True)
class ComparatorAbstractState:
    status: ComparatorStatus
    digest_state: DigestState
    exit_code: int


@dataclass(frozen=True)
class TlcAbstractState:
    exit_code: int
    simulation_mode: bool
    summary_state: TlcSummaryState
    completed_banner: bool
    config_digest_match: bool
    property_state: TlcPropertyState
    bounds_state: TlcBoundsState


@dataclass(frozen=True)
class PropertyAbstractState:
    outcome: str
    generator_present: bool
    measured_examples: int
    pinned_steps: int
    measured_steps: int


@dataclass(frozen=True)
class NodeAbstractState:
    required_present: bool
    directive: str | None
    verdict: str
    code: str


def _blocked_token(result: Blocked) -> str:
    return result.detail.partition(":")[0]


def _classify_result(result: Any) -> ExpectedOutcome:
    if isinstance(result, Blocked):
        return ExpectedOutcome(OutcomeKind.BLOCKED, result.reason, _blocked_token(result))
    if result.observations and not result.counterexamples:
        return ExpectedOutcome(OutcomeKind.PASS)
    return ExpectedOutcome(OutcomeKind.FAIL_WITNESS)


def _lean_expected_axioms(profile: AxiomProfile) -> tuple[str, ...]:
    mapping: dict[AxiomProfile, tuple[str, ...]] = {
        AxiomProfile.NONE: (),
        AxiomProfile.PERMITTED: tuple(sorted(LEAN_PERMITTED_AXIOMS)),
        AxiomProfile.SORRY: tuple(sorted(("propext", lean_adapter.SORRY_AXIOM))),
        AxiomProfile.UNAPPROVED: tuple(sorted(("propext", "Lean.ofReduceBool"))),
        AxiomProfile.CUSTOM: tuple(sorted(("propext", "CustomAx"))),
        AxiomProfile.SORRY_AND_CUSTOM: tuple(sorted((lean_adapter.SORRY_AXIOM, "CustomAx"))),
    }
    return mapping[profile]


def _lean_oracle(state: LeanAbstractState) -> ExpectedOutcome:
    """Independent specification oracle for reviewed-profile Lean interpretation."""
    if state.digest_state is DigestState.EMPTY:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.ARTIFACT_MALFORMED, "challenge_unknown")
    if state.digest_state is DigestState.MISMATCH:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.SOURCE_CHANGED, "challenge_altered")
    if state.build1_exit != 0 or state.recheck_state is RecheckState.EXIT_NONZERO:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.FORMAL_OBLIGATION, "incomplete_proof")
    if state.build1_sorry_msg:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.FORMAL_OBLIGATION, "incomplete_proof")
    if state.recheck_state in {RecheckState.MISSING, RecheckState.DIGEST_MISMATCH}:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.INTERNAL_ERROR, "recheck_diverged")
    if state.theorem_resolution is TheoremResolution.MISSING_ERROR:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.SCENARIO_UNKNOWN, "theorem_absent")
    if state.theorem_resolution is TheoremResolution.AUDIT_NONZERO:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.INTERNAL_ERROR, "audit_failed")
    if state.theorem_resolution is TheoremResolution.UNREPORTED:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.FORMAL_OBLIGATION, "axioms_unreported")
    if state.axiom_profile in {AxiomProfile.SORRY, AxiomProfile.SORRY_AND_CUSTOM}:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.FORMAL_OBLIGATION, "proof_incomplete")
    if state.axiom_profile in {AxiomProfile.UNAPPROVED, AxiomProfile.CUSTOM}:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.FORMAL_OBLIGATION, "axioms_unapproved")
    return ExpectedOutcome(OutcomeKind.PASS)


def _lean_safety_violations(
    state: LeanAbstractState,
    actual: ExpectedOutcome,
    result: lean_adapter.AdapterResult | Blocked,
) -> list[str]:
    """Safety invariants that must hold for every Lean abstract state."""
    violations: list[str] = []
    if actual.kind is OutcomeKind.PASS:
        if state.axiom_profile in {AxiomProfile.SORRY, AxiomProfile.SORRY_AND_CUSTOM}:
            violations.append("lean_passed_with_sorryAx")
        if state.build1_sorry_msg:
            violations.append("lean_passed_with_sorry_message")
        if state.axiom_profile in {AxiomProfile.UNAPPROVED, AxiomProfile.CUSTOM}:
            violations.append("lean_passed_with_unapproved_axiom")
        if state.digest_state is not DigestState.MATCH:
            violations.append("lean_passed_with_digest_mismatch_or_empty")
        if state.recheck_state is not RecheckState.MATCH:
            violations.append("lean_passed_without_matching_recheck2")
        if state.build1_exit != 0:
            violations.append("lean_passed_with_nonzero_build_exit")
        if state.theorem_resolution is not TheoremResolution.RESOLVED:
            violations.append("lean_passed_without_resolved_theorem")
        assert isinstance(result, lean_adapter.AdapterResult)
        if result.logical_trust is None:
            violations.append("lean_pass_missing_logical_trust")
        elif result.logical_trust["axioms"]["status"] != "reported":
            violations.append("lean_pass_axioms_not_reported_in_trust")
    return violations


def _comparator_oracle(state: ComparatorAbstractState) -> ExpectedOutcome:
    if state.status is ComparatorStatus.CHALLENGE_CHANGED:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.NOT_APPROVED, "challenge_changed")
    if state.status is ComparatorStatus.ACCEPTED:
        if state.digest_state is DigestState.EMPTY:
            return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.ARTIFACT_MALFORMED, "challenge_unknown")
        if state.digest_state is DigestState.MISMATCH:
            return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.SOURCE_CHANGED, "challenge_altered")
        if state.exit_code != 0:
            return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.ARTIFACT_MALFORMED, "report_malformed")
        return ExpectedOutcome(OutcomeKind.PASS)
    if state.status is ComparatorStatus.REJECTED:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.FORMAL_OBLIGATION, "proof_rejected")
    return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.ARTIFACT_MALFORMED, "report_malformed")


def _comparator_safety_violations(
    state: ComparatorAbstractState,
    actual: ExpectedOutcome,
) -> list[str]:
    violations: list[str] = []
    if actual.kind is OutcomeKind.PASS:
        if state.status is not ComparatorStatus.ACCEPTED:
            violations.append("comparator_passed_without_accepted_status")
        if state.digest_state is not DigestState.MATCH:
            violations.append("comparator_passed_with_bad_challenge_digest")
        if state.exit_code != 0:
            violations.append("comparator_passed_with_nonzero_exit_code")
    return violations


def _build_lean_report(
    state: LeanAbstractState,
    challenge_path: Path,
    measured_sha256: str,
) -> bytes:
    if state.digest_state is DigestState.MATCH:
        source_sha = measured_sha256
    elif state.digest_state is DigestState.EMPTY:
        source_sha = ""
    else:
        source_sha = LEAN_WRONG_DIGEST

    build1_messages: list[dict[str, Any]] = []
    if state.build1_exit != 0:
        build1_messages.append({
            "severity": "error",
            "kind": "error",
            "data": "type mismatch",
        })
    if state.build1_sorry_msg:
        build1_messages.append({
            "severity": "warning",
            "kind": "hasSorry",
            "data": "declaration uses 'sorry'",
        })

    steps: list[dict[str, Any]] = [
        {
            "name": "build:1",
            "exit_code": state.build1_exit,
            "olean_digest": LEAN_OLEAN_DIGEST,
            "messages": build1_messages,
        }
    ]

    if state.recheck_state is RecheckState.MATCH:
        steps.append({
            "name": "recheck:2",
            "exit_code": 0,
            "olean_digest": LEAN_OLEAN_DIGEST,
            "messages": [],
        })
    elif state.recheck_state is RecheckState.EXIT_NONZERO:
        steps.append({
            "name": "recheck:2",
            "exit_code": 1,
            "olean_digest": LEAN_OLEAN_DIGEST,
            "messages": [{"severity": "error", "kind": "error", "data": "recheck failed"}],
        })
    elif state.recheck_state is RecheckState.DIGEST_MISMATCH:
        steps.append({
            "name": "recheck:2",
            "exit_code": 0,
            "olean_digest": LEAN_OLEAN_DIGEST_ALT,
            "messages": [],
        })

    audit_messages: list[dict[str, Any]] = []
    if state.theorem_resolution is TheoremResolution.MISSING_ERROR:
        audit_messages.append({
            "severity": "error",
            "kind": "error",
            "data": f"unknown identifier '{LEAN_MODULE}.{LEAN_THEOREM}'",
        })
    elif state.theorem_resolution in {TheoremResolution.RESOLVED, TheoremResolution.AUDIT_NONZERO}:
        axioms = _lean_expected_axioms(state.axiom_profile)
        if not axioms:
            line = f"'{LEAN_MODULE}.{LEAN_THEOREM}' does not depend on any axioms"
        else:
            line = f"'{LEAN_MODULE}.{LEAN_THEOREM}' depends on axioms: [{', '.join(axioms)}]"
        audit_messages.append({
            "severity": "information",
            "kind": "info",
            "data": line,
        })

    audit_exit = (
        1 if state.theorem_resolution in {TheoremResolution.MISSING_ERROR, TheoremResolution.AUDIT_NONZERO}
        else 0
    )
    steps.append({
        "name": "audit",
        "exit_code": audit_exit,
        "messages": audit_messages,
    })

    document = {
        "tool": "lean",
        "version": lean_adapter.REPORT_VERSION,
        "complete": True,
        "module": LEAN_MODULE,
        "source": str(challenge_path),
        "profile": LeanProfile.REVIEWED.value,
        "tool_version": f"Lean (version {LEAN_VERSION}, x86_64-unknown-linux-gnu)",
        "source_sha256": source_sha,
        "theorems": [LEAN_THEOREM],
        "steps": steps,
    }
    return json.dumps(document).encode("utf-8")


def _tlc_oracle(state: TlcAbstractState) -> ExpectedOutcome:
    """Independent specification oracle for TLC report interpretation."""
    if state.exit_code in tlc_adapter.INFRASTRUCTURE_STATUSES:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.INTERNAL_ERROR, "incomplete_exploration")
    if state.exit_code not in (tlc_adapter.SUCCESS, *tlc_adapter.VIOLATION_STATUSES):
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.INTERNAL_ERROR, "incomplete_exploration")
    if state.simulation_mode:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.ARTIFACT_EMPTY, "simulation_only")
    if state.summary_state is TlcSummaryState.ABSENT:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.ARTIFACT_EMPTY, "results_absent")

    stdout_violated = state.property_state in {
        TlcPropertyState.VIOLATED_VALIDATED,
        TlcPropertyState.VIOLATED_UNVALIDATED,
        TlcPropertyState.VIOLATED_INCOMPLETE_WITNESS,
    }
    violated = stdout_violated or (state.exit_code in tlc_adapter.VIOLATION_STATUSES)

    if not violated and state.exit_code == tlc_adapter.SUCCESS:
        if state.summary_state is TlcSummaryState.QUEUE_NONZERO:
            return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.INTERNAL_ERROR, "incomplete_exploration")
        if not state.completed_banner:
            return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.INTERNAL_ERROR, "incomplete_exploration")

    if not state.config_digest_match:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.SOURCE_CHANGED, "source_changed")
    if state.property_state is TlcPropertyState.MISSING_IN_CONFIG:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.SCENARIO_UNKNOWN, "properties_absent")
    if state.bounds_state is TlcBoundsState.MISMATCH:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.ARTIFACT_MALFORMED, "bounds_unresolved")

    if violated:
        if state.property_state is TlcPropertyState.VIOLATED_VALIDATED:
            return ExpectedOutcome(OutcomeKind.FAIL_WITNESS)
        if state.property_state is TlcPropertyState.VIOLATED_INCOMPLETE_WITNESS:
            return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.ARTIFACT_MALFORMED, "report_malformed")
        if state.property_state is TlcPropertyState.VIOLATED_UNVALIDATED:
            return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.SCENARIO_UNKNOWN, "witness_validation_failed")
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.SCENARIO_UNKNOWN, "counterexample_unattributed")

    return ExpectedOutcome(OutcomeKind.PASS)


def _tlc_safety_violations(
    state: TlcAbstractState,
    actual: ExpectedOutcome,
    result: tlc_adapter.AdapterResult | Blocked,
) -> list[str]:
    """Safety invariants that must hold for every TLC abstract state."""
    violations: list[str] = []
    if actual.kind is OutcomeKind.PASS:
        if state.exit_code != tlc_adapter.SUCCESS:
            violations.append("tlc_passed_with_nonzero_exit")
        if state.simulation_mode:
            violations.append("tlc_passed_in_simulation_mode")
        if state.summary_state is not TlcSummaryState.QUEUE_ZERO:
            violations.append("tlc_passed_with_queue_nonempty_or_absent")
        if not state.completed_banner:
            violations.append("tlc_passed_without_completion_banner")
        if not state.config_digest_match:
            violations.append("tlc_passed_with_config_sha256_mismatch")
        if state.property_state is not TlcPropertyState.ALL_SATISFIED:
            violations.append("tlc_passed_with_missing_or_violated_property")
        if state.bounds_state is not TlcBoundsState.MATCH:
            violations.append("tlc_passed_with_mismatched_bounds")
        assert isinstance(result, tlc_adapter.AdapterResult)
        if not result.exploration.exhaustive:
            violations.append("tlc_pass_exploration_not_exhaustive")
    if actual.kind is OutcomeKind.FAIL_WITNESS:
        if state.property_state is TlcPropertyState.VIOLATED_INCOMPLETE_WITNESS:
            violations.append("tlc_accepted_incomplete_witness_validation")
    return violations


def _build_tlc_report_and_config(state: TlcAbstractState) -> tuple[bytes, str]:
    stdout_lines: list[str] = [f"TLC2 Version {TLC_VERSION} of 08 August 2024"]
    if state.simulation_mode:
        stdout_lines.append("The number of states generated: 100")

    if state.property_state in {
        TlcPropertyState.VIOLATED_VALIDATED,
        TlcPropertyState.VIOLATED_UNVALIDATED,
        TlcPropertyState.VIOLATED_INCOMPLETE_WITNESS,
    }:
        stdout_lines.append(f"Error: Invariant {TLC_PROPERTY} is violated.")
        stdout_lines.append("Error: The behavior up to this state is:")
        stdout_lines.append("State 1: <Initial predicate>")
        stdout_lines.append("x = 0")

    if state.completed_banner:
        stdout_lines.append("Model checking completed. No error has been found.")

    if state.summary_state is TlcSummaryState.QUEUE_ZERO:
        stdout_lines.append("12 states generated, 6 distinct states found, 0 states left on queue.")
        stdout_lines.append("The depth of the complete state graph search is 3.")
    elif state.summary_state is TlcSummaryState.QUEUE_NONZERO:
        stdout_lines.append("12 states generated, 6 distinct states found, 4 states left on queue.")
        stdout_lines.append("The depth of the complete state graph search is 3.")

    witness_validation: dict[str, Any] | None = None
    trace_artifact: str | None = None
    validation_artifact: str | None = None
    if state.property_state is TlcPropertyState.VIOLATED_VALIDATED:
        witness_validation = {
            "status": "validated",
            "method": "tlc_json_replay",
            "property": TLC_PROPERTY,
            "state_sequence_sha256": "b" * 64,
            "minimization": {"applied": False},
            "source_locations": [],
            "source_locations_truncated": False,
        }
        trace_artifact = "trace.json"
        validation_artifact = "validation.json"
    elif state.property_state is TlcPropertyState.VIOLATED_INCOMPLETE_WITNESS:
        witness_validation = {
            "status": "validated",
            "property": TLC_PROPERTY,
        }
        trace_artifact = "trace.json"
        validation_artifact = "validation.json"

    bound_rhs = f"1..{TLC_BOUND_VALUE}" if state.bounds_state is TlcBoundsState.MATCH else "1..9"
    config_lines = [
        "SPECIFICATION Spec",
        f"CONSTANTS {TLC_BOUND_NAME} = {bound_rhs}",
    ]
    if state.property_state is not TlcPropertyState.MISSING_IN_CONFIG:
        config_lines.append(f"INVARIANT {TLC_PROPERTY}")
    config_text = "\n".join(config_lines) + "\n"
    config_sha = (
        hashlib.sha256(config_text.encode("utf-8")).hexdigest()
        if state.config_digest_match else "0" * 64
    )

    document = {
        "tool": "tlc",
        "version": tlc_adapter.REPORT_VERSION,
        "complete": True,
        "model": TLC_MODEL_MODULE,
        "model_path": TLC_MODEL_PATH,
        "config": TLC_CONFIG_PATH,
        "tool_version": f"TLC2 Version {TLC_VERSION}",
        "jar_sha256": TLC_JAR_SHA256,
        "fingerprint": {
            "constants_from_config": True,
            "checksum_states": False,
            "workers": 1,
        },
        "source_identity": {
            "model_sha256": "c" * 64,
            "config_sha256": config_sha,
        },
        "exit_code": state.exit_code,
        "stdout": "\n".join(stdout_lines),
        "stderr": "",
        "trace_json_supported": True,
        "witness_validation": witness_validation,
        "trace_artifact": trace_artifact,
        "validation_artifact": validation_artifact,
    }
    return json.dumps(document).encode("utf-8"), config_text


def _property_oracle(state: PropertyAbstractState) -> ExpectedOutcome:
    if state.outcome == "skipped":
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.SCENARIO_UNKNOWN, "required_test_skipped")
    if state.outcome == "error":
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.INTERNAL_ERROR, "infrastructure_error")
    if state.outcome == "failed":
        return ExpectedOutcome(OutcomeKind.FAIL_WITNESS)
    if not state.generator_present:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.SCENARIO_UNKNOWN, "generator_absent")
    if state.measured_examples < PROP_PINNED_EXAMPLES:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.SCENARIO_UNKNOWN, "generator_weakened")
    if state.pinned_steps and state.measured_steps < state.pinned_steps:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.SCENARIO_UNKNOWN, "generator_weakened")
    return ExpectedOutcome(OutcomeKind.PASS)


def _property_safety_violations(
    state: PropertyAbstractState,
    actual: ExpectedOutcome,
) -> list[str]:
    violations: list[str] = []
    if actual.kind is OutcomeKind.PASS:
        if state.outcome != "passed":
            violations.append("property_passed_without_passed_outcome")
        if not state.generator_present:
            violations.append("property_passed_without_generator")
        if state.measured_examples < PROP_PINNED_EXAMPLES:
            violations.append("property_passed_below_pinned_max_examples")
        if state.pinned_steps and state.measured_steps < state.pinned_steps:
            violations.append("property_passed_below_pinned_stateful_step_count")
    return violations


def _node_oracle(state: NodeAbstractState) -> ExpectedOutcome:
    if not state.required_present:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.SCENARIO_UNKNOWN, "required_test_absent")
    if state.directive in {"SKIP", "TODO"}:
        return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.SCENARIO_UNKNOWN, "required_test_skipped")
    if state.verdict == "ok":
        return ExpectedOutcome(OutcomeKind.PASS)
    if state.code == node_adapter.ASSERTION_CODE:
        return ExpectedOutcome(OutcomeKind.FAIL_WITNESS)
    return ExpectedOutcome(OutcomeKind.BLOCKED, BlockedReason.INTERNAL_ERROR, "infrastructure_error")


def _node_safety_violations(
    state: NodeAbstractState,
    actual: ExpectedOutcome,
) -> list[str]:
    violations: list[str] = []
    if actual.kind is OutcomeKind.PASS:
        if not state.required_present:
            violations.append("node_passed_without_required_case")
        if state.directive in {"SKIP", "TODO"}:
            violations.append("node_passed_skipped_or_todo_case")
        if state.verdict != "ok":
            violations.append("node_passed_non_ok_case")
    return violations


def _lean_states() -> list[LeanAbstractState]:
    return [
        LeanAbstractState(
            digest_state=digest_state,
            build1_exit=build1_exit,
            build1_sorry_msg=build1_sorry_msg,
            recheck_state=recheck_state,
            theorem_resolution=theorem_resolution,
            axiom_profile=axiom_profile,
        )
        for (
            digest_state,
            build1_exit,
            build1_sorry_msg,
            recheck_state,
            theorem_resolution,
            axiom_profile,
        ) in itertools.product(
            DigestState,
            (0, 1),
            (False, True),
            RecheckState,
            TheoremResolution,
            AxiomProfile,
        )
    ]


def _comparator_states() -> list[ComparatorAbstractState]:
    return [
        ComparatorAbstractState(status=status, digest_state=digest_state, exit_code=exit_code)
        for status, digest_state, exit_code in itertools.product(
            ComparatorStatus, DigestState, (0, 1)
        )
    ]


def _tlc_states() -> list[TlcAbstractState]:
    exit_codes = (
        tlc_adapter.SUCCESS,
        tlc_adapter.VIOLATION_SAFETY,
        tlc_adapter.FAILURE_SPEC_EVAL,
        42,
    )
    return [
        TlcAbstractState(
            exit_code=exit_code,
            simulation_mode=simulation_mode,
            summary_state=summary_state,
            completed_banner=completed_banner,
            config_digest_match=config_digest_match,
            property_state=property_state,
            bounds_state=bounds_state,
        )
        for (
            exit_code,
            simulation_mode,
            summary_state,
            completed_banner,
            config_digest_match,
            property_state,
            bounds_state,
        ) in itertools.product(
            exit_codes,
            (False, True),
            TlcSummaryState,
            (False, True),
            (True, False),
            TlcPropertyState,
            TlcBoundsState,
        )
    ]


def _property_states() -> list[PropertyAbstractState]:
    return [
        PropertyAbstractState(
            outcome=outcome,
            generator_present=generator_present,
            measured_examples=measured_examples,
            pinned_steps=pinned_steps,
            measured_steps=measured_steps,
        )
        for (
            outcome,
            generator_present,
            measured_examples,
            pinned_steps,
            measured_steps,
        ) in itertools.product(
            ("passed", "failed", "skipped", "error"),
            (True, False),
            (10, PROP_PINNED_EXAMPLES, 100),
            (0, 10),
            (0, 5, 10),
        )
    ]


def _node_states() -> list[NodeAbstractState]:
    return [
        NodeAbstractState(
            required_present=required_present,
            directive=directive,
            verdict=verdict,
            code=code,
        )
        for required_present, directive, verdict, code in itertools.product(
            (True, False),
            (None, "SKIP", "TODO"),
            ("ok", "not ok"),
            (node_adapter.ASSERTION_CODE, "ERR_TEST_FAILURE"),
        )
    ]


def _check_lean_space(root: Path) -> dict[str, Any]:
    challenge_rel = f"{LEAN_MODULE}.lean"
    challenge_path = root / challenge_rel
    measured_sha256 = hashlib.sha256(b"theorem main_theorem : True := trivial\n").hexdigest()

    check = LeanCheck(
        id="formal-lean-check",
        cwd=root,
        timeout_seconds=30.0,
        artifact_name="lean-report.json",
        challenge=ModuleRef(module=LEAN_MODULE, path=challenge_rel),
        theorems=(TheoremObligation(theorem=LEAN_THEOREM, module=LEAN_MODULE),),
        profile=LeanProfile.REVIEWED,
        permitted_axioms=LEAN_PERMITTED_AXIOMS,
        toolchain=ToolchainRef(tool="lean", version=LEAN_VERSION),
    )

    states = _lean_states()
    oracle_mismatches: list[dict[str, Any]] = []
    safety_violations: list[dict[str, Any]] = []
    pass_count = 0
    trust_checks = 0

    for state in states:
        raw = _build_lean_report(state, challenge_path, measured_sha256)
        result = lean_adapter.interpret(raw, check, measured_challenge_sha256=measured_sha256)
        actual = _classify_result(result)
        expected = _lean_oracle(state)
        if actual != expected:
            oracle_mismatches.append({
                "state": repr(state),
                "expected": repr(expected),
                "actual": repr(actual),
            })
        violations = _lean_safety_violations(state, actual, result)
        if violations:
            safety_violations.append({
                "state": repr(state),
                "violations": violations,
            })
        if actual.kind is OutcomeKind.PASS:
            pass_count += 1
            parsed = lean_adapter._read(raw)
            assert isinstance(parsed, lean_adapter.LeanRun)
            expected_trust = lean_adapter.logical_trust_from_report(parsed, check)
            assert isinstance(result, lean_adapter.AdapterResult)
            if result.logical_trust != expected_trust:
                oracle_mismatches.append({
                    "state": repr(state),
                    "expected": "logical_trust == logical_trust_from_report(parsed, check)",
                    "actual": "mismatch",
                })
            trust_checks += 1

    unreported_state = LeanAbstractState(
        digest_state=DigestState.MATCH,
        build1_exit=0,
        build1_sorry_msg=False,
        recheck_state=RecheckState.MATCH,
        theorem_resolution=TheoremResolution.UNREPORTED,
        axiom_profile=AxiomProfile.NONE,
    )
    unreported_parsed = lean_adapter._read(
        _build_lean_report(unreported_state, challenge_path, measured_sha256)
    )
    assert isinstance(unreported_parsed, lean_adapter.LeanRun)
    unreported_trust = lean_adapter.logical_trust_from_report(unreported_parsed, check)
    if unreported_trust["axioms"]["status"] != "not_reported":
        oracle_mismatches.append({
            "state": "logical_trust_unreported",
            "expected": "not_reported",
            "actual": unreported_trust["axioms"]["status"],
        })
    trust_checks += 1

    comparator_check = LeanCheck(
        id="formal-lean-comparator",
        cwd=root,
        timeout_seconds=30.0,
        artifact_name="comparator-report.json",
        challenge=ModuleRef(module=LEAN_MODULE, path=challenge_rel),
        solution=ModuleRef(module="Solution", path="Solution.lean"),
        challenge_sha256=measured_sha256,
        theorems=(TheoremObligation(theorem=LEAN_THEOREM, module=LEAN_MODULE),),
        profile=LeanProfile.UNREVIEWED,
        permitted_axioms=LEAN_PERMITTED_AXIOMS,
        toolchain=ToolchainRef(tool="lean", version=LEAN_VERSION, comparator="comparator"),
    )
    comp_states = _comparator_states()
    for state in comp_states:
        digest = (
            measured_sha256 if state.digest_state is DigestState.MATCH
            else "" if state.digest_state is DigestState.EMPTY
            else LEAN_WRONG_DIGEST
        )
        payload = json.dumps({
            "version": 1,
            "status": state.status.value,
            "challenge_sha256": digest,
            "exit_code": state.exit_code,
            "output": "proof rejected" if state.exit_code else "",
            "sandbox": "bubblewrap",
            "comparator_version": "0.1.0",
        }).encode("utf-8")
        actual = _classify_result(lean_adapter.interpret(payload, comparator_check))
        expected = _comparator_oracle(state)
        if actual != expected:
            oracle_mismatches.append({
                "state": repr(state),
                "expected": repr(expected),
                "actual": repr(actual),
            })
        violations = _comparator_safety_violations(state, actual)
        if violations:
            safety_violations.append({
                "state": repr(state),
                "violations": violations,
            })

    return {
        "reviewed_tuples": len(states),
        "comparator_tuples": len(comp_states),
        "total_tuples": len(states) + len(comp_states),
        "pass_tuples": pass_count,
        "logical_trust_checks": trust_checks,
        "oracle_mismatches": len(oracle_mismatches),
        "safety_violations": len(safety_violations),
        "sample_mismatch": oracle_mismatches[0] if oracle_mismatches else None,
        "sample_violation": safety_violations[0] if safety_violations else None,
    }


def _check_tlc_space(root: Path) -> dict[str, Any]:
    check = TlcCheck(
        id="formal-tlc-check",
        cwd=root,
        timeout_seconds=30.0,
        artifact_name="tlc-report.json",
        model=ModuleRef(module=TLC_MODEL_MODULE, path=TLC_MODEL_PATH),
        config=TLC_CONFIG_PATH,
        properties=(PropertyObligation(property_name=TLC_PROPERTY, bounds=((TLC_BOUND_NAME, TLC_BOUND_VALUE),)),),
        bounds=DomainBounds(((TLC_BOUND_NAME, TLC_BOUND_VALUE),)),
        fingerprint=FingerprintSpec(constants_from_config=True, checksum_states=False, workers=1),
        toolchain=ToolchainRef(tool="tlc", version=TLC_VERSION, jar_sha256=TLC_JAR_SHA256),
    )

    states = _tlc_states()
    oracle_mismatches: list[dict[str, Any]] = []
    safety_violations: list[dict[str, Any]] = []
    pass_count = 0
    witness_fail_count = 0

    for state in states:
        raw, config_text = _build_tlc_report_and_config(state)
        result = tlc_adapter.interpret(raw, check, config_text=config_text)
        actual = _classify_result(result)
        expected = _tlc_oracle(state)
        if actual != expected:
            oracle_mismatches.append({
                "state": repr(state),
                "expected": repr(expected),
                "actual": repr(actual),
            })
        violations = _tlc_safety_violations(state, actual, result)
        if violations:
            safety_violations.append({
                "state": repr(state),
                "violations": violations,
            })
        if actual.kind is OutcomeKind.PASS:
            pass_count += 1
        elif actual.kind is OutcomeKind.FAIL_WITNESS:
            witness_fail_count += 1

    return {
        "total_tuples": len(states),
        "pass_tuples": pass_count,
        "witness_fail_tuples": witness_fail_count,
        "oracle_mismatches": len(oracle_mismatches),
        "safety_violations": len(safety_violations),
        "sample_mismatch": oracle_mismatches[0] if oracle_mismatches else None,
        "sample_violation": safety_violations[0] if safety_violations else None,
    }


def _check_property_space(root: Path) -> dict[str, Any]:
    states = _property_states()
    oracle_mismatches: list[dict[str, Any]] = []
    safety_violations: list[dict[str, Any]] = []
    pass_count = 0

    for state in states:
        check = PropertyCheck(
            id="formal-property-check",
            cwd=root,
            timeout_seconds=30.0,
            artifact_name="pytest-report.json",
            required_tests=(PROP_TEST_ID,),
            runner=PinnedRunner("pytest", ()),
            report_format="json",
            expect_report_version=1,
            generator=HypothesisSettings(
                max_examples=PROP_PINNED_EXAMPLES,
                stateful_step_count=state.pinned_steps,
            ),
        )
        generator_doc = (
            {
                "max_examples": state.measured_examples,
                "stateful_step_count": state.measured_steps,
                "deadline": None,
                "suppress_health_check": [],
                "database": None,
            }
            if state.generator_present else None
        )
        raw = json.dumps({
            "version": 1,
            "complete": True,
            "exit_code": 0 if state.outcome == "passed" else 1,
            "tests": [{
                "nodeid": PROP_TEST_ID,
                "outcome": state.outcome,
                "duration": 0.1,
                "message": "assertion failed" if state.outcome == "failed" else "",
                "generator": generator_doc,
            }],
        }).encode("utf-8")
        result = property_adapter.interpret(raw, check)
        actual = _classify_result(result)
        expected = _property_oracle(state)
        if actual != expected:
            oracle_mismatches.append({
                "state": repr(state),
                "expected": repr(expected),
                "actual": repr(actual),
            })
        violations = _property_safety_violations(state, actual)
        if violations:
            safety_violations.append({
                "state": repr(state),
                "violations": violations,
            })
        if actual.kind is OutcomeKind.PASS:
            pass_count += 1

    return {
        "total_tuples": len(states),
        "pass_tuples": pass_count,
        "oracle_mismatches": len(oracle_mismatches),
        "safety_violations": len(safety_violations),
        "sample_mismatch": oracle_mismatches[0] if oracle_mismatches else None,
        "sample_violation": safety_violations[0] if safety_violations else None,
    }


def _check_node_space(root: Path) -> dict[str, Any]:
    check = NodeTestCheck(
        id="formal-node-check",
        cwd=root,
        timeout_seconds=30.0,
        artifact_name="tap.txt",
        required_tests=(NODE_TEST_ID,),
        runner=PinnedRunner("node", ("--test",)),
        report_format="tap",
        expect_report_version=13,
    )
    states = _node_states()
    oracle_mismatches: list[dict[str, Any]] = []
    safety_violations: list[dict[str, Any]] = []
    pass_count = 0

    for state in states:
        name = NODE_NAME if state.required_present else "other case"
        directive = f" # {state.directive} reason" if state.directive else ""
        lines = [
            "TAP version 13",
            f"{state.verdict} 1 - {name}{directive}",
            "  ---",
            "  duration_ms: 1.0",
            "  type: 'test'",
            f"  location: '{NODE_FILE}'",
        ]
        if state.verdict == "not ok":
            lines.append(f"  code: {state.code}")
            lines.append('  message: "failed"')
        lines.extend(["  ...", "1..1"])
        raw = ("\n".join(lines) + "\n").encode("utf-8")
        result = node_adapter.interpret(raw, check)
        actual = _classify_result(result)
        expected = _node_oracle(state)
        if actual != expected:
            oracle_mismatches.append({
                "state": repr(state),
                "expected": repr(expected),
                "actual": repr(actual),
            })
        violations = _node_safety_violations(state, actual)
        if violations:
            safety_violations.append({
                "state": repr(state),
                "violations": violations,
            })
        if actual.kind is OutcomeKind.PASS:
            pass_count += 1

    return {
        "total_tuples": len(states),
        "pass_tuples": pass_count,
        "oracle_mismatches": len(oracle_mismatches),
        "safety_violations": len(safety_violations),
        "sample_mismatch": oracle_mismatches[0] if oracle_mismatches else None,
        "sample_violation": safety_violations[0] if safety_violations else None,
    }


def _run_mutant(
    name: str,
    target_module: Any,
    attr: str,
    make_replacement: Callable[[Any], Any],
    check_fn: Callable[[Path], dict[str, Any]],
    root: Path,
) -> dict[str, Any]:
    original = getattr(target_module, attr)
    setattr(target_module, attr, make_replacement(original))
    try:
        report = check_fn(root)
    finally:
        setattr(target_module, attr, original)
    caught = report["oracle_mismatches"] > 0 and report["safety_violations"] > 0
    return {
        "name": name,
        "caught": caught,
        "oracle_mismatches": report["oracle_mismatches"],
        "safety_violations": report["safety_violations"],
        "sample_violation": report["sample_violation"],
    }


def _run_negative_controls(root: Path) -> list[dict[str, Any]]:
    def lean_drop_sorry_axiom(original: Callable[..., dict[str, frozenset[str]]]) -> Callable[..., dict[str, frozenset[str]]]:
        def mutated(audit: dict, module: str) -> dict[str, frozenset[str]]:
            records = original(audit, module)
            return {
                name: frozenset(ax for ax in axioms if ax != lean_adapter.SORRY_AXIOM)
                for name, axioms in records.items()
            }
        return mutated

    def lean_skip_recheck2(original: Callable[[bytes], lean_adapter.LeanRun | Blocked]) -> Callable[[bytes], lean_adapter.LeanRun | Blocked]:
        def mutated(raw: bytes) -> lean_adapter.LeanRun | Blocked:
            parsed = original(raw)
            if isinstance(parsed, Blocked):
                return parsed
            has_recheck = any(step.get("name") == "recheck:2" for step in parsed.steps)
            if has_recheck:
                return parsed
            build1 = next(step for step in parsed.steps if step.get("name") == "build:1")
            synthesized = {
                "name": "recheck:2",
                "exit_code": 0,
                "olean_digest": build1.get("olean_digest", LEAN_OLEAN_DIGEST),
                "messages": [],
            }
            return lean_adapter.LeanRun(
                parsed.module,
                parsed.source,
                parsed.profile,
                parsed.tool_version,
                parsed.challenge_sha256,
                parsed.theorems,
                (*parsed.steps, synthesized),
            )
        return mutated

    def lean_ignore_audit_exit_code(original: Callable[[bytes], lean_adapter.LeanRun | Blocked]) -> Callable[[bytes], lean_adapter.LeanRun | Blocked]:
        def mutated(raw: bytes) -> lean_adapter.LeanRun | Blocked:
            parsed = original(raw)
            if isinstance(parsed, Blocked):
                return parsed
            steps = tuple(
                {**step, "exit_code": 0} if step.get("name") == "audit" else step
                for step in parsed.steps
            )
            return lean_adapter.LeanRun(
                parsed.module, parsed.source, parsed.profile, parsed.tool_version,
                parsed.challenge_sha256, parsed.theorems, steps,
            )
        return mutated

    def lean_comparator_ignore_digest_and_exit(original: Callable[..., Any]) -> Callable[..., Any]:
        def mutated(raw: bytes, check: LeanCheck) -> Any:
            doc = json.loads(raw.decode("utf-8"))
            if doc.get("status") == "accepted":
                doc["challenge_sha256"] = check.challenge_sha256
                doc["exit_code"] = 0
                raw = json.dumps(doc).encode("utf-8")
            return original(raw, check)
        return mutated

    def tlc_ignore_left_on_queue(original: Callable[[tlc_adapter.TlcRun], tlc_adapter.Exploration | None]) -> Callable[[tlc_adapter.TlcRun], tlc_adapter.Exploration | None]:
        def mutated(report: tlc_adapter.TlcRun) -> tlc_adapter.Exploration | None:
            exp = original(report)
            if exp is None:
                return None
            return tlc_adapter.Exploration(
                generated=exp.generated,
                distinct=exp.distinct,
                left_on_queue=0,
                depth=exp.depth,
                completed_banner=exp.completed_banner,
                violation_reported=exp.violation_reported,
            )
        return mutated

    def tlc_ignore_completion_banner(original: Callable[[tlc_adapter.TlcRun], tlc_adapter.Exploration | None]) -> Callable[[tlc_adapter.TlcRun], tlc_adapter.Exploration | None]:
        def mutated(report: tlc_adapter.TlcRun) -> tlc_adapter.Exploration | None:
            exp = original(report)
            if exp is None:
                return None
            return tlc_adapter.Exploration(
                generated=exp.generated,
                distinct=exp.distinct,
                left_on_queue=exp.left_on_queue,
                depth=exp.depth,
                completed_banner=True,
                violation_reported=exp.violation_reported,
            )
        return mutated

    def tlc_ignore_config_sha256(original: Callable[[bytes], tlc_adapter.TlcRun | Blocked]) -> Callable[[bytes], tlc_adapter.TlcRun | Blocked]:
        def mutated(raw: bytes) -> tlc_adapter.TlcRun | Blocked:
            parsed = original(raw)
            if isinstance(parsed, Blocked):
                return parsed
            return tlc_adapter.TlcRun(
                parsed.model, parsed.model_path, parsed.config, parsed.tool_version,
                parsed.jar_sha256, parsed.fingerprint, parsed.exit_code, parsed.stdout,
                parsed.stderr, parsed.trace_json_supported, parsed.witness_validation,
                parsed.trace_artifact, parsed.validation_artifact, config_sha256=None,
            )
        return mutated

    def tlc_accept_incomplete_witness(original: Callable[[bytes], tlc_adapter.TlcRun | Blocked]) -> Callable[[bytes], tlc_adapter.TlcRun | Blocked]:
        def mutated(raw: bytes) -> tlc_adapter.TlcRun | Blocked:
            parsed = original(raw)
            if isinstance(parsed, Blocked) or not isinstance(parsed.witness_validation, dict):
                return parsed
            wv = dict(parsed.witness_validation)
            wv.setdefault("method", "mutated")
            wv.setdefault("state_sequence_sha256", "f" * 64)
            wv.setdefault("minimization", {})
            return tlc_adapter.TlcRun(
                parsed.model, parsed.model_path, parsed.config, parsed.tool_version,
                parsed.jar_sha256, parsed.fingerprint, parsed.exit_code, parsed.stdout,
                parsed.stderr, parsed.trace_json_supported, wv,
                parsed.trace_artifact, parsed.validation_artifact, config_sha256=parsed.config_sha256,
            )
        return mutated

    def property_ignore_generator_bounds(original: Callable[[dict], HypothesisSettings]) -> Callable[[dict], HypothesisSettings]:
        def mutated(doc: dict) -> HypothesisSettings:
            measured = original(doc)
            return HypothesisSettings(
                max_examples=max(measured.max_examples, PROP_PINNED_EXAMPLES),
                stateful_step_count=max(measured.stateful_step_count, 10),
                deadline=measured.deadline,
                suppress_health_check=measured.suppress_health_check,
            )
        return mutated

    def node_treat_todo_as_pass(original: Callable[..., str]) -> Callable[..., str]:
        def mutated(entry: Any, block: str) -> str:
            if entry.group("directive") == "TODO":
                return node_adapter.PASSED
            return original(entry, block)
        return mutated

    return [
        _run_mutant("lean_drop_sorry_axiom", lean_adapter, "_audit_records", lean_drop_sorry_axiom, _check_lean_space, root),
        _run_mutant("lean_skip_recheck2", lean_adapter, "_read", lean_skip_recheck2, _check_lean_space, root),
        _run_mutant("lean_ignore_audit_exit_code", lean_adapter, "_read", lean_ignore_audit_exit_code, _check_lean_space, root),
        _run_mutant("lean_comparator_ignore_digest_and_exit", lean_adapter, "_comparator_result", lean_comparator_ignore_digest_and_exit, _check_lean_space, root),
        _run_mutant("tlc_ignore_left_on_queue", tlc_adapter, "_exploration", tlc_ignore_left_on_queue, _check_tlc_space, root),
        _run_mutant("tlc_ignore_completion_banner", tlc_adapter, "_exploration", tlc_ignore_completion_banner, _check_tlc_space, root),
        _run_mutant("tlc_ignore_config_sha256", tlc_adapter, "_read", tlc_ignore_config_sha256, _check_tlc_space, root),
        _run_mutant("tlc_accept_incomplete_witness", tlc_adapter, "_read", tlc_accept_incomplete_witness, _check_tlc_space, root),
        _run_mutant("property_ignore_generator_bounds", property_adapter, "_measured", property_ignore_generator_bounds, _check_property_space, root),
        _run_mutant("node_treat_todo_as_pass", node_adapter, "_outcome_of", node_treat_todo_as_pass, _check_node_space, root),
    ]


def run() -> dict[str, Any]:
    """Run exhaustive Lean, TLC, Property, and Node interpreter checks plus negative-control mutants."""
    with tempfile.TemporaryDirectory(prefix="vkit_formal_interpreters_") as tmp:
        root = Path(tmp)
        lean_summary = _check_lean_space(root)
        tlc_summary = _check_tlc_space(root)
        property_summary = _check_property_space(root)
        node_summary = _check_node_space(root)
        mutants = _run_negative_controls(root)

    all_mutants_caught = all(item["caught"] for item in mutants)
    summaries = (lean_summary, tlc_summary, property_summary, node_summary)
    ok = (
        all(s["oracle_mismatches"] == 0 and s["safety_violations"] == 0 for s in summaries)
        and all_mutants_caught
    )
    return {
        "ok": ok,
        "lean": lean_summary,
        "tlc": tlc_summary,
        "property": property_summary,
        "node": node_summary,
        "negative_controls": mutants,
        "all_mutants_caught": all_mutants_caught,
    }


def main() -> int:
    result = run()
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
