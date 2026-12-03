"""Report every comment in vkit's Python source as a SARIF finding.

A comment is where an agent justifies code instead of fixing it. vkit's own `no-comments` check runs this and
fails on any comment that is not in the baseline a human pinned. Tool directives (`noqa`, `type:`, `pragma:`,
`ruff:`, `fmt:`) and shebangs are not prose and are not reported.
"""
from __future__ import annotations

import io
import json
import sys
import tokenize
from pathlib import Path

_EXEMPT_PREFIXES = ("noqa", "type:", "pragma:", "ruff:", "fmt:")
_SKIPPED_DIRS = frozenset({"_dafny_gen"})


def findings(root: Path) -> list[dict]:
    results = []
    paths = [root] if root.is_file() else sorted(
        path for path in root.rglob("*.py")
        if not (_SKIPPED_DIRS & set(path.parts))
    )
    for path in paths:
        source = path.read_text(encoding="utf-8")
        try:
            tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
        except tokenize.TokenError as exc:
            message, position = exc.args
            line = position[0] if isinstance(position, tuple) and position else 1
            results.append({"ruleId": "no-comments", "message": {"text": f"tokenize error: {message}"},
                            "locations": [{"physicalLocation": {"artifactLocation": {"uri": path.as_posix()},
                                                                "region": {"startLine": line}}}]})
            continue
        for token in tokens:
            if token.type != tokenize.COMMENT:
                continue
            if token.start == (1, 0) and token.string.startswith("#!"):
                continue
            text = token.string.lstrip("#").strip()
            if text.lower().startswith(_EXEMPT_PREFIXES):
                continue
            results.append({"ruleId": "no-comments", "message": {"text": text},
                            "locations": [{"physicalLocation": {"artifactLocation": {"uri": path.as_posix()},
                                                                "region": {"startLine": token.start[0]}}}]})
    return results


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) not in (1, 2):
        print("usage: comment_lint.py <path> [sarif-output]", file=sys.stderr)
        return 2
    target = Path(args[0])
    if not target.exists():
        print(f"path not found: {target}", file=sys.stderr)
        return 2
    report = {"version": "2.1.0", "runs": [{"tool": {"driver": {"name": "vkit-comment-lint"}},
                                             "results": findings(target)}]}
    rendered = json.dumps(report, indent=2)
    if len(args) == 2:
        Path(args[1]).write_text(rendered, encoding="utf-8")
    elif report["runs"][0]["results"]:
        print(rendered)
    return 1 if report["runs"][0]["results"] else 0


if __name__ == "__main__":
    sys.exit(main())
