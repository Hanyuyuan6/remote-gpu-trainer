#!/usr/bin/env python3
"""Drift check: every scenario's answer still has its file and entry, and no page points at a missing file.

Usage: python3 evals/run_evals.py        exits 1 on a problem. Whether an agent finds the answer: README.md here.
"""
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OWN = "profiles/my-machines.md"  # the user writes this one, so it may be missing
LINK = re.compile(r"(?<![\w/.-])((?:references|scripts|profiles|evals)/[\w./-]+\.(?:md|py|sh\.template|sh|jsonl|js)\b)")


def main() -> int:
    cases = [json.loads(line) for line in (REPO / "evals/cases.jsonl").read_text(encoding="utf-8").splitlines() if line]
    failed = 0
    for case in cases:
        texts = [(REPO / name).read_text(encoding="utf-8") if (REPO / name).is_file() else None
                 for name in case["expect_files"]]
        problems = [f"missing file: {name}" for name, text in zip(case["expect_files"], texts) if text is None]
        body = "\n".join(text or "" for text in texts)
        problems += [f"missing entry: {entry}" for entry in case.get("expect_ids", ())
                     if not re.search(rf"^###\s+{re.escape(entry)}\b", body, re.M)]
        failed += bool(problems)
        for problem in problems:
            print(f"[FAIL] {case['id']}: {problem}")
    print(f"{len(cases) - failed}/{len(cases)} cases reachable")
    broken = sorted({f"{page.relative_to(REPO)} -> {name}" for page in REPO.rglob("*.md")
                     for name in LINK.findall(page.read_text(encoding="utf-8")) if name != OWN and not (REPO / name).exists()})
    print("\n".join(f"[FAIL] broken link: {item}" for item in broken) or "links ok")
    return 1 if failed or broken else 0


if __name__ == "__main__":
    sys.exit(main())
