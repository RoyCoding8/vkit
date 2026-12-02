from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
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
        hidden_window,
        resolve_java,
        resolve_tlc_jar,
        sha256_file,
        tlc_version,
    )
except ImportError:
    from _tlc_env import (  # type: ignore[no-redef]
        ROOT,
        hidden_window,
        resolve_java,
        resolve_tlc_jar,
        sha256_file,
        tlc_version,
    )

MODEL_DIR = ROOT / "formal" / "models" / "coordination"
DEFAULT_OUTPUT = ROOT / "tmp" / "limb-coordination"

TLC_SUITES: dict[str, dict[str, Any]] = {
    "store_runner_lifecycle": {
        "model": MODEL_DIR / "StoreRunnerLifecycle.tla",
        "cases": {
            "clean": ("StoreRunnerLifecycle.cfg", None),
            "mutant_start_cancelled": (
                "StoreRunnerLifecycle.mutant-start-cancelled.cfg",
                "CancelledQueuedNeverStarts",
            ),
            "mutant_orphan_container": (
                "StoreRunnerLifecycle.mutant-orphan-container.cfg",
                "CrashLeavesNoOrphanContainer",
            ),
            "mutant_stale_gate": (
                "StoreRunnerLifecycle.mutant-stale-gate.cfg",
                "SourceDriftInvalidatesFreshPass",
            ),
            "mutant_blocking_probe": (
                "StoreRunnerLifecycle.mutant-blocking-probe.cfg",
                "NonBlockingLivenessProbe",
            ),
        },
    },
    "agent_stop_hook_protocol": {
        "model": MODEL_DIR / "AgentStopHookProtocol.tla",
        "cases": {
            "clean": ("AgentStopHookProtocol.cfg", None),
            "mutant_allow_stale_stop": (
                "AgentStopHookProtocol.mutant-allow-stale-stop.cfg",
                "StopBlockedOnStaleOrBlockedUnlessBypass",
            ),
            "mutant_unlogged_bypass": (
                "AgentStopHookProtocol.mutant-unlogged-bypass.cfg",
                "BypassAlwaysRecordedInTelemetry",
            ),
            "mutant_shared_base": (
                "AgentStopHookProtocol.mutant-shared-base.cfg",
                "ConcurrentSessionDoesNotCorruptBase",
            ),
            "mutant_stale_run_releases": (
                "AgentStopHookProtocol.mutant-stale-run-releases.cfg",
                "EditAfterRunStartCannotReleaseStop",
            ),
        },
    },
}


def _run_tlc_case(
    suite_name: str,
    model: Path,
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
    case_dir = output / f"{suite_name}-{case_name}"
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
            str(model),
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
            f"{suite_name}/{case_name}: TLC exit={done.returncode}, "
            f"expected={expected_violation!r}, violations={violations!r}\n{transcript[-3000:]}"
        )
    states_match = re.search(r"([0-9,]+) distinct states found", transcript)
    return {
        "suite": suite_name,
        "case": case_name,
        "config": cfg_name,
        "expected_counterexample": expected_violation,
        "observed_counterexamples": violations,
        "result": "counterexample" if expected_violation else "invariants_hold",
        "distinct_states": int(states_match.group(1).replace(",", "")) if states_match else None,
        "elapsed_seconds": elapsed,
        "tlc_exit_code": done.returncode,
    }


def _fixture_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        [str(ROOT / "src"), *filter(None, env.get("PYTHONPATH", "").split(os.pathsep))]
    )
    env["VKIT_ALLOW_YES"] = "1"
    return env


def _run_cmd(argv: list[str], cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    done = subprocess.run(
        argv,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        **hidden_window(),
    )
    if done.returncode != 0:
        raise RuntimeError(
            f"command failed ({done.returncode}): {argv!r}\nstdout:\n{done.stdout}\nstderr:\n{done.stderr}"
        )
    return done


def _init_fixture_repo(directory: Path, env: dict[str, str], *, slow_barrier: bool) -> Path:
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
        json.dumps({"schema_version": 3, "description": "Coordination replay fixture.", "checks": [check]}, indent=2)
        + "\n",
        encoding="utf-8",
    )
    _run_cmd(["git", "init", "-q"], directory, env)
    _run_cmd(
        ["git", "-c", "user.name=VKit Coord", "-c", "user.email=coord@vkit.invalid", "add", "."],
        directory,
        env,
    )
    _run_cmd(
        ["git", "-c", "user.name=VKit Coord", "-c", "user.email=coord@vkit.invalid", "commit", "-qm", "init"],
        directory,
        env,
    )
    return directory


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


def _kill_worker(store: Any, run_id: str, env: dict[str, str]) -> None:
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
            env=env,
            timeout=15,
            **hidden_window(),
        )
    else:
        os.killpg(pid, signal.SIGKILL)
    deadline = time.monotonic() + 10.0
    while _process_alive(pid) and time.monotonic() < deadline:
        time.sleep(0.02)


def _gate_verdict(project: Any, manifest: Any, store: Any) -> dict[str, Any]:
    from vkit.core.inputs import Snapshot
    from vkit.core.state import approved_inventory, check_states, gate

    snap = Snapshot(project)
    states = check_states(manifest, store, snap)
    return gate(states, obligations=approved_inventory(store.approved()))


def replay_store_runner_lifecycle(work_dir: Path) -> dict[str, Any]:
    from vkit.core import jobs
    from vkit.core.manifest import parse_manifest
    from vkit.core.store import Store
    from vkit.runtime.paths import open_project

    env = _fixture_env()
    repo = _init_fixture_repo(work_dir / "store-runner-repo", env, slow_barrier=True)
    project = open_project(repo)
    manifest = parse_manifest(project)
    store = Store.of(project)

    unapproved_gate = _gate_verdict(project, manifest, store)
    if unapproved_gate["verdict"] != "REJECTED":
        raise RuntimeError(f"unapproved gate must be REJECTED, got {unapproved_gate!r}")

    _run_cmd([sys.executable, "-m", "vkit.cli", "accept", "--yes", "--project", str(repo), "--json"], repo, env)

    first = jobs.submit(project, manifest, "app-check", store=store)
    _wait_for_file(store.run_dir(first["run_id"]) / "started")
    (store.run_dir(first["run_id"]) / "release").touch()
    passed = jobs.wait(store, first["run_id"], 30)
    if passed["state"] != "done" or (passed.get("outcome") or {}).get("result") != "PASS":
        raise RuntimeError(f"first run did not PASS: {passed!r}")

    ready_gate = _gate_verdict(project, manifest, store)
    if ready_gate["verdict"] != "READY":
        raise RuntimeError(f"gate after fresh PASS must be READY, got {ready_gate!r}")

    (repo / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    drifted_gate = _gate_verdict(project, manifest, store)
    if drifted_gate["verdict"] != "BLOCKED":
        raise RuntimeError(f"gate after source drift must be BLOCKED, got {drifted_gate!r}")

    crashed_run = jobs.submit(project, manifest, "app-check", store=store)
    _wait_for_file(store.run_dir(crashed_run["run_id"]) / "started")
    probe_started = time.monotonic()
    probed = store.record(crashed_run["run_id"])
    probe_elapsed = time.monotonic() - probe_started
    if probed is None or probed["state"] != "running" or probe_elapsed > 5.0:
        raise RuntimeError(f"non-blocking liveness probe failed: {probed!r} ({probe_elapsed:.3f}s)")

    _kill_worker(store, crashed_run["run_id"], env)
    interrupted = _wait_state(store, crashed_run["run_id"], "interrupted")
    if interrupted.get("outcome") is not None:
        raise RuntimeError(f"interrupted run must have no outcome: {interrupted!r}")

    retried = jobs.retry(project, crashed_run["run_id"], store=store)
    _wait_for_file(store.run_dir(retried["run_id"]) / "started")
    (store.run_dir(retried["run_id"]) / "release").touch()
    retried_done = jobs.wait(store, retried["run_id"], 30)
    if retried_done["state"] != "done" or (retried_done.get("outcome") or {}).get("result") != "PASS":
        raise RuntimeError(f"retried run did not PASS: {retried_done!r}")

    final_gate = _gate_verdict(project, manifest, store)
    if final_gate["verdict"] != "READY":
        raise RuntimeError(f"gate after retry PASS must be READY, got {final_gate!r}")

    return {
        "result": "PASS",
        "unapproved_verdict": unapproved_gate["verdict"],
        "fresh_pass_verdict": ready_gate["verdict"],
        "post_drift_verdict": drifted_gate["verdict"],
        "probe_elapsed_seconds": round(probe_elapsed, 4),
        "crashed_state": interrupted["state"],
        "post_retry_verdict": final_gate["verdict"],
    }


def _load_hook_module() -> Any:
    hook_path = ROOT / "plugin" / "scripts" / "vkit_hook.py"
    spec = importlib.util.spec_from_file_location("vkit_hook_conformance", hook_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load hook script from {hook_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def replay_agent_stop_hook_protocol(work_dir: Path) -> dict[str, Any]:
    from vkit.core import jobs
    from vkit.core.manifest import parse_manifest
    from vkit.core.store import Store
    from vkit.runtime.paths import open_project

    env = _fixture_env()
    hook = _load_hook_module()
    repo = _init_fixture_repo(work_dir / "session-repo", env, slow_barrier=True)
    _run_cmd([sys.executable, "-m", "vkit.cli", "accept", "--yes", "--project", str(repo), "--json"], repo, env)

    head_1 = _run_cmd(["git", "rev-parse", "HEAD"], repo, env).stdout.strip()
    start_1 = hook.handle("SessionStart", {"session_id": "session-1"}, str(repo))
    if "hookSpecificOutput" not in start_1:
        raise RuntimeError(f"SessionStart for session-1 failed: {start_1!r}")

    (repo / "app.py").write_text("VALUE = 10\n", encoding="utf-8")
    _run_cmd(
        ["git", "-c", "user.name=VKit Coord", "-c", "user.email=coord@vkit.invalid", "add", "app.py"],
        repo,
        env,
    )
    _run_cmd(
        ["git", "-c", "user.name=VKit Coord", "-c", "user.email=coord@vkit.invalid", "commit", "-qm", "second"],
        repo,
        env,
    )
    head_2 = _run_cmd(["git", "rev-parse", "HEAD"], repo, env).stdout.strip()
    start_2 = hook.handle("SessionStart", {"session_id": "session-2"}, str(repo))
    if "hookSpecificOutput" not in start_2:
        raise RuntimeError(f"SessionStart for session-2 failed: {start_2!r}")

    base_file_1 = hook._session_base_path(str(repo), {"session_id": "session-1"})
    base_file_2 = hook._session_base_path(str(repo), {"session_id": "session-2"})
    base_1 = base_file_1.read_text(encoding="utf-8").splitlines()[1]
    base_2 = base_file_2.read_text(encoding="utf-8").splitlines()[1]
    if base_1 != head_1 or base_2 != head_2 or base_1 == base_2:
        raise RuntimeError(
            f"concurrent session bases corrupted: s1={base_1}/{head_1}, s2={base_2}/{head_2}"
        )

    stop_blocked = hook.handle("Stop", {"session_id": "session-1"}, str(repo))
    subagent_blocked = hook.handle("SubagentStop", {"session_id": "session-1"}, str(repo))
    if stop_blocked.get("decision") != "block" or subagent_blocked.get("decision") != "block":
        raise RuntimeError(f"Stop/SubagentStop did not block missing check: {stop_blocked!r}, {subagent_blocked!r}")

    bypass_reply = hook.handle("Stop", {"session_id": "session-1", "stop_hook_active": True}, str(repo))
    if bypass_reply.get("decision") == "block":
        raise RuntimeError(f"stop_hook_active bypass was unexpectedly blocked: {bypass_reply!r}")
    telemetry_path = open_project(repo).git_common_dir / "vkit" / "telemetry.jsonl"
    telemetry_events = [
        json.loads(line)["event"]
        for line in telemetry_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if "stop_hook_bypass" not in telemetry_events:
        raise RuntimeError(f"bypass was not recorded in telemetry: {telemetry_events!r}")

    project = open_project(repo)
    manifest = parse_manifest(project)
    store = Store.of(project)

    clean_run = jobs.submit(project, manifest, "app-check", store=store)
    _wait_for_file(store.run_dir(clean_run["run_id"]) / "started")
    (store.run_dir(clean_run["run_id"]) / "release").touch()
    clean_done = jobs.wait(store, clean_run["run_id"], 30)
    if (clean_done.get("outcome") or {}).get("result") != "PASS":
        raise RuntimeError(f"clean run did not PASS: {clean_done!r}")
    stop_released = hook.handle("Stop", {"session_id": "session-2"}, str(repo))
    if stop_released != {}:
        raise RuntimeError(f"Stop was not released on fresh PASS: {stop_released!r}")

    (repo / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    raced_run = jobs.submit(project, manifest, "app-check", store=store)
    _wait_for_file(store.run_dir(raced_run["run_id"]) / "started")
    (repo / "app.py").write_text("VALUE = 3\n", encoding="utf-8")
    (store.run_dir(raced_run["run_id"]) / "release").touch()
    raced_done = jobs.wait(store, raced_run["run_id"], 30)
    if (raced_done.get("outcome") or {}).get("result") == "PASS":
        raise RuntimeError(f"edit during run unexpectedly produced PASS: {raced_done!r}")
    stop_after_edit = hook.handle("Stop", {"session_id": "session-2"}, str(repo))
    if stop_after_edit.get("decision") != "block":
        raise RuntimeError(f"edit after run start released Stop: {stop_after_edit!r}")

    return {
        "result": "PASS",
        "session_bases_isolated": True,
        "stop_blocked_on_missing": stop_blocked.get("decision") == "block",
        "subagent_blocked_on_missing": subagent_blocked.get("decision") == "block",
        "bypass_logged": "stop_hook_bypass" in telemetry_events,
        "stop_released_on_fresh_pass": stop_released == {},
        "edit_during_run_outcome": (raced_done.get("outcome") or {}).get("result"),
        "stop_blocked_after_edit_during_run": stop_after_edit.get("decision") == "block",
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify TLA+ cross-limb coordination models and Python trace-replay conformance."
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

    tlc_results: list[dict[str, Any]] = []
    for suite_name, suite in TLC_SUITES.items():
        model = suite["model"]
        for case_name, (cfg_name, expected) in suite["cases"].items():
            tlc_results.append(
                _run_tlc_case(suite_name, model, case_name, cfg_name, expected, run_root / "tlc", java, jar)
            )

    conformance = {
        "store_runner_lifecycle": replay_store_runner_lifecycle(run_root / "replay-store"),
        "agent_stop_hook_protocol": replay_agent_stop_hook_protocol(run_root / "replay-hook"),
    }

    report = {
        "schema_version": 1,
        "result": "PASS",
        "toolchain": {"tool": "tlc", "version": version, "jar_sha256": sha256_file(jar)},
        "tlc_cases": tlc_results,
        "conformance": conformance,
    }
    report_path = run_root / "limb-coordination-report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary = {
        "result": "PASS",
        "tlc_cases": len(tlc_results),
        "clean_models": sum(item["expected_counterexample"] is None for item in tlc_results),
        "mutants_caught": sum(item["expected_counterexample"] is not None for item in tlc_results),
        "conformance_replays": {name: value["result"] for name, value in conformance.items()},
        "report": str(report_path),
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError, KeyError) as exc:
        print(f"limb coordination check failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
