from __future__ import annotations

import ast
import importlib
import sys

from helpers import ROOT
from vkit.kernel import (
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

KERNEL_DIR = ROOT / "src" / "vkit" / "kernel"
FORBIDDEN_IO_MODULES = frozenset({
    "os",
    "subprocess",
    "socket",
    "http",
    "urllib",
    "shutil",
    "tempfile",
    "sqlite3",
    "io",
    "requests",
    "ctypes",
    "multiprocessing",
    "threading",
    "asyncio",
})
ALLOWED_BRIDGE_STDLIB = frozenset({
    "__future__",
    "collections",
    "fractions",
    "functools",
    "importlib",
    "math",
    "pathlib",
    "sys",
    "types",
    "typing",
    "vkit",
})


def test_kernel_python_files_forbid_io_imports_and_sys_path_mutation():
    files = sorted(
        path for path in KERNEL_DIR.rglob("*.py")
        if "_dafny_gen" not in path.parts
    )
    assert files
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top not in FORBIDDEN_IO_MODULES, f"{path}: forbidden import {top}"
                    assert top in ALLOWED_BRIDGE_STDLIB, f"{path}: unexpected import {top}"
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    top = node.module.split(".")[0]
                    assert top not in FORBIDDEN_IO_MODULES, f"{path}: forbidden import {top}"
                    assert top in ALLOWED_BRIDGE_STDLIB, f"{path}: unexpected import {top}"
            elif isinstance(node, (ast.Call, ast.Assign, ast.AugAssign)):
                rendered = ast.unparse(node)
                assert not rendered.startswith((
                    "sys.path.insert(",
                    "sys.path.append(",
                    "sys.path.extend(",
                    "sys.path =",
                    "sys.path[",
                    "sys.path +=",
                )), f"{path}:{node.lineno}: mutates sys.path"


def test_importing_kernel_does_not_mutate_sys_path():
    before = list(sys.path)
    import vkit.kernel.bridge as bridge

    importlib.reload(bridge)
    assert sys.path == before


def test_gate_kernel_boundary():
    assert decide_gate(
        ["fresh_pass"], [], has_inventory=True, has_ghosts=False,
        has_weakened=False, has_incomparable=False, has_uncovered=False,
    ) == ("READY", "ready")
    assert decide_gate(
        ["fresh_pass"], [], has_inventory=True, has_ghosts=False,
        has_weakened=False, has_incomparable=False, has_uncovered=True,
    ) == ("READY_SCOPED", "uncovered_change")
    assert decide_gate(
        ["fresh_pass", "fresh_fail"], [], has_inventory=True, has_ghosts=False,
        has_weakened=False, has_incomparable=False, has_uncovered=False,
    ) == ("REJECTED", "fresh_fail")
    assert decide_gate(
        ["fresh_pass"], [], has_inventory=True, has_ghosts=False,
        has_weakened=True, has_incomparable=True, has_uncovered=False,
    ) == ("REJECTED", "weakened_check")
    assert decide_gate(
        [], [], has_inventory=False, has_ghosts=False,
        has_weakened=False, has_incomparable=False, has_uncovered=False,
    ) == ("BLOCKED", "no_checks")


def test_budgets_kernel_boundary():
    assert check_limit("lower", 10.0, 10.0) is True
    assert check_limit("lower", 10.5, 10.0) is False
    assert check_limit("higher", 9.0, 10.0) is False
    assert check_limit("lower", float("nan"), 10.0) is False
    assert check_regression("lower", 0.0, 0.0, 0.0) is True
    assert check_regression("lower", 1.0, 0.0, 10.0) is False
    assert check_regression("lower", -1.0, 0.0, 10.0) is True
    assert check_regression("higher", 1.0, 0.0, 10.0) is True
    assert check_regression("higher", -1.0, 0.0, 10.0) is False
    assert check_regression("lower", 110.0, 100.0, 10.0) is True
    assert check_regression("lower", 111.0, 100.0, 10.0) is False
    assert check_regression("lower", float("inf"), 100.0, 10.0) is False


def test_acceptance_kernel_boundary():
    assert run_exit_code_kernel("PASS", "done", 0) == 0
    assert run_exit_code_kernel("FAIL", "done", 0) == 1
    assert run_exit_code_kernel("BLOCKED", "done", 0) == 3
    assert run_exit_code_kernel(None, "interrupted", 0) == 3
    assert run_exit_code_kernel(None, "running", 7) == 7
    assert verdict_exit_code_kernel("READY") == 0
    assert verdict_exit_code_kernel("READY_SCOPED") == 0
    assert verdict_exit_code_kernel("REJECTED") == 1
    assert verdict_exit_code_kernel("BLOCKED") == 3
    assert def_change_kernel(False, []) == "incomparable"
    assert def_change_kernel(True, []) == "unchanged"
    assert def_change_kernel(True, [("list", ["a"], ["a", "b"])]) == "strengthening"
    assert def_change_kernel(True, [("list", ["a", "b"], ["a"])]) == "weakening"
    assert def_change_kernel(True, [("timeout", 10, 5)]) == "strengthening"
    assert def_change_kernel(True, [("timeout", 5, 10)]) == "weakening"
    assert def_change_kernel(True, [("opaque", 1, 2)]) == "incomparable"


def test_receipt_kernel_boundary():
    assert derive_assurance(has_check=True, is_shadow=False, kind="lean") == "kernel_proof"
    assert derive_assurance(has_check=True, is_shadow=False, kind="tlc") == "finite_model"
    assert derive_assurance(has_check=True, is_shadow=True, kind="lean") == "empirical"
    assert derive_assurance(has_check=False, is_shadow=False, kind="other") == "trusted_engine"
    assert derive_claim_outcome("PASS", is_lean=False, is_shadow=False) == "established"
    assert derive_claim_outcome("FAIL", is_lean=True, is_shadow=False) == "unknown"
    assert derive_claim_outcome("PASS", is_lean=False, is_shadow=True) == "unknown"
    assert verify_receipt_core(
        receipt_digest_matches=True,
        artifacts_match=True,
        subject_matches=True,
        policy_matches=True,
        job_id_matches=True,
        authority_matches=True,
        claim_outcome_consistent=True,
        assurance_consistent=True,
    ) is True
    assert verify_passing_receipt(
        "FAIL",
        is_shadow=False,
        receipt_digest_matches=True,
        artifacts_match=True,
        subject_matches=True,
        policy_matches=True,
        job_id_matches=True,
        authority_matches=True,
        claim_outcome_consistent=True,
        assurance_consistent=True,
    ) is False


def test_change_kernel_boundary():
    kind, o2n, n2o = compare_contracts_kernel(
        "d1", ["x"], {"x": ["a", "b"]},
        "d1", ["x"], {"x": ["a"]},
    )
    assert kind == "strengthens"
    assert o2n == (True, True, None, None)
    assert n2o == (True, False, None, ("x", "b"))

    ent_kind, in_ok, out_ok, in_w, out_w = intent_entails_claim_kernel(
        "d1", ["x"], {"x": ["a"]},
        "d1", ["x"], {"x": ["a", "b"]},
    )
    assert (ent_kind, in_ok, out_ok, in_w, out_w) == ("entailed", True, True, None, None)

    ok, err, w_in, w_out = check_delegation_kernel(
        intent_digest="i1",
        basis_intent_digest="i1",
        intent_domain_digest="d1",
        intent_inputs=["x"],
        intent_outputs={"x": ["a"]},
        baseline_domain_digest="d1",
        baseline_inputs=["x"],
        baseline_outputs={"x": ["a", "b"]},
        assumptions_domain_digest="d1",
        assumptions_inputs=["x"],
        assumptions_outputs={"x": ["a", "b"]},
        claim_domain_digest="d1",
        claim_inputs=["x"],
        claim_outputs={"x": ["a"]},
        domain_observations=["a", "b"],
        near_miss_input="x",
        near_miss_output="b",
    )
    assert (ok, err, w_in, w_out) == (True, "", "x", "b")

    assert classify_difference(
        "a", "a", {"a"}, has_guards=False, guard_intersection=set()
    ) == "preserved"
    assert assess_difference_status(1, 0, ["preserved"]) == "observed_conformance"
    assert assess_difference_status(1, 0, ["preserved", "violation"]) == "observed_violation"
    assert assess_difference_status(1, 0, ["preserved", "unknown"]) == "unknown"
    assert conclude_change_methods(["observed_conformance", "verified"]) == "model_verified"
    assert conclude_change_methods(["observed_violation", "verified"]) == "observed_violation"
    assert conclude_change_methods([]) == "unsupported"
