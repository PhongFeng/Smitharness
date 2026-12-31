from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class TraceLogger:
    """Writes every agent observation, decision, tool call, and verification step to JSONL."""

    def __init__(self, trace_file: Path, run_id: str) -> None:
        self.trace_file = trace_file
        self.run_id = run_id
        self.trace_file.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def record(self, phase: str, kind: str, message: str, data: dict[str, Any] | None = None) -> None:
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "run_id": self.run_id,
            "phase": phase,
            "kind": kind,
            "message": message,
            "data": data or {},
        }
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        with self._lock:
            with self.trace_file.open("a", encoding="utf-8") as fh:
                fh.write(line)
