from __future__ import annotations

from helpers import DRIVER, McpClient, scenario_check

PASSES = DRIVER + 'report([("ok", True, "printed ok")])\n'


def test_an_agent_runs_waits_reads_and_exports_durable_check_evidence(make_project, tmp_path):
    project = make_project({"ok.py": PASSES + '\nprint("run log marker")\n', "README.md": "hi"},
                           [scenario_check("ok", "ok.py", scenarios=["ok"], inputs=["ok.py"])])
    client = McpClient(project)
    try:
        tools = sorted(t["name"] for t in client.request("tools/list", {})["tools"])
        assert tools == ["help", "invoke"]

        body, error = client.call("gate")
        assert (error, body["verdict"], body["checks"][0]["state"]) == (False, "BLOCKED", "missing")

        body, error = client.call("check_run", needed=True, wait_seconds=60)
        assert (error, [r["outcome"]["result"] for r in body["runs"]]) == (False, ["PASS"])
        run_id = body["runs"][0]["run_id"]

        body, error = client.call("run_wait", run_id=run_id, wait_seconds=0)
        assert not error and (body["summary"]["state"], body["summary"]["outcome"]["result"]) == ("done", "PASS")
        assert "log" not in body

        bundle = tmp_path / "evidence-bundle"
        body, error = client.call("evidence_export", run_id=run_id, output=str(bundle))
        assert not error and body["run_id"] == run_id and body["bundle"] == str(bundle)
        assert (bundle / "receipt.json").is_file()
        body, error = client.call("evidence_replay", bundle=str(bundle), wait_seconds=0)
        assert error and "external, Lean, or TLC" in body["error"]

        body, _ = client.call("gate")
        assert body["verdict"] == "READY"

        (project / "ok.py").write_text(PASSES + "\n", encoding="utf-8")
        body, _ = client.call("status", paths=["ok.py", "README.md"])
        assert ([c["state"] for c in body["checks"]], body["unmapped_paths"]) == (["not_approved"], ["README.md"])

        body, _ = client.call("run_get", run_id=run_id)
        assert body["summary"]["run_id"] == run_id and "log" not in body
        details, error = client.call("run_get", run_id=run_id, sections=["obligations", "log"])
        assert not error and details["obligations"]["satisfied"][0]["obligation"]["obligation"] == "ok"
        assert details["log"]["text"]
        all_details, error = client.call("run_get", run_id=run_id, sections=["all"])
        assert not error and all_details["sections"] == ["summary", "diagnostics", "obligations",
                                                          "provenance", "coverage", "compilation", "artifacts", "log"]
        assert all_details["coverage"] is None and all_details["compilation"] is None
        _, error = client.call("run_get", run_id=run_id, sections=["all", "log"])
        assert error
        _, error = client.call("run_get", run_id=run_id, sections=["not-a-section"])
        assert error
    finally:
        client.close()


def test_a_request_with_a_command_or_unknown_field_is_refused(make_project):
    project = make_project({"ok.py": PASSES}, [scenario_check("ok", "ok.py", scenarios=["ok"], inputs=["ok.py"])])
    client = McpClient(project)
    try:
        body, error = client.call("check_run", command="rm -rf /")
        assert (error, body["error"]) == (True, "unknown argument(s): command")
        body, error = client.call("check_run", check_ids=["not-registered"])
        assert error and "unknown check 'not-registered'" in body["error"]
        body, error = client.call("run_wait", run_id="missing", wait_seconds=61)
        assert error and "61" in body["error"]
    finally:
        client.close()


def test_tool_descriptions_carry_the_verdict_and_doubt_contract():
    from vkit.mcp import tool_definitions
    from vkit.core.state import DOUBTS, Verdict

    text = " ".join(t["description"] for t in tool_definitions())
    for verdict in Verdict:
        assert verdict.value in text, verdict.value
    for doubt in DOUBTS:
        assert doubt.field in text, doubt.field


def test_help_all_false_returns_categories_and_run_tools_require_run_id(make_project):
    from vkit.mcp import BY_NAME, Server

    project = make_project({"ok.py": PASSES}, [scenario_check("ok", "ok.py", scenarios=["ok"], inputs=["ok.py"])],
                           accept=False)
    server = Server(project)
    body, is_error = server.call("help", {"all": False})
    assert not is_error and "categories" in body and "tools" not in body
    body, is_error = server.call("help", {"all": False, "offset": 1})
    assert is_error and "pagination requires" in body["error"]
    for name in ("run_get", "run_cancel"):
        assert BY_NAME[name].input_schema["required"] == ["run_id"]
        body, is_error = server.call(name, {})
        assert is_error and "run_id" in body["error"]


def test_vkit_mcp_imports_cleanly_in_isolation():
    import subprocess
    import sys
    from helpers import NO_WINDOW

    done = subprocess.run(
        [sys.executable, "-c", "import vkit.mcp; assert 'gate' in vkit.mcp.BY_NAME"],
        capture_output=True, text=True, timeout=30, **NO_WINDOW,
    )
    assert done.returncode == 0, done.stderr


def test_evidence_export_rejects_in_tree_and_symlink_outputs(make_project, tmp_path):
    from vkit.mcp import Server

    project = make_project({"ok.py": PASSES}, [scenario_check("ok", "ok.py", scenarios=["ok"], inputs=["ok.py"])])
    server = Server(project)
    body, is_error = server.call("check_run", {"check_ids": ["ok"], "wait_seconds": 60})
    assert not is_error
    run_id = body["runs"][0]["run_id"]

    inside, is_error = server.call("evidence_export", {"run_id": run_id, "output": str(project / "exported")})
    assert is_error and "outside the project working tree" in inside["error"]

    symlink_target = tmp_path / "real_out"
    symlink_path = tmp_path / "link_out"
    symlink_path.symlink_to(symlink_target)
    linked, is_error = server.call("evidence_export", {"run_id": run_id, "output": str(symlink_path)})
    assert is_error and "symlink" in linked["error"]


def test_mcp_server_call_catches_project_error(tmp_path):
    from vkit.mcp import Server

    not_a_repo = tmp_path / "plain"
    not_a_repo.mkdir()
    body, is_error = Server(not_a_repo).call("status", {})
    assert is_error and "error" in body
