from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Any

from vkit.runtime.nowindow import hidden_window

ROOT = Path(__file__).resolve().parents[1]
NO_WINDOW = hidden_window()


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.email=t@vkit", "-c", "user.name=t", "-c", "core.autocrlf=false", *args],
                   cwd=cwd, check=True, capture_output=True, **NO_WINDOW)


def git_head(cwd: Path) -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=cwd, check=True, capture_output=True, text=True, **NO_WINDOW,
    ).stdout.strip()


def write_manifest(
    project: Path, checks: list[dict[str, Any]], *, description: str = "test project", **extra: Any
) -> Path:
    path = project / "verification" / "manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"schema_version": 3, "description": description, "checks": checks, **extra}
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path


def vkit_argv(project: Path, *args: str) -> list[str]:
    return [sys.executable, "-m", "vkit.cli", *args, "--project", str(project), "--json"]


def vkit(project: Path, *args: str, timeout: float = 300) -> tuple[int, Any]:
    done = subprocess.run(vkit_argv(project, *args), capture_output=True, text=True, timeout=timeout, **NO_WINDOW)
    try:
        return done.returncode, json.loads(done.stdout)
    except json.JSONDecodeError:
        raise AssertionError(f"exit {done.returncode}, not JSON:\n{done.stdout}\n{done.stderr}") from None


def scenario_check(check_id: str, script: str, *, scenarios: list[str], inputs: list[str],
                   timeout: float = 60) -> dict[str, Any]:
    return {
        "id": check_id, "kind": "scenario", "timeout_seconds": timeout, "artifact": "result.json",
        "command": ["{{python}}", script, "{{run_dir}}/result.json"], "required_scenarios": scenarios,
        "inputs": inputs, "subject": {"paths": inputs, "digest": None}, "claim_id": check_id,
    }


def pytest_kind_check(check_id: str, tests: list[str], inputs: list[str]) -> dict[str, Any]:
    return {
        "id": check_id, "kind": "pytest", "timeout_seconds": 120, "artifact": "pytest-report.json",
        "required_tests": tests, "runner": {"executable": "{{python}}", "base_argv": ["-m", "pytest", "-q", "-p", "no:cacheprovider"]},
        "report_format": "pytest_json_report", "expect_report_version": 1,
        "inputs": inputs, "subject": {"paths": inputs, "digest": None}, "claim_id": check_id,
    }


DRIVER = textwrap.dedent('''
    import json, sys
    def report(results):
        with open(sys.argv[1], "w", encoding="utf-8") as handle:
            json.dump({"schema_version": 1, "scenarios": [
                {"id": i, "result": "PASS" if ok else "FAIL", "observation": o} for i, ok, o in results]}, handle)
''')

PASSES = DRIVER + 'report([("ok", True, "printed ok")])\n'


class McpClient:
    """Newline-delimited JSON-RPC over the real `vkit mcp serve` subprocess."""

    def __init__(self, project: Path, *, exposure: str | None = None, categories: list[str] | None = None) -> None:
        argv = [sys.executable, "-m", "vkit.cli", "mcp", "serve", "--project", str(project)]
        if exposure is not None:
            argv += ["--exposure", exposure]
        if categories is not None:
            argv += ["--categories", *categories]
        self.proc = subprocess.Popen(argv,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, encoding="utf-8", **NO_WINDOW)
        self.next_id = 0
        self.initialize = self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                      "clientInfo": {"name": "vkit-tests", "version": "0"}})
        self.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self.compact = any(tool["name"] == "invoke" for tool in self.request("tools/list", {})["tools"])

    def send(self, message: dict[str, Any]) -> None:
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self.next_id += 1
        self.send({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params})
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise AssertionError("server closed stdout: " + self.proc.stderr.read())
            message = json.loads(line)
            if message.get("id") == self.next_id:
                if "error" in message:
                    raise AssertionError(message["error"])
                return message["result"]

    def call(self, tool_name: str, **arguments: Any) -> tuple[Any, bool]:
        if self.compact and tool_name not in ("help", "invoke"):
            tool_name, arguments = "invoke", {"name": tool_name, "arguments": arguments}
        result = self.request("tools/call", {"name": tool_name, "arguments": arguments})
        return json.loads(result["content"][0]["text"]), result.get("isError", False)

    def close(self) -> None:
        self.proc.stdin.close()
        self.proc.wait(timeout=30)
