"""Reads what a repository declares about building, testing and launching it, with provenance.
Nothing is executed except `--version` probes.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from vkit.runtime.nowindow import hidden_window
from vkit.runtime.paths import Project

MAX_PER_CATEGORY = 40

TEST_SCRIPT_NAMES = frozenset(
    {"test", "tests", "test:unit", "test:integration", "test:e2e", "test:watch"}
)

LAUNCH_SCRIPT_NAMES = frozenset({"start", "serve", "dev", "run", "preview"})

MAKE_TEST_TARGETS = frozenset({"test", "tests", "check", "unit", "unit-tests", "integration"})
MAKE_LAUNCH_TARGETS = frozenset({"serve", "start", "run", "dev", "server"})


class DiscoveryError(Exception):
    """A file could not be read; recorded as a gap rather than stopping the report."""


@dataclass(frozen=True)
class Provenance:
    """Where a fact was read from; `line` 0 means no single line."""

    file: str
    line: int
    detail: str = ""

    def to_json(self) -> dict[str, Any]:
        return {"file": self.file, "line": self.line, "detail": self.detail}


@dataclass(frozen=True)
class Prerequisite:
    """An executable a command needs, with whether this host has it."""

    name: str
    executable: str
    satisfied: bool
    detail: str

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "executable": self.executable,
            "satisfied": self.satisfied,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class DiscoveredCommand:
    """A command the repository describes. `argv` is a suggestion and has never been run."""

    id: str
    kind: str
    argv: tuple[str, ...]
    summary: str
    provenance: Provenance
    ambiguity: tuple[str, ...]
    prerequisites: tuple[Prerequisite, ...]
    runner: str

    @property
    def ambiguous(self) -> bool:
        return bool(self.ambiguity)

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "runner": self.runner,
            "argv": list(self.argv),
            "summary": self.summary,
            "provenance": self.provenance.to_json(),
            "ambiguity": list(self.ambiguity),
            "prerequisites": [p.to_json() for p in self.prerequisites],
        }

    def render(self) -> str:
        marks = []
        if self.ambiguous:
            marks.append("ambiguous")
        unmet = [p.name for p in self.prerequisites if not p.satisfied]
        if unmet:
            marks.append("missing:" + ",".join(unmet))
        suffix = f"  ({'; '.join(marks)})" if marks else ""
        return f"{self.id:28} {self.runner:9} {' '.join(self.argv)}{suffix}"


@dataclass(frozen=True)
class ToolVersion:
    """A version the repository declares, with the one measured on this host when known."""

    name: str
    declared: str | None
    measured: str | None
    source: str
    satisfied: bool | None

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "declared": self.declared,
            "measured": self.measured,
            "source": self.source,
            "satisfied": self.satisfied,
        }


@dataclass(frozen=True)
class PythonTestConfig:
    file: str
    runner: str


@dataclass(frozen=True)
class PythonTestConfigs:
    declarations: tuple[PythonTestConfig, ...]
    failures: tuple[tuple[str, str], ...]

    @property
    def runners(self) -> set[str]:
        return {config.runner for config in self.declarations}

    @property
    def failed_files(self) -> set[str]:
        return {name for name, _ in self.failures}


@dataclass
class Inspection:
    """Everything found in one repository, with `gaps` for what could not be determined."""

    project: Project
    ecosystem: list[str] = field(default_factory=list)
    commands: list[DiscoveredCommand] = field(default_factory=list)
    test_configuration: list[str] = field(default_factory=list)
    ci_commands: list[DiscoveredCommand] = field(default_factory=list)
    tools: list[ToolVersion] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)
    files_read: list[str] = field(default_factory=list)
    truncated: bool = False

    def by_kind(self, kind: str) -> list[DiscoveredCommand]:
        return [c for c in self.commands if c.kind == kind]

    def to_json(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "command": "project inspect",
            "project": str(self.project.root),
            "ecosystem": list(self.ecosystem),
            "commands": [c.to_json() for c in self.commands],
            "test_configuration": list(self.test_configuration),
            "ci_commands": [c.to_json() for c in self.ci_commands],
            "tools": [t.to_json() for t in self.tools],
            "gaps": list(self.gaps),
            "files_read": list(self.files_read),
            "truncated": self.truncated,
        }

    def render(self) -> str:
        lines = [f"project : {self.project.root}", f"kind     : {', '.join(self.ecosystem) or 'unknown'}"]
        if self.test_configuration:
            lines.append(f"tests   : {', '.join(self.test_configuration)}")
        if self.commands:
            lines.append("")
            lines.append("commands")
            for command in self.commands:
                lines.append(f"  {command.render()}")
        if self.ci_commands:
            lines.append("")
            lines.append("ci")
            for command in self.ci_commands:
                lines.append(f"  {command.render()}")
        if self.tools:
            lines.append("")
            lines.append("tools")
            for tool in self.tools:
                declared = tool.declared or "-"
                measured = tool.measured or "-"
                lines.append(f"  {tool.name:10} declared {declared:12} measured {measured}")
        if self.gaps:
            lines.append("")
            lines.append("gaps")
            lines.extend(f"  {gap}" for gap in self.gaps)
        lines.append("")
        lines.append("nothing was executed and nothing was installed")
        return "\n".join(lines)


def _read_text(root: Path, relative: str) -> str | None:
    """Read a repository file, or None if absent."""
    path = root / relative
    if not path.is_file():
        return None
    try:
        if path.stat().st_size > 1_048_576:
            raise DiscoveryError(f"{relative} exceeds 1 MiB")
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise DiscoveryError(f"cannot read {relative}: {exc}") from exc


def _line_of(text: str, needle: str) -> int:
    """The 1-based line where `needle` first appears, or 0."""
    for index, line in enumerate(text.splitlines(), start=1):
        if needle in line:
            return index
    return 0


def _probe_version(executable: str, args: tuple[str, ...] = ("--version",)) -> str | None:
    """First line of `<executable> --version`, or None. The only subprocess discovery runs."""
    found = shutil.which(executable)
    if found is None:
        return None
    try:
        done = subprocess.run(
            [found, *args], stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
            errors="replace", timeout=15, check=False,
            **hidden_window(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    output = (done.stdout or done.stderr or "").strip()
    if not output:
        return None
    return output.splitlines()[0][:120]


def _executable_prerequisites(names: Iterable[str]) -> tuple[Prerequisite, ...]:
    prerequisites = []
    for name in names:
        executable = shutil.which(name)
        prerequisites.append(Prerequisite(
            name=name,
            executable=name,
            satisfied=executable is not None,
            detail=executable or f"{name!r} is not on PATH",
        ))
    return tuple(prerequisites)


INSTALL_SCRIPT_NAMES = frozenset(
    {"preinstall", "install", "postinstall", "prepare", "prepublish",
     "prepublishonly", "prepack", "postpack", "dependencies"}
)

_SCRIPT_DIRECTORIES = frozenset({"pre", "post", "pretest", "posttest", "predocs"})


def _npm_script_kind(name: str) -> str | None:
    base = name.split(":")[0].lower()
    if name.lower() in TEST_SCRIPT_NAMES or base in ("test", "tests"):
        return "test"
    if name.lower() in LAUNCH_SCRIPT_NAMES:
        return "launch"
    if base in ("build", "compile", "bundle"):
        return "build"
    if base in ("lint", "eslint", "typecheck"):
        return "lint"
    if base in ("format", "fmt", "prettier"):
        return "format"
    return None


def _read_package_json(root: Path, inspection: Inspection, test_configs: PythonTestConfigs) -> None:
    text = _read_text(root, "package.json")
    if text is None:
        return
    if "node" not in inspection.ecosystem:
        inspection.ecosystem.append("node")
    try:
        document = json.loads(text)
    except json.JSONDecodeError as exc:
        inspection.gaps.append(f"package.json is not valid JSON: {exc}")
        return
    if not isinstance(document, dict):
        inspection.gaps.append("package.json does not contain an object")
        return

    inspection.files_read.append("package.json")

    engines = document.get("engines")
    if isinstance(engines, dict) and isinstance(engines.get("node"), str):
        declared = engines["node"]
        measured = _probe_version("node")
        inspection.tools.append(
            ToolVersion(
                name="node",
                declared=declared,
                measured=measured,
                source="package.json:engines.node",
                satisfied=_node_range_satisfied(declared, measured),
            )
        )

    scripts = document.get("scripts")
    if not isinstance(scripts, dict):
        inspection.gaps.append("package.json declares no scripts, so no node command is discoverable")
        return

    runners = test_configs.runners
    found_test = False
    for name, command in scripts.items():
        if not isinstance(name, str) or not isinstance(command, str):
            continue
        lowered = name.lower()
        if lowered in INSTALL_SCRIPT_NAMES:
            inspection.commands.append(
                DiscoveredCommand(
                    id=f"npm:{name}",
                    kind="install",
                    argv=("npm", "run", name),
                    summary=command.strip()[:160],
                    provenance=Provenance(
                        "package.json", _line_of(text, f'"{name}"'), f"scripts.{name}"
                    ),
                    ambiguity=(
                        "npm runs this automatically during `npm install`; vkit never "
                        "runs it, and enrolling must not make it run either",
                    ),
                    prerequisites=_executable_prerequisites(("npm", "node")),
                    runner="npm",
                )
            )
            continue
        base = name.split(":")[0].lower()
        if base in _SCRIPT_DIRECTORIES:
            continue
        kind = _npm_script_kind(name)
        if kind is None:
            continue
        if kind == "test":
            found_test = True
        ambiguity: list[str] = []
        if kind == "test" and runners:
            ambiguity.append(
                "this repository also configures " + ", ".join(sorted(runners))
                + f", so `npm run {name}` and that runner are different entry points"
            )
        if command.strip() == "":
            continue
        inspection.commands.append(
            DiscoveredCommand(
                id=f"npm:{name}",
                kind=kind,
                argv=("npm", "run", name),
                summary=command.strip()[:160],
                provenance=Provenance(
                    "package.json",
                    _line_of(text, f'"{name}"'),
                    f"scripts.{name}",
                ),
                ambiguity=tuple(ambiguity),
                prerequisites=_executable_prerequisites(("npm", "node")),
                runner="npm",
            )
        )
    if not found_test and not runners and not test_configs.failures:
        inspection.gaps.append(
            "package.json has scripts but none of them is a test entry point, "
            "and no test configuration file was found; the repository declares no test command"
        )


def _node_range_satisfied(declared: str, measured: str | None) -> bool | None:
    """Whether this node meets a `>=X`/`<Y`/`<=Y` or `X` major range; None for anything else."""
    if measured is None:
        return None
    match = re.search(r"v?(\d+)\.", measured)
    if match is None:
        return None
    have = int(match.group(1))
    floor = re.search(r">=\s*v?(\d+)", declared)
    ceiling_lt = re.search(r"<(?!=)\s*v?(\d+)", declared)
    ceiling_le = re.search(r"<=\s*v?(\d+)", declared)
    if floor is not None or ceiling_lt is not None or ceiling_le is not None:
        if floor is not None and have < int(floor.group(1)):
            return False
        if ceiling_lt is not None and have >= int(ceiling_lt.group(1)):
            return False
        if ceiling_le is not None and have > int(ceiling_le.group(1)):
            return False
        return True
    major = re.fullmatch(r"[\^~]?\s*v?(\d+)(?:\.x)?", declared.strip())
    if major is not None:
        return have == int(major.group(1))
    return None


_PYTEST_SECTION = re.compile(r"^\[(?:tool:pytest|pytest)\]", re.MULTILINE)
_TOX_TESTENV = re.compile(r"^\[testenv(?:\s*:[^\]]+)?\]", re.MULTILINE)


def _read_python_config(root: Path, inspection: Inspection, test_configs: PythonTestConfigs) -> None:
    pyproject = None
    if "pyproject.toml" not in test_configs.failed_files:
        pyproject = _read_text(root, "pyproject.toml")
    if pyproject is not None:
        try:
            document = tomllib.loads(pyproject)
        except tomllib.TOMLDecodeError as exc:
            inspection.gaps.append(f"pyproject.toml is not valid TOML: {exc}")
            document = {}
        if document:
            if "python" not in inspection.ecosystem:
                inspection.ecosystem.append("python")
            inspection.files_read.append("pyproject.toml")
            project = document.get("project")
            if isinstance(project, dict):
                requires = project.get("requires-python")
                if isinstance(requires, str):
                    inspection.tools.append(
                        ToolVersion(
                            name="python",
                            declared=requires,
                            measured=f"{sys.version_info.major}.{sys.version_info.minor}",
                            source="pyproject.toml:project.requires-python",
                            satisfied=_python_spec_satisfied(requires),
                        )
                    )
            tool_table = document.get("tool")
            if isinstance(tool_table, dict) and "tox" in tool_table:
                inspection.test_configuration.append("pyproject.toml [tool.tox]")

    labels = {
        "pyproject.toml": "pyproject.toml [tool.pytest.ini_options]",
        "pytest.ini": "pytest.ini",
        "tox.ini": "tox.ini",
        "setup.cfg": "setup.cfg [tool:pytest]",
    }
    seen_runners: set[str] = set()
    for config in test_configs.declarations:
        name = config.file
        text = _read_text(root, name)
        if text is None:
            continue
        if "python" not in inspection.ecosystem:
            inspection.ecosystem.append("python")
        inspection.files_read.append(name)
        label = labels[name]
        inspection.test_configuration.append(label)
        if config.runner in seen_runners:
            continue
        seen_runners.add(config.runner)
        if config.runner == "tox":
            argv = ("tox",)
            line = _line_of(text, "[testenv")
            prerequisites = ("python", "tox")
        else:
            argv = ("python", "-m", "pytest")
            needle = "[tool.pytest.ini_options]" if name == "pyproject.toml" else (
                "[tool:pytest]" if "[tool:pytest]" in text else "[pytest]"
            )
            line = _line_of(text, needle)
            prerequisites = ("python", "pytest")
        inspection.commands.append(
            DiscoveredCommand(
                id=f"{config.runner}:configured",
                kind="test",
                argv=argv,
                summary=f"test configuration present in {name}",
                provenance=Provenance(name, line, label),
                ambiguity=(),
                prerequisites=_executable_prerequisites(prerequisites),
                runner=config.runner,
            )
        )

    make = _read_makefile(root)
    if make is not None:
        _add_make_commands(*make, inspection)


def _python_spec_satisfied(declared: str) -> bool | None:
    """Whether this interpreter meets a `>=`/`<` requires-python bound; None for anything else."""
    floor = re.search(r">=\s*(\d+)(?:\.(\d+))?", declared)
    ceiling = re.search(r"<(?!=)\s*(\d+)(?:\.(\d+))?", declared)
    if floor is None and ceiling is None:
        return None
    current = (sys.version_info.major, sys.version_info.minor)
    if floor is not None and current < (int(floor.group(1)), int(floor.group(2) or 0)):
        return False
    return ceiling is None or current < (int(ceiling.group(1)), int(ceiling.group(2) or 0))


_MAKE_TARGET = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)\s*:(?!=)")


def _read_makefile(root: Path) -> tuple[str, str] | None:
    for name in ("Makefile", "makefile", "GNUmakefile"):
        text = _read_text(root, name)
        if text is not None:
            return name, text
    return None


def _add_make_commands(name: str, text: str, inspection: Inspection) -> None:
    if "make" not in inspection.ecosystem:
        inspection.ecosystem.append("make")
    inspection.files_read.append(name)
    lines = text.splitlines()
    seen: set[str] = set()
    for index, line in enumerate(lines, start=1):
        match = _MAKE_TARGET.match(line)
        if match is None:
            continue
        target = match.group(1)
        if target in seen:
            continue
        seen.add(target)
        kind = (
            "test" if target in MAKE_TEST_TARGETS
            else "launch" if target in MAKE_LAUNCH_TARGETS
            else "build" if target in ("build", "all", "compile")
            else None
        )
        if kind is None:
            continue
        recipe = _make_recipe(lines, index)
        inspection.commands.append(
            DiscoveredCommand(
                id=f"make:{target}",
                kind=kind,
                argv=("make", target),
                summary=recipe[:160],
                provenance=Provenance(name, index, f"target {target}"),
                ambiguity=(
                    ("the target body was not found in the file, so what it does is "
                     "not established",)
                    if not recipe else ()
                ),
                prerequisites=_executable_prerequisites(("make",)),
                runner="make",
            )
        )


def _make_recipe(lines: list[str], start: int) -> str:
    """The first recipe line following a target at 1-based line `start`, or ""."""
    for follow in lines[start:]:
        if not follow.startswith(("\t", " ")):
            break
        stripped = follow.strip()
        if stripped:
            return stripped
    return ""


_WORKFLOW_RUN = re.compile(r"^\s*(?:-\s*)?run:\s*(?:\|[-+]?\s*)?(.*)$")


def _read_workflows(root: Path, inspection: Inspection) -> None:
    base = root / ".github" / "workflows"
    if not base.is_dir():
        return
    workflow_files = sorted(base.glob("*.y*ml"))
    if not workflow_files:
        return
    for path in workflow_files:
        relative = path.relative_to(root).as_posix()
        try:
            text = _read_text(root, relative)
        except DiscoveryError as exc:
            inspection.gaps.append(str(exc))
            continue
        if text is None:
            continue
        inspection.files_read.append(relative)
        for index, line in enumerate(text.splitlines(), start=1):
            match = _WORKFLOW_RUN.match(line)
            if match is None:
                continue
            command = match.group(1).strip()
            if not command or command.startswith(("${{", "echo")):
                continue
            kind = _ci_kind(command)
            if kind is None:
                continue
            inspection.ci_commands.append(
                DiscoveredCommand(
                    id=f"ci:{path.stem}:{index}",
                    kind=kind,
                    argv=("sh", "-c", command) if os.name != "nt" else ("cmd", "/c", command),
                    summary=command[:160],
                    provenance=Provenance(relative, index, "workflow step"),
                    ambiguity=(
                        ("this is a CI shell line, not a local command; the runner's "
                         "working directory and installed tools may differ from a "
                         "developer machine",)
                    ),
                    prerequisites=_executable_prerequisites(
                        _tools_named_in(command) or ("git",)
                    ),
                    runner="workflow",
                )
            )
    if not inspection.ci_commands:
        inspection.gaps.append(
            f".github/workflows has {len(workflow_files)} workflow file(s) "
            "but none names a recognizable test, build or launch command"
        )


def _ci_kind(command: str) -> str | None:
    lowered = command.lower()
    if any(word in lowered for word in ("pytest", "npm test", "npm run test", "yarn test",
                                        "go test", "cargo test", "make test", "tox", "jest",
                                        "vitest", "unittest")):
        return "test"
    if "npm run build" in lowered or lowered.startswith("make ") or "cargo build" in lowered:
        return "build"
    if lowered.startswith("npm start") or lowered.startswith("npm run dev"):
        return "launch"
    return None


def _tools_named_in(command: str) -> tuple[str, ...]:
    """Executables a CI line names, from a closed list."""
    words = set(re.findall(r"[A-Za-z0-9_.-]+", command))
    known = {"python", "python3", "node", "npm", "npx", "yarn", "pnpm", "go", "cargo",
             "make", "tox", "pytest", "dotnet", "deno", "bun"}
    return tuple(sorted(words & known))


def _python_test_configs(root: Path) -> PythonTestConfigs:
    configs = []
    failures = []
    for name in ("pyproject.toml", "pytest.ini", "tox.ini", "setup.cfg"):
        try:
            text = _read_text(root, name)
        except DiscoveryError as exc:
            failures.append((name, str(exc)))
            continue
        if not text:
            continue
        if name == "pyproject.toml":
            try:
                document = tomllib.loads(text)
            except tomllib.TOMLDecodeError:
                continue
            tool = document.get("tool")
            pytest = tool.get("pytest") if isinstance(tool, dict) else None
            if isinstance(pytest, dict) and isinstance(pytest.get("ini_options"), dict):
                configs.append(PythonTestConfig(name, "pytest"))
        elif name in ("pytest.ini", "setup.cfg"):
            if _PYTEST_SECTION.search(text):
                configs.append(PythonTestConfig(name, "pytest"))
        elif name == "tox.ini":
            if _PYTEST_SECTION.search(text):
                configs.append(PythonTestConfig(name, "pytest"))
            if _TOX_TESTENV.search(text):
                configs.append(PythonTestConfig(name, "tox"))
    return PythonTestConfigs(tuple(configs), tuple(failures))


def inspect_repository(project: Project) -> Inspection:
    """Read every supported project file. Each reader is independent, so one failure adds a gap and
    the rest still run.
    """
    inspection = Inspection(project=project, ecosystem=[])

    test_configs = _python_test_configs(project.root)
    inspection.gaps.extend(message for _, message in test_configs.failures)

    for step in (
        lambda: _read_package_json(project.root, inspection, test_configs),
        lambda: _read_python_config(project.root, inspection, test_configs),
        lambda: _read_workflows(project.root, inspection),
    ):
        try:
            step()
        except DiscoveryError as exc:
            inspection.gaps.append(str(exc))
        except Exception as exc:  # noqa: BLE001 - a reader must not take the report down
            inspection.gaps.append(f"inspection step failed: {exc}")

    if not inspection.ecosystem:
        inspection.gaps.append(
            "no supported project file was found (looked for package.json, "
            "pyproject.toml, setup.cfg, tox.ini, pytest.ini and Makefile)"
        )
    if not inspection.commands:
        inspection.gaps.append(
            "no runnable test, build or launch command could be derived; "
            "a check must be written before this repository has evidence"
        )

    inspection.files_read = sorted(set(inspection.files_read))
    inspection.test_configuration = sorted(set(inspection.test_configuration))
    _bound(inspection)
    return inspection


_PRIORITY = ("test", "install", "launch", "build", "lint", "format", "ci")


def _bound(inspection: Inspection) -> None:
    """Cap each command list at MAX_PER_CATEGORY, dropping the lowest-priority kinds first."""
    for label, collection in (("commands", inspection.commands), ("CI commands", inspection.ci_commands)):
        if len(collection) <= MAX_PER_CATEGORY:
            continue
        kept: list[DiscoveredCommand] = []
        dropped: list[DiscoveredCommand] = []
        for kind in _PRIORITY:
            room = MAX_PER_CATEGORY - len(kept)
            of_kind = [c for c in collection if c.kind == kind]
            kept.extend(of_kind[:room])
            dropped.extend(of_kind[room:])
            if room > 0 and len(of_kind) > room and kind in ("test", "install", "launch"):
                inspection.gaps.append(
                    f"more than {room} {kind} commands were discovered; some are not shown"
                )
        dropped.extend(c for c in collection if c.kind not in _PRIORITY)
        inspection.truncated = True
        kinds = sorted({c.kind for c in dropped})
        spared = [k for k in ("test", "install", "launch") if k in kinds]
        if spared:
            inspection.gaps.append(
                f"more than {MAX_PER_CATEGORY} {label} were discovered; "
                f"{len(dropped)} of kind {', '.join(kinds)} are not shown, "
                f"including {len([c for c in dropped if c.kind in spared])} "
                f"{'/'.join(spared)} command(s). The bound has no room for them."
            )
        else:
            inspection.gaps.append(
                f"more than {MAX_PER_CATEGORY} {label} were discovered; "
                f"{len(dropped)} of kind {', '.join(kinds)} are not shown. "
                "Test, install and launch commands are never dropped by this bound"
            )
        if label == "commands":
            inspection.commands = kept
        else:
            inspection.ci_commands = kept
