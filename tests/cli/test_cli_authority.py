from __future__ import annotations

import argparse
import json
from types import SimpleNamespace

import pytest

from vkit.cli import Refused, _confirm


def _tty(monkeypatch, interactive: bool) -> None:
    monkeypatch.setattr("vkit.cli.sys.stdin", SimpleNamespace(isatty=lambda: interactive))


def test_confirm_refuses_an_acceptance_spawned_from_the_agent_hook_chain(monkeypatch):
    args = argparse.Namespace(yes=True, json=False)
    monkeypatch.setenv("VKIT_ALLOW_YES", "1")
    _tty(monkeypatch, False)
    monkeypatch.setattr("vkit.cli._parent_commands", lambda: (["bash", "python vkit_hook.py Stop"], False))
    with pytest.raises(Refused):
        _confirm(args, "approve the definition", "accept it?")


def test_interactive_confirm_records_interactive_authority(monkeypatch):
    args = argparse.Namespace(yes=False, json=False)
    _tty(monkeypatch, True)
    monkeypatch.setattr("builtins.input", lambda prompt: "y")
    assert _confirm(args, "approve the definition", "accept it?") == "interactive"
    monkeypatch.setattr("builtins.input", lambda prompt: "n")
    assert _confirm(args, "approve the definition", "accept it?") is None


def test_yes_requires_operator_authorization(monkeypatch):
    args = argparse.Namespace(yes=True, json=False)
    _tty(monkeypatch, True)
    monkeypatch.setattr("vkit.cli._parent_commands", lambda: ([], False))
    monkeypatch.delenv("VKIT_ALLOW_YES", raising=False)
    with pytest.raises(Refused) as exc:
        _confirm(args, "approve the definition", "accept it?")
    assert "--yes" not in str(exc.value)
    monkeypatch.setenv("VKIT_ALLOW_YES", "1")
    assert _confirm(args, "approve the definition", "accept it?") == "operator_env"
    monkeypatch.setenv("VKIT_ALLOW_YES", "0")
    with pytest.raises(Refused):
        _confirm(args, "approve the definition", "accept it?")


def test_definition_changes_are_labeled():
    from vkit.cli import _def_change

    base = {"required_scenarios": ["a"], "inputs": ["x.py"], "timeout_seconds": 30}
    label, lines = _def_change(base, {**base, "required_scenarios": ["a", "b"]})
    assert label == "strengthening" and any("required_scenarios" in ln for ln in lines)
    assert _def_change(base, {"inputs": ["x.py"], "timeout_seconds": 30})[0] == "weakening"
    assert _def_change(base, {**base, "timeout_seconds": 60, "required_scenarios": ["a", "b"]})[0] == "incomparable"
    assert _def_change(None, base)[0] == "incomparable"
    assert _def_change(base, dict(base))[0] == "unchanged"


def _card(project, approved, checks):
    from vkit.cli import _accept_card
    from vkit.core.evidence import backend_identity
    from vkit.core.inputs import Snapshot
    from vkit.core.manifest import parse_manifest
    from vkit.runtime.paths import open_project
    from vkit.core.store import Store

    project_obj = open_project(project)
    manifest = parse_manifest(project_obj)
    identities = {c: backend_identity(manifest.require(c)) for c in checks}
    return "\n".join(_accept_card(manifest, identities, list(checks), {}, approved,
                                  Snapshot(project_obj), Store.of(project_obj)))


def test_accept_card_surfaces_gaps_and_prior_diff(make_project):
    from helpers import DRIVER, scenario_check

    entry = scenario_check("ok", "ok.py", scenarios=["ok"], inputs=["ok.py"])
    project = make_project({"ok.py": DRIVER + 'report([("ok", True, "ok")])\n', "README.md": "hi"}, [entry],
                           accept=False)
    card = _card(project, {}, ["ok"])
    assert "incomparable vs last acceptance" in card
    assert "null-subject sentinel:" in card
    assert "uncovered paths: README.md" in card


def test_accept_card_compares_against_the_last_and_the_first_acceptance(make_project):
    from helpers import DRIVER, scenario_check

    base = scenario_check("ok", "ok.py", scenarios=["ok"], inputs=["ok.py"])
    project = make_project({"ok.py": DRIVER + 'report([("ok", True, "ok")])\n'}, [base], accept=False)
    approved = {
        "0" * 64: {"kind": "check_definition", "check_id": "ok", "accepted_at": "2024-01-01T00:00:00.000+00:00",
                   "definition": base},
        "f" * 64: {"kind": "check_definition", "check_id": "ok", "accepted_at": "2024-06-01T00:00:00.000+00:00",
                   "confirmed_via": "shell_env", "definition": {**base, "required_scenarios": ["ok", "extra"]}},
    }
    card = _card(project, approved, ["ok"])
    assert "weakening vs last acceptance (2024-06-01T00:00:00.000+00:00, shell_env)" in card
    assert "unchanged vs first acceptance (2024-01-01" in card


def test_accept_card_renders_formal_obligation_removal_and_demotion():
    from vkit.cli import _inventory_diff

    previous = {"checks": {"ok": "a"}, "formal_required": {"alloc": "d"}, "dropped": {}}
    current = {"checks": {"ok": "a"}, "formal_required": {}, "dropped": {}}
    lines = "\n".join(_inventory_diff(previous, current, {}))
    assert "formal obligations" in lines and "alloc" in lines and "no longer required" in lines
    lines = "\n".join(_inventory_diff(previous, {**current, "formal_required": {"alloc": "d"}}, {"alloc": False}))
    assert "formal obligation demoted: alloc" in lines


def test_the_strengthening_label_declares_the_added_obligations_without_claiming_execution(make_project):
    from helpers import DRIVER, scenario_check

    base = scenario_check("ok", "ok.py", scenarios=["ok"], inputs=["ok.py"])
    grown = scenario_check("ok", "ok.py", scenarios=["ok", "more"], inputs=["ok.py"])
    project = make_project({"ok.py": DRIVER + 'report([("ok", True, "ok"), ("more", True, "ok")])\n'},
                           [grown], accept=False)
    approved = {"f" * 64: {"kind": "check_definition", "check_id": "ok",
                           "accepted_at": "2024-01-01T00:00:00.000+00:00", "definition": base}}
    card = _card(project, approved, ["ok"])
    assert "declared: 1 added obligation(s), not executed" in card and "demonstrated" not in card


def test_the_card_names_a_timeout_and_an_error_sentinel_honestly():
    from vkit.cli import _sentinel_line

    assert "TIMEOUT" in _sentinel_line({"verdict": "timeout"})
    assert "ERROR" in _sentinel_line({"verdict": "error"})


def test_a_cleared_drop_marker_is_described_not_misdescribed():
    from vkit.cli import _inventory_diff

    previous = {"checks": {}, "formal_required": {}, "dropped": {"bad": "r1"}}
    cleared = "\n".join(_inventory_diff(previous, {"checks": {}, "formal_required": {}, "dropped": {}}, None))
    assert "drop marker cleared by this acceptance revision: bad" in cleared
    assert "recorded" not in cleared
    kept = "\n".join(_inventory_diff(previous, {"checks": {}, "formal_required": {}, "dropped": {"bad": "r1"}}, None))
    assert "cleared" not in kept


def test_a_degraded_provenance_walk_is_recorded_in_the_telemetry_sink(monkeypatch, tmp_path):
    from types import SimpleNamespace

    import vkit.cli

    class Unreadable:
        def __init__(self, *args):
            pass

        def read_text(self):
            raise OSError("no /proc")

        def read_bytes(self):
            raise OSError("no /proc")

    monkeypatch.setattr(vkit.cli, "Path", Unreadable)
    args = argparse.Namespace(yes=True, json=False)
    monkeypatch.setenv("VKIT_ALLOW_YES", "1")
    _tty(monkeypatch, False)
    assert _confirm(args, "d", "q", SimpleNamespace(git_common_dir=tmp_path)) == "shell_env"
    line = (tmp_path / "vkit" / "telemetry.jsonl").read_text(encoding="utf-8").splitlines()[-1]
    assert "provenance_walk_degraded" in line
    vkit.cli._telemetry(SimpleNamespace(git_common_dir=tmp_path), "second_event")
    lines = (tmp_path / "vkit" / "telemetry.jsonl").read_text(encoding="utf-8").splitlines()
    for line in lines:
        entry = json.loads(line)
        assert sorted(entry) == ["event", "project", "ts"]


def test_confirm_matches_agent_markers_at_token_level(monkeypatch):
    args = argparse.Namespace(yes=True, json=False)
    monkeypatch.setenv("VKIT_ALLOW_YES", "1")
    _tty(monkeypatch, False)
    for safe_cmd in (
        "pytest tests/cli/test_mcp.py",
        "/working_dir/vkit/.worktrees/audit-cli-console-mcp/.venv/bin/python -m pytest",
        "python /tmp/audit-cli-console-mcp/script.py",
    ):
        monkeypatch.setattr("vkit.cli._parent_commands", lambda c=safe_cmd: ([c], False))
        assert _confirm(args, "approve", "accept?") == "shell_env"
    for agent_cmd in (
        "python vkit_hook.py Stop",
        "/usr/local/bin/claude --print",
        "/opt/bin/claude-code",
        "python -m vkit.cli mcp serve",
        r"C:\tools\aider.exe --yes",
    ):
        monkeypatch.setattr("vkit.cli._parent_commands", lambda c=agent_cmd: ([c], False))
        with pytest.raises(Refused):
            _confirm(args, "approve", "accept?")


def test_inventory_record_drop_removes_formal_obligations(make_project):
    from helpers import DRIVER, scenario_check
    from vkit.cli import _inventory_record
    from vkit.core.manifest import parse_manifest
    from vkit.core.store import Store
    from vkit.runtime.paths import open_project

    project = open_project(make_project(
        {"ok.py": DRIVER + 'report([("ok", True, "ok")])\n'},
        [scenario_check("ok", "ok.py", scenarios=["ok"], inputs=["ok.py"])],
        accept=False,
    ))
    store = Store.of(project)
    manifest = parse_manifest(project)
    store.approve({"__inventory__": {
        "kind": "obligation_inventory", "accepted_at": "2026-01-01T00:00:00.000+00:00",
        "checks": {}, "formal_required": {"alloc": "d" * 64}, "dropped": {}, "confirmed_via": "shell_env",
    }})
    updated = _inventory_record(store, manifest, [], "shell_env", formal={}, drop_names=("alloc",))
    assert updated["formal_required"] == {}


def test_committed_gate_reports_invalid_project_as_request_error(tmp_path, capsys):
    from vkit.cli import EXIT_INVALID, main

    code = main(["gate", "--candidate", "HEAD", "--target", "HEAD",
                 "--output", str(tmp_path / "out"), "--project", str(tmp_path / "missing"), "--json"])
    assert code == EXIT_INVALID
    assert "does not exist" in json.loads(capsys.readouterr().out)["error"]


def test_run_exit_code_and_verdict_exit_code_handle_interrupted_and_scoped():
    from vkit.core.acceptance import (
        EXIT_BLOCKED,
        EXIT_FAILED,
        EXIT_OK,
        run_exit_code,
        verdict_exit_code,
    )

    assert run_exit_code({"state": "interrupted", "outcome": None}) == EXIT_BLOCKED
    assert run_exit_code({"state": "done", "outcome": {"result": "PASS"}}) == EXIT_OK
    assert run_exit_code({"state": "done", "outcome": {"result": "FAIL"}}) == EXIT_FAILED
    assert run_exit_code({"state": "done", "outcome": {"result": "BLOCKED"}}) == EXIT_BLOCKED
    assert run_exit_code({"state": "running", "outcome": None}) == EXIT_OK
    assert run_exit_code({"state": "running", "outcome": None}, unfinished=EXIT_BLOCKED) == EXIT_BLOCKED
    assert verdict_exit_code("READY") == EXIT_OK
    assert verdict_exit_code("READY_SCOPED") == EXIT_OK
    assert verdict_exit_code("REJECTED") == EXIT_FAILED
    assert verdict_exit_code("FAILED") == EXIT_FAILED
    assert verdict_exit_code("BLOCKED") == EXIT_BLOCKED


def test_accept_proposal_refuses_unpinned_evaluator_before_mutating_tree(make_project, monkeypatch):
    from helpers import DRIVER, scenario_check
    from vkit.cli import EXIT_INVALID, main
    from vkit.core.proposals import pending, submit
    from vkit.core.store import Store
    from vkit.runtime.paths import open_project

    project = make_project({"ok.py": DRIVER + 'report([("ok", True, "ok")])\n'},
                           [scenario_check("ok", "ok.py", scenarios=["ok"], inputs=["ok.py"])])
    opened = open_project(project)
    store = Store.of(opened)
    bad_check = scenario_check("missing_driver", "does_not_exist.py", scenarios=["ok"], inputs=["ok.py"])
    proposal = submit(opened, store, {
        "rationale": "Add unpinned check with a new file",
        "checks": [bad_check],
        "files": {"extra.txt": "should not be written\n"},
    })
    monkeypatch.setenv("VKIT_ALLOW_YES", "1")
    monkeypatch.setattr("vkit.cli._parent_commands", lambda: ([], False))
    code = main(["accept", "--proposal", proposal.digest[:12], "--yes", "--project", str(project)])
    assert code == EXIT_INVALID
    assert not (project / "extra.txt").exists()
    assert len(pending(store)) == 1


def test_cli_validation_error_writes_to_stderr_in_human_mode(make_project, capsys, tmp_path):
    from vkit.cli import EXIT_INVALID, main

    project = make_project({"README.md": "hi\n"}, [], accept=False)
    bad_req = tmp_path / "bad.json"
    bad_req.write_text("{not-json", encoding="utf-8")
    code = main(["model", "compare", "--request", str(bad_req), "--project", str(project)])
    captured = capsys.readouterr()
    assert code == EXIT_INVALID
    assert captured.out == ""
    assert "not valid UTF-8 JSON" in captured.err


def test_comment_lint_supports_single_file_and_directive_exemptions(tmp_path):
    import subprocess
    import sys
    from helpers import NO_WINDOW, ROOT

    script = ROOT / "scripts" / "tools" / "comment_lint.py"
    clean = tmp_path / "clean.py"
    clean.write_text(
        "#!/usr/bin/env python3\n"
        "x = 1  # noqa: E501\n"
        "y = 2  # NOQA\n"
        "z = 3  # type: ignore\n"
        "a = 4  # pragma: no cover\n"
        "b = 5  # ruff: noqa\n"
        "c = 6  # fmt: off\n",
        encoding="utf-8",
    )
    done = subprocess.run([sys.executable, str(script), str(clean)], capture_output=True, text=True, **NO_WINDOW)
    assert done.returncode == 0, done.stdout + done.stderr

    dirty = tmp_path / "dirty.py"
    dirty.write_text("x = 1  # prose comment\n", encoding="utf-8")
    done_dirty = subprocess.run([sys.executable, str(script), str(dirty)], capture_output=True, text=True, **NO_WINDOW)
    assert done_dirty.returncode == 1
    assert "prose comment" in done_dirty.stdout

    missing_args = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, **NO_WINDOW)
    assert missing_args.returncode == 2
