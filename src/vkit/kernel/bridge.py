"""Typed adapter between Python facades and the Dafny-compiled pure kernel."""
from __future__ import annotations

import functools
import importlib.util
import math
import sys
from collections.abc import Iterable, Mapping, Sequence
from fractions import Fraction
from pathlib import Path
from types import ModuleType
from typing import Any

_GEN_ROOT = Path(__file__).resolve().parent / "_dafny_gen" / "vkit_kernel-py"

_LOAD_ORDER: tuple[tuple[str, Path, bool], ...] = (
    ("_dafny", _GEN_ROOT / "_dafny" / "__init__.py", True),
    ("System_", _GEN_ROOT / "System_" / "__init__.py", True),
    ("module_", _GEN_ROOT / "module_.py", False),
    ("VKitChange", _GEN_ROOT / "VKitChange.py", False),
    ("VKitReceipt", _GEN_ROOT / "VKitReceipt.py", False),
    ("VKitAcceptance", _GEN_ROOT / "VKitAcceptance.py", False),
    ("VKitBudgets", _GEN_ROOT / "VKitBudgets.py", False),
    ("VKitGate", _GEN_ROOT / "VKitGate.py", False),
)


def _load_generated_modules() -> dict[str, ModuleType]:
    loaded: dict[str, ModuleType] = {}
    pending: list[tuple[Any, ModuleType]] = []
    for name, path, is_package in _LOAD_ORDER:
        existing = sys.modules.get(name)
        if existing is not None and getattr(existing, "__file__", None) == str(path):
            loaded[name] = existing
            continue
        locations = [str(path.parent)] if is_package else None
        spec = importlib.util.spec_from_file_location(
            name, path, submodule_search_locations=locations
        )
        if spec is None or spec.loader is None:
            raise ImportError(f"unable to load generated kernel module {name} from {path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        loaded[name] = module
        pending.append((spec, module))
    for spec, module in pending:
        spec.loader.exec_module(module)
    return loaded


_MODULES = _load_generated_modules()
_dafny = _MODULES["_dafny"]
_VKitGate = _MODULES["VKitGate"]
_VKitBudgets = _MODULES["VKitBudgets"]
_VKitAcceptance = _MODULES["VKitAcceptance"]
_VKitReceipt = _MODULES["VKitReceipt"]
_VKitChange = _MODULES["VKitChange"]


@functools.lru_cache(maxsize=8192)
def _dstr(value: str) -> Any:
    return _dafny.SeqWithoutIsStrInference(map(_dafny.CodePoint, value))


def _pystr(value: Any) -> str:
    return value.VerbatimString(False)


def _dreal(value: float) -> tuple[Any, bool]:
    if not math.isfinite(value):
        return _dafny.BigRational(0, 1), False
    frac = Fraction(value)
    return _dafny.BigRational(frac.numerator, frac.denominator), True


_FRESHNESS_TO_DAFNY = {
    "fresh_pass": _VKitGate.Freshness_FreshPass(),
    "fresh_fail": _VKitGate.Freshness_FreshFail(),
    "fresh_blocked": _VKitGate.Freshness_FreshBlocked(),
    "stale": _VKitGate.Freshness_Stale(),
    "missing": _VKitGate.Freshness_Missing(),
    "not_approved": _VKitGate.Freshness_NotApproved(),
    "blocked": _VKitGate.Freshness_Blocked(),
}

_VERDICT_FROM_DAFNY = {
    _VKitGate.Verdict_Ready(): "READY",
    _VKitGate.Verdict_ReadyScoped(): "READY_SCOPED",
    _VKitGate.Verdict_Rejected(): "REJECTED",
    _VKitGate.Verdict_GateBlocked(): "BLOCKED",
}

_REASON_FROM_DAFNY = {
    _VKitGate.GateReason_ReasonWeakenedCheck(): "weakened_check",
    _VKitGate.GateReason_ReasonIncomparable(): "incomparable",
    _VKitGate.GateReason_ReasonNoChecks(): "no_checks",
    _VKitGate.GateReason_ReasonMissingInventory(): "obligation_inventory",
    _VKitGate.GateReason_ReasonObligationRemoved(): "obligation_removed",
    _VKitGate.GateReason_ReasonFreshFail(): "fresh_fail",
    _VKitGate.GateReason_ReasonNotApproved(): "not_approved",
    _VKitGate.GateReason_ReasonUncoveredChange(): "uncovered_change",
    _VKitGate.GateReason_ReasonReady(): "ready",
    _VKitGate.GateReason_ReasonFreshBlocked(): "fresh_blocked",
    _VKitGate.GateReason_ReasonBlocked(): "blocked",
    _VKitGate.GateReason_ReasonStale(): "stale",
    _VKitGate.GateReason_ReasonMissing(): "missing",
}


def decide_gate(
    check_freshness: Sequence[str],
    required_formal_freshness: Sequence[str],
    *,
    has_inventory: bool,
    has_ghosts: bool,
    has_weakened: bool,
    has_incomparable: bool,
    has_uncovered: bool,
) -> tuple[str, str]:
    checks_seq = _dafny.SeqWithoutIsStrInference(
        [_FRESHNESS_TO_DAFNY[item] for item in check_freshness]
    )
    formal_seq = _dafny.SeqWithoutIsStrInference(
        [_FRESHNESS_TO_DAFNY[item] for item in required_formal_freshness]
    )
    decision = _VKitGate.default__.DecideGate(
        checks_seq,
        formal_seq,
        has_inventory,
        has_ghosts,
        has_weakened,
        has_incomparable,
        has_uncovered,
    )
    return _VERDICT_FROM_DAFNY[decision.verdict], _REASON_FROM_DAFNY[decision.reason]


_BETTER_TO_DAFNY = {
    "lower": _VKitBudgets.Better_Lower(),
    "higher": _VKitBudgets.Better_Higher(),
}


def check_limit(better: str, value: float, limit: float) -> bool:
    d_val, val_fin = _dreal(value)
    d_lim, lim_fin = _dreal(limit)
    return bool(
        _VKitBudgets.default__.CheckLimit(
            _BETTER_TO_DAFNY[better], d_val, val_fin, d_lim, lim_fin
        )
    )


def check_regression(
    better: str, value: float, base: float, max_regression_pct: float
) -> bool:
    d_val, val_fin = _dreal(value)
    d_base, base_fin = _dreal(base)
    d_pct, pct_fin = _dreal(max_regression_pct)
    return bool(
        _VKitBudgets.default__.CheckRegression(
            _BETTER_TO_DAFNY[better],
            d_val,
            val_fin,
            d_base,
            base_fin,
            d_pct,
            pct_fin,
        )
    )


_RUN_RESULT_TO_DAFNY = {
    None: _VKitAcceptance.RunResult_ResNone(),
    "PASS": _VKitAcceptance.RunResult_ResPass(),
    "FAIL": _VKitAcceptance.RunResult_ResFail(),
    "BLOCKED": _VKitAcceptance.RunResult_ResBlocked(),
}
_RUN_RESULT_OTHER = _VKitAcceptance.RunResult_ResOther()

_RUN_STATE_TO_DAFNY = {
    "interrupted": _VKitAcceptance.RunState_StateInterrupted(),
    "done": _VKitAcceptance.RunState_StateDone(),
}
_RUN_STATE_OTHER = _VKitAcceptance.RunState_StateOther()

_VERDICT_TAG_TO_DAFNY = {
    "READY": _VKitAcceptance.VerdictTag_TagReady(),
    "READY_SCOPED": _VKitAcceptance.VerdictTag_TagReadyScoped(),
    "REJECTED": _VKitAcceptance.VerdictTag_TagRejected(),
    "FAILED": _VKitAcceptance.VerdictTag_TagFailed(),
    "BLOCKED": _VKitAcceptance.VerdictTag_TagBlocked(),
}
_VERDICT_TAG_OTHER = _VKitAcceptance.VerdictTag_TagOther()

_DEF_CHANGE_FROM_DAFNY = {
    _VKitAcceptance.DefChangeKind_DefUnchanged(): "unchanged",
    _VKitAcceptance.DefChangeKind_DefStrengthening(): "strengthening",
    _VKitAcceptance.DefChangeKind_DefWeakening(): "weakening",
    _VKitAcceptance.DefChangeKind_DefIncomparable(): "incomparable",
}


def run_exit_code_kernel(result: str | None, state: str | None, unfinished: int) -> int:
    d_res = _RUN_RESULT_TO_DAFNY.get(result, _RUN_RESULT_OTHER)
    d_state = _RUN_STATE_TO_DAFNY.get(state, _RUN_STATE_OTHER) if state is not None else _RUN_STATE_OTHER
    return int(_VKitAcceptance.default__.RunExitCode(d_res, d_state, unfinished))


def verdict_exit_code_kernel(verdict: str) -> int:
    d_tag = _VERDICT_TAG_TO_DAFNY.get(verdict, _VERDICT_TAG_OTHER)
    return int(_VKitAcceptance.default__.VerdictExitCode(d_tag))


def def_change_kernel(
    has_old_dict: bool,
    field_diffs: Sequence[tuple[str, Any, Any]],
) -> str:
    d_diffs = []
    for kind, was, current in field_diffs:
        if kind == "list":
            d_was = _dafny.Set(_dstr(str(item)) for item in (was or ()))
            d_cur = _dafny.Set(_dstr(str(item)) for item in (current or ()))
            d_diffs.append(_VKitAcceptance.FieldDiff_ListFieldDiff(d_was, d_cur))
        elif kind == "timeout":
            was_present = was is not None and math.isfinite(float(was))
            cur_present = current is not None and math.isfinite(float(current))
            d_was_val = _dreal(float(was))[0] if was_present else _dafny.BigRational(0, 1)
            d_cur_val = _dreal(float(current))[0] if cur_present else _dafny.BigRational(0, 1)
            d_diffs.append(
                _VKitAcceptance.FieldDiff_TimeoutFieldDiff(
                    was_present, d_was_val, cur_present, d_cur_val
                )
            )
        else:
            d_diffs.append(_VKitAcceptance.FieldDiff_OpaqueFieldDiff())
    result = _VKitAcceptance.default__.DefChange(
        has_old_dict, _dafny.SeqWithoutIsStrInference(d_diffs)
    )
    return _DEF_CHANGE_FROM_DAFNY[result]


_OUTCOME_TO_DAFNY = {
    "PASS": _VKitReceipt.OutcomeResult_OutPass(),
    "FAIL": _VKitReceipt.OutcomeResult_OutFail(),
    "BLOCKED": _VKitReceipt.OutcomeResult_OutBlocked(),
}

_CLAIM_OUTCOME_FROM_DAFNY = {
    _VKitReceipt.ClaimOutcome_ClaimEstablished(): "established",
    _VKitReceipt.ClaimOutcome_ClaimRefuted(): "refuted",
    _VKitReceipt.ClaimOutcome_ClaimUnknown(): "unknown",
}

_CHECK_KIND_TO_DAFNY = {
    "lean": _VKitReceipt.CheckKindTag_KindLean(),
    "tlc": _VKitReceipt.CheckKindTag_KindTlc(),
}
_CHECK_KIND_OTHER = _VKitReceipt.CheckKindTag_KindOther()


def derive_assurance(
    *,
    has_check: bool,
    is_shadow: bool,
    kind: str,
    custom_assurance: str = "empirical",
) -> str:
    d_kind = _CHECK_KIND_TO_DAFNY.get(kind, _CHECK_KIND_OTHER)
    out = _VKitReceipt.default__.DeriveAssurance(
        has_check, is_shadow, d_kind, _dstr(custom_assurance)
    )
    return _pystr(out)


def derive_claim_outcome(result: str, *, is_lean: bool, is_shadow: bool) -> str:
    out = _VKitReceipt.default__.DeriveClaimOutcome(
        _OUTCOME_TO_DAFNY[result], is_lean, is_shadow
    )
    return _CLAIM_OUTCOME_FROM_DAFNY[out]


def verify_receipt_core(
    *,
    receipt_digest_matches: bool,
    artifacts_match: bool,
    subject_matches: bool,
    policy_matches: bool,
    job_id_matches: bool,
    authority_matches: bool,
    claim_outcome_consistent: bool,
    assurance_consistent: bool,
) -> bool:
    return bool(
        _VKitReceipt.default__.VerifyReceiptCore(
            receipt_digest_matches,
            artifacts_match,
            subject_matches,
            policy_matches,
            job_id_matches,
            authority_matches,
            claim_outcome_consistent,
            assurance_consistent,
        )
    )


def verify_passing_receipt(
    result: str,
    *,
    is_shadow: bool,
    receipt_digest_matches: bool,
    artifacts_match: bool,
    subject_matches: bool,
    policy_matches: bool,
    job_id_matches: bool,
    authority_matches: bool,
    claim_outcome_consistent: bool,
    assurance_consistent: bool,
) -> bool:
    return bool(
        _VKitReceipt.default__.VerifyPassingReceipt(
            _OUTCOME_TO_DAFNY[result],
            is_shadow,
            receipt_digest_matches,
            artifacts_match,
            subject_matches,
            policy_matches,
            job_id_matches,
            authority_matches,
            claim_outcome_consistent,
            assurance_consistent,
        )
    )


_COMP_KIND_FROM_DAFNY = {
    _VKitChange.ComparisonKind_CompEquivalent(): "equivalent",
    _VKitChange.ComparisonKind_CompStrengthens(): "strengthens",
    _VKitChange.ComparisonKind_CompWeakens(): "weakens",
    _VKitChange.ComparisonKind_CompIncomparable(): "incomparable",
    _VKitChange.ComparisonKind_CompVacuous(): "vacuous",
    _VKitChange.ComparisonKind_CompUnknown(): "unknown",
}

_ENT_KIND_FROM_DAFNY = {
    _VKitChange.EntailmentKind_EntEntailed(): "entailed",
    _VKitChange.EntailmentKind_EntNotEntailed(): "not_entailed",
    _VKitChange.EntailmentKind_EntVacuous(): "vacuous",
    _VKitChange.EntailmentKind_EntUnknown(): "unknown",
}

_DELEGATION_ERR_FROM_DAFNY = {
    _VKitChange.DelegationError_ErrDifferentIntent(): "different_intent",
    _VKitChange.DelegationError_ErrDifferentDomains(): "different_domains",
    _VKitChange.DelegationError_ErrEmptyLegalInputs(): "empty_legal_inputs",
    _VKitChange.DelegationError_ErrDifferentLegalInputs(): "different_legal_inputs",
    _VKitChange.DelegationError_ErrEmptyIntersection(): "empty_intersection",
    _VKitChange.DelegationError_ErrNotEntailed(): "not_entailed",
    _VKitChange.DelegationError_ErrNotStrictStrengthening(): "not_strict_strengthening",
    _VKitChange.DelegationError_ErrMissingStrictnessWitness(): "missing_strictness_witness",
    _VKitChange.DelegationError_ErrNearMissInputIllegal(): "near_miss_input_illegal",
    _VKitChange.DelegationError_ErrNearMissOutputOutsideDomain(): "near_miss_output_outside_domain",
    _VKitChange.DelegationError_ErrNearMissOutputNotInBaseline(): "near_miss_output_not_in_baseline",
    _VKitChange.DelegationError_ErrNearMissOutputInIntent(): "near_miss_output_in_intent",
    _VKitChange.DelegationError_ErrNearMissOutputInClaim(): "near_miss_output_in_claim",
}

_DIFF_KIND_TO_DAFNY = {
    "preserved": _VKitChange.DifferenceKind_DiffPreserved(),
    "guarded_requirement_met": _VKitChange.DifferenceKind_DiffGuardedRequirementMet(),
    "standing_intent_repair": _VKitChange.DifferenceKind_DiffStandingIntentRepair(),
    "violation": _VKitChange.DifferenceKind_DiffViolation(),
    "unknown": _VKitChange.DifferenceKind_DiffUnknown(),
}

_DIFF_KIND_FROM_DAFNY = {v: k for k, v in _DIFF_KIND_TO_DAFNY.items()}

_DIFF_STATUS_FROM_DAFNY = {
    _VKitChange.DifferenceStatus_StatusObservedConformance(): "observed_conformance",
    _VKitChange.DifferenceStatus_StatusObservedViolation(): "observed_violation",
    _VKitChange.DifferenceStatus_StatusUnknown(): "unknown",
}

_METHOD_STATUS_TO_DAFNY = {
    "observed_violation": _VKitChange.ChangeMethodStatus_MethodObservedViolation(),
    "proof_rejected": _VKitChange.ChangeMethodStatus_MethodProofRejected(),
    "observed_conformance": _VKitChange.ChangeMethodStatus_MethodObservedConformance(),
    "verified": _VKitChange.ChangeMethodStatus_MethodVerified(),
    "unknown": _VKitChange.ChangeMethodStatus_MethodUnknown(),
}
_METHOD_STATUS_OTHER = _VKitChange.ChangeMethodStatus_MethodOther()

_CONCLUSION_FROM_DAFNY = {
    _VKitChange.ChangeConclusion_ConclObservedViolation(): "observed_violation",
    _VKitChange.ChangeConclusion_ConclProofRejected(): "proof_rejected",
    _VKitChange.ChangeConclusion_ConclUnsupported(): "unsupported",
    _VKitChange.ChangeConclusion_ConclUnknown(): "unknown",
    _VKitChange.ChangeConclusion_ConclModelVerified(): "model_verified",
    _VKitChange.ChangeConclusion_ConclObservedConformance(): "observed_conformance",
}


def _dcontract(
    domain_digest: str,
    admissible_inputs: Sequence[str],
    allowed_outputs: Mapping[str, Sequence[str]],
) -> Any:
    sorted_inputs = sorted(admissible_inputs)
    d_inputs = _dafny.SeqWithoutIsStrInference([_dstr(token) for token in sorted_inputs])
    d_map = _dafny.Map(
        {
            _dstr(token): _dafny.SeqWithoutIsStrInference(
                [_dstr(out) for out in sorted(outs)]
            )
            for token, outs in allowed_outputs.items()
        }
    )
    return _VKitChange.Contract_Contract(_dstr(domain_digest), d_inputs, d_map)


def _unpack_refinement(ref_opt: Any) -> tuple[bool, bool, str | None, tuple[str, str] | None] | None:
    if ref_opt.is_None:
        return None
    ref = ref_opt.val
    in_w = None if ref.inputWitness.is_None else _pystr(ref.inputWitness.val)
    if ref.outputWitness.is_None:
        out_w = None
    else:
        pair = ref.outputWitness.val
        out_w = (_pystr(pair[0]), _pystr(pair[1]))
    return bool(ref.preconditionIncluded), bool(ref.postconditionIncluded), in_w, out_w


def compare_contracts_kernel(
    old_domain_digest: str,
    old_inputs: Sequence[str],
    old_outputs: Mapping[str, Sequence[str]],
    new_domain_digest: str,
    new_inputs: Sequence[str],
    new_outputs: Mapping[str, Sequence[str]],
) -> tuple[
    str,
    tuple[bool, bool, str | None, tuple[str, str] | None] | None,
    tuple[bool, bool, str | None, tuple[str, str] | None] | None,
]:
    res = _VKitChange.default__.CompareContracts(
        _dcontract(old_domain_digest, old_inputs, old_outputs),
        _dcontract(new_domain_digest, new_inputs, new_outputs),
    )
    return (
        _COMP_KIND_FROM_DAFNY[res.kind],
        _unpack_refinement(res.oldToNew),
        _unpack_refinement(res.newToOld),
    )


def intent_entails_claim_kernel(
    intent_domain_digest: str,
    intent_inputs: Sequence[str],
    intent_outputs: Mapping[str, Sequence[str]],
    claim_domain_digest: str,
    claim_inputs: Sequence[str],
    claim_outputs: Mapping[str, Sequence[str]],
) -> tuple[str, bool | None, bool | None, str | None, tuple[str, str] | None]:
    res = _VKitChange.default__.IntentEntailsClaim(
        _dcontract(intent_domain_digest, intent_inputs, intent_outputs),
        _dcontract(claim_domain_digest, claim_inputs, claim_outputs),
    )
    in_inc = None if res.inputsIncluded.is_None else bool(res.inputsIncluded.val)
    out_inc = None if res.outputsIncluded.is_None else bool(res.outputsIncluded.val)
    in_w = None if res.inputWitness.is_None else _pystr(res.inputWitness.val)
    if res.outputWitness.is_None:
        out_w = None
    else:
        pair = res.outputWitness.val
        out_w = (_pystr(pair[0]), _pystr(pair[1]))
    return _ENT_KIND_FROM_DAFNY[res.kind], in_inc, out_inc, in_w, out_w


def check_delegation_kernel(
    *,
    intent_digest: str,
    basis_intent_digest: str,
    intent_domain_digest: str,
    intent_inputs: Sequence[str],
    intent_outputs: Mapping[str, Sequence[str]],
    baseline_domain_digest: str,
    baseline_inputs: Sequence[str],
    baseline_outputs: Mapping[str, Sequence[str]],
    assumptions_domain_digest: str,
    assumptions_inputs: Sequence[str],
    assumptions_outputs: Mapping[str, Sequence[str]],
    claim_domain_digest: str,
    claim_inputs: Sequence[str],
    claim_outputs: Mapping[str, Sequence[str]],
    domain_observations: Iterable[str],
    near_miss_input: str,
    near_miss_output: str,
) -> tuple[bool, str, str, str]:
    res = _VKitChange.default__.CheckDelegation(
        _dstr(intent_digest),
        _dstr(basis_intent_digest),
        _dcontract(intent_domain_digest, intent_inputs, intent_outputs),
        _dcontract(baseline_domain_digest, baseline_inputs, baseline_outputs),
        _dcontract(assumptions_domain_digest, assumptions_inputs, assumptions_outputs),
        _dcontract(claim_domain_digest, claim_inputs, claim_outputs),
        _dafny.Set(_dstr(obs) for obs in domain_observations),
        _dstr(near_miss_input),
        _dstr(near_miss_output),
    )
    if res.is_DelegationAccepted:
        return True, "", _pystr(res.strictnessInput), _pystr(res.strictnessOutput)
    return (
        False,
        _DELEGATION_ERR_FROM_DAFNY[res.error],
        _pystr(res.detailInput),
        _pystr(res.detailOutput),
    )


def classify_difference(
    base_output: str,
    candidate_output: str,
    standing_outputs: Iterable[str],
    *,
    has_guards: bool,
    guard_intersection: Iterable[str],
) -> str:
    res = _VKitChange.default__.ClassifyDifference(
        _dstr(base_output),
        _dstr(candidate_output),
        _dafny.Set(_dstr(item) for item in standing_outputs),
        has_guards,
        _dafny.Set(_dstr(item) for item in guard_intersection),
    )
    return _DIFF_KIND_FROM_DAFNY[res]


def assess_difference_status(
    admissible_count: int, missing_count: int, kinds: Sequence[str]
) -> str:
    d_kinds = _dafny.SeqWithoutIsStrInference([_DIFF_KIND_TO_DAFNY[k] for k in kinds])
    res = _VKitChange.default__.AssessDifferenceStatus(
        admissible_count, missing_count, d_kinds
    )
    return _DIFF_STATUS_FROM_DAFNY[res]


def conclude_change_methods(statuses: Sequence[str]) -> str:
    d_statuses = _dafny.SeqWithoutIsStrInference(
        [_METHOD_STATUS_TO_DAFNY.get(s, _METHOD_STATUS_OTHER) for s in statuses]
    )
    res = _VKitChange.default__.ConcludeChangeMethods(d_statuses)
    return _CONCLUSION_FROM_DAFNY[res]
