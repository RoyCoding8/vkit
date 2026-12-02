"""Pytest entrypoint for the verifier report interpreter formal checker."""
from __future__ import annotations

from formal.checks.check_verifier_interpreters import run


def test_verifier_interpreters_exhaustive_formal_check():
    summary = run()
    assert summary["ok"] is True, summary

    lean = summary["lean"]
    assert lean["reviewed_tuples"] == 1152
    assert lean["comparator_tuples"] == 24
    assert lean["total_tuples"] == 1176
    assert lean["pass_tuples"] == 2
    assert lean["logical_trust_checks"] == 3
    assert lean["oracle_mismatches"] == 0
    assert lean["safety_violations"] == 0

    tlc = summary["tlc"]
    assert tlc["total_tuples"] == 960
    assert tlc["pass_tuples"] == 1
    assert tlc["oracle_mismatches"] == 0
    assert tlc["safety_violations"] == 0

    prop = summary["property"]
    assert prop["total_tuples"] == 144
    assert prop["pass_tuples"] == 8
    assert prop["oracle_mismatches"] == 0
    assert prop["safety_violations"] == 0

    node = summary["node"]
    assert node["total_tuples"] == 24
    assert node["pass_tuples"] == 2
    assert node["oracle_mismatches"] == 0
    assert node["safety_violations"] == 0

    mutants = summary["negative_controls"]
    assert len(mutants) == 10
    assert summary["all_mutants_caught"] is True
    for mutant in mutants:
        assert mutant["caught"] is True, mutant
        assert mutant["oracle_mismatches"] > 0, mutant
        assert mutant["safety_violations"] > 0, mutant
