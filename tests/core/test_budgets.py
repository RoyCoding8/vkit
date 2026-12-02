from __future__ import annotations

import math

import pytest

from vkit.core.budgets import Budget, Measurement, evaluate
from vkit.core.schemas import SchemaValidationError, parse_artifact


def rows(results):
    return [(r.scenario_id, r.passed, r.observation) for r in results]


def test_limits_respect_the_direction_of_better():
    measured = (Measurement("latency", 50.0, "ms", "lower"), Measurement("throughput", 900.0, "rps", "higher"))
    results, unchecked = evaluate((Budget("latency", limit=40), Budget("throughput", limit=1000)), measured, None)
    assert rows(results) == [
        ("budget:latency:limit", False, "50 ms, at most 40 allowed"),
        ("budget:throughput:limit", False, "900 rps, at least 1000 allowed"),
    ]
    assert unchecked == ()


def test_regression_is_judged_against_the_pinned_baseline_only():
    measured = (Measurement("latency", 12.0, "ms", "lower"),)
    budget = (Budget("latency", max_regression_pct=10),)
    assert rows(evaluate(budget, measured, {"latency": 10.0})[0]) == [
        ("budget:latency:regression", False, "12 ms vs baseline 10 (+20.0%), at most 10% worse allowed")]
    assert rows(evaluate(budget, measured, {"latency": 11.5})[0])[0][1] is True
    assert evaluate(budget, measured, None) == ((), ("latency: no baseline is pinned, so regression was not checked",))


def test_a_budget_on_a_measurement_the_check_did_not_report_fails():
    results, _ = evaluate((Budget("latency", limit=1),), (), None)
    assert rows(results) == [("budget:latency", False, "the check did not report this measurement")]


@pytest.mark.parametrize(
    ("better", "value", "baseline", "expected"),
    [
        ("lower", 0.0, 0.0, True),
        ("lower", 1.0, 0.0, False),
        ("lower", -1.0, 0.0, True),
        ("higher", 0.0, 0.0, True),
        ("higher", -1.0, 0.0, False),
        ("higher", 1.0, 0.0, True),
        ("higher", 80.0, 100.0, False),
        ("higher", 95.0, 100.0, True),
    ],
)
def test_zero_baseline_and_higher_is_better_regressions(better, value, baseline, expected):
    results, unchecked = evaluate(
        (Budget("metric", max_regression_pct=10),),
        (Measurement("metric", value, "u", better),),
        {"metric": baseline},
    )
    assert unchecked == ()
    assert len(results) == 1 and results[0].passed is expected


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_non_finite_values_and_limits_fail_budgets(bad):
    limit_res, _ = evaluate((Budget("m", limit=10.0),), (Measurement("m", bad, "ms", "lower"),), None)
    assert len(limit_res) == 1 and limit_res[0].passed is False

    bad_limit_res, _ = evaluate((Budget("m", limit=bad),), (Measurement("m", 5.0, "ms", "lower"),), None)
    assert len(bad_limit_res) == 1 and bad_limit_res[0].passed is False

    reg_res, _ = evaluate((Budget("m", max_regression_pct=10.0),), (Measurement("m", bad, "ms", "lower"),), {"m": 5.0})
    assert len(reg_res) == 1 and reg_res[0].passed is False


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity"])
def test_parse_artifact_rejects_non_finite_json_constants(token):
    with pytest.raises(SchemaValidationError, match="non-finite"):
        parse_artifact(f'{{"value": {token}}}'.encode("utf-8"))
