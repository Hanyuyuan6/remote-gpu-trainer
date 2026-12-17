#!/usr/bin/env python3
"""Find numbers in a paper, slides, README or CSV that no longer match the evidence file.

    python3 reconcile.py --evidence EVIDENCE.json --docs paper.md README.md results.csv [--rtol 1e-3] [--window 60]

EVIDENCE.json holds the one true value of each reported number:
    {"claims": [{"id": "C1", "aliases": ["PSNR/Set5"], "evidence": [{"metric": "psnr_set5", "value": 31.42}]}]}

Wherever an alias appears in a document, the first number after it (within --window characters) must equal the value.
Without aliases the first word of the metric (`psnr`) is used, which is enough when only one claim uses it. Numbers glued to
a word (Set5, v2) and later ones in the sentence (± 0.08, n=100) are ignored. A claim missing from a document is not
reported: the tool finds wrong numbers, not absent ones.

Exit 0: nothing differs. Exit 1: a number differs, or an input cannot be used.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import NamedTuple

NUMBER = re.compile(r"(?<![A-Za-z\d.])[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?")


class Claim(NamedTuple):
    metric: str
    value: float
    anchors: list[str]


class Drift(NamedTuple):
    doc: str
    line: int
    metric: str
    authoritative: float
    reported: float
    context: str


def load_claims(path: Path) -> list[Claim]:
    claims = []
    for claim in json.loads(path.read_text(encoding="utf-8"))["claims"]:
        for row in claim.get("evidence", []):
            metric, value = row.get("metric", claim.get("metric")), row.get("value")
            if metric is None or isinstance(value, bool):
                continue
            try:
                value = float(value)
            except (TypeError, ValueError):  # Some rows name a method rather than report a number.
                continue
            first_word = re.search(r"[^\W_]*[^\W\d_][^\W_]*", str(metric))
            aliases = [*row.get("aliases", []), *claim.get("aliases", [])]
            claims.append(Claim(str(metric), value,
                                [a.lower() for a in aliases] or [(first_word[0] if first_word else str(metric)).lower()]))
    return claims


def reconcile(evidence, docs, *, window: int = 60, rtol: float = 1e-9, atol: float = 0.0) -> list[Drift]:
    claims, drifts = load_claims(Path(evidence)), []
    for doc in docs:
        for number, line in enumerate(Path(doc).read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for claim in claims:
                for anchor in dict.fromkeys(claim.anchors):
                    for hit in re.finditer(re.escape(anchor), line, re.I):
                        found = NUMBER.search(line, hit.end(), hit.end() + window)
                        if found and not math.isclose(float(found[0]), claim.value, rel_tol=rtol, abs_tol=atol):
                            drifts.append(Drift(str(doc), number, claim.metric, claim.value, float(found[0]),
                                                line[hit.start():hit.end() + window].strip()[:120]))
    return drifts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--docs", type=Path, nargs="+", required=True)
    parser.add_argument("--window", type=int, default=60)
    parser.add_argument("--rtol", type=float, default=1e-9)
    parser.add_argument("--atol", type=float, default=0.0)
    args = parser.parse_args(argv)
    try:
        claims = load_claims(args.evidence)
        drifts = reconcile(args.evidence, args.docs, window=args.window, rtol=args.rtol, atol=args.atol)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"reconcile: {error!r}", file=sys.stderr)
        return 1
    if not claims:
        print(f"reconcile: no metric with a numeric value in {args.evidence}", file=sys.stderr)
        return 1
    for drift in drifts:
        print(f"{drift.doc}:{drift.line} {drift.metric}: {drift.reported} here, {drift.authoritative} in the evidence\n"
              f"    {drift.context}")
    print(f"{len(args.docs)} documents, {len(claims)} claims, {len(drifts)} differing numbers")
    return 1 if drifts else 0


if __name__ == "__main__":
    sys.exit(main())
