from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

try:
    from formal.checks._tlc_env import (
        ROOT,
        ToolchainUnavailable,
        hidden_window,
        resolve_java,
        resolve_tlc_jar,
        sha256_file,
        tlc_version,
    )
except ImportError:
    from _tlc_env import (  # type: ignore[no-redef]
        ROOT,
        ToolchainUnavailable,
        hidden_window,
        resolve_java,
        resolve_tlc_jar,
        sha256_file,
        tlc_version,
    )

MODEL_DIR = ROOT / "formal" / "models"
PROTOCOL_MODEL = MODEL_DIR / "VKitProtocol.tla"
TRACE_MODEL = MODEL_DIR / "TraceVKit.tla"
DEFAULT_OUTPUT = ROOT / "tmp" / "protocol-trace"

PROTOCOL_CASES: dict[str, tuple[str, str | None]] = {
    "clean": ("VKitProtocol.cfg", None),
    "mutant_start_cancelled": (
        "VKitProtocol.mutant-start-cancelled.cfg",
        "CancelledQueuedNeverStarts",
    ),
    "mutant_orphan_container": (
        "VKitProtocol.mutant-orphan-container.cfg",
        "CrashLeavesNoOrphanContainer",
    ),
    "mutant_stale_gate": (
        "VKitProtocol.mutant-stale-gate.cfg",
        "SourceDriftInvalidatesFreshPass",
    ),
    "mutant_allow_stale_stop": (
        "VKitProtocol.mutant-allow-stale-stop.cfg",
        "StopBlockedUnlessReadyOrBypass",
    ),
}

TRACE_INVARIANTS = (
    "TypeOK",
    "CancelledQueuedNeverStarts",
    "SourceDriftInvalidatesFreshPass",
    "CrashLeavesNoOrphanContainer",
    "GateNeverReadyWithStaleOrUnapproved",
    "StopBlockedUnlessReadyOrBypass",
    "BypassAlwaysRecordedInTelemetry",
)


def run_protocol_tlc_case(
    case_name: str,
    cfg_name: str,
    expected_violation: str | None,
    output: Path,
    java: Path,
    jar: Path,
) -> dict[str, Any]:
    config = MODEL_DIR / cfg_name
    if not config.is_file():
        raise RuntimeError(f"missing TLC configuration: {config}")
    case_dir = output / f"protocol-{case_name}"
    states_dir = case_dir / "states"
    traces_dir = case_dir / "traces"
    states_dir.mkdir(parents=True, exist_ok=True)
    traces_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    done = subprocess.run(
        [
            str(java),
            "-XX:+UseParallelGC",
            "-cp",
            str(jar),
            "tlc2.TLC",
            "-workers",
            "1",
            "-cleanup",
            "-config",
            str(config),
            "-metadir",
            str(states_dir),
            "-teSpecOutDir",
            str(traces_dir),
            str(PROTOCOL_MODEL),
        ],
        cwd=case_dir,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        **hidden_window(),
    )
    elapsed = round(time.monotonic() - started, 3)
    transcript = done.stdout + ("\n--- stderr ---\n" + done.stderr if done.stderr else "")
    (case_dir / "tlc.txt").write_text(transcript, encoding="utf-8")
    violations = re.findall(r"Invariant ([A-Za-z][A-Za-z0-9_]*) is violated", transcript)
    if expected_violation is None:
        passed = done.returncode == 0 and not violations and "No error has been found" in transcript
    else:
        passed = done.returncode == 12 and expected_violation in violations
    if not passed:
        raise RuntimeError(
            f"protocol/{case_name}: TLC exit={done.returncode}, "
            f"expected={expected_violation!r}, violations={violations!r}\n{transcript[-3000:]}"
        )
    states_match = re.search(r"([0-9,]+) distinct states found", transcript)
    return {
        "case": case_name,
        "config": cfg_name,
        "expected_counterexample": expected_violation,
        "observed_counterexamples": violations,
        "result": "counterexample" if expected_violation else "invariants_hold",
        "distinct_states": int(states_match.group(1).replace(",", "")) if states_match else None,
        "elapsed_seconds": elapsed,
        "tlc_exit_code": done.returncode,
    }


def run_protocol_tlc_suite(output: Path, java: Path, jar: Path) -> list[dict[str, Any]]:
    return [
        run_protocol_tlc_case(case_name, cfg_name, expected, output, java, jar)
        for case_name, (cfg_name, expected) in PROTOCOL_CASES.items()
    ]


def _tla_str(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _tla_bool(value: bool) -> str:
    return "TRUE" if value else "FALSE"


def ndjson_to_trace_events(ndjson_path: Path) -> tuple[list[dict[str, Any]], int, int]:
    run_slots: dict[str, int] = {}
    run_states: dict[int, str] = {}
    events: list[dict[str, Any]] = []
    source_rev = 1
    lock_held = False

    def slot_for(run_id: str) -> int:
        if run_id not in run_slots:
            run_slots[run_id] = len(run_slots) + 1
        return run_slots[run_id]

    for raw_line in ndjson_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        item = json.loads(line)
        kind = item.get("event")
        if kind == "store_approve":
            events.append({"action": "ClientAccept"})
        elif kind == "source_edit":
            source_rev += 1
            events.append({"action": "ClientEditSource"})
        elif kind == "store_save":
            run_id = item.get("run_id")
            if not isinstance(run_id, str):
                continue
            slot = slot_for(run_id)
            state = item.get("state")
            outcome = item.get("outcome")
            prev = run_states.get(slot, "absent")
            if state == "queued" and prev == "absent":
                run_states[slot] = "queued"
                events.append({"action": "ClientSubmit", "run": slot})
            elif state == "running" and prev == "queued":
                run_states[slot] = "running"
                events.append({"action": "WorkerStart", "run": slot})
            elif state == "done":
                res = outcome if outcome in {"PASS", "FAIL", "BLOCKED"} else "BLOCKED"
                if prev in {"absent", "queued"} and res == "BLOCKED":
                    run_states[slot] = "done"
                    events.append({"action": "WorkerFastBlock", "run": slot})
                elif prev == "running":
                    run_states[slot] = "done"
                    events.append({"action": "WorkerComplete", "run": slot, "res": res})
        elif kind == "cancel_request":
            run_id = item.get("run_id")
            if isinstance(run_id, str) and run_id in run_slots:
                slot = run_slots[run_id]
                if run_states.get(slot) in {"queued", "running"}:
                    events.append({"action": "ClientCancel", "run": slot})
        elif kind == "lock_acquire":
            if not lock_held:
                lock_held = True
                events.append({"action": "StoreAcquireLock"})
        elif kind == "lock_release":
            if lock_held:
                lock_held = False
                events.append({"action": "StoreReleaseLock"})
        elif kind == "worker_crash_recovered":
            run_id = item.get("run_id")
            if isinstance(run_id, str) and run_id in run_slots:
                slot = run_slots[run_id]
                if run_states.get(slot) == "running":
                    events.append({"action": "WorkerCrash", "run": slot})
                    events.append({"action": "WorkerCleanupCrash", "run": slot})
                    run_states[slot] = "interrupted"
                if lock_held:
                    lock_held = False
                    events.append({"action": "StoreReleaseLock"})
        elif kind == "hook_session_start":
            events.append({"action": "HookSessionStart"})
        elif kind == "hook_stop":
            events.append({
                "action": "HookStop",
                "bypass": bool(item.get("bypass", False)),
                "decision": str(item.get("decision", "block")),
                "verdict": str(item.get("verdict", "BLOCKED")),
            })
        elif kind == "gate_check":
            events.append({
                "action": "GateObserve",
                "verdict": str(item.get("verdict", "BLOCKED")),
            })
    return events, max(len(run_slots), 1), max(source_rev, 1)


def _render_trace_data(events: list[dict[str, Any]], max_run: int, max_rev: int) -> str:
    rows: list[str] = []
    for ev in events:
        row = (
            f"  [action |-> {_tla_str(ev['action'])}, "
            f"run |-> {int(ev.get('run', 0))}, "
            f"res |-> {_tla_str(str(ev.get('res', 'none')))}, "
            f"bypass |-> {_tla_bool(bool(ev.get('bypass', False)))}, "
            f"decision |-> {_tla_str(str(ev.get('decision', 'none')))}, "
            f"verdict |-> {_tla_str(str(ev.get('verdict', 'BLOCKED')))}]"
        )
        rows.append(row)
    body = ",\n".join(rows)
    return (
        "---- MODULE TraceData ----\n"
        "EXTENDS Naturals, Sequences\n"
        f"MaxRun == {max_run}\n"
        f"MaxRev == {max_rev}\n"
        "Trace == <<\n"
        f"{body}\n"
        ">>\n"
        "====\n"
    )


def validate_ndjson_trace(
    ndjson_path: Path,
    work_dir: Path,
    java: Path,
    jar: Path,
    *,
    expect_valid: bool = True,
) -> dict[str, Any]:
    events, max_run, max_rev = ndjson_to_trace_events(ndjson_path)
    if not events:
        raise RuntimeError(f"empty NDJSON trace: {ndjson_path}")
    work_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(TRACE_MODEL, work_dir / "TraceVKit.tla")
    (work_dir / "TraceData.tla").write_text(
        _render_trace_data(events, max_run, max_rev), encoding="utf-8"
    )
    cfg_lines = ["SPECIFICATION TraceSpec", *(f"INVARIANT {inv}" for inv in TRACE_INVARIANTS)]
    cfg_path = work_dir / "TraceVKit.cfg"
    cfg_path.write_text("\n".join(cfg_lines) + "\n", encoding="utf-8")
    states_dir = work_dir / "states"
    states_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    done = subprocess.run(
        [
            str(java),
            "-XX:+UseParallelGC",
            "-cp",
            str(jar),
            "tlc2.TLC",
            "-workers",
            "1",
            "-cleanup",
            "-config",
            str(cfg_path),
            "-metadir",
            str(states_dir),
            str(work_dir / "TraceVKit.tla"),
        ],
        cwd=work_dir,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        **hidden_window(),
    )
    elapsed = round(time.monotonic() - started, 3)
    transcript = done.stdout + ("\n--- stderr ---\n" + done.stderr if done.stderr else "")
    (work_dir / "tlc.txt").write_text(transcript, encoding="utf-8")
    accepted = done.returncode == 0 and "No error has been found" in transcript
    if expect_valid and not accepted:
        raise RuntimeError(
            f"TraceVKit rejected valid trace ({len(events)} steps, rc={done.returncode}):\n"
            f"{transcript[-2500:]}"
        )
    if not expect_valid and accepted:
        raise RuntimeError(
            f"TraceVKit unexpectedly accepted mutated trace ({len(events)} steps):\n"
            f"{transcript[-2500:]}"
        )
    reason = "accepted"
    if not accepted:
        if "Deadlock reached" in transcript:
            reason = "deadlock_rejected"
        elif "Invariant" in transcript:
            reason = "invariant_violated"
        else:
            reason = f"tlc_exit_{done.returncode}"
    return {
        "accepted": accepted,
        "expected_valid": expect_valid,
        "steps": len(events),
        "tlc_exit_code": done.returncode,
        "elapsed_seconds": elapsed,
        "reason": reason,
    }


def mutate_trace_ndjson(source_ndjson: Path, target_ndjson: Path) -> Path:
    lines = [
        json.loads(line)
        for line in source_ndjson.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    mutated = False
    for entry in lines:
        if entry.get("event") == "hook_stop" and entry.get("decision") == "block":
            entry["decision"] = "allow"
            entry["bypass"] = False
            mutated = True
            break
    if not mutated:
        lines.append({
            "event": "hook_stop",
            "hook": "Stop",
            "decision": "allow",
            "verdict": "BLOCKED",
            "bypass": False,
            "ts": round(time.time(), 6),
        })
    target_ndjson.write_text(
        "\n".join(json.dumps(item, sort_keys=True) for item in lines) + "\n",
        encoding="utf-8",
    )
    return target_ndjson


def load_hook_module() -> Any:
    hook_path = ROOT / "plugin" / "scripts" / "vkit_hook.py"
    spec = importlib.util.spec_from_file_location("vkit_hook_trace", hook_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load hook script from {hook_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_git(argv: list[str], cwd: Path) -> None:
    done = subprocess.run(
        argv,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        **hidden_window(),
    )
    if done.returncode != 0:
        raise RuntimeError(f"git failed ({done.returncode}): {argv!r}\n{done.stderr}")


def init_trace_fixture_repo(directory: Path, *, slow_barrier: bool = False) -> Path:
    directory.mkdir(parents=True, exist_ok=False)
    (directory / "verification").mkdir()
    (directory / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    if slow_barrier:
        checker_code = (
            "import json, sys, time\n"
            "from pathlib import Path\n"
            "output = Path(sys.argv[1])\n"
            "root = output.parent\n"
            "(root / 'started').touch()\n"
            "while not (root / 'release').exists():\n"
            "    time.sleep(0.01)\n"
            "output.write_text(json.dumps({'schema_version': 1, 'scenarios': "
            "[{'id': 'ok', 'result': 'PASS', 'observation': 'ok'}]}), encoding='utf-8')\n"
        )
    else:
        checker_code = (
            "import json, sys\n"
            "from pathlib import Path\n"
            "output = Path(sys.argv[1])\n"
            "output.write_text(json.dumps({'schema_version': 1, 'scenarios': "
            "[{'id': 'ok', 'result': 'PASS', 'observation': 'ok'}]}), encoding='utf-8')\n"
        )
    (directory / "check_app.py").write_text(checker_code, encoding="utf-8")
    check = {
        "id": "app-check",
        "kind": "scenario",
        "cwd": ".",
        "timeout_seconds": 60,
        "artifact": "result.json",
        "command": ["{{python}}", "check_app.py", "{{run_dir}}/result.json"],
        "required_scenarios": ["ok"],
        "inputs": ["app.py", "check_app.py"],
        "subject": {"paths": ["app.py"], "digest": None},
        "claim_id": "app-check",
    }
    (directory / "verification" / "manifest.json").write_text(
        json.dumps({"schema_version": 3, "description": "Protocol trace fixture.", "checks": [check]}, indent=2)
        + "\n",
        encoding="utf-8",
    )
    _run_git(["git", "init", "-q"], directory)
    _run_git(["git", "-c", "user.name=VKit Trace", "-c", "user.email=trace@vkit.invalid", "add", "."], directory)
    _run_git(["git", "-c", "user.name=VKit Trace", "-c", "user.email=trace@vkit.invalid", "commit", "-qm", "init"], directory)
    return directory


def approve_check(manifest: Any, store: Any, check_id: str) -> None:
    from vkit.core.evidence import backend_identity
    from vkit.core.inputs import canonical_digest
    from vkit.core.state import evaluator, evaluator_digests
    from vkit.core.store import now

    check = manifest.require(check_id)
    digest = manifest.digest(check_id)
    files = evaluator_digests(check)
    record: dict[str, Any] = {
        "kind": "check_definition",
        "check_id": check_id,
        "accepted_at": now(),
        "backend": backend_identity(check),
    }
    if files:
        store.retain_evaluator(check_id, evaluator(check))
        record["oracle"] = {
            "files": files,
            "digest": canonical_digest(files),
            "external": False,
        }
    store.approve({
        digest: record,
        "__inventory__": {
            "kind": "obligation_inventory",
            "checks": {check_id: digest},
            "formal_required": {},
            "accepted_at": now(),
        },
    })


def gate_verdict(project: Any, manifest: Any, store: Any) -> str:
    from vkit.core.inputs import Snapshot
    from vkit.core.state import approved_inventory, check_states, gate

    states = check_states(manifest, store, Snapshot(project))
    return gate(states, obligations=approved_inventory(store.approved()))["verdict"]


def _wait_for_file(path: Path, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file():
            return
        time.sleep(0.02)
    raise RuntimeError(f"timed out waiting for {path}")


def _wait_state(store: Any, run_id: str, expected: str, timeout: float = 20.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    latest = None
    while time.monotonic() < deadline:
        latest = store.record(run_id)
        if latest and latest["state"] == expected:
            return latest
        time.sleep(0.02)
    raise RuntimeError(f"run {run_id} did not reach state {expected!r}: {latest!r}")


def _kill_worker(store: Any, run_id: str) -> None:
    from vkit.core.store import _process_alive, read_json

    worker = read_json(store.run_dir(run_id) / "worker.json")
    if not worker or not isinstance(worker.get("pid"), int):
        raise RuntimeError(f"run {run_id} has no worker pid")
    pid = worker["pid"]
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
            **hidden_window(),
        )
    else:
        os.killpg(pid, signal.SIGKILL)
    deadline = time.monotonic() + 10.0
    while _process_alive(pid) and time.monotonic() < deadline:
        time.sleep(0.02)


def record_lifecycle_and_hook_trace(work_dir: Path) -> Path:
    from vkit.core import jobs
    from vkit.core.manifest import parse_manifest
    from vkit.core.store import Store
    from vkit.core.trace import emit_trace
    from vkit.runtime.paths import open_project

    trace_path = work_dir / "runtime-trace.ndjson"
    prev_env = os.environ.get("VKIT_TRACE_LOG")
    os.environ["VKIT_TRACE_LOG"] = str(trace_path)
    try:
        repo = init_trace_fixture_repo(work_dir / "repo", slow_barrier=True)
        hook = load_hook_module()
        project = open_project(repo)
        manifest = parse_manifest(project)
        store = Store.of(project)

        hook.handle("SessionStart", {"session_id": "trace-s1"}, str(repo))
        emit_trace("gate_check", verdict=gate_verdict(project, manifest, store))

        blocked_stop = hook.handle("Stop", {"session_id": "trace-s1"}, str(repo))
        if blocked_stop.get("decision") != "block":
            raise RuntimeError(f"expected Stop block on unapproved gate: {blocked_stop!r}")
        bypass_stop = hook.handle("Stop", {"session_id": "trace-s1", "stop_hook_active": True}, str(repo))
        if bypass_stop.get("decision") == "block":
            raise RuntimeError(f"expected Stop bypass allow: {bypass_stop!r}")

        approve_check(manifest, store, "app-check")
        emit_trace("gate_check", verdict=gate_verdict(project, manifest, store))

        first = jobs.submit(project, manifest, "app-check", store=store)
        _wait_for_file(store.run_dir(first["run_id"]) / "started")
        (store.run_dir(first["run_id"]) / "release").touch()
        passed = jobs.wait(store, first["run_id"], 30)
        if passed["state"] != "done" or (passed.get("outcome") or {}).get("result") != "PASS":
            raise RuntimeError(f"first run did not PASS: {passed!r}")
        emit_trace("gate_check", verdict=gate_verdict(project, manifest, store))

        ready_stop = hook.handle("Stop", {"session_id": "trace-s1"}, str(repo))
        if ready_stop != {}:
            raise RuntimeError(f"expected Stop release on READY gate: {ready_stop!r}")

        (repo / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
        emit_trace("source_edit", rev=2)
        emit_trace("gate_check", verdict=gate_verdict(project, manifest, store))

        drifted_stop = hook.handle("SubagentStop", {"session_id": "trace-s1"}, str(repo))
        if drifted_stop.get("decision") != "block":
            raise RuntimeError(f"expected SubagentStop block after source drift: {drifted_stop!r}")

        crashed = jobs.submit(project, manifest, "app-check", store=store)
        _wait_for_file(store.run_dir(crashed["run_id"]) / "started")
        _kill_worker(store, crashed["run_id"])
        _wait_state(store, crashed["run_id"], "interrupted")
        emit_trace("worker_crash_recovered", run_id=crashed["run_id"])

        retried = jobs.retry(project, crashed["run_id"], store=store)
        _wait_for_file(store.run_dir(retried["run_id"]) / "started")
        (store.run_dir(retried["run_id"]) / "release").touch()
        retried_done = jobs.wait(store, retried["run_id"], 30)
        if retried_done["state"] != "done" or (retried_done.get("outcome") or {}).get("result") != "PASS":
            raise RuntimeError(f"retried run did not PASS: {retried_done!r}")
        emit_trace("gate_check", verdict=gate_verdict(project, manifest, store))
        final_stop = hook.handle("Stop", {"session_id": "trace-s1"}, str(repo))
        if final_stop != {}:
            raise RuntimeError(f"expected final Stop release on READY gate: {final_stop!r}")
    finally:
        if prev_env is None:
            os.environ.pop("VKIT_TRACE_LOG", None)
        else:
            os.environ["VKIT_TRACE_LOG"] = prev_env
    return trace_path


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify VKitProtocol.tla (clean + 4 mutants) and NDJSON runtime trace validation via TraceVKit.tla."
    )
    parser.add_argument("--java", type=Path)
    parser.add_argument("--jar", type=Path)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    java = resolve_java(args.java)
    jar = resolve_tlc_jar(args.jar)
    version = tlc_version(java, jar)

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    run_root = Path(tempfile.mkdtemp(prefix="run-", dir=output))

    tlc_results = run_protocol_tlc_suite(run_root / "tlc", java, jar)
    trace_path = record_lifecycle_and_hook_trace(run_root / "runtime")
    clean_trace = validate_ndjson_trace(trace_path, run_root / "trace-clean", java, jar, expect_valid=True)
    mutated_path = mutate_trace_ndjson(trace_path, run_root / "runtime" / "mutated-trace.ndjson")
    mutated_trace = validate_ndjson_trace(mutated_path, run_root / "trace-mutated", java, jar, expect_valid=False)

    report = {
        "schema_version": 2,
        "result": "PASS",
        "toolchain": {"tool": "tlc", "version": version, "jar_sha256": sha256_file(jar)},
        "tlc_cases": tlc_results,
        "trace_validation": {
            "clean_trace": clean_trace,
            "mutated_trace": mutated_trace,
        },
    }
    report_path = run_root / "protocol-trace-report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary = {
        "result": "PASS",
        "tlc_cases": len(tlc_results),
        "clean_models": sum(item["expected_counterexample"] is None for item in tlc_results),
        "mutants_caught": sum(item["expected_counterexample"] is not None for item in tlc_results),
        "clean_trace_accepted": clean_trace["accepted"],
        "clean_trace_steps": clean_trace["steps"],
        "mutated_trace_rejected": not mutated_trace["accepted"],
        "mutated_trace_reason": mutated_trace["reason"],
        "report": str(report_path),
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ToolchainUnavailable, OSError, RuntimeError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        print(f"protocol trace check failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
