from __future__ import annotations

from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from helpers import NO_WINDOW, git
from vkit.change.certification import ChangeCertificationRequest, FiniteContract, IntentRevision
from vkit.change.paired_profiles import identify_environment
from vkit.core.store import write_json

POLICY_PATH = "verification/change-intents/accepted.v1.json"
SEMANTIC_ROLES = ("binding", "codec", "observation", "environment")


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode()


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def git_output(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-c", "user.email=t@vkit", "-c", "user.name=t", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
        **NO_WINDOW,
    )
    return result.stdout.strip()


def git_commit(root: Path, message: str, *paths: str) -> str:
    git(root, "add", *(paths or (".",)))
    git(root, "commit", "-qm", message)
    return git_output(root, "rev-parse", "HEAD")


def resolve_language_tools(language: str) -> tuple[Path | None, Path | None]:
    if language == "python":
        return None, Path(sys.executable).resolve()
    if language == "rust":
        raw = os.environ.get("VKIT_TEST_RUSTC")
        if raw is None:
            rustup = shutil.which("rustup")
            if rustup is not None:
                result = subprocess.run(
                    [rustup, "which", "rustc"],
                    capture_output=True,
                    text=True,
                    check=False,
                    **NO_WINDOW,
                )
                if result.returncode == 0:
                    raw = result.stdout.strip()
            raw = raw or shutil.which("rustc")
        if raw is None or not Path(raw).is_file():
            pytest.skip("Rust compiler is unavailable; set VKIT_TEST_RUSTC to its executable")
        return Path(raw).resolve(), None
    compiler = os.environ.get("VKIT_TEST_TSC")
    runtime = shutil.which("node")
    if compiler is None or not Path(compiler).is_file() or runtime is None:
        pytest.skip("native TypeScript compiler or Node is unavailable; set VKIT_TEST_TSC")
    return Path(compiler).resolve(), Path(runtime).resolve()


def binding_source(language: str, delta: int) -> tuple[str, str]:
    if language == "rust":
        return "candidate.rs", f"pub fn convert(value: u32) -> u32 {{ value + {delta} }}\n"
    if language == "typescript":
        return "candidate.ts", f"export function convert(value: number): number {{ return value + {delta}; }}\n"
    return "candidate.py", f"def convert(value):\n    return value + {delta}\n"


def domain_json(
    *,
    binding: str = "ledger::reserve",
    inputs: tuple[str, ...] | list[str] = ("x", "y"),
    observations: tuple[str, ...] | list[str] = ("zero", "one", "two"),
    codec_sha256: str = "a" * 64,
    observation_sha256: str = "b" * 64,
    environment_sha256: str = "c" * 64,
    **changes: object,
) -> dict:
    value: dict[str, object] = {
        "binding": binding,
        "inputs": list(inputs),
        "observations": list(observations),
        "codec_sha256": codec_sha256,
        "observation_sha256": observation_sha256,
        "environment_sha256": environment_sha256,
    }
    value.update(changes)
    return value


def contract_json(
    outputs: dict[str, list[str]],
    *,
    admissible: tuple[str, ...] | list[str] | None = None,
    domain_raw: dict | None = None,
) -> dict:
    return {
        "domain": domain_raw if domain_raw is not None else domain_json(),
        "admissible_inputs": list(outputs.keys() if admissible is None else admissible),
        "allowed_outputs": [
            {"input": token, "outputs": list(values)} for token, values in outputs.items()
        ],
    }


def request_json(
    contract_raw: dict,
    *,
    base_oid: str = "1" * 40,
    candidate_oid: str = "2" * 40,
    intent_sha256: str = "d" * 64,
) -> dict:
    return {
        "schema_version": 1,
        "base_oid": base_oid,
        "candidate_oid": candidate_oid,
        "intent_sha256": intent_sha256,
        "claim": {"kind": "finite_contract", "contract": contract_raw},
    }


def parse_finite_contract(contract_raw: dict) -> FiniteContract:
    return ChangeCertificationRequest.from_json(request_json(contract_raw)).claim


def intent_revision_json(
    contract_raw: dict,
    *,
    source: str = "requirements.md#choice",
    statement: str = "Return one of the listed values for each input.",
    binding_sha256: str = "d" * 64,
    artifact_prefix: str = "",
) -> dict:
    dom = contract_raw["domain"]
    hashes = {
        "binding": binding_sha256,
        "codec": dom["codec_sha256"],
        "observation": dom["observation_sha256"],
        "environment": dom["environment_sha256"],
    }
    return {
        "schema_version": 1,
        "requirement": {"source": source, "statement": statement},
        "contract": contract_raw,
        "artifacts": {
            role: {"path": f"{artifact_prefix}{role}.json", "sha256": hashes[role]}
            for role in SEMANTIC_ROLES
        },
    }


def make_intent_revision(contract_raw: dict, **kwargs: object) -> IntentRevision:
    return IntentRevision.from_json(intent_revision_json(contract_raw, **kwargs))


def build_paired_repo(
    tmp_path: Path,
    *,
    language: str,
    candidate_delta: int,
    outputs: dict[str, list[str]],
    semantic_changes: dict[str, object] | None = None,
    candidate_source: str | None = None,
    wrong_tool_pin: bool = False,
    inputs: tuple[str, ...] = ("0", "1"),
    observations: tuple[str, ...] = ("0", "1", "2", "3"),
) -> tuple[Path, str, dict]:
    root = tmp_path / "repo"
    root.mkdir(parents=True)
    git(root, "init", "-q")

    compiler, runtime = resolve_language_tools(language)
    environment = json.loads(json.dumps(identify_environment(language, compiler=compiler, runtime=runtime)))
    if wrong_tool_pin:
        role = "runtime" if language == "python" else "compiler"
        environment["tools"][role]["sha256"] = "0" * 64
    source_map = {"rust": "candidate.rs", "python": "candidate.py", "typescript": "candidate.ts"}
    semantic: dict[str, object] = {
        "binding": {
            "schema_version": 1,
            "kind": "u32_function",
            "language": language,
            "source": source_map[language],
            "symbol": "convert",
        },
        "codec": {"schema_version": 1, "kind": "u32_le"},
        "observation": {"schema_version": 1, "kind": "u32_return"},
        "environment": environment,
    }
    if semantic_changes:
        semantic.update(semantic_changes)
    raw_artifacts = {role: json_bytes(value) for role, value in semantic.items()}
    hashes = {role: sha256_bytes(raw) for role, raw in raw_artifacts.items()}
    dom = domain_json(
        binding="example::convert",
        inputs=inputs,
        observations=observations,
        codec_sha256=hashes["codec"],
        observation_sha256=hashes["observation"],
        environment_sha256=hashes["environment"],
    )
    ctr = contract_json(dict(sorted(outputs.items())), admissible=inputs, domain_raw=dom)
    revision = make_intent_revision(
        ctr,
        source="requirements.md#conversion",
        statement="The conversion may return any listed value for each input.",
        binding_sha256=hashes["binding"],
        artifact_prefix="verification/semantics/",
    )
    for role, content in raw_artifacts.items():
        path = root / f"verification/semantics/{role}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    revision_path = root / f"verification/change-intents/{revision.digest}.v1.json"
    revision_path.parent.mkdir(parents=True, exist_ok=True)
    revision_path.write_bytes(json_bytes(revision.to_json()))
    (root / POLICY_PATH).write_bytes(json_bytes({"schema_version": 1, "accepted": [revision.digest]}))

    source_name, base_source = binding_source(language, 0)
    source = root / source_name
    source.write_text(base_source, encoding="utf-8")
    target_oid = git_commit(root, "accepted target")

    _, generated_candidate = binding_source(language, candidate_delta)
    comment = {"rust": "// candidate revision\n", "python": "# candidate revision\n",
               "typescript": "// candidate revision\n"}[language]
    source.write_text(
        candidate_source if candidate_source is not None else generated_candidate + comment,
        encoding="utf-8",
    )
    candidate_oid = git_commit(root, "candidate", source_name)
    request = request_json(
        revision.contract.to_json(),
        base_oid=target_oid,
        candidate_oid=candidate_oid,
        intent_sha256=revision.digest,
    )
    return root, target_oid, request


def build_intent_repo(
    tmp_path: Path,
    *,
    object_format: str = "sha1",
    change_revision=None,
    change_target=None,
) -> tuple[Path, str, dict, dict, str]:
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", f"--object-format={object_format}")
    hashes = {}
    for role in SEMANTIC_ROLES:
        content = f'{{"role":"{role}"}}\n'.encode()
        target = root / f"verification/semantics/{role}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        hashes[role] = sha256_bytes(content)
    dom = domain_json(
        binding="example::choose",
        inputs=("x", "y"),
        observations=("allow", "deny", "other"),
        codec_sha256=hashes["codec"],
        observation_sha256=hashes["observation"],
        environment_sha256=hashes["environment"],
    )
    ctr = contract_json({"x": ["allow", "deny"]}, admissible=("x",), domain_raw=dom)
    revision_raw = intent_revision_json(
        ctr,
        source="requirements.md#choice",
        statement="Either allow or deny is legal.",
        binding_sha256=hashes["binding"],
        artifact_prefix="verification/semantics/",
    )
    if change_revision:
        change_revision(revision_raw)
    revision = IntentRevision.from_json(revision_raw)
    revision_path = f"verification/change-intents/{revision.digest}.v1.json"
    write_json(root / revision_path, revision.to_json())
    write_json(root / POLICY_PATH, {"schema_version": 1, "accepted": [revision.digest]})
    (root / "candidate.rs").write_text("pub fn choose() -> bool { true }\n", encoding="utf-8")
    if change_target:
        change_target(root, revision_path, revision_raw)
    target_oid = git_commit(root, "accept intent in target")
    (root / "candidate.rs").write_text("pub fn choose() -> bool { false }\n", encoding="utf-8")
    candidate_oid = git_commit(root, "change application source")
    request = request_json(
        deepcopy(revision_raw["contract"]),
        base_oid=target_oid,
        candidate_oid=candidate_oid,
        intent_sha256=revision.digest,
    )
    return root, target_oid, request, revision_raw, revision_path
