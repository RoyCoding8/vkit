from __future__ import annotations

import subprocess

import pytest

from vkit.runtime import container
from vkit.core.store import Store, write_json


@pytest.mark.parametrize("case,expected,deleted,expected_cid", [
    ("owned", "removed", ["a" * 64], "a" * 64),
    ("absent", "removed", [], "a" * 64),
    ("foreign", "blocked", [], "a" * 64),
    ("engine_error", "blocked", [], "a" * 64),
    ("empty_cid_labeled", "removed", ["a" * 64], "a" * 64),
    ("empty_cid_absent", "absent", [], None),
])
def test_orphan_recovery_is_exact_and_idempotent(tmp_path, monkeypatch, case, expected, deleted, expected_cid):
    store = Store(tmp_path / "state")
    run_id, cid = "attempt-123", "a" * 64
    label = run_id + "-nonce"
    run_dir = store.run_dir(run_id)
    store.save({"run_id": run_id, "state": "running"})
    empty_cid = case.startswith("empty_cid_")
    write_json(container.control_path(run_dir), {
        "schema_version": 1, "run_id": label, "cid_file": "container.cid",
        "container_id": None if empty_cid else cid,
        "status": "creating" if empty_cid else "created",
    })
    (container.control_path(run_dir).parent / "container.cid").write_text("" if empty_cid else cid, encoding="ascii")
    actual = {} if case in {"absent", "empty_cid_absent"} else {cid: "somebody-else" if case == "foreign" else label}
    removed, commands = [], []

    def docker(argv, timeout=15):
        commands.append(argv)
        if case == "engine_error":
            return subprocess.CompletedProcess(argv, 1, "", "daemon unavailable")
        if argv[0] == "ps":
            assert argv[-1] == f"label=vkit.formal.run_id={label}"
            return subprocess.CompletedProcess(argv, 0, "\n".join(key for key, value in actual.items() if value == label), "")
        if argv[0] == "inspect":
            return (subprocess.CompletedProcess(argv, 0, actual[cid], "") if cid in actual else
                    subprocess.CompletedProcess(argv, 1, "", "No such object"))
        assert argv == ["rm", "--force", cid]
        removed.append(cid)
        actual.pop(cid)
        return subprocess.CompletedProcess(argv, 0, cid, "")

    monkeypatch.setattr(container, "_docker", docker)
    record = store.record(run_id)
    assert record["state"] == "interrupted"
    assert record["container_cleanup"]["status"] == expected
    assert record["container_cleanup"]["container_id"] == expected_cid
    if empty_cid:
        assert record["container_cleanup"]["detail"] is None
    assert removed == deleted
    second = store.record(run_id)
    assert second["container_cleanup"]["status"] == expected
    assert second["container_cleanup"]["container_id"] == expected_cid
    assert removed == deleted
    assert record.get("outcome") is None


def test_recovery_rejects_a_descriptor_for_another_attempt(tmp_path, monkeypatch):
    run = tmp_path / "mine"
    write_json(container.control_path(run), {"schema_version": 1, "run_id": "foreign-label",
                                            "cid_file": "container.cid", "container_id": "a" * 64})
    def forbidden(*args, **kwargs):
        pytest.fail("foreign control data must not reach Docker")
    monkeypatch.setattr(container, "_docker", forbidden)
    result = container.recover_attempt(run)
    assert result["status"] == "blocked"
    assert "does not belong" in result["detail"]
