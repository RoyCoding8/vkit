"""Run one registered check and record what it established."""

from __future__ import annotations

import os
import hashlib
import json
import platform
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from vkit.runtime import proc
from vkit.core.budgets import evaluate
from vkit.core.evidence import backend_identity, deps_receipt, deps_recorder_source, evaluator_closure, is_link, pin_evaluators, policy_identity, seal, sha256
from vkit.formal.policy import FormalComponent
from vkit.core.inputs import (
    CapturedSource,
    InputSet,
    Snapshot,
    canonical_digest,
    capture_git_commit,
    capture_working_tree,
    file_digest,
    load_capture,
    matches,
)
from vkit.core.job import ChangeCertification, FormalGoal, RegisteredCheck, seal_job, validate_job
from vkit.rust.kani_toolchain import KaniToolchain
from vkit.core.manifest import Manifest, parse_check_definition
from vkit.core.outcome import Blocked, BlockedReason, Failed, Outcome, Passed
from vkit.runtime.paths import Project, ProjectError
from vkit.change.requests import GitCommit, PackageVerificationRequest, WorkingTree
from vkit.core.store import Store, new_run_id, now, read_json, write_json
from vkit.verifiers import dispatch, static_adapter
from vkit.verifiers.dispatch import ScenarioReading
from vkit.verifiers.spec import CheckSpec, ExternalCheck

_VKIT_SRC = str(Path(__file__).resolve().parents[2])


def missing_prerequisite(check: CheckSpec) -> Blocked | None:
    for need in check.prerequisites:
        if shutil.which(need.executable) is None:
            return Blocked(
                BlockedReason.PREREQUISITE_MISSING,
                f"{need.name}: {need.executable!r} is not on PATH",
            )
    return None


def _child_env(extra: tuple[str, ...] = ()) -> dict[str, str]:
    previous = os.environ.get("PYTHONPATH")
    paths = dict.fromkeys(
        [*extra, _VKIT_SRC, *(previous.split(os.pathsep) if previous else [])]
    )
    return {**os.environ, "PYTHONPATH": os.pathsep.join(paths)}


def _read_deps_log(log_path: Path) -> list[dict[str, Any]] | None:
    if not log_path.is_file():
        return None
    entries: list[dict[str, Any]] = []
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict) and "e" in item:
            entries.append(item)
    return entries


def _pinned_intact(pin: dict[str, Any]) -> bool:
    path = Path(pin["path"])
    try:
        info = path.stat()
        return [info.st_dev, info.st_ino] == pin["inode"] and sha256(path) == pin["sha256"]
    except OSError:
        return False


def _derive(
    check: CheckSpec, exit: proc.Exit, artifact: Path, baseline: dict[str, Any] | None
) -> tuple[Outcome, Any]:
    if exit.launch_error is not None:
        return Blocked(BlockedReason.LAUNCH_FAILED, exit.launch_error), None
    if exit.cancelled:
        return Blocked(
            BlockedReason.CANCELLED, "stopped on request; descendants were stopped"
        ), None
    if exit.timed_out:
        return Blocked(
            BlockedReason.TIMEOUT,
            f"exceeded {check.timeout_seconds:g}s; descendants were stopped",
        ), None
    if not artifact.is_file() or is_link(artifact):
        return Blocked(
            BlockedReason.ARTIFACT_MISSING, f"{check.artifact_name} was not written"
        ), None
    reading = dispatch.interpret(check, artifact.read_bytes())
    outcome = dispatch.outcome_from_reading(reading, baseline)
    if isinstance(outcome, Blocked):
        return outcome, None
    if isinstance(outcome, Failed):
        return outcome, reading
    if exit.code not in (0, 1) or (
        check.kind.value in ("lean", "tlc") and exit.code != 0
    ):
        return Blocked(
            BlockedReason.ARTIFACT_MALFORMED,
            f"the check exited {exit.code} after writing an artifact, so the artifact is not trusted",
        ), None
    return outcome, reading


def _apply_budgets(
    check: CheckSpec, outcome: Outcome, reading: Any, baseline: dict[str, Any] | None
) -> tuple[Outcome, tuple[str, ...]]:
    if not isinstance(reading, ScenarioReading) or isinstance(outcome, Blocked):
        return outcome, ()
    results, unchecked = evaluate(
        getattr(check, "budgets", ()),
        reading.measurements,
        (baseline or {}).get("measurements"),
    )
    if not results:
        return outcome, unchecked
    scenarios = outcome.scenarios + results
    return (
        Failed(scenarios) if any(not r.passed for r in scenarios) else Passed(scenarios)
    ), unchecked


def _measurements(
    reading: Any, baseline: dict[str, Any] | None
) -> list[dict[str, Any]]:
    if not isinstance(reading, ScenarioReading):
        return []
    pinned = (baseline or {}).get("measurements", {})
    return [
        {**m.to_json(), "baseline": pinned.get(m.name)} for m in reading.measurements
    ]


def _findings(reading: Any) -> list[dict[str, Any]]:
    return (
        [f.to_json() for f in reading.findings]
        if isinstance(reading, static_adapter.StaticReading)
        else []
    )


def _obligations(reading: Any) -> dict[str, Any] | None:
    if reading is None or not hasattr(reading, "obligation_results"):
        return None
    satisfied, counterexamples = reading.obligation_results()
    return {"satisfied": list(satisfied), "counterexamples": list(counterexamples)}


def _external_logical_trust(
    check: ExternalCheck, metadata: dict[str, Any]
) -> dict[str, Any]:
    identity = metadata.get("identity") or {}
    backend = identity.get("backend") or {}
    checker = identity.get("checker") or {}
    checker_executable = checker.get("executable") or {}
    receipt = metadata.get("checker_receipt") or {}
    receipt_document = receipt.get("document") or {}
    independent_status = {"accepted": "checked", "rejected": "rejected", "unknown": "unknown"}.get(
        receipt_document.get("verdict"), "not_provided")
    pinned_dependencies = []
    for role, command in (("producer", backend), ("checker", checker)):
        if isinstance(command.get("executable"), dict):
            pinned_dependencies.append({"role": role, **command["executable"]})
        for dependency in command.get("dependencies", []):
            pinned_dependencies.append({"role": role, **dependency})
    pinned_dependencies.extend(identity.get("trusted_tool_dependencies", []))
    return {
        "schema_version": 1,
        "engine": {
            "name": Path((backend.get("executable") or {}).get("path", "external")).name,
            "version": None,
        },
        "scope": {
            "kind": "external_specification",
            "items": [{
                "model_scope": check.model_scope,
                "specification": metadata.get("specification"),
                "obligations": metadata.get("obligations", list(check.obligations)),
            }],
            "assumptions": {"status": "policy_bound", "items": list(check.assumptions)},
        },
        "dependencies": {
            "status": "policy_bound" if pinned_dependencies else "not_reported",
            "items": pinned_dependencies,
        },
        "axioms": {
            "status": "not_reported",
            "by_obligation": [
                {"obligation": str(name), "status": "not_reported", "items": []}
                for name in check.obligations
            ],
        },
        "independent_check": {
            "status": independent_status,
            "checker": ({
                "name": Path(checker_executable.get("path", "checker")).name,
                "version": None,
                "digest": checker_executable.get("sha256"),
            } if receipt_document else None),
            "certificate": None,
        },
    }


def _record_logical_trust(
    check: CheckSpec, reading: Any, metadata: dict[str, Any],
    run_dir: Path, record: dict[str, Any],
) -> None:
    reported = getattr(reading, "logical_trust", None)
    if isinstance(reported, dict):
        metadata["logical_trust"] = reported
    elif isinstance(check, ExternalCheck):
        metadata["logical_trust"] = _external_logical_trust(check, metadata)
    if check.kind.value == "lean":
        from vkit.verifiers import lean_adapter

        artifact = run_dir / check.artifact_name
        if not artifact.is_file() or is_link(artifact):
            return
        raw = artifact.read_bytes()
        if "logical_trust" not in metadata:
            trust = lean_adapter.reported_logical_trust(raw, check)
            if trust is not None:
                metadata["logical_trust"] = trust
        diagnostics = lean_adapter.source_diagnostics(
            raw, check, record["inputs"].get("files", []), snapshot_root=run_dir / "snapshot")
        if diagnostics:
            metadata["source_diagnostics"] = diagnostics


def prepare(
    project: Project,
    manifest: Manifest,
    check_id: str,
    *,
    store: Store,
    run_id: str | None = None,
    replay_source: Path | None = None,
    replay_receipt: str | None = None,
    source: CapturedSource | None = None,
    authority: dict[str, Any] | None = None,
    backend: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Persist an immutable job and a separate queued execution attempt."""
    check = manifest.require(check_id)
    if source is None:
        inputs = Snapshot(project).inputs(check.inputs)
        source = capture_working_tree(project, [name for name, _ in inputs.files])
    else:
        chosen = [f for f in source.files if not check.inputs or any(matches(f.path, p) for p in check.inputs)]
        inputs = InputSet(check.inputs, tuple((f.path, hashlib.sha256(f.content.replace(b"\r\n", b"\n")).hexdigest()) for f in chosen),
                          tuple(p for p in check.inputs if not any(matches(f.path, p) for f in source.files)))
    baseline = None if authority else store.baselines().get(check_id)
    backend = backend if backend is not None else backend_identity(check)
    job = seal_job(
        RegisteredCheck.resolve(
            manifest, check_id, baseline, backend, inputs.to_json(), source, authority
        ).payload()
    )
    record = _record_for_job(job, run_id or new_run_id())
    record.update(category=check.evidence_kind().value, description=check.description,
                  claim_id=check.claim_id, worktree=str(project.root))
    run_dir = store.run_dir(record["run_id"])
    run_dir.mkdir(parents=True, exist_ok=False)
    try:
        snapshot = run_dir / "snapshot"
        snapshot.mkdir()
        source.materialize(snapshot)
        if replay_source is not None:
            from vkit.core.evidence import validate_record

            retained = run_dir / "replay"
            source_record = read_json(replay_source / "record.json")
            if (
                source_record is None
                or source_record["receipt"]["sha256"] != replay_receipt
            ):
                raise ValueError("source receipt changed before replay capture")
            replay_root = replay_source.resolve()
            excluded = {"lock", "cancel", "worker.log", "worker.json", "replay"}

            def _ignore_root(directory: str, names: list[str]) -> set[str]:
                if Path(directory).resolve() == replay_root:
                    return excluded & set(names)
                return set()

            shutil.copytree(
                replay_source,
                retained,
                symlinks=True,
                ignore=_ignore_root,
            )
            if not validate_record(source_record, retained):
                raise ValueError("evidence changed while capturing replay bundle")
            record["replayed_from"] = {
                "run_id": source_record["run_id"],
                "receipt": source_record["receipt"]["sha256"],
            }
        write_json(run_dir / "job.json", job)
        store.save(record)
    except BaseException:
        shutil.rmtree(run_dir, ignore_errors=True)
        raise
    return record


def prepare_formal(
    project: Project,
    request: PackageVerificationRequest,
    component: FormalComponent,
    checker_sha256: str,
    *,
    store: Store,
    run_id: str | None = None,
    source: CapturedSource | None = None,
    authority: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if request.claim != component.claim:
        raise ValueError("verification request package claim differs from the formal component")
    if source is not None:
        if not isinstance(request.candidate, GitCommit) or source.commit != request.candidate.oid:
            raise ValueError("provided capture differs from the requested Git candidate")
    elif isinstance(request.candidate, GitCommit):
        source = capture_git_commit(project, request.candidate.oid)
    elif isinstance(request.candidate, WorkingTree):
        source = capture_working_tree(project)
    else:
        raise ValueError("unsupported formal candidate source")
    job = seal_job(FormalGoal(request, component, checker_sha256, source, authority).payload())
    if request.reuse and component.is_accepted(store.approved().get(component.digest, {}), checker_sha256):
        pointer = store.evidence_for("formal_goal", component.id, job["job_id"])
        if pointer is not None and pointer["result"] == "PASS":
            return store.record(pointer["run_id"])
    record = _record_for_job(job, run_id or new_run_id())
    record.update(category="source_verification", description=component.contract, claim_id=component.id)
    run_dir = store.run_dir(record["run_id"])
    run_dir.mkdir(parents=True, exist_ok=False)
    try:
        snapshot = run_dir / "snapshot"
        snapshot.mkdir()
        source.materialize(snapshot)
        write_json(run_dir / "job.json", job)
        store.save(record)
    except BaseException:
        shutil.rmtree(run_dir, ignore_errors=True)
        raise
    return record


def prepare_retry(
    source_run: str, *, store: Store, run_id: str | None = None
) -> dict[str, Any]:
    old_dir = store.run_dir(source_run)
    job = validate_job(read_json(old_dir / "job.json"))
    source = load_capture(job["source"], old_dir / "snapshot")
    run_id = run_id or new_run_id()
    run_dir = store.run_dir(run_id)
    run_dir.mkdir(parents=True, exist_ok=False)
    try:
        snapshot = run_dir / "snapshot"
        snapshot.mkdir()
        source.materialize(snapshot)
        if job["subject"]["kind"] == "change_certification":
            target = load_capture(job["target_source"], old_dir / "target-snapshot")
            target_root = run_dir / "target-snapshot"
            target_root.mkdir()
            target.materialize(target_root)
        if (old_dir / "replay").is_dir():
            shutil.copytree(old_dir / "replay", run_dir / "replay", symlinks=True)
        record = _record_for_job(job, run_id)
        old_record = store.record(source_run)
        if old_record:
            for name in ("category", "description", "claim_id", "worktree"):
                if name in old_record:
                    record[name] = old_record[name]
            if old_record.get("replayed_from"):
                record["replayed_from"] = old_record["replayed_from"]
        write_json(run_dir / "job.json", job)
        store.save(record)
    except BaseException:
        shutil.rmtree(run_dir, ignore_errors=True)
        raise
    return record


def _record_for_job(job: dict[str, Any], run_id: str) -> dict[str, Any]:
    subject = job["subject"]
    source = job["source"]
    registered = subject["kind"] == "registered_check"
    inputs = (
        job["inputs"]
        if registered
        else {
            "digest": source["digest"],
            "scope": f"whole tree ({len(source['files'])} files)",
            "declared": [],
            "files": [
                {"path": item["path"], "sha256": item["raw_sha256"]}
                for item in source["files"]
            ],
            "unmatched": [],
        }
    )
    record: dict[str, Any] = {
        "schema_version": 2,
        "job_id": job["job_id"],
        "key": job["job_id"],
        "subject": subject,
        "source": source,
        "run_id": run_id,
        "inputs": inputs,
        "state": "queued",
        "submitted_at": now(),
        "started_at": None,
        "ended_at": None,
        "outcome": None,
        "obligations": None,
        "measurements": [],
        "argv": None,
        "exit_code": None,
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
        },
    }
    if "authority" in job:
        record["authority"] = job["authority"]
    if subject["kind"] == "formal_goal":
        for name in ("policy_sha256", "package_sha256", "checker_sha256"):
            record[name] = job[name]
    elif registered:
        record.update(
            check_id=subject["id"],
            check_digest=job["check_digest"],
            backend=job["backend"],
            baseline=job["baseline"],
        )
    else:
        for name in ("target_source", "trusted_target_oid", "change_request",
                     "bound_request_sha256", "method_plan", "implementation"):
            record[name] = job[name]
        record.update(method="change_methods", category="change_certification", scope="shadow",
                      source_proof=False, approval_authority=False)
    return record


def prepare_change(
    project: Project, raw_request: object, *, trusted_target_oid: str,
    requested_method: str = "auto", kani_toolchain: KaniToolchain | None = None, store: Store,
) -> dict[str, Any]:
    from vkit.change.methods import select_change_methods
    from vkit.change.intent import _prepare_change_request

    bound, base, candidate = _prepare_change_request(
        project, raw_request, trusted_target_oid=trusted_target_oid,
    )
    methods = select_change_methods(
        bound, base, candidate, requested=requested_method, kani_toolchain=kani_toolchain,
    )
    job = seal_job(ChangeCertification(bound, base, candidate, methods, policy_identity()).payload())
    record = _record_for_job(job, new_run_id())
    record.update(description=bound.intent.requirement_statement, claim_id=bound.intent.digest)
    directory = store.run_dir(record["run_id"])
    directory.mkdir(parents=True, exist_ok=False)
    try:
        for name, source in (("snapshot", candidate), ("target-snapshot", base)):
            target = directory / name
            target.mkdir()
            source.materialize(target)
        write_json(directory / "job.json", job)
        store.save(record)
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return record


def execute(project: Project | None, run_id: str, *, store: Store) -> dict[str, Any]:
    """Claim one attempt. The OS lock prevents two workers from executing it."""
    run_dir = store.run_dir(run_id)
    with store.hold(run_id):
        record = store.record(run_id)
        if record is None:
            raise ValueError(f"unknown run: {run_id}")
        if record["state"] != "queued":
            return record
        job = validate_job(read_json(run_dir / "job.json"))
        if (
            job["job_id"] != record["job_id"]
            or job["subject"] != record["subject"]
            or job["source"] != record["source"]
            or _record_for_job(job, run_id)["inputs"] != record["inputs"]
            or job["job_id"] != record["key"]
            or job.get("authority") != record.get("authority")
        ):
            raise ValueError("persisted job does not match its queued run record")
        load_capture(job["source"], run_dir / "snapshot")
        if "authority" in job:
            from vkit.core.ci import validate_authority

            if project is None:
                raise ValueError("target-policy execution requires its trusted host Git repository")
            validate_authority(job, project)
        if record["subject"]["kind"] == "registered_check":
            if (job["check_digest"] != record["check_digest"]
                    or job["backend"] != record["backend"]
                    or job["baseline"] != record["baseline"]):
                raise ValueError("registered-check record does not match its persisted job")
            if project is None and "authority" not in job:
                raise ValueError(
                    "registered-check worker requires its live project for freshness"
                )
            snapshot_project = Project(run_dir / "snapshot", project.git_common_dir if project else store.root)
            check = parse_check_definition(job["definition"], snapshot_project)
            if check.id != record["subject"]["id"] or job[
                "check_digest"
            ] != canonical_digest(job["definition"]):
                raise ValueError(
                    "registered-check definition does not match its persisted identity"
                )
        elif record["subject"]["kind"] == "formal_goal":
            if any(job[name] != record[name] for name in (
                "policy_sha256", "package_sha256", "checker_sha256"
            )):
                raise ValueError("formal record does not match its persisted job")
            check = None
        else:
            from vkit.change.methods import ChangeMethodPlan
            from vkit.change.intent import _bind_captured_change_request

            if project is None:
                raise ValueError("change certification requires its trusted host Git repository")
            for name in ("target_source", "trusted_target_oid", "change_request",
                         "bound_request_sha256", "method_plan", "implementation"):
                if job[name] != record.get(name):
                    raise ValueError("change record does not match its persisted job")
            if job["implementation"] != policy_identity():
                raise ValueError("change method implementation differs from its queued identity")
            base = load_capture(job["target_source"], run_dir / "target-snapshot")
            candidate = load_capture(job["source"], run_dir / "snapshot")
            bound = _bind_captured_change_request(
                project, job["change_request"], base, candidate,
                trusted_target_oid=job["trusted_target_oid"],
            )
            if bound.digest != job["bound_request_sha256"]:
                raise ValueError("retained change differs from its queued bound request")
            methods = ChangeMethodPlan.from_json(job["method_plan"])
            check = None
        record.update(state="running", started_at=now(), worker_pid=os.getpid())
        store.save(record)
        metadata: dict[str, Any] = {}
        try:
            if record["subject"]["kind"] == "change_certification":
                from vkit.change.service import run_change_methods

                report = run_change_methods(
                    bound, base, candidate, methods, output_dir=run_dir / "change-output",
                    should_cancel=lambda: store.cancel_requested(run_id),
                )
                if report["status"] in {"observed_violation", "proof_rejected"}:
                    outcome = Failed(())
                elif report["status"] in {"observed_conformance", "model_verified"}:
                    outcome = Passed(())
                else:
                    reason = BlockedReason.CANCELLED if report["stopped"] == "cancelled" else BlockedReason.FORMAL_OBLIGATION
                    outcome = Blocked(reason, f"shadow change result: {report['status']}")
                metadata = {"change_certification": report, "source_proof": False,
                            "approval_authority": False}
                reading, exit, unchecked = None, None, ()
            elif check is None:
                outcome, metadata = _execute_formal(job, run_id, run_dir, store)
                reading, exit, unchecked = None, None, ()
            else:
                check.cwd.mkdir(parents=True, exist_ok=True)
                outcome, reading, exit, metadata = _execute(
                    project, check, store, record, job
                )
                outcome, unchecked = _apply_budgets(
                    check, outcome, reading, record["baseline"]
                )
                if "authority" in job and unchecked:
                    outcome = Blocked(BlockedReason.INPUT_MISSING,
                                      "target policy budgets lack a trusted baseline: " + ", ".join(unchecked))
        except Exception as exc:
            outcome = Blocked(
                BlockedReason.INTERNAL_ERROR, f"{type(exc).__name__}: {exc}"
            )
            reading, exit, unchecked = None, None, ()
        record.update(
            {
                "state": "done",
                "ended_at": now(),
                "outcome": outcome.to_json(),
                "measurements": _measurements(reading, record.get("baseline")),
                "unchecked_budgets": list(unchecked),
                "findings": _findings(reading),
                "obligations": metadata.get("obligations", _obligations(reading)),
                "verification": metadata,
                "exit_code": None if exit is None else exit.code,
                "argv": None
                if exit is None or check is None
                else metadata["argv"] if "authority" in job else list(
                    dispatch.argv_for(
                        check, run_dir, None, input_digest=record["inputs"]["digest"]
                    )
                ),
            }
        )
        seal(record, run_dir, check)
        delegated = metadata.get("change_certification", {}).get("delegated_claim", {})
        if delegated.get("status") == "accepted":
            from vkit.core.evidence import validate_record

            if not validate_record(record, run_dir):
                raise ValueError("delegated claim acceptance failed final receipt validation")
        store.publish(record)
    return record


def _execute_formal(
    job: dict[str, Any], run_id: str, run_dir: Path, store: Store
) -> tuple[Outcome, dict[str, Any]]:
    request = PackageVerificationRequest.from_json(job["request"])
    component = FormalComponent.from_json(job["component"])
    if (
        request.claim != component.claim
        or component.digest != job["policy_sha256"]
        or component.package.sha256 != job["package_sha256"]
    ):
        return Blocked(
            BlockedReason.NOT_APPROVED, "formal job policy or checker identity changed"
        ), {}
    if isinstance(request.candidate, GitCommit):
        if (
            job["source"]["kind"] != "git_commit"
            or job["source"]["commit"] != request.candidate.oid
        ):
            return Blocked(
                BlockedReason.SOURCE_CHANGED,
                "captured Git commit differs from the request",
            ), {}
    elif job["source"]["kind"] != "working_tree":
        return Blocked(
            BlockedReason.SOURCE_CHANGED,
            "captured source kind differs from the request",
        ), {}
    if component.entry not in {item["path"] for item in job["source"]["files"]}:
        return Blocked(
            BlockedReason.INPUT_MISSING,
            f"formal entry file is missing: {component.entry}",
        ), {}
    approval = store.approved().get(component.digest, {})
    if "authority" not in job and not component.is_accepted(approval, job["checker_sha256"]):
        return Blocked(
            BlockedReason.NOT_APPROVED,
            "formal policy, package, and checker are not accepted",
        ), {}
    if store.cancel_requested(run_id):
        return Blocked(BlockedReason.CANCELLED, "stopped on request"), {}
    from vkit.formal.ledger import verify_package
    from vkit.formal.verus import execute_formal

    try:
        verify_package(component)
    except (OSError, ValueError) as exc:
        return Blocked(BlockedReason.NOT_APPROVED, str(exc)), {}
    return execute_formal(
        component,
        run_dir / "snapshot",
        run_dir,
        job["checker_sha256"],
        lambda: store.cancel_requested(run_id),
    )


def _external_job(job: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "job_id": job["job_id"],
        "run_id": record["run_id"],
        "check_id": job["subject"]["id"],
        "check_digest": job["check_digest"],
        "entry": job["definition"],
        "backend": job["backend"],
        "inputs": job["inputs"],
    }


def run_check(
    project: Project,
    manifest: Manifest,
    check_id: str,
    *,
    store: Store | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    """Synchronous library entry point using the same job and receipt contract."""
    store = store or Store.of(project)
    record = prepare(project, manifest, check_id, store=store, run_id=run_id)
    return execute(project, record["run_id"], store=store)


def _execute(
    project: Project | None,
    check: CheckSpec,
    store: Store,
    record: dict[str, Any],
    resolved_job: dict[str, Any],
) -> tuple[Outcome, Any, proc.Exit | None, dict[str, Any]]:
    run_id, digest = record["run_id"], record["check_digest"]
    if store.cancel_requested(run_id):
        return Blocked(BlockedReason.CANCELLED, "stopped on request"), None, None, {}
    if "authority" in resolved_job:
        from vkit.core.ci import execute_empirical

        if record["inputs"]["unmatched"]:
            return Blocked(BlockedReason.INPUT_MISSING, "target policy inputs are missing"), None, None, {}
        return execute_empirical(check, store, record, resolved_job)
    from vkit.core.state import oracle_matches

    approved = store.approved()
    approval = approved.get(digest, {})
    if (
        approval.get("kind") != "check_definition"
        or approval.get("backend") != record["backend"]
        or not oracle_matches(approved, check, digest)
    ):
        return (
            Blocked(
                BlockedReason.NOT_APPROVED,
                "this check, its checker identity or its evaluator content have not been accepted; run `vkit accept`",
            ),
            None,
            None,
            {},
        )
    if backend_identity(check) != record["backend"]:
        return (
            Blocked(
                BlockedReason.NOT_APPROVED, "checker identity changed after submission"
            ),
            None,
            None,
            {},
        )
    if record["inputs"]["unmatched"]:
        return (
            Blocked(
                BlockedReason.INPUT_MISSING,
                "declared inputs match no file: "
                + ", ".join(record["inputs"]["unmatched"]),
            ),
            None,
            None,
            {},
        )
    blocked = missing_prerequisite(check)
    if blocked is not None:
        return blocked, None, None, {}
    run_dir = store.run_dir(run_id)
    metadata = {}
    if check.kind.value == "external":
        from vkit.verifiers import external

        execution_job = _external_job(resolved_job, record)
        if (run_dir / "replay").is_dir():
            outcome, metadata = external.replay(
                check,
                run_dir / "replay",
                run_dir,
                execution_job,
                lambda: store.cancel_requested(run_id),
            )
        else:
            outcome, metadata = external.execute(
                check, run_dir, execution_job, lambda: store.cancel_requested(run_id)
            )
        reading, exit = None, None
    else:
        pinned = pin_evaluators(check)
        if {name: pin["sha256"] for name, pin in pinned.items()} != approval.get("oracle", {}).get("files"):
            return (
                Blocked(
                    BlockedReason.NOT_APPROVED,
                    "evaluator bytes changed between the acceptance check and execution; run `vkit accept` again",
                ),
                None,
                None,
                {},
            )
        closure = evaluator_closure(check)
        with tempfile.TemporaryDirectory(prefix="vkit-deps-") as recorder:
            root = Path(recorder)
            (root / "sitecustomize.py").write_text(deps_recorder_source(), encoding="utf-8")
            log_path = root / "deps-log.jsonl"
            env = _child_env((str(root),))
            env["VKIT_DEPS_LOG"] = str(log_path)
            exit = proc.run(
                dispatch.argv_for(
                    check, run_dir, None, input_digest=record["inputs"]["digest"]
                ),
                cwd=check.cwd,
                env=env,
                stdout_path=run_dir / "stdout.log",
                stderr_path=run_dir / "stderr.log",
                timeout_seconds=check.timeout_seconds,
                should_cancel=lambda: store.cancel_requested(run_id),
            )
            log = _read_deps_log(log_path)
        opened = {entry["p"] for entry in log or () if entry["e"] in ("read", "enumerate")}
        snapshot_root = run_dir / "snapshot"
        unused = tuple(
            item["path"] for item in record["inputs"]["files"]
            if str((snapshot_root / item["path"]).resolve()).replace(os.sep, "/") not in opened
        )
        drift = [name for name, pin in pinned.items() if not _pinned_intact(pin)]
        write_json(
            run_dir / "deps.json",
            deps_receipt(log=log, pinned=pinned, closure=closure, declared=unused, drift=drift),
        )
        if drift:
            return (
                Blocked(
                    BlockedReason.NOT_APPROVED,
                    "evaluator bytes changed during execution: " + ", ".join(drift),
                ),
                None,
                exit,
                {},
            )
        outcome, reading = _derive(
            check, exit, run_dir / check.artifact_name, record["baseline"]
        )
    _record_logical_trust(check, reading, metadata, run_dir, record)
    try:
        after = Snapshot(project).inputs(check.inputs)
        current_source = capture_working_tree(
            project, [item["path"] for item in record["source"]["files"]]
        )
    except ProjectError as exc:
        return (
            Blocked(
                BlockedReason.SOURCE_CHANGED,
                f"inputs changed while the check ran: {exc}",
            ),
            None,
            exit,
            {},
        )
    changed = [
        item["path"]
        for item in record["inputs"]["files"]
        if not (run_dir / "snapshot" / item["path"]).is_file()
        or file_digest(run_dir / "snapshot" / item["path"]) != item["sha256"]
    ]
    if (
        after.digest != record["inputs"]["digest"]
        or current_source.digest != record["source"]["digest"]
        or changed
    ):
        before_map = {item["path"]: item["sha256"] for item in record["inputs"]["files"]}
        after_map = dict(after.files)
        live_changed = sorted(
            path for path in set(before_map) | set(after_map)
            if before_map.get(path) != after_map.get(path)
        )
        names = changed or live_changed
        detail = (
            "inputs changed while the check ran: " + ", ".join(names[:10])
            if names
            else "inputs changed while the check ran"
        )
        return (
            Blocked(BlockedReason.SOURCE_CHANGED, detail),
            None,
            exit,
            {},
        )
    if backend_identity(check) != record["backend"]:
        return (
            Blocked(
                BlockedReason.NOT_APPROVED, "checker identity changed during execution"
            ),
            None,
            exit,
            {},
        )
    return outcome, reading, exit, metadata
