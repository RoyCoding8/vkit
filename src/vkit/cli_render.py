"""Human and JSON output rendering helpers for the vkit CLI."""
from __future__ import annotations

import json
from typing import Any


def _emit(payload: dict[str, Any], as_json: bool, human: str) -> None:
    print(json.dumps(payload, indent=2) if as_json else human)


def _outcome_line(record: dict[str, Any]) -> str:
    outcome = record.get("outcome") or {}
    subject_id = record.get("subject", {}).get("id", record.get("check_id"))
    line = f"{subject_id}: {outcome.get('result', record['state'].upper())}"
    if outcome.get("reason"):
        line += f" ({outcome['reason']}) {outcome.get('detail', '')}".rstrip()
    for scenario in outcome.get("scenarios", []):
        line += f"\n  [{scenario['result']}] {scenario['id']}: {scenario['observation']}"
    return line + f"\n  run {record['run_id']}"


def _run_view_line(view: dict[str, Any]) -> str:
    summary = view["summary"]
    lines = [_outcome_line(summary)]
    if "change_certification" in summary:
        shadow = summary["change_certification"]
        lines.append(f"shadow analysis: {shadow['status']} ({summary.get('assurance') or 'empirical'}, no approval authority)")
        if shadow["requirement"] is not None:
            lines.append(f"requirement: {shadow['requirement']['source']}")
        if "delegated_claim" in shadow:
            delegated = shadow["delegated_claim"]
            lines.append(f"delegated claim: {delegated['status']}")
            if "acceptance" in delegated:
                lines.append(f"acceptance evidence: {delegated['acceptance']['path']}")
            elif "reason" in delegated:
                lines.append(f"claim reason: {delegated['reason']}")
    for section in ("diagnostics", "obligations", "provenance", "artifacts"):
        if section in view:
            lines.append(f"{section}: {json.dumps(view[section], ensure_ascii=False)}")
    if "log" in view:
        lines.append(view["log"]["text"])
    return "\n\n".join(line for line in lines if line)


def _sentinel_line(found: dict[str, Any]) -> str:
    if found["verdict"] == "rejects":
        return "null-subject sentinel: rejects the null subject (" + ", ".join(found["subject"]) + " emptied)"
    if found["verdict"] == "vacuous":
        return ("null-subject sentinel: VACUOUS - the evaluator passes with "
                + ", ".join(found["subject"]) + " emptied")
    if found["verdict"] == "timeout":
        return "null-subject sentinel: TIMEOUT - no artifact before the probe deadline; a slow evaluator proves nothing"
    if found["verdict"] == "error":
        return "null-subject sentinel: ERROR - the probe produced no judgeable artifact (crash or missing report)"
    return {"not_bound": "null-subject sentinel: NOT BOUND - no subject path distinct from the evaluator",
            "exempt": "null-subject sentinel: exempt for this check kind",
            "unavailable": "null-subject sentinel: unavailable - " + found.get("detail", "unknown")}[found["verdict"]]


def render_doctor(report: dict[str, Any]) -> str:
    lines = [f"project : {report['project']}", f"state   : {report['state_root']}"]
    for finding in report["findings"]:
        lines.append(f"  [{'ok  ' if finding['ok'] else 'FAIL'}] {finding.get('prerequisite', finding['check'])}: {finding['detail']}")
    lines.append("ready" if report["ok"] else "not ready")
    return "\n".join(lines)


def render_status(report: dict[str, Any]) -> str:
    lines = [f"gate: {report['gate']['verdict']} - {report['gate']['reason']}"]
    for check in report["checks"]:
        lines.append(f"  {check['state']:<14} {check['id']}  [{check['category']}] {check['inputs']['scope']}")
    for component in report["formal"]:
        lines.append(f"  {component['state']:<14} {component['id']}  [verus_source, required_api]")
        if component["detail"]:
            lines.append(f"    {component['detail']}")
    for path in report["unmapped_paths"]:
        lines.append(f"  no check reads {path}")
    if report["needs_run"]:
        lines.append("run: vkit check run --needed")
    return "\n".join(lines)


def render_gate(report: dict[str, Any]) -> str:
    lines = [f"{report['verdict']}: {report['reason']}"]
    lines += [f"  {c['state']:<14} {c['id']}" for c in report["checks"]]
    lines += [f"  {c['state']:<14} {c['id']} [formal]" for c in report.get("formal", [])]
    return "\n".join(lines)


def render_model_compare(report: dict[str, Any]) -> str:
    lines = [f"model comparison: {report['kind']} ({report['scope']})"]
    for delta in report["deltas"]:
        witness = delta["witness"]
        lines.append(f"  {delta['kind']}: {delta['removed']} removed, {delta['added']} added; "
                     f"{witness['side']} witness from {witness['initial_state']} "
                     f"in {len(witness['path'])} steps")
        for step in witness["path"]:
            lines.append(f"    {step['source']} --{step['action']}({step['input']})--> {step['target']}")
        if "probe" in witness:
            probe = witness["probe"]
            lines.append(f"    inspect {probe['state']} with {probe['action']}({probe['input']})")
        lines.append(f"    difference present in {witness['side']}: {', '.join(witness['difference'])}")
    if "reason" in report:
        lines.append(report["reason"])
    lines.append("Explicit finite models only; no source proof or code approval.")
    return "\n".join(lines)


def render_features(features: list[dict[str, Any]]) -> str:
    lines = []
    for feature in features:
        lines.append(f"[{'verified ' if feature['verified'] else 'UNVERIFIED'}] {feature['id']}: {feature['behavior']}")
        lines += [f"    reach: {step}" for step in feature["how_to_reach"]]
        lines += [f"    gap: {gap}" for gap in feature["gaps"]]
        lines += [f"    problem: {problem}" for problem in feature["problems"]]
    return "\n".join(lines) or "no feature map"
