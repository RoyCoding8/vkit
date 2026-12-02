"""Pure zero-IO acceptance, inventory, provenance marker, and CLI exit-code logic."""
from __future__ import annotations

import json
import os
from collections.abc import Mapping
from typing import Any

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_INVALID = 2
EXIT_BLOCKED = 3
EXIT_INTERNAL = 4
EXIT_UNAVAILABLE = 5

_RESULT_EXIT = {"PASS": EXIT_OK, "FAIL": EXIT_FAILED, "BLOCKED": EXIT_BLOCKED}
_VERDICT_EXIT = {
    "READY": EXIT_OK,
    "READY_SCOPED": EXIT_OK,
    "REJECTED": EXIT_FAILED,
    "FAILED": EXIT_FAILED,
    "BLOCKED": EXIT_BLOCKED,
}

AGENT_MARKERS = ("vkit_hook", "claude", "codex", "deepai", "aider", "mcp")
_LIST_FIELDS = ("required_scenarios", "required_tests", "scenarios", "inputs")


def run_exit_code(record: Mapping[str, Any], *, unfinished: int = EXIT_OK) -> int:
    outcome = record.get("outcome") or {}
    result = outcome.get("result")
    if result is not None:
        return _RESULT_EXIT.get(result, EXIT_BLOCKED)
    if record.get("state") in ("interrupted", "done"):
        return EXIT_BLOCKED
    return unfinished


def verdict_exit_code(verdict: str) -> int:
    return _VERDICT_EXIT.get(verdict, EXIT_BLOCKED)


def _command_has_agent_marker(command: str) -> bool:
    for raw in command.lower().split():
        token = raw.strip("\"'")
        if not token:
            continue
        base = token.replace("\\", "/").rsplit("/", 1)[-1]
        stem = os.path.splitext(base)[0]
        if base in AGENT_MARKERS or stem in AGENT_MARKERS or any(base.startswith(f"{m}-") for m in AGENT_MARKERS):
            return True
    return False


def _def_change(old: Any, new: Any) -> tuple[str, list[str]]:
    if not isinstance(old, dict):
        return "incomparable", ["prior accepted definition not recorded"]
    changes = [(key, old.get(key), new.get(key)) for key in sorted(set(old) | set(new))
               if old.get(key) != new.get(key)]
    if not changes:
        return "unchanged", []
    stronger = weaker = False
    lines = []
    for key, was, current in changes:
        lines.append(f"{key}: {was!r} -> {current!r}")
        if key in _LIST_FIELDS:
            was, current = was or [], current or []
            if not set(was) <= set(current):
                weaker = True
            if not set(current) <= set(was):
                stronger = True
        elif key == "timeout_seconds":
            if was is None or current is None:
                stronger = weaker = True
            else:
                stronger = stronger or current < was
                weaker = weaker or current > was
        else:
            stronger = weaker = True
    label = ("strengthening" if stronger and not weaker else
             "weakening" if weaker and not stronger else "incomparable")
    return label, lines


def _demonstrated_label(label: str, demo: dict[str, int] | None) -> str:
    if label != "strengthening":
        return label
    if not demo or not demo["added"]:
        return "strengthening (unproven: no rejection corpus)"
    return f"strengthening (declared: {demo['added']} added obligation(s), not executed)"


def _corpus(prior_definition: Any, entry: Any) -> dict[str, int]:
    prior = prior_definition if isinstance(prior_definition, dict) else {}
    return {"added": sum(len(set(entry.get(key) or ()) - set(prior.get(key) or ())) for key in _LIST_FIELDS)}


def _prior_acceptances(approved: Mapping[str, Any], check_id: str) -> list[dict[str, Any]]:
    records = [r for r in approved.values()
               if r.get("kind") == "check_definition" and r.get("check_id") == check_id]
    return sorted(records, key=lambda r: r.get("accepted_at") or "")


def _inventory_diff(previous: Mapping[str, Any] | None, inventory: Mapping[str, Any],
                    required: Mapping[str, bool] | None = None) -> list[str]:
    if previous is None:
        return []
    lines = []
    for key, prefix in (("checks", "obligation inventory: "), ("formal_required", "formal obligations: ")):
        was, current = previous.get(key, {}), inventory[key]
        delta = {"removed": sorted(set(was) - set(current)), "added": sorted(set(current) - set(was)),
                 "rebound": sorted(name for name in current if was.get(name) != current[name])}
        if any(delta.values()):
            lines.append(prefix + json.dumps(delta))
    lines += [f"formal obligation no longer required: {name} (still bound until --drop {name})"
              for name in sorted(previous.get("formal_required", {}))
              if required is not None and name not in required]
    lines += [f"formal obligation demoted: {name} (still bound until --drop {name})"
              for name in sorted(previous.get("formal_required", {}))
              if required is not None and required.get(name) is False]
    lines += [f"drop requested: {name} (last evidence run {run})"
              for name, run in sorted(inventory["dropped"].items())
              if previous.get("dropped", {}).get(name) != run]
    lines += [f"drop marker cleared by this acceptance revision: {name} (slot re-accepted; its obligations bind again)"
              for name in sorted(previous.get("dropped", {})) if name not in inventory["dropped"]]
    return lines


def _inventory_record(base: Mapping[str, Any] | None, check_digests: Mapping[str, str],
                      via: str, accepted_at: str, *,
                      dropped: Mapping[str, str] | None = None,
                      formal: Mapping[str, str] | None = None,
                      drop_names: tuple[str, ...] = ()) -> dict[str, Any]:
    prior = base or {}
    checks = {**prior.get("checks", {}), **check_digests}
    formal_required = {**prior.get("formal_required", {}), **(formal or {})}
    for name in (*(dropped or {}), *drop_names):
        checks.pop(name, None)
        formal_required.pop(name, None)
    reaccepted = {*check_digests, *(formal or {})}
    return {"kind": "obligation_inventory", "accepted_at": accepted_at,
            "checks": checks,
            "formal_required": formal_required,
            "dropped": {**{n: r for n, r in prior.get("dropped", {}).items() if n not in reaccepted},
                        **(dropped or {})},
            "confirmed_via": via}
