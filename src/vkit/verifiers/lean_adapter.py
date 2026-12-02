"""Builds the argv for a Lean check and reads the runner's report into theorem obligations with the
axioms each used. The unreviewed profile is answered only by the comparator report; the reviewed
profile is kernel-checked twice and axiom-audited.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vkit.core.outcome import Blocked, BlockedReason, ScenarioResult
from ._common import refuse as _refuse
from .obligation import TheoremObligation, obligation_to_json
from .spec import LeanCheck, LeanProfile

REPORT_VERSION = 1

DEFAULT_PROFILE = LeanProfile.UNREVIEWED

SORRY_AXIOM = "sorryAx"

UNSOLVED_KINDS = frozenset({"hasSorry", "hasSorry'"})

AUDIT_FLAG = "--theorems"

RUNNER_PATH = Path(__file__).resolve().parent / "lean_runner.py"
COMPARATOR_RUNNER_PATH = Path(__file__).resolve().parent / "comparator_runner.py"


@dataclass(frozen=True)
class LeanRun:
    """A report that passed every shape check in `_read`."""

    module: str
    source: str
    profile: str
    tool_version: str
    challenge_sha256: str
    theorems: tuple[str, ...]
    steps: tuple[dict, ...]


@dataclass(frozen=True)
class AdapterResult:
    """What one Lean run established; a run can hold both satisfied theorems and counterexamples."""

    observations: tuple[tuple[TheoremObligation, tuple[str, ...]], ...]
    counterexamples: tuple[tuple[TheoremObligation, str], ...]
    prose: str = ""
    logical_trust: dict[str, Any] | None = None

    def scenarios(self) -> tuple:
        """The reading as outcome `ScenarioResult`s."""
        return tuple(
            ScenarioResult(f"{o.module}.{o.theorem}", True, self.prose or _axiom_prose(axioms))
            for o, axioms in self.observations
        ) + tuple(
            ScenarioResult(f"{o.module}.{o.theorem}", False, trace)
            for o, trace in self.counterexamples
        )

    def obligation_results(self) -> tuple[list[dict], list[dict]]:
        """Satisfied theorems (with their axioms) and counterexamples as run-record dicts."""
        satisfied = [
            {
                "kind": "theorem_satisfied",
                "obligation": obligation_to_json(obligation),
                "axioms": sorted(axioms),
            }
            for obligation, axioms in self.observations
        ]
        counterexamples = [
            {"obligation": obligation_to_json(obligation), "trace": trace}
            for obligation, trace in self.counterexamples
        ]
        return satisfied, counterexamples


def _comparator_result(raw: bytes, check: LeanCheck) -> AdapterResult | Blocked:
    try:
        report = json.loads(raw.decode("utf-8"))
        if not isinstance(report, dict):
            raise TypeError(f"expected object, got {type(report).__name__}")
        status = report["status"]
    except (UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
        return _refuse("report_malformed", BlockedReason.ARTIFACT_MALFORMED, f"comparator report unreadable: {exc}")
    version = report.get("version")
    if type(version) is not int or version != REPORT_VERSION:
        return _refuse(
            "report_version", BlockedReason.ARTIFACT_MALFORMED,
            f"comparator report version is {version!r}; this vkit reads version {REPORT_VERSION} only",
        )
    if status == "challenge_changed":
        return _refuse("challenge_changed", BlockedReason.NOT_APPROVED,
                       f"the challenge now digests to {report.get('challenge_sha256')}, not the accepted "
                       f"{check.challenge_sha256}; a human must accept the new statements")
    if status == "accepted":
        if not check.theorems:
            return _refuse(
                "report_malformed", BlockedReason.ARTIFACT_MALFORMED,
                "the check declares no required theorems to accept",
            )
        reported_digest = report.get("challenge_sha256")
        if not isinstance(reported_digest, str) or not reported_digest:
            return _refuse(
                "challenge_unknown", BlockedReason.ARTIFACT_MALFORMED,
                "comparator report recorded no challenge_sha256 digest",
            )
        if not check.challenge_sha256 or reported_digest != check.challenge_sha256:
            return _refuse(
                "challenge_altered", BlockedReason.SOURCE_CHANGED,
                f"comparator checked challenge {reported_digest}, not the accepted {check.challenge_sha256}",
            )
        exit_code = report.get("exit_code")
        if type(exit_code) is not int or exit_code != 0:
            return _refuse(
                "report_malformed", BlockedReason.ARTIFACT_MALFORMED,
                f"comparator reported status 'accepted' with exit_code {exit_code!r}",
            )
        prose = (f"comparator: same statement as the frozen challenge, axioms within "
                 f"{', '.join(check.permitted_axioms) or 'none'}, kernel accepted; build sandbox: "
                 f"{report.get('sandbox')}")
        return AdapterResult(
            tuple((t, ()) for t in check.theorems), (), prose,
            _comparator_trust(report, check),
        )
    if status == "rejected":
        lines = [line for line in str(report.get("output", "")).splitlines() if line.strip()]
        trace = lines[-1] if lines else f"comparator exited {report.get('exit_code')}"
        return _refuse(
            "proof_rejected", BlockedReason.FORMAL_OBLIGATION,
            f"the comparator did not accept the proof: {trace}. Rejection does not "
            "provide a counterexample to the theorem.",
        )
    return _refuse("report_malformed", BlockedReason.ARTIFACT_MALFORMED, f"unknown comparator status {status!r}")


def _axiom_prose(axioms: tuple[str, ...]) -> str:
    if not axioms:
        return "the kernel checked it and `#print axioms` reported no axioms"
    return f"the kernel checked it against {', '.join(axioms)}"


def _comparator_trust(report: dict[str, Any], check: LeanCheck) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "engine": {"name": "comparator", "version": report.get("comparator_version")},
        "scope": {
            "kind": "lean_theorems",
            "items": [{
                "module": check.challenge.module,
                "source": check.challenge.path,
                "source_sha256": check.challenge_sha256,
                "theorems": [item.theorem for item in check.theorems],
            }],
            "assumptions": {
                "status": "policy_bound",
                "items": [{"permitted_axioms": sorted(check.permitted_axioms)}],
            },
        },
        "dependencies": {"status": "not_reported", "items": []},
        "axioms": {
            "status": "not_reported",
            "by_obligation": [
                {"obligation": f"{item.module}.{item.theorem}", "status": "not_reported", "items": []}
                for item in check.theorems
            ],
        },
        "independent_check": {"status": "not_provided", "checker": None, "certificate": None},
    }


def logical_trust_from_report(report: LeanRun, check: LeanCheck) -> dict[str, Any]:
    """Normalize only facts present in the engine report and accepted check policy."""
    audit = _audit_step(report)
    records = _audit_records(audit, check.challenge.module) if audit is not None else {}
    rows = []
    for item in check.theorems:
        axioms = records.get(item.theorem)
        rows.append({
            "obligation": f"{item.module}.{item.theorem}",
            "status": "reported" if axioms is not None else "not_reported",
            "items": sorted(axioms) if axioms is not None else [],
        })
    complete = all(item["status"] == "reported" for item in rows)
    return {
        "schema_version": 1,
        "engine": {"name": "lean", "version": _lean_version(report.tool_version)},
        "scope": {
            "kind": "lean_theorems",
            "items": [{
                "module": report.module,
                "source": report.source,
                "source_sha256": report.challenge_sha256,
                "theorems": list(report.theorems),
                "profile": report.profile,
            }],
            "assumptions": {
                "status": "policy_bound",
                "items": [{"permitted_axioms": sorted(check.permitted_axioms)}],
            },
        },
        "dependencies": {"status": "not_reported", "items": []},
        "axioms": {
            "status": "reported" if complete else "not_reported",
            "by_obligation": rows,
        },
        "independent_check": {"status": "not_provided", "checker": None, "certificate": None},
    }


def reported_logical_trust(raw: bytes, check: LeanCheck) -> dict[str, Any] | None:
    """Keep valid engine trust facts visible when a later policy gate blocks the proof."""
    report = _read(raw)
    if isinstance(report, Blocked):
        return None
    return logical_trust_from_report(report, check)


def source_diagnostics(
    raw: bytes, check: LeanCheck, inputs: list[dict[str, Any]], *, snapshot_root: Path,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Return Lean source messages only when their location resolves to frozen input bytes."""
    report = _read(raw)
    if isinstance(report, Blocked):
        return []
    root = snapshot_root.resolve()
    captured = {item.get("path"): item.get("sha256") for item in inputs}
    diagnostics = []
    for step in report.steps:
        for message in step.get("messages", ()):
            if message.get("severity") not in {"error", "warning"} or not message.get("file"):
                continue
            path = Path(message["file"])
            if not path.is_absolute():
                path = Path(check.cwd) / path
            try:
                resolved = path.resolve(strict=True)
                relative = resolved.relative_to(root).as_posix()
            except (OSError, ValueError):
                continue
            expected = captured.get(relative)
            if not expected or _digest(resolved) != expected:
                continue
            line, column = message.get("line", 0), message.get("column", 0)
            if type(line) is not int or line < 1 or type(column) is not int or column < 0:
                continue
            location = {"path": relative, "source_sha256": expected,
                        "start": {"line": line, "column": column + 1}}
            end_line, end_column = message.get("end_line", 0), message.get("end_column", 0)
            if type(end_line) is int and end_line > 0 and type(end_column) is int and end_column >= 0:
                location["end"] = {"line": end_line, "column": end_column + 1}
            diagnostics.append({
                "kind": "lean_message",
                "step": step.get("name"),
                "severity": message["severity"],
                "message": str(message.get("data", ""))[:2000],
                "location": location,
            })
            if len(diagnostics) >= limit:
                return diagnostics
    return diagnostics


def argv_for(check: LeanCheck, run_dir: Path, python: str | None) -> tuple[str, ...]:
    """The argument list a Lean check runs with.

    The runner is the script beside this module, never a path from the environment.
    """
    interpreter = python or sys.executable
    if check.profile == LeanProfile.UNREVIEWED:
        if check.solution is None or not check.challenge_sha256:
            raise ValueError(
                "the unreviewed_agent profile requires both a solution module and a challenge_sha256"
            )
        return (
            interpreter, str(COMPARATOR_RUNNER_PATH),
            "--comparator", check.toolchain.comparator or "comparator",
            "--project-dir", str(Path(check.cwd)),
            "--challenge-path", check.challenge.path, "--challenge-sha256", check.challenge_sha256,
            "--challenge-module", check.challenge.module, "--solution-module", check.solution.module,
            "--theorems", ",".join(t.theorem for t in check.theorems),
            "--axioms", ",".join(check.permitted_axioms),
            "--run-dir", str(run_dir), "--report", str(run_dir / check.artifact_name),
        )
    return (
        interpreter, str(RUNNER_PATH),
        "--lean", check.toolchain.tool if _is_path(check.toolchain.tool) else "lean",
        "--source", _absolute(check.challenge.path, check),
        "--module", check.challenge.module,
        AUDIT_FLAG, ",".join(t.theorem for t in check.theorems),
        "--profile", check.profile or DEFAULT_PROFILE,
        "--run-dir", str(run_dir),
        "--report", str(run_dir / check.artifact_name),
    )


def _is_path(value: str) -> bool:
    return "/" in value or "\\" in value or value.endswith(".exe")


def _absolute(relative: str, check: Any) -> str:
    """A declared repository-relative path resolved against the check's `cwd`."""
    root = Path(check.cwd)
    return str((root / relative).resolve())


def interpret(
    raw: bytes,
    check: LeanCheck,
    *,
    measured_challenge_sha256: str | None = None,
) -> AdapterResult | Blocked:
    """What one Lean run established, or why it established nothing."""
    profile = check.profile or DEFAULT_PROFILE
    if profile == LeanProfile.UNREVIEWED:
        return _comparator_result(raw, check)
    if profile != LeanProfile.REVIEWED:
        return _refuse(
            "profile_unsupported", BlockedReason.ARTIFACT_MALFORMED,
            f"the check selected unsupported Lean profile {profile!r}",
        )
    if any(item.module != check.challenge.module for item in check.theorems):
        return _refuse(
            "module_mismatch", BlockedReason.ARTIFACT_MALFORMED,
            "every required theorem must name the same module as the declared "
            f"challenge {check.challenge.module!r}",
        )

    report = _read(raw)
    if isinstance(report, Blocked):
        return report

    expected_version = check.toolchain.version
    if not isinstance(expected_version, str) or not expected_version.strip():
        return _refuse(
            "toolchain_unpinned", BlockedReason.TOOL_MISSING,
            "the check declares no Lean version, so the kernel that checked the "
            "theorem is unknown",
        )
    actual_version = _lean_version(report.tool_version)
    if actual_version is None:
        return _refuse(
            "tool_version_unreported", BlockedReason.ARTIFACT_MALFORMED,
            f"the report's Lean version {report.tool_version!r} has no readable "
            "numeric version",
        )
    if actual_version != expected_version:
        return _refuse(
            "tool_version_mismatch", BlockedReason.PREREQUISITE_MISSING,
            f"the check pins Lean {expected_version}, but the report names "
            f"Lean {actual_version}",
        )
    expected_theorems = tuple(item.theorem for item in check.theorems)
    expected_source = Path(_absolute(check.challenge.path, check)).resolve()
    reported_source = Path(report.source)
    if not reported_source.is_absolute():
        reported_source = Path(check.cwd) / reported_source
    if (report.module != check.challenge.module
            or report.profile != profile
            or reported_source.resolve() != expected_source
            or report.theorems != expected_theorems):
        return _refuse(
            "module_mismatch", BlockedReason.ARTIFACT_MALFORMED,
            f"the check names module {check.challenge.module!r}, source "
            f"{str(expected_source)!r}, profile {profile!r}, and theorem list "
            f"{expected_theorems!r}, but the report names module {report.module!r}, "
            f"source {report.source!r}, profile {report.profile!r}, and theorem "
            f"list {report.theorems!r}",
        )

    if measured_challenge_sha256 is not None:
        measured = measured_challenge_sha256
    else:
        challenge = Path(_absolute(check.challenge.path, check))
        if not challenge.is_file():
            return _refuse(
                "challenge_absent", BlockedReason.ARTIFACT_MISSING,
                f"the approved challenge module {challenge} does not exist, so the run "
                "compared nothing against anything",
            )
        measured = _digest(challenge)
    if not report.challenge_sha256:
        return _refuse(
            "challenge_unknown", BlockedReason.ARTIFACT_MALFORMED,
            f"the run recorded no digest for the challenge module it compiled, so "
            f"there is nothing to compare {measured} against. A challenge "
            "comparison that cannot name the bytes it compared proves nothing "
            "about whether the challenge was altered.",
        )
    if report.challenge_sha256 != measured:
        return _refuse(
            "challenge_altered", BlockedReason.SOURCE_CHANGED,
            f"the challenge module measured {measured} and the run read "
            f"{report.challenge_sha256}. The proof was checked against a different "
            "statement than the one on disk now, so it is not a result.",
        )

    elaborations = [
        step for step in report.steps
        if step.get("name", "").startswith(("build:", "recheck:"))
    ]
    initial_builds = [step for step in elaborations if step.get("name") == "build:1"]
    rechecks = [step for step in elaborations if step.get("name") == "recheck:2"]
    if not initial_builds:
        return _refuse(
            "report_malformed", BlockedReason.ARTIFACT_MALFORMED,
            "the report records no elaboration, so there is no kernel check to read",
        )

    errored = [
        step for step in elaborations
        if step.get("exit_code") != 0
        or any(m["severity"] == "error" for m in step.get("messages", ()))
    ]
    if errored:
        detail = _first_error(errored)
        return _refuse(
            "incomplete_proof", BlockedReason.FORMAL_OBLIGATION,
            f"the module did not elaborate, so nothing was proved: {detail}. A "
            "failed elaboration is a check that could not answer, not a check that "
            "answered no.",
        )
    for step in elaborations:
        sorry = [m for m in step.get("messages", ()) if m.get("kind") in UNSOLVED_KINDS]
        if sorry:
            return _refuse(
                "incomplete_proof", BlockedReason.FORMAL_OBLIGATION,
                f"{len(sorry)} declaration(s) in the module were left unproved and "
                f"Lean reported {sorry[0]['kind']!r}. A module with an unsolved goal "
                "elaborates and then says nothing about the statement.",
            )

    if (len(initial_builds) != 1 or len(rechecks) != 1
            or not initial_builds[0].get("olean_digest")
            or initial_builds[0].get("olean_digest") != rechecks[0].get("olean_digest")):
        return _refuse(
            "recheck_diverged", BlockedReason.INTERNAL_ERROR,
            "the reviewed profile requires a fresh second elaboration of the "
            "same bytes, and the two did not produce the same module. A second "
            "check that cannot reproduce the first is not a recheck.",
        )

    audit = _audit_step(report)
    if audit is None:
        return _refuse(
            "report_malformed", BlockedReason.ARTIFACT_MALFORMED,
            "the report records no axiom audit, so nothing here is a theorem "
            "result rather than a compiled module",
        )
    audit_errors = [m for m in audit.get("messages", ()) if m["severity"] == "error"]
    if audit_errors:
        missing = sorted(_unresolved(audit, check))
        return _refuse(
            "theorem_absent", BlockedReason.SCENARIO_UNKNOWN,
            f"the axiom audit did not resolve "
            f"{len(missing) or 'a'} required declaration(s): "
            f"{', '.join(missing) if missing else audit_errors[0]['data']}. A "
            "theorem the kernel could not name is not a theorem that holds.",
        )
    unparsed_audit = [m for m in audit.get("messages", ()) if m["severity"] == "unparsed"]
    if unparsed_audit:
        return _refuse(
            "report_malformed", BlockedReason.ARTIFACT_MALFORMED,
            f"the axiom audit emitted unparsed Lean output: {unparsed_audit[0]['data'][:200]}",
        )
    if audit.get("exit_code") != 0:
        return _refuse(
            "audit_failed", BlockedReason.INTERNAL_ERROR,
            f"the axiom audit exited {audit.get('exit_code')}, so its output is not a valid audit",
        )

    records = _audit_records(audit, check.challenge.module)
    permitted = frozenset(check.permitted_axioms)
    logical_trust = logical_trust_from_report(report, check)
    observations: list[tuple[TheoremObligation, tuple[str, ...]]] = []
    for obligation in check.theorems:
        axioms = records.get(obligation.theorem)
        if axioms is None:
            return _refuse(
                "axioms_unreported", BlockedReason.FORMAL_OBLIGATION,
                f"`#print axioms` did not report dependencies for {obligation.module}.{obligation.theorem}; "
                "the theorem's assumptions are unknown.",
            )
        if SORRY_AXIOM in axioms:
            return _refuse(
                "proof_incomplete", BlockedReason.FORMAL_OBLIGATION,
                f"{obligation.module}.{obligation.theorem} depends on {SORRY_AXIOM}; "
                "the declaration compiled, but its theorem is not established.",
            )
        unapproved = sorted(axioms - permitted)
        if unapproved:
            return _refuse(
                "axioms_unapproved", BlockedReason.FORMAL_OBLIGATION,
                f"{obligation.module}.{obligation.theorem} depends on unapproved "
                f"axiom(s) {', '.join(unapproved)}; the proof is outside the "
                "accepted axiom policy.",
            )
        observations.append((obligation, tuple(sorted(axioms))))

    return AdapterResult(tuple(observations), (), logical_trust=logical_trust)


def _lean_version(text: str) -> str | None:
    """Lean's numeric version from its `--version` text."""
    match = re.search(r"\bversion\s+([0-9]+\.[0-9]+\.[0-9]+)\b", text)
    return match.group(1) if match else None


def _digest(path: Path) -> str:
    """sha256 of the file with CRLF folded to LF, so a line-ending change does not read as an
    altered challenge.
    """
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _first_error(steps: list[dict]) -> str:
    for step in steps:
        for message in step.get("messages", ()):
            if message["severity"] == "error":
                lines = message["data"].strip().splitlines()
                if lines:
                    return lines[0]
    return f"exit {steps[0].get('exit_code')}"


def _audit_step(report: LeanRun) -> dict | None:
    return next((s for s in report.steps if s.get("name") == "audit"), None)


def _unresolved(audit: dict, check: LeanCheck) -> tuple[str, ...]:
    """Required declarations the axiom audit failed to resolve."""
    resolved = _audit_records(audit, check.challenge.module)
    return tuple(
        t.theorem for t in check.theorems
        if t.theorem not in resolved
    )


def _audit_records(audit: dict, module: str) -> dict[str, frozenset[str]]:
    """Each `#print axioms` result keyed by short theorem name.

    Lean quotes the fully qualified declaration name, and reports axioms relative to the audit's
    `namespace <module>`, so both are stripped of the module prefix to match the obligation and
    the policy.
    """
    prefix = f"{module}."
    found: dict[str, frozenset[str]] = {}
    for message in audit.get("messages", ()):
        data = message["data"].strip()
        if "depends on axioms: [" in data:
            name, _, tail = data.partition("depends on axioms: [")
            axioms = frozenset(
                part.strip().removeprefix(prefix)
                for part in tail.rstrip("]").split(",") if part.strip()
            )
        elif "does not depend on any axioms" in data:
            name = data.split("does not depend on any axioms", 1)[0]
            axioms = frozenset()
        else:
            continue
        key = name.strip().strip("'\"").removeprefix(prefix)
        if key:
            found[key] = axioms
    return found


def _read(raw: bytes) -> LeanRun | Blocked:
    """Decode and shape-check the runner's report, refusing each unusable form."""
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return _refuse(
            "report_malformed", BlockedReason.ARTIFACT_MALFORMED,
            f"the report is not UTF-8 JSON: {exc}",
        )
    if not isinstance(document, dict):
        return _refuse(
            "report_malformed", BlockedReason.ARTIFACT_MALFORMED,
            f"the report is a {type(document).__name__}, not an object",
        )
    if document.get("tool") != "lean":
        return _refuse(
            "report_malformed", BlockedReason.ARTIFACT_MALFORMED,
            f"the report names tool {document.get('tool')!r}, not 'lean'",
        )
    version = document.get("version")
    if not isinstance(version, int) or isinstance(version, bool):
        return _refuse(
            "report_version", BlockedReason.ARTIFACT_MALFORMED,
            f"the report declares version {version!r}, which is not a version number",
        )
    if version != REPORT_VERSION:
        return _refuse(
            "report_version", BlockedReason.ARTIFACT_MALFORMED,
            f"the report is version {version}; this vkit reads version "
            f"{REPORT_VERSION} only",
        )
    if document.get("complete") is not True:
        return _refuse(
            "report_truncated", BlockedReason.ARTIFACT_MALFORMED,
            f"the runner did not finish: {document.get('failure', 'no reason given')}",
        )
    steps = document.get("steps")
    if not isinstance(steps, list) or not all(isinstance(s, dict) for s in steps):
        return _refuse(
            "report_malformed", BlockedReason.ARTIFACT_MALFORMED,
            "the report's steps member is not a list of objects",
        )
    for step in steps:
        name = step.get("name")
        code = step.get("exit_code")
        messages = step.get("messages")
        if (not isinstance(name, str) or not name
                or not isinstance(code, int) or isinstance(code, bool)
                or not isinstance(messages, list)
                or not all(
                    isinstance(message, dict)
                    and isinstance(message.get("severity"), str)
                    and isinstance(message.get("kind"), str)
                    and isinstance(message.get("data"), str)
                    for message in messages
                )):
            return _refuse(
                "report_malformed", BlockedReason.ARTIFACT_MALFORMED,
                "a step is missing its name, integer exit code, or readable messages",
            )
    step_names = [step["name"] for step in steps]
    if "build:1" not in step_names or step_names.count("audit") != 1:
        return _refuse(
            "report_malformed", BlockedReason.ARTIFACT_MALFORMED,
            "the report must contain its initial elaboration and exactly one axiom audit",
        )
    theorems = document.get("theorems")
    if (not isinstance(theorems, list)
            or not all(isinstance(name, str) and name for name in theorems)):
        return _refuse(
            "report_malformed", BlockedReason.ARTIFACT_MALFORMED,
            "the report's theorems member is not a list of names",
        )
    source = document.get("source")
    profile = document.get("profile")
    if not isinstance(source, str) or not source or not isinstance(profile, str):
        return _refuse(
            "report_malformed", BlockedReason.ARTIFACT_MALFORMED,
            "the report's source path or profile is missing",
        )
    return LeanRun(
        str(document.get("module", "")),
        source,
        profile,
        str(document.get("tool_version", "")),
        str(document.get("source_sha256", "")),
        tuple(theorems),
        tuple(steps),
    )


__all__ = [
    "DEFAULT_PROFILE",
    "REPORT_VERSION",
    "RUNNER_PATH",
    "SORRY_AXIOM",
    "AdapterResult",
    "argv_for",
    "interpret",
]
