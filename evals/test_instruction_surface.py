#!/usr/bin/env python3
"""Regression for entrypoint size."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    entry = (ROOT / "SKILL.md").read_text(encoding="utf-8")
    entry_bytes = len(entry.encode("utf-8"))
    entry_lines = len(entry.splitlines())
    assert entry_bytes <= 16_384, f"remote-gpu-trainer entrypoint grew to {entry_bytes} bytes"
    assert entry_lines <= 190, f"remote-gpu-trainer entrypoint grew to {entry_lines} lines"

    print(f"REMOTE_INSTRUCTION_SURFACE_OK bytes={entry_bytes} lines={entry_lines}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
