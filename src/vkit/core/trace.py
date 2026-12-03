from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any


def emit_trace(event: str, **fields: Any) -> None:
    target = os.environ.get("VKIT_TRACE_LOG")
    if not target:
        return
    record = {"event": event, "ts": round(time.time(), 6), **fields}
    path = Path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as out:
        out.write(json.dumps(record, sort_keys=True) + "\n")
