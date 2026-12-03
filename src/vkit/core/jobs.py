"""Durable local jobs. CLI, MCP, and CI share this process-independent service."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from vkit.core.evidence import backend_identity, validate_record
from vkit.formal.policy import FormalComponent
from vkit.core.inputs import Snapshot, canonical_digest
from vkit.rust.kani_toolchain import KaniToolchain
from vkit.core.manifest import Manifest
from vkit.runtime.nowindow import hidden_window
from vkit.core.outcome import Blocked, BlockedReason
from vkit.runtime.paths import Project, open_project
from vkit.change.requests import GitCommit, PackageVerificationRequest
from vkit.core.runner import _child_env, execute, prepare, prepare_change, prepare_formal, prepare_retry
from vkit.core.store import Store, new_run_id, now, read_json, write_json
from vkit.core.trace import emit_trace


def _failed_submission(store: Store, run_id: str, outcome: Blocked) -> None:
    try:
        with store.hold(run_id):
            record = read_json(store.run_dir(run_id) / "record.json")
            if record is not None and record["state"] == "queued":
                record.update(state="done", ended_at=now(), outcome=outcome.to_json())
                store.save(record)
                emit_trace("job_failed_submission", run_id=run_id, reason=outcome.reason.value)
    except RuntimeError:
        # A live worker owns publication; a failed competing launcher cannot overwrite it.
        return


def _launch(
    project: Project | None, store: Store, record: dict[str, Any],
    *, asset_environment: dict[str, str] | None = None,
) -> dict[str, Any]:
    if record["state"] != "queued":
        return record
    run_id = record["run_id"]
    if record.get("subject", {}).get("kind") == "formal_goal" and "authority" not in record:
        project = None
    options = hidden_window()
    if os.name == "nt":
        options["creationflags"] |= (
            subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        )
    else:
        options["start_new_session"] = True
    try:
        with (store.run_dir(run_id) / "worker.log").open("ab") as log:
            command = [
                sys.executable,
                "-m",
                "vkit.core.jobs",
                "--store-root",
                str(store.root),
                "--run",
                run_id,
            ]
            if project is not None:
                command.extend(("--project", str(project.root)))
            worker = subprocess.Popen(
                command,
                cwd=project.root if project else store.root,
                env={**_child_env(), **(asset_environment or {})},
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                close_fds=True,
                **options,
            )
            write_json(store.run_dir(run_id) / "worker.json", {
                "pid": worker.pid, **({"assets": asset_environment} if asset_environment else {}),
            })
    except OSError as exc:
        # Submission failure is durable and visible; it never publishes passing evidence.
        _failed_submission(
            store, run_id, Blocked(BlockedReason.LAUNCH_FAILED, str(exc))
        )
        record = store.record(run_id)
    return record


def submit(
    project: Project, manifest: Manifest, check_id: str, *, store: Store | None = None
) -> dict[str, Any]:
    store = store or Store.of(project)
    record = _launch(project, store, prepare(project, manifest, check_id, store=store))
    emit_trace("job_submit", check_id=check_id, run_id=record["run_id"], state=record["state"])
    return record


def submit_formal(
    project: Project,
    request: PackageVerificationRequest,
    component: FormalComponent,
    checker_sha256: str,
    *,
    store: Store | None = None,
) -> dict[str, Any]:
    store = store or Store.of(project)
    return _launch(
        project,
        store,
        prepare_formal(project, request, component, checker_sha256, store=store),
    )


def retry(project: Project | None, run_id: str, *, store: Store) -> dict[str, Any]:
    previous = store.record(run_id)
    if previous is None or previous["state"] in ("queued", "running"):
        raise ValueError("retry requires a finished or interrupted attempt")
    worker = read_json(store.run_dir(run_id) / "worker.json")
    record = _launch(project, store, prepare_retry(run_id, store=store),
                     asset_environment=worker.get("assets") if isinstance(worker, dict) else None)
    emit_trace("job_retry", from_run_id=run_id, run_id=record["run_id"], state=record["state"])
    return record


def submit_change(
    project: Project, raw_request: object, *, trusted_target_oid: str,
    requested_method: str = "auto", kani_toolchain: KaniToolchain | None = None,
    store: Store | None = None,
) -> dict[str, Any]:
    store = store or Store.of(project)
    record = prepare_change(
        project, raw_request, trusted_target_oid=trusted_target_oid,
        requested_method=requested_method, kani_toolchain=kani_toolchain, store=store,
    )
    return _launch(project, store, record)


def wait(
    store: Store, run_id: str, timeout_seconds: float | None = None
) -> dict[str, Any]:
    if timeout_seconds is not None and timeout_seconds < 0:
        raise ValueError("timeout_seconds must be nonnegative")
    deadline = None if timeout_seconds is None else time.monotonic() + timeout_seconds
    while True:
        record = store.record(run_id)
        if record is None:
            raise ValueError(f"no run {run_id!r}")
        pending = record["state"] in ("queued", "running") or (
            record["state"] == "done" and store.is_alive(run_id)
        )
        if not pending or (deadline is not None and time.monotonic() >= deadline):
            return record
        time.sleep(0.05)


def replay(
    project: Project, manifest: Manifest, bundle: Path, *, store: Store | None = None,
    restore_assets: bool = False,
) -> dict[str, Any]:
    """Recheck evidence with the current accepted checker, never commands from a bundle."""
    store = store or Store.of(project)
    bundle = bundle.resolve()
    source = read_json(bundle / "record.json")
    if (
        not isinstance(source, dict)
        or source.get("state") != "done"
        or not validate_record(source, bundle)
    ):
        raise ValueError("bundle is incomplete or its evidence digests do not match")
    if source.get("schema_version") != 2:
        raise ValueError("historical evidence is available for inspection, not replay")
    if source.get("authority") is not None:
        raise ValueError("target-policy evidence requires a fresh trusted-host gate; it cannot grant local authority")
    if source["subject"]["kind"] == "change_certification":
        raise ValueError("shadow change evidence requires a fresh request with a host-selected target; local attempts can be retried")
    if source["subject"]["kind"] == "formal_goal":
        from vkit.formal.verus import resolve_execution
        from vkit.core.inputs import capture_git_commit, capture_working_tree
        from vkit.core.job import validate_job

        job = validate_job(read_json(bundle / "job.json"))
        component = manifest.require_component(source["subject"]["id"])
        if component.to_json() != job["component"]:
            raise ValueError("bundle formal policy differs from the current component")
        request = PackageVerificationRequest.from_json(job["request"])
        captured = (capture_git_commit(project, request.candidate.oid)
                    if isinstance(request.candidate, GitCommit) else capture_working_tree(project))
        if captured.digest != job["source"]["digest"]:
            raise ValueError("bundle source differs from independently captured candidate files")
        asset_environment = None
        asset_dir = None
        if restore_assets:
            from vkit.core.replay_assets import restore

            approval = store.approved().get(component.digest, {})
            if not component.is_accepted(approval, job["checker_sha256"]):
                raise ValueError("portable replay requires the currently accepted formal checker")
            asset_dir = store.root / "replay-assets" / new_run_id()
            asset_environment = restore(
                bundle, asset_dir, record=source,
                accepted_checker_sha256=approval["checker_sha256"],
            )
        try:
            identity = resolve_execution(component, {**os.environ, **asset_environment}) if asset_environment else resolve_execution(component)
            if canonical_digest(identity["semantic"]) != job["checker_sha256"]:
                raise ValueError("bundle checker differs from the current verifier")
            record = prepare_formal(project, request, component, job["checker_sha256"], store=store)
            if record["job_id"] != job["job_id"]:
                _failed_submission(store, record["run_id"], Blocked(
                    BlockedReason.SOURCE_CHANGED, "candidate changed while preparing formal evidence replay"))
                raise ValueError("candidate changed while preparing formal evidence replay")
            record["replayed_from"] = {"run_id": source["run_id"], "receipt": source["receipt"]["sha256"]}
            store.save(record)
        except BaseException:
            if asset_dir is not None:
                shutil.rmtree(asset_dir, ignore_errors=True)
            raise
        return _launch(project, store, record, asset_environment=asset_environment)
    if restore_assets:
        raise ValueError("portable replay assets are supported only for formal component jobs")
    check = manifest.require(source["check_id"])
    if (
        manifest.digest(check.id) != source["check_digest"]
        or Snapshot(project).inputs(check.inputs).digest != source["inputs"]["digest"]
        or backend_identity(check) != source["backend"]
    ):
        raise ValueError(
            "bundle does not match the current specification, inputs, and checker identity"
        )
    if check.kind.value not in ("external", "lean", "tlc"):
        raise ValueError("evidence replay requires an external, Lean, or TLC checker")
    record = prepare(
        project,
        manifest,
        check.id,
        store=store,
        replay_source=bundle,
        replay_receipt=source["receipt"]["sha256"],
    )
    return _launch(project, store, record)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project")
    parser.add_argument("--store-root")
    parser.add_argument("--run", required=True)
    args = parser.parse_args()
    store = None
    try:
        if args.store_root:
            store = Store(Path(args.store_root))
        elif args.project:
            store = Store.of(open_project(args.project))
        else:
            raise ValueError("worker requires --store-root or --project")
        job = read_json(store.run_dir(args.run) / "job.json")
        project = (
            open_project(args.project)
            if args.project and (job["subject"]["kind"] != "formal_goal" or "authority" in job)
            else None
        )
        execute(project, args.run, store=store)
    except Exception as exc:
        if store is not None:
            _failed_submission(
                store,
                args.run,
                Blocked(BlockedReason.INTERNAL_ERROR, f"{type(exc).__name__}: {exc}"),
            )
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
