"""Shared formal submission boundary for CLI and MCP."""
from __future__ import annotations

import os
import subprocess
from typing import Any

from vkit.core import jobs
from vkit.core.inputs import canonical_digest
from vkit.runtime.nowindow import hidden_window
from vkit.runtime.paths import Project
from vkit.core.query import Context
from vkit.change.requests import PackageVerificationRequest
from . import verus


def resolve_commit(project: Project, revision: str) -> str:
    result = subprocess.run(
        ["git", "rev-parse", "--verify", "--end-of-options", revision + "^{commit}"],
        cwd=project.root, capture_output=True, text=True, timeout=30,
        env={**os.environ, "GIT_NO_REPLACE_OBJECTS": "1"}, **hidden_window(),
    )
    if result.returncode:
        raise ValueError(result.stderr.strip() or "candidate must resolve to a Git commit")
    return result.stdout.strip()


def verify(ctx: Context, raw: Any) -> dict[str, Any]:
    request = PackageVerificationRequest.from_json(raw)
    component = ctx.require_manifest().require_component(request.claim.component)
    if request.claim != component.claim:
        raise ValueError("package claim does not match the current component policy and package identities")
    approval = ctx.store.approved().get(component.digest, {})
    if approval.get("kind") != "formal_policy":
        raise ValueError("formal policy is not accepted; run `vkit accept --component " + component.id + "`")
    current = verus.resolve_execution(component)
    checker_sha256 = canonical_digest(current["semantic"])
    if not component.is_accepted(approval, checker_sha256):
        if request.reuse:
            raise ValueError("formal policy, package or checker changed; accept them before reuse")
        raise ValueError("formal policy, package or checker changed; run `vkit accept --component " + component.id + "`")
    record = jobs.submit_formal(ctx.project, request, component, checker_sha256, store=ctx.store)
    if request.wait_seconds:
        record = jobs.wait(ctx.store, record["run_id"], request.wait_seconds)
    return record
