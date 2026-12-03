"""Compiled pure decision kernel backed by verified Dafny modules."""
from __future__ import annotations

from vkit.kernel.bridge import (
    assess_difference_status,
    check_delegation_kernel,
    check_limit,
    check_regression,
    classify_difference,
    compare_contracts_kernel,
    conclude_change_methods,
    decide_gate,
    def_change_kernel,
    derive_assurance,
    derive_claim_outcome,
    intent_entails_claim_kernel,
    run_exit_code_kernel,
    verdict_exit_code_kernel,
    verify_passing_receipt,
    verify_receipt_core,
)

__all__ = [
    "assess_difference_status",
    "check_delegation_kernel",
    "check_limit",
    "check_regression",
    "classify_difference",
    "compare_contracts_kernel",
    "conclude_change_methods",
    "decide_gate",
    "def_change_kernel",
    "derive_assurance",
    "derive_claim_outcome",
    "intent_entails_claim_kernel",
    "run_exit_code_kernel",
    "verdict_exit_code_kernel",
    "verify_passing_receipt",
    "verify_receipt_core",
]
