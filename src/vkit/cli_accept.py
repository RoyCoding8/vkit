"""Operator acceptance workflow for checks, formal components, and proposals."""
from __future__ import annotations

import argparse
import difflib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vkit.cli_render import _emit, _sentinel_line
from vkit.core import acceptance, query
from vkit.core.acceptance import (
    EXIT_BLOCKED,
    EXIT_INVALID,
    EXIT_OK,
    _corpus,
    _def_change,
    _demonstrated_label,
    _inventory_diff,
    _prior_acceptances,
)
from vkit.core.manifest import Manifest, ManifestError
from vkit.core.store import Store, now
from vkit.runtime.paths import Project


class Refused(Exception):
    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


def _oracle_diff(store: Store, prior: dict[str, Any], check: Any) -> list[str]:
    from vkit.core.state import evaluator
    from vkit.verifiers.spec import ExternalCheck

    if isinstance(getattr(check, "variant", None) or check, ExternalCheck):
        return ["oracle: external check - evaluator content is not pinned"]
    was = store.evaluator_bytes(check.id, (prior.get("oracle") or {}).get("digest"))
    if was is None:
        return ["oracle: prior evaluator bytes are not retained (pre byte-store acceptance)"]
    current = evaluator(check)
    changed = [name for name in sorted(set(was) | set(current)) if was.get(name) != current.get(name)]
    lines = ["oracle byte diff vs last acceptance: " + ("; ".join(changed) or "unchanged")]
    for name in changed:
        diff = list(difflib.unified_diff(
            was.get(name, b"").decode("utf-8", "replace").splitlines(),
            current.get(name, b"").decode("utf-8", "replace").splitlines(),
            fromfile=f"{name} (accepted)", tofile=f"{name} (candidate)", lineterm=""))
        lines += [f"  {line}" for line in diff[:20]]
    return lines


def _accept_card(manifest: Manifest, identities: dict[str, Any], pending: list[str],
                 formal_records: dict[str, Any], approved: dict[str, Any], snapshot: Any,
                 store: Store, sentinels: dict[str, Any] | None = None) -> list[str]:
    from vkit.core.state import sentinel

    sentinels = sentinels or {}
    lines = []
    for check_id in pending:
        entry = manifest.entries[check_id]
        check = manifest.require(check_id)
        priors = _prior_acceptances(approved, check_id)
        prior = priors[-1] if priors else None
        label, changes = _def_change((prior or {}).get("definition"), entry)
        demo = _corpus((prior or {}).get("definition"), entry)
        lines.append(f"{check_id} ({manifest.digest(check_id)[:12]}): "
                     f"{_demonstrated_label(label, demo)} vs last acceptance"
                     + (f" ({prior.get('accepted_at')}, {prior.get('confirmed_via') or 'unrecorded'})"
                        if prior else ""))
        lines += [f"  {change}" for change in changes]
        if prior is not None:
            first_label, _ = _def_change(priors[0].get("definition"), entry)
            if priors[0] is not prior:
                lines.append(f"  {_demonstrated_label(first_label, demo)} vs first acceptance"
                             f" ({priors[0].get('accepted_at')}, {priors[0].get('confirmed_via') or 'unrecorded'})")
            lines += ["  " + line for line in _oracle_diff(store, prior, check)]
        lines.append("  " + _sentinel_line(sentinels.get(check_id) or sentinel(snapshot.project, check)))
        last = store.latest(check_id)
        lines.append("  evidence: " + (f"last run {last['run_id']} {last['result']}" if last
                                       else "no finished run - accept-before-run relies on this card"))
        lines.append("  inputs: " + ", ".join(entry.get("inputs", ())))
        lines.append("  checker identity: " + json.dumps(identities[check_id], sort_keys=True))
    for component_id, (record, execution) in formal_records.items():
        component = manifest.require_component(component_id)
        lines += [f"formal component {component_id} ({component.digest[:12]})",
                  json.dumps(component.to_json(), indent=2),
                  "coverage: required_api; assurance: trusted_engine; method: verus_source",
                  "checker identity: " + json.dumps(execution, sort_keys=True)]
    sets = [snapshot.inputs(c.inputs) for c in manifest.checks.values()]
    uncovered = [f for f in snapshot.files if not any(s.covers(f) for s in sets)]
    lines.append("uncovered paths: " + (", ".join(uncovered[:20])
                 + (f" (+{len(uncovered) - 20} more)" if len(uncovered) > 20 else "") if uncovered else "none"))
    return lines


def _definition_record(manifest: Manifest, check_id: str, identity: dict[str, Any],
                       checked: dict[str, Any], via: str, files: dict[str, str]) -> dict[str, Any]:
    from vkit.core.inputs import canonical_digest
    from vkit.verifiers.spec import ExternalCheck

    external = isinstance(getattr(manifest.require(check_id), "variant", None) or manifest.require(check_id),
                          ExternalCheck)
    return {"kind": "check_definition", "check_id": check_id, "accepted_at": now(), "confirmed_via": via,
            "backend": identity, "definition": manifest.entries[check_id],
            "oracle": {"files": files, "digest": canonical_digest(files), "sentinel": checked,
                       "external": external}}


def _inventory_record(store: Store, manifest: Manifest, ids: list[str], via: str,
                      *, dropped: dict[str, str] | None = None,
                      formal: dict[str, str] | None = None,
                      drop_names: tuple[str, ...] = ()) -> dict[str, Any]:
    from vkit.core.state import approved_inventory

    base = approved_inventory(store.approved())
    return acceptance._inventory_record(
        base,
        {c: manifest.digest(c) for c in ids},
        via,
        now(),
        dropped=dropped,
        formal=formal,
        drop_names=drop_names,
    )


def _pinned_or_refuse(manifest: Manifest, check_ids: list[str],
                      *, proposed_files: set[Path] | None = None) -> None:
    from vkit.core.state import evaluator_gaps

    for check_id in check_ids:
        check = manifest.require(check_id)
        gaps = evaluator_gaps(check)
        if proposed_files:
            root = check.cwd.resolve()
            filtered = []
            for gap in gaps:
                name, _, reason = gap.rpartition(": ")
                if reason == "missing" and (root / name).resolve() in proposed_files:
                    continue
                filtered.append(gap)
            gaps = filtered
        if gaps:
            raise Refused(f"{check_id}: evaluator content is not pinned ({'; '.join(gaps)}); "
                          "an empty oracle would match every future edit, so acceptance is refused", EXIT_INVALID)


def _accept_proposal(args: argparse.Namespace, ctx: query.Context,
                     confirm_fn: Callable[[argparse.Namespace, str, str, Project | None], str | None]) -> int:
    from vkit.core.proposals import ProposalError, _resulting_manifest, apply, find, validate

    try:
        proposal = find(ctx.store, args.proposal)
        body = validate(ctx.project, proposal.body)
        proposed_checks = [entry["id"] for entry in body.get("checks", ())]
        if proposed_checks:
            _, preview_manifest = _resulting_manifest(ctx.project, body)
            proposed_files = {(ctx.project.root / rel).resolve() for rel in body.get("files", ())}
            _pinned_or_refuse(preview_manifest, proposed_checks, proposed_files=proposed_files)
        via = confirm_fn(args, proposal.describe(), "apply this proposal to the working tree?", ctx.project)
        if via is None:
            print("nothing accepted")
            return EXIT_BLOCKED
        accepted = apply(ctx.project, ctx.store, proposal)
        has_formal = "formal" in body
        if accepted or has_formal:
            from vkit.core.evidence import backend_identity
            from vkit.core.manifest import parse_manifest
            from vkit.core.state import evaluator, evaluator_digests, sentinel as probe

            manifest = parse_manifest(ctx.project)
            records: dict[str, Any] = {}
            if accepted:
                for c in accepted:
                    ctx.store.retain_evaluator(c, evaluator(manifest.require(c)))
                checked = {c: probe(ctx.project, manifest.require(c)) for c in accepted}
                records.update({manifest.digest(c): _definition_record(
                    manifest, c, backend_identity(manifest.require(c)), checked[c], via,
                    evaluator_digests(manifest.require(c))) for c in accepted})
            formal_required = ({c: comp.digest for c, comp in manifest.components.items() if comp.required}
                               if has_formal else None)
            records["__inventory__"] = _inventory_record(ctx.store, manifest, accepted, via,
                                                         formal=formal_required)
            ctx.store.approve(records)
    except ProposalError as exc:
        raise Refused(str(exc), EXIT_INVALID) from exc
    _emit({"proposal": proposal.digest, "accepted_checks": accepted}, args.json,
          f"applied proposal {proposal.digest[:12]}; accepted checks: {', '.join(accepted) or 'none'}")
    return EXIT_OK


def run_accept(args: argparse.Namespace, ctx: query.Context,
               confirm_fn: Callable[[argparse.Namespace, str, str, Project | None], str | None]) -> int:
    if args.proposal:
        return _accept_proposal(args, ctx, confirm_fn)
    try:
        manifest = ctx.require_manifest()
        explicit = bool(args.check or args.component)
        wanted = args.check or ([] if explicit else sorted(manifest.checks))
        components = args.component or ([] if explicit else sorted(manifest.components))
        for check_id in wanted:
            manifest.require(check_id)
        for component_id in components:
            manifest.require_component(component_id)
    except ManifestError as exc:
        raise Refused(str(exc), EXIT_INVALID) from exc
    approved = ctx.store.approved()
    from vkit.core.evidence import backend_identity
    from vkit.core.state import comparison, evaluator, evaluator_digests, oracle_matches, sentinel

    identities = {c: backend_identity(manifest.require(c)) for c in wanted}
    pending = [c for c in wanted if not oracle_matches(approved, manifest.require(c), manifest.digest(c))]
    _pinned_or_refuse(manifest, pending)
    sentinels = {check_id: sentinel(ctx.project, manifest.require(check_id)) for check_id in pending}
    oracle = {check_id: evaluator_digests(manifest.require(check_id)) for check_id in pending}

    comparisons = {}
    for check_id in pending:
        priors = _prior_acceptances(approved, check_id)
        outcome = comparison(ctx.store, ctx.project, manifest.require(check_id), priors[-1] if priors else None)
        comparisons[check_id] = outcome
        if outcome["outcome"] == "weakened_check":
            raise Refused(f"{check_id}: weakened_check - the candidate evaluator passes a retained legitimate "
                          "FAIL; acceptance is refused: " + json.dumps(outcome["receipts"], indent=2),
                          EXIT_BLOCKED)
        if outcome["outcome"] == "incomparable":
            raise Refused(f"{check_id}: incomparable - the accepted evaluator cannot run against the current "
                          f"candidate; clearing: {outcome['clearing']}", EXIT_BLOCKED)
    from vkit.core.inputs import Snapshot, canonical_digest
    from vkit.core.state import approved_inventory
    from vkit.formal.verus import ExecutionSetupError, resolve_execution

    formal_records = {}
    for component_id in components:
        component = manifest.require_component(component_id)
        try:
            execution = resolve_execution(component)
        except ExecutionSetupError as exc:
            raise Refused(str(exc), EXIT_BLOCKED) from exc
        record = {"kind": "formal_policy", "policy_sha256": component.digest,
                  "package_sha256": component.package.sha256,
                  "checker_sha256": canonical_digest(execution["semantic"])}
        if any(approved.get(component.digest, {}).get(key) != value for key, value in record.items()):
            formal_records[component_id] = (record, execution["semantic"])

    previous = approved_inventory(approved)
    inventory = {"kind": "obligation_inventory", "accepted_at": now(),
                 "checks": dict((previous or {}).get("checks", {})),
                 "formal_required": dict((previous or {}).get("formal_required", {})),
                 "dropped": {name: run for name, run in (previous or {}).get("dropped", {}).items()
                             if name not in wanted and name not in components}}
    inventory["checks"].update({c: manifest.digest(c) for c in wanted})
    inventory["formal_required"].update({c: manifest.require_component(c).digest for c in components
                                         if manifest.require_component(c).required})
    for name in args.drop or ():
        inventory["checks"].pop(name, None)
        inventory["formal_required"].pop(name, None)
        last = ctx.store.latest(name) or ctx.store.latest_for("formal_goal", name)
        if last is not None and last.get("result") == "FAIL":
            inventory["dropped"][name] = last["run_id"]
    lines = _accept_card(manifest, identities, pending, formal_records, approved, Snapshot(ctx.project),
                         ctx.store, sentinels)
    for check_id, outcome in comparisons.items():
        lines.append(f"{check_id} comparison: {outcome['outcome']}"
                     + (f" - clearing: {outcome['clearing']}" if outcome["clearing"] else ""))
    lines += _inventory_diff(previous, inventory, {c: comp.required for c, comp in manifest.components.items()})
    inventory_changed = previous != {k: inventory[k] for k in ("checks", "formal_required", "dropped")}
    if not pending and not formal_records and not inventory_changed:
        _emit({"accepted": [], "accepted_components": [], "pending": []}, args.json,
              "every named definition is already accepted")
        return EXIT_OK
    via = confirm_fn(args, "\n".join(lines), f"accept {len(pending) + len(formal_records)} definition(s)?", ctx.project)
    if via is None:
        print("nothing accepted")
        return EXIT_BLOCKED
    records = {manifest.digest(c): _definition_record(manifest, c, identities[c], sentinels[c], via, oracle[c])
               for c in pending}
    records.update({manifest.require_component(c).digest: {**entry, "accepted_at": now(), "confirmed_via": via}
                    for c, (entry, _) in formal_records.items()})
    records["__inventory__"] = _inventory_record(ctx.store, manifest, wanted, via,
                                                 dropped=inventory["dropped"],
                                                 formal=inventory["formal_required"],
                                                 drop_names=tuple(args.drop or ()))
    for check_id in pending:
        ctx.store.retain_evaluator(check_id, evaluator(manifest.require(check_id)))
    ctx.store.approve(records)
    _emit({"accepted": pending, "accepted_components": list(formal_records), "confirmed_via": via}, args.json,
          f"accepted ({via}): {', '.join(pending + list(formal_records))}")
    return EXIT_OK
