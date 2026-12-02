"""MCP tools for one project root. Agents ask what is known, run registered checks, and read the gate."""
from __future__ import annotations

import json
import sqlite3
import sys
import time
from collections import Counter
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any, Callable

from jsonschema import ValidationError, validate

from .. import __version__
from vkit.console.settings import load_settings
from vkit.console.workspaces import remember
from vkit.core import evidence
from vkit.core import jobs
from vkit.core import query
from vkit.core.categories import CATEGORIES, INFRASTRUCTURE_TOOLS
from vkit.core.manifest import ManifestError
from vkit.core.schemas import VERIFICATION_REQUEST, SchemaValidationError, schema
from vkit.runtime.paths import Project, ProjectError, open_project

MAX_WAIT_SECONDS = query.MAX_WAIT_SECONDS
INSTRUCTIONS = (
    "Call help for enabled categories, help with category or query for tool summaries, "
    "and help with name for one exact input contract. In compact mode, use invoke with that name and arguments. "
    "Verification evidence concerns one Git repository. Registered checks come from the manifest; "
    "no tool accepts an arbitrary command, and only a human can accept a check definition. "
    "Each check describes its scope and possible outcomes. Results record which accepted checker ran, its "
    "inputs, artifacts, and assurance level; use them only for the claim they establish."
    " Use feedback_add when a missing capability would materially help verify your task. "
    "Describe the task and benefit; prioritize formal verification. This creates Markdown feedback; "
    "only maintainers consolidate or edit it. Feedback is a request, not evidence."
)


class MCPUnavailable(Exception):
    """The `mcp` SDK is not installed."""


class Refusal(Exception):
    """A request this server will not honour; returned to the client as an error result."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    properties: dict[str, Any]
    handler: Callable[["Server", dict[str, Any]], Any]
    read_only: bool = True
    required: tuple[str, ...] = ()
    category: str | None = field(kw_only=True)

    def __post_init__(self) -> None:
        if self.name == "help" and self.category is None:
            return
        if self.name not in INFRASTRUCTURE_TOOLS and self.category in CATEGORIES:
            return
        raise ValueError(f"invalid tool category {self.category!r}")

    @property
    def input_schema(self) -> dict[str, Any]:
        return {"type": "object", "properties": self.properties, "required": list(self.required),
                "additionalProperties": False}


def _check(arguments: dict[str, Any], schema: dict[str, Any]) -> None:
    if not isinstance(arguments, dict):
        raise Refusal("arguments must be an object")
    unknown = sorted(set(arguments) - set(schema["properties"]))
    if unknown:
        raise Refusal(f"unknown argument(s): {', '.join(unknown)}")
    try:
        validate(arguments, schema)
    except ValidationError as exc:
        raise Refusal(exc.message) from exc


@dataclass
class Server:
    root: Path
    exposure: str = "compact"
    categories: tuple[str, ...] | None = None

    @classmethod
    def for_mcp(cls, root: Path, exposure: str | None = None,
                categories: list[str] | None = None) -> "Server":
        server = cls(root)
        settings = load_settings(server.project)
        mode = settings.mcp_exposure if exposure is None else exposure
        scope = settings.mcp_categories if categories is None else (
            None if categories == ["all"] else tuple(categories))
        if mode not in ("compact", "named") or (scope is not None and set(scope) - CATEGORIES.keys()):
            raise ValueError("invalid MCP exposure or category scope")
        server.exposure, server.categories = mode, scope
        return server

    @cached_property
    def project(self) -> Project:
        return open_project(self.root)

    def context(self) -> query.Context:
        return query.open_context(self.root)

    def tools(self) -> tuple[Tool, ...]:
        settings = load_settings(self.project)
        return tuple(tool for tool in BY_NAME.values() if settings.allows(tool.name, tool.category, self.categories))

    def definitions(self) -> list[dict[str, Any]]:
        if self.exposure == "named":
            return tool_definitions(self.tools())
        return [*tool_definitions((BY_NAME["help"],)), _INVOKE]

    def call_mcp(self, name: str, arguments: dict[str, Any] | None) -> tuple[Any, bool]:
        if self.exposure == "compact" and name == "invoke":
            try:
                arguments = {} if arguments is None else arguments
                _check(arguments, _INVOKE["inputSchema"])
                if arguments["name"] in INFRASTRUCTURE_TOOLS:
                    raise Refusal("unknown or unavailable tool")
            except Refusal as exc:
                return {"error": str(exc)}, True
            return self.call(arguments["name"], arguments["arguments"])
        if self.exposure == "compact" and name != "help":
            return {"error": "unknown or unavailable tool"}, True
        return self.call(name, arguments)

    def call(self, name: str, arguments: dict[str, Any] | None) -> tuple[Any, bool]:
        arguments = {} if arguments is None else arguments
        try:
            tool = BY_NAME.get(name)
            if tool is None or not load_settings(self.project).allows(name, tool.category, self.categories):
                return {"error": "unknown or unavailable tool"}, True
            _check(arguments, tool.input_schema)
            return tool.handler(self, arguments), False
        except (OSError, Refusal, ManifestError, ProjectError, sqlite3.Error, ValueError, SchemaValidationError) as exc:
            return {"error": str(exc)}, True


def _status(server: Server, args: dict[str, Any]) -> Any:
    return query.status(server.context(), args.get("paths", ()))


def _gate(server: Server, args: dict[str, Any]) -> Any:
    return query.status(server.context())["gate"]


def _features(server: Server, args: dict[str, Any]) -> Any:
    report = query.status(server.context())
    if report["feature_error"]:
        raise Refusal(report["feature_error"])
    words = str(args.get("query", "")).lower().split()
    return {"features": [f for f in report["features"]
                         if all(w in json.dumps(f).lower() for w in words)]}


def _feedback_add(server: Server, args: dict[str, Any]) -> Any:
    from vkit.core.feedback import submit

    return submit(server.context().store, args)


def _feedback_list(server: Server, args: dict[str, Any]) -> Any:
    from vkit.core.feedback import collect

    return collect(server.context().store, **args)


def _help(server: Server, args: dict[str, Any]) -> Any:
    tools = tuple(tool for tool in server.tools() if tool.name != "help")
    if "name" in args:
        if len(args) != 1:
            raise Refusal("name cannot be combined with other help selectors")
        tool = next((tool for tool in tools if tool.name == args["name"]), None)
        if tool is None:
            raise Refusal("unknown or unavailable tool")
        return {"contract_version": 2, "tools": [{**tool_definitions((tool,))[0],
                "category": tool.category, "contract_version": 1}]}
    counts = Counter(tool.category for tool in tools)
    if "category" in args and not counts.get(args["category"]):
        raise Refusal("unknown or unavailable category")
    if args.get("all") and "category" in args:
        raise Refusal("all cannot be combined with category")
    if not (args.get("all") or "category" in args or "query" in args):
        if any(key != "all" for key in args):
            raise Refusal("pagination requires a category, query, or all selector")
        return {"contract_version": 2, "categories": [
            {"id": category, "label": label, "count": counts[category]}
            for category, label in CATEGORIES.items() if counts[category]]}
    words = args.get("query", "").lower().split()
    matches = []
    for tool in tools:
        if "category" in args and tool.category != args["category"]:
            continue
        if words:
            text = (tool.name + " " + tool.description + " " + json.dumps(tool.input_schema)).lower()
            if not all(word in text for word in words):
                continue
        matches.append(tool)
    matches.sort(key=lambda tool: (tool.category, tool.name))
    offset, limit = args.get("offset", 0), args.get("limit", 10)
    page = matches[offset:offset + limit]
    return {"contract_version": 2, "tools": [
        {"name": tool.name, "category": tool.category, "description": tool.description,
         "annotations": {"readOnlyHint": tool.read_only}} for tool in page],
        "total": len(matches), "next_offset": offset + limit if offset + limit < len(matches) else None}


def _check_run(server: Server, args: dict[str, Any]) -> Any:
    ctx = server.context()
    manifest = ctx.require_manifest()
    report = query.status(ctx)
    active = {c["id"]: c["running"][0] for c in report["checks"] if c["running"]}
    if args.get("needed"):
        wanted = report["needs_run"]
    else:
        wanted = args.get("check_ids") or []
        if not wanted:
            raise Refusal("pass check_ids, or needed=true to run every stale or missing check")
        for check_id in wanted:
            manifest.require(check_id)
    run_ids = []
    for check_id in wanted:
        run_id = active.get(check_id)
        if run_id is None:
            run_id = jobs.submit(ctx.project, manifest, check_id, store=ctx.store)["run_id"]
        run_ids.append(run_id)
    deadline = time.monotonic() + min(max(int(args.get("wait_seconds", 20)), 0), MAX_WAIT_SECONDS)
    records = []
    for run_id in run_ids:
        records.append(jobs.wait(ctx.store, run_id, max(0, deadline - time.monotonic())))
    summaries = [query.run_summary(record) for record in records]
    return {"runs": summaries,
            "note": "poll run_get for runs still queued or running" if any(
                record["state"] in ("queued", "running") for record in records) else ""}


def _run_get(server: Server, args: dict[str, Any]) -> Any:
    query.normalize_run_sections(args.get("sections"))
    view = query.run_view(server.context(), args["run_id"], sections=args.get("sections"),
                          log=args.get("log", "stdout"), offset=args.get("log_offset", 0),
                          limit=min(args.get("log_limit", 16_000), 64_000),
                          artifact_offset=args.get("artifact_offset", 0),
                          artifact_limit=args.get("artifact_limit", query.MAX_ARTIFACTS))
    if view is None:
        raise Refusal(f"no run {args['run_id']!r}")
    return view


def _verify(server: Server, args: dict[str, Any]) -> Any:
    from ..formal.service import verify

    ctx = server.context()
    query.normalize_run_sections(args.get("sections"))
    record = verify(ctx, {key: value for key, value in args.items() if key != "sections"})
    return query.run_view(ctx, record["run_id"], sections=args.get("sections"))


def _model_compare(server: Server, args: dict[str, Any]) -> Any:
    from ..formal.transitions import compare_transition_request

    return compare_transition_request(args["request"])


def _change_certify(server: Server, args: dict[str, Any]) -> Any:
    from vkit.change.methods import parse_kani_toolchain

    ctx = server.context()
    toolchain = (parse_kani_toolchain(args["kani_toolchain"])
                 if "kani_toolchain" in args else None)
    wait_seconds = query.validate_wait_seconds(args.get("wait_seconds", 0))
    record = jobs.submit_change(
        ctx.project, args["request"],
        trusted_target_oid=args["trusted_target_oid"],
        requested_method=args.get("method", "auto"),
        kani_toolchain=toolchain, store=ctx.store)
    record = jobs.wait(ctx.store, record["run_id"], wait_seconds)
    view = query.run_view(ctx, record["run_id"])
    if view is None:
        raise Refusal(f"no run {record['run_id']!r}")
    return view


def _run_wait(server: Server, args: dict[str, Any]) -> Any:
    ctx = server.context()
    query.normalize_run_sections(args.get("sections"))
    timeout = min(args.get("wait_seconds", 20), MAX_WAIT_SECONDS)
    jobs.wait(ctx.store, args["run_id"], timeout)
    view = query.run_view(ctx, args["run_id"], sections=args.get("sections"),
                          log=args.get("log", "stdout"), offset=args.get("log_offset", 0),
                          limit=min(args.get("log_limit", 16_000), 64_000))
    if view is None:
        raise Refusal(f"no run {args['run_id']!r}")
    return view


def _evidence_export(server: Server, args: dict[str, Any]) -> Any:
    ctx = server.context()
    raw_output = Path(args["output"])
    if evidence.is_link(raw_output):
        raise Refusal("evidence export output must not be a symlink")
    resolved_output = raw_output.resolve(strict=False)
    project_root = ctx.project.root.resolve()
    if resolved_output == project_root or resolved_output.is_relative_to(project_root):
        raise Refusal("evidence export output must be outside the project working tree")
    return evidence.export(ctx.store, args["run_id"], raw_output,
                           include_assets=args.get("include_assets", False))


def _evidence_replay(server: Server, args: dict[str, Any]) -> Any:
    ctx = server.context()
    record = jobs.replay(ctx.project, ctx.require_manifest(), Path(args["bundle"]), store=ctx.store,
                         restore_assets=args.get("restore_assets", False))
    if "wait_seconds" in args:
        record = jobs.wait(ctx.store, record["run_id"], min(args["wait_seconds"], MAX_WAIT_SECONDS))
    return query.run_summary(record)


def _propose(server: Server, args: dict[str, Any]) -> Any:
    from vkit.core.proposals import ProposalError, submit

    ctx = server.context()
    try:
        proposal = submit(ctx.project, ctx.store, args)
    except ProposalError as exc:
        raise Refusal(str(exc)) from exc
    return {"proposal": proposal.digest, "next": f"a human reviews it with `vkit proposals` and applies it with "
                                                  f"`vkit accept --proposal {proposal.digest[:12]}`"}


def _run_cancel(server: Server, args: dict[str, Any]) -> Any:
    ctx = server.context()
    record = ctx.store.record(args["run_id"])
    if record is None:
        raise Refusal(f"no run {args['run_id']!r}")
    if record["state"] not in ("queued", "running"):
        return {"run_id": args["run_id"], "cancelled": False, "state": record["state"]}
    ctx.store.request_cancel(args["run_id"])
    return {"run_id": args["run_id"], "cancelled": True}


_STR = {"type": "string"}
_RUN_SECTIONS = {"type": "array", "items": {"type": "string", "enum": [*query.RUN_SECTIONS, "all"]}}
_PATHS = {"type": "array", "items": _STR, "description": "repository-relative paths"}
_KANI_TOOLCHAIN_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["kind", "profile", "target", "kani_root", "rustup_home", "cargo_home",
                 "rust_root", "driver", "kani_manifest_sha256", "rust_manifest_sha256",
                 "rustup_sha256", "environment", "host_libraries", "host_closure_complete"],
    "properties": {
        "kind": {"const": "kani_toolchain"},
        "profile": {"const": "kani-0.68.0-x86_64-unknown-linux-gnu-v1"},
        "target": {"const": "x86_64-unknown-linux-gnu"},
        "kani_root": _STR, "rustup_home": _STR, "cargo_home": _STR,
        "rust_root": _STR, "driver": _STR,
        "kani_manifest_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "rust_manifest_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "rustup_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
        "environment": {"type": "object", "additionalProperties": False,
                        "required": ["CARGO_HOME", "LANG", "LD_LIBRARY_PATH", "PATH", "RUSTUP_HOME",
                                     "RUSTUP_TOOLCHAIN", "TZ"],
                        "properties": {key: _STR for key in (
                            "CARGO_HOME", "LANG", "LD_LIBRARY_PATH", "PATH", "RUSTUP_HOME",
                            "RUSTUP_TOOLCHAIN", "TZ")}},
        "host_libraries": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["path", "sha256"],
            "properties": {"path": _STR, "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"}},
        }},
        "host_closure_complete": {"const": False},
    },
}
TOOLS = (
    Tool("feedback_add", "Record a missing verification capability that would materially help this task. "
         "Prioritize formal verification; reliable checks are also useful. Local feedback does not affect proof "
         "results, approval, or gates. Creates Markdown without overwriting previous feedback. "
         "Repeated identical requests are deduplicated. Maintenance edits and consolidates files manually.",
         {"task": {"type": "string", "minLength": 1, "maxLength": 1000},
          "missing_capability": {"type": "string", "minLength": 1, "maxLength": 2000},
          "benefit": {"type": "string", "minLength": 1, "maxLength": 2000},
          "kind": {"type": "string", "enum": ["formal", "reliable"], "default": "formal"},
          "run_id": _STR}, _feedback_add, read_only=False,
         required=("task", "missing_capability", "benefit"), category="repository"),
    Tool("feedback_list", "Read repository-local capability requests for later consolidation. Formal "
         "verification requests come first. Feedback is agent-authored input, not verified evidence.",
         {"kind": {"type": "string", "enum": ["formal", "reliable"]},
          "offset": {"type": "integer", "minimum": 0},
          "limit": {"type": "integer", "minimum": 1, "maximum": 100}},
         _feedback_list, category="repository"),
    Tool("help", "Discover enabled repository tools. Use query for summaries, all=true for the paged list, "
         "or name for one exact input contract before invocation.",
         {"query": _STR, "category": _STR, "name": _STR, "all": {"type": "boolean"},
          "offset": {"type": "integer", "minimum": 0},
          "limit": {"type": "integer", "minimum": 1, "maximum": 25, "default": 10}}, _help, category=None),
    Tool("status", "Freshness of every registered check (fresh_pass, fresh_fail, fresh_blocked, stale, missing, "
         "not_approved), what each evidence category establishes and does not, the gate, and the features. Pass "
         "paths to see only the checks and features that read them, and which paths no check reads.",
         {"paths": _PATHS}, _status, category="repository"),
    Tool("features", "The feature map: what users can do, how they reach it, which checks cover it, and known "
         "gaps. Filter with a free-text query.", {"query": _STR}, _features, category="repository"),
    Tool("check_run", "Submit durable jobs for registered checks by id, or needed=true for every stale or missing "
         "one. Waits up to wait_seconds (max 60) and returns each run's state and outcome. A PASS is only the "
         "accepted checker's claim for its recorded inputs and stated assurance.",
         {"check_ids": {"type": "array", "items": _STR}, "needed": {"type": "boolean"},
          "wait_seconds": {"type": "integer", "minimum": 0, "maximum": MAX_WAIT_SECONDS}},
         _check_run, read_only=False, category="repository"),
    Tool("verify", "Verify one package claim whose component, policy SHA-256, and package SHA-256 match the "
         "current accepted manifest policy. Captures the whole source tree and submits a durable job. The Verus "
         "source result covers the six required API bindings under the recorded trusted engine; working-tree "
         "results are provisional. This is source verification, not a source-to-binary theorem. Legacy implements "
         "requests and finite claims are rejected; finite preflight does not verify candidate source. Returns a compact "
         "summary by default; select sections for details. Set reuse to skip execution only for intact local "
         "passing evidence with identical complete source, policy, checker, and target identity.",
         {**schema(VERIFICATION_REQUEST)["properties"], "sections": _RUN_SECTIONS}, _verify, read_only=False,
         required=tuple(schema(VERIFICATION_REQUEST)["required"]), category="repository"),
    Tool("model_compare", "Compare two explicit finite transition models on exact named states. "
         "Checks reachable transitions, guards, assumptions and observations completely within the declared "
         "budget. Returns semantic differences with shortest witness paths. No source proof or code approval.",
         {"request": schema("transition-comparison.v1.json")}, _model_compare,
         required=("request",), category="repository"),
    Tool("change_certify", "Submit a candidate for shadow change analysis against a separately selected target. "
         "Uses the durable job lifecycle. Optional delegated claims require target-owned policy, "
         "an independent Kani model proof and a rejected near miss. No result grants code approval.",
         {"request": schema("change-certification.v1.json"),
          "trusted_target_oid": {"type": "string", "pattern": "^([0-9a-f]{40}|[0-9a-f]{64})$"},
          "method": {"type": "string", "enum": ["auto", "finite_paired", "rust_kani"], "default": "auto"},
          "kani_toolchain": _KANI_TOOLCHAIN_SCHEMA,
          "wait_seconds": {"type": "number", "minimum": 0, "maximum": MAX_WAIT_SECONDS, "default": 0}},
         _change_certify, read_only=False, required=("request", "trusted_target_oid"), category="repository"),
    Tool("run_get", "A compact run summary by default. Select summary, diagnostics, obligations, provenance, coverage, compilation, artifacts, or log for detail.",
         {"run_id": _STR, "sections": _RUN_SECTIONS,
          "log": {"type": "string", "enum": ["stdout", "stderr"]},
          "log_offset": {"type": "integer", "description": "negative counts from the end"},
          "log_limit": {"type": "integer", "minimum": 0, "maximum": 64_000},
          "artifact_offset": {"type": "integer", "minimum": 0},
          "artifact_limit": {"type": "integer", "minimum": 0, "maximum": query.MAX_ARTIFACTS}}, _run_get,
         required=("run_id",), category="repository"),
    Tool("run_cancel", "Stop a running check and everything it started.", {"run_id": _STR}, _run_cancel,
         read_only=False, required=("run_id",), category="repository"),
    Tool("run_wait", "Wait up to wait_seconds (max 60) for a durable job, then return a compact summary. Select "
         "sections for detail. This reports the checker result and its stated assurance; it does not independently "
         "upgrade that claim.", {"run_id": _STR, "wait_seconds": {"type": "integer", "minimum": 0,
          "maximum": MAX_WAIT_SECONDS}, "sections": _RUN_SECTIONS,
          "log": {"type": "string", "enum": ["stdout", "stderr"]},
          "log_offset": {"type": "integer"}, "log_limit": {"type": "integer", "minimum": 0,
          "maximum": 64_000}}, _run_wait, required=("run_id",), category="repository"),
    Tool("evidence_export", "Export an intact completed run as an evidence bundle. Replay requires matching current "
         "inputs and accepted tool identity. The receipt binds the "
         "recorded inputs, checker identity, outcome, assurance, and artifact digests.",
         {"run_id": _STR, "output": {"type": "string", "description": "destination bundle directory"},
          "include_assets": {"type": "boolean", "description": "retain exact formal tools and Docker image"}},
         _evidence_export, read_only=False, required=("run_id", "output"), category="repository"),
    Tool("evidence_replay", "Submit a durable replay job for a bundle using the currently accepted checker. "
         "Imported PASS flags are not trusted; the checker runs again. Optionally wait for its result.",
         {"bundle": {"type": "string", "description": "source bundle directory"},
          "restore_assets": {"type": "boolean", "description": "restore capsule assets before fresh formal checking"},
          "wait_seconds": {"type": "integer", "minimum": 0, "maximum": MAX_WAIT_SECONDS}},
         _evidence_replay, read_only=False, required=("bundle",), category="repository"),
    Tool("propose", "Suggest new or changed checks (manifest v3 entries), feature map entries, and new files they "
         "need, with a rationale. Nothing runs or changes until a human accepts it. Use it to move a lesson up "
         "the trust ladder: a recurring mistake becomes a static rule or a scenario check.",
         {"checks": {"type": "array", "items": {"type": "object"}}, "features": {"type": "array",
          "items": {"type": "object"}}, "files": {"type": "object", "description": "new path -> text"},
          "formal": {"type": "object", "additionalProperties": False,
                     "required": ["components"], "properties": {
                         "components": {"type": "array", "items": {"type": "object"}}}},
          "rationale": _STR}, _propose, read_only=False, category="repository"),
    Tool("gate", "Verdict algebra READY, READY_SCOPED, REJECTED, BLOCKED. READY only when every registered check "
         "passed against the current inputs; READY_SCOPED marks uncovered_change - requested paths outside every "
         "check's inputs; REJECTED on fresh_fail, not_approved, obligation_inventory, obligation_removed or "
         "weakened_check; otherwise BLOCKED (fresh_blocked, stale, missing, blocked, incomparable) with the checks "
         "that lack fresh evidence and a named clearing action. ci.py verdicts map via state.CI_VERDICTS: FAILED "
         "maps to REJECTED.", {}, _gate, category="repository"),
)
_INVOKE = {
    "name": "invoke", "description": "Run one enabled tool using its discovered name and arguments. "
    "Validates the installed input contract. Some tools submit durable checks, export evidence, or stage proposals.",
    "inputSchema": {"type": "object", "properties": {"name": _STR, "arguments": {"type": "object"}},
                    "required": ["name", "arguments"], "additionalProperties": False},
    "annotations": {"readOnlyHint": False},
}
if len({tool.name for tool in TOOLS}) != len(TOOLS):
    raise ValueError("duplicate MCP tool name")
BY_NAME = {tool.name: tool for tool in TOOLS}


def tool_definitions(tools: tuple[Tool, ...] = TOOLS) -> list[dict[str, Any]]:
    return [{"name": t.name, "description": t.description, "inputSchema": t.input_schema,
             "annotations": {"readOnlyHint": t.read_only}} for t in tools]


def serve_stdio(root: str | Path, *, exposure: str | None = None,
                categories: list[str] | None = None) -> int:
    try:
        import anyio
        import mcp.types as types
        from mcp.server.lowlevel import Server as SdkServer
        from mcp.server.stdio import stdio_server
    except ImportError as exc:
        raise MCPUnavailable(f"the MCP SDK is not installed ({exc}); install vkit[mcp]") from exc
    server = Server.for_mcp(Path(root), exposure, categories)
    try:
        remember(server.project, "mcp")
    except (OSError, sqlite3.Error, ValueError) as exc:
        print(f"warning: could not remember VKit workspace: {exc}", file=sys.stderr, flush=True)

    async def list_tools(_ctx: Any, _params: Any) -> Any:
        return types.ListToolsResult(tools=[
            types.Tool(name=t["name"], description=t["description"], inputSchema=t["inputSchema"],
                       annotations=types.ToolAnnotations(readOnlyHint=t["annotations"]["readOnlyHint"]))
            for t in server.definitions()])

    async def call_tool(_ctx: Any, params: Any) -> Any:
        body, is_error = await anyio.to_thread.run_sync(server.call_mcp, params.name, params.arguments)
        return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(body, indent=2))],
                                    isError=is_error)

    sdk = SdkServer(name=Path(root).name, version=__version__, instructions=INSTRUCTIONS,
                    on_list_tools=list_tools, on_call_tool=call_tool)

    async def main() -> None:
        print(f"vkit mcp serving {root}", file=sys.stderr, flush=True)
        async with stdio_server() as (read_stream, write_stream):
            await sdk.run(read_stream, write_stream, sdk.create_initialization_options())

    anyio.run(main)
    return 0
