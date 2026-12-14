#!/usr/bin/env python3
"""Cross-document number-drift checker -- the single owner of cross-document reconciliation (references/verifying/methodology.md section 14).

The delivering principle (references/verifying/methodology.md section 14; references/delivering/legacy-publication-guidance.md): every number in a paper / thesis /
slide / README / CSV is a deterministic function of the immutable evidence layer. EVIDENCE.json
holds the AUTHORITATIVE scalar for each reported metric. The moment a human re-types a number
into prose, it can drift. This script greps the presentation-layer docs and reports every
reported value that diverges from its authoritative source in EVIDENCE.json, so the cross-doc
reconciliation in the delivery gate is mechanical, not a proofreading ritual.

It REPORTS drift; it does not edit anything. Pure stdlib, no network, no third-party deps.

How a reported number is associated with an authoritative metric
----------------------------------------------------------------
For each authoritative claim, explicit `aliases` are the preferred anchors. When aliases are
present they REPLACE the generic metric anchor, which prevents multiple PSNR claims from being
cross-compared. Without aliases, the leading metric token is used (`psnr_set5` -> `psnr`). Only
the FIRST standalone numeric token after an anchor is compared; variance, sample count, epoch,
and table numbers later in the same sentence are not reinterpreted as the metric value. This is
deliberately a lightweight heuristic, not a parser. It reports drift but cannot prove that an
omitted claim should have appeared in a particular document; use stable, dataset-qualified aliases
or generate documents from the evidence layer for that stronger contract.

EVIDENCE.json shape (only the fields this tool needs):
    {
      "claims": [
        {
          "id": "C1",
          "aliases": ["PSNR/Set5"],          # optional, claim-level
          "evidence": [
            {"metric": "psnr_set5", "value": 31.42, ...},   # the AUTHORITATIVE scalar lives here
            {"metric": "psnr_set5", "value": 31.42, ...}     # (multiple supporting rows allowed)
          ]
        }
      ]
    }
The authoritative scalar is NESTED under claims[].evidence[].value (not claims[].value); the metric
keyword that anchors the doc scan is read from each evidence row's `metric` (falling back to the
claim's `metric` if present), plus any `aliases` on the evidence row OR the claim.

Usage:
    python reconcile.py --evidence EVIDENCE.json --docs paper.md thesis.md README.md results.csv
    python reconcile.py --evidence EVIDENCE.json --docs paper.md --window 80 --rtol 1e-3

Exit code:
    0 = no drift found across all docs.
    1 = at least one drift, or a usage / load error (missing EVIDENCE.json, no scalar claims,
        a doc path that does not exist).

Results page for the author (--page): mainline numbers versus old-configuration numbers
-------------------------------------------------------------------------------------
    python reconcile.py --page research/RESULTS.md --ledger STATE-HEAD.md [--json]
    python reconcile.py --page results.html --evidence EVIDENCE.json [--json]
The page keeps three sections: 主线 (the current pipeline), 旁证 (side evidence; numbers from an
old configuration appear only here) and 缺口 (gaps). Sections are read from headings,
<details><summary>, bold lead-ins such as **缺口：** and table header cells. The per-number
ledger is the project's own: the state head's 「主线与证据」 block, one line per point,
    - 主线与证据（新管线；旧配置单列）：
      - <point>｜主线：<numbers with conditions>｜旧配置：<numbers with conditions>｜缺口：<text>
(a segment starting 旧配置 is legacy, 旁证 alone is side evidence of the current pipeline, an
unlabelled segment is mainline), or EVIDENCE.json rows carrying "pipeline": "mainline" | "legacy"
| "side". Reported: a ledger-legacy number outside the 旁证 section; a number written next to an
old-configuration cue (旧配置, 旧主模型, 旧协议, legacy config ...) outside the 旁证 section; a page
lacking one of the three sections; page numbers the ledger does not label. Numbers compare by
magnitude at the coarser printed precision, integers exactly, and units must agree when both
sides print one. Figure text (<svg>), styles and scripts are not read. Exit 1 when a number is
misplaced or a section is missing; unlabelled numbers are listed, not counted against the page.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

# A numeric token: optional sign, digits with optional decimal part, optional exponent,
# or a bare ".5"-style fraction. Percent sign (if present) is captured so we can strip it.
_NUM = re.compile(r"[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?%?")


@dataclass
class Drift:
    """One reported value that diverges from its authoritative source."""

    doc: str          # document path where the divergent number was found
    line: int         # 1-based line number
    metric: str       # authoritative metric key from EVIDENCE.json
    authoritative: float
    reported: float
    context: str      # the snippet of text the number was read from (trimmed)


@dataclass
class _Claim:
    metric: str
    value: float
    anchors: list[str]   # lowercased keywords that, when seen, gate a nearby-number check


def _load_claims(evidence_path: Path) -> list[_Claim]:
    """Read EVIDENCE.json and return the scalar evidence rows (metric + authoritative value + anchors).

    The authoritative scalar is NESTED: each claim carries an `evidence[]` list, and each evidence
    row holds the `metric` + `value` that documents must match. We
    iterate every claim's `evidence[]` and emit one `_Claim` per scalar evidence row. The anchor
    metric/aliases are taken from the evidence row, falling back to the parent claim for either
    field. Evidence rows without a numeric `value` (or whose metric is non-scalar) are skipped;
    this pass is only about reported scalars. Method-name reconciliation is a separate concern.
    """
    data = json.loads(evidence_path.read_text(encoding="utf-8"))
    raw_claims = data.get("claims", [])
    if not isinstance(raw_claims, list):
        raise ValueError("EVIDENCE.json: 'claims' must be a list")

    out: list[_Claim] = []
    for c in raw_claims:
        if not isinstance(c, dict):
            continue
        evidence = c.get("evidence", [])
        if not isinstance(evidence, list):
            continue
        # claim-level fallbacks for the doc anchor (metric/aliases may live on the claim)
        claim_metric = c.get("metric")
        claim_aliases = c.get("aliases", []) or []
        for ev in evidence:
            if not isinstance(ev, dict):
                continue
            metric = ev.get("metric", claim_metric)
            value = ev.get("value")
            if metric is None or value is None:
                continue
            try:
                fval = float(value)
            except (TypeError, ValueError):
                continue  # value is non-numeric (e.g. a method name) -> not a scalar claim

            anchors: list[str] = []
            # The anchor is the MEASURE keyword -- the leading alphabetic token of the metric key
            # (`psnr_set5` -> `psnr`). We deliberately do NOT anchor on a trailing dataset qualifier
            # (`set5`): a dataset name legitimately appears in clean prose, and a digit inside it
            # ("Set5") is not a reported metric value. Anchoring on the measure keeps the gate tight.
            parts = [p for p in re.split(r"[^0-9A-Za-z]+", str(metric)) if p]
            # prefer the first token that contains a letter (skip a leading numeric, unusual but safe)
            lead = next((p for p in parts if any(ch.isalpha() for ch in p)), parts[0] if parts else str(metric))
            # Explicit aliases are claim-disambiguating and therefore replace the generic lead.
            # Falling back to the lead remains useful for a single unambiguous metric.
            explicit_aliases = list(ev.get("aliases", []) or []) + list(claim_aliases)
            if explicit_aliases:
                anchors.extend(str(alias).lower() for alias in explicit_aliases)
            else:
                anchors.append(lead.lower())
            # de-dup, preserve order
            seen: set[str] = set()
            anchors = [a for a in anchors if not (a in seen or seen.add(a))]
            out.append(_Claim(metric=str(metric), value=fval, anchors=anchors))
    return out


def _parse_num(tok: str) -> float | None:
    """Parse a numeric token, treating a trailing '%' as a literal-character match (not /100).

    We compare the *written* number to the *written* authoritative value; converting percent
    would create false 'matches'. So '31.50%' parses to 31.50 here and only matches an
    authoritative 31.50.
    """
    t = tok[:-1] if tok.endswith("%") else tok
    try:
        return float(t)
    except ValueError:
        return None


def _values_equal(a: float, b: float, rtol: float, atol: float) -> bool:
    return math.isclose(a, b, rel_tol=rtol, abs_tol=atol)


def reconcile(
    evidence_path: str | Path,
    docs: list[str | Path],
    *,
    window: int = 60,
    rtol: float = 1e-9,
    atol: float = 0.0,
) -> list[Drift]:
    """Return every reported value in `docs` that diverges from EVIDENCE.json's authoritative value.

    For each scalar claim, scan each doc line; wherever an anchor keyword appears, inspect the
    first standalone numeric token within `window` characters after it. A number that does not equal the
    authoritative value (within rtol/atol) is recorded as a Drift. A number equal to it is clean.
    """
    evidence_path = Path(evidence_path)
    claims = _load_claims(evidence_path)
    drifts: list[Drift] = []

    for doc in docs:
        doc = Path(doc)
        text = doc.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), 1):
            low = line.lower()
            for claim in claims:
                for anchor in claim.anchors:
                    start = 0
                    while True:
                        idx = low.find(anchor, start)
                        if idx == -1:
                            break
                        start = idx + len(anchor)
                        seg = line[idx : idx + len(anchor) + window]
                        reported_value: float | None = None
                        for m in _NUM.finditer(seg):
                            # Skip a number glued to a letter ("Set5", "v2", "H264"): it is part
                            # of an identifier/dataset name, not a reported metric value. A real
                            # value is preceded by whitespace or a separator (= : ( , ~), not [A-Za-z].
                            if m.start() > 0 and seg[m.start() - 1].isalpha():
                                continue
                            reported_value = _parse_num(m.group(0))
                            if reported_value is not None:
                                break
                        if reported_value is not None and not _values_equal(
                            reported_value, claim.value, rtol, atol
                        ):
                            drifts.append(
                                Drift(
                                    doc=str(doc),
                                    line=lineno,
                                    metric=claim.metric,
                                    authoritative=claim.value,
                                    reported=reported_value,
                                    context=seg.strip()[:120],
                                )
                            )
    return drifts


# --------------------------------------------------------------------------------------------
# Provenance mode (--page): is every number on the author's results page labelled mainline or
# legacy, and does every old-configuration number sit in the side-evidence section?
# --------------------------------------------------------------------------------------------
_PNUM = re.compile(r"(?<![A-Za-z0-9_.])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![0-9])")
_PUNIT = re.compile(r"[ \t]*(dB|pp|%|％|×(?![0-9])|倍|周|个百分点|percentage points?|points?)(?![A-Za-z])")
_PLIST = re.compile(r"(?:[ \t]*(?:[、,，/~～–—\-]|到|至|和|及|±|\band\b|\bor\b)[ \t]*[+\-−]?"
                    r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)+")
_UNIT_NAMES = {"％": "%", "×": "x", "倍": "x", "个百分点": "pp"}
_SECTION_WORDS = (("side", ("旁证", "旧配置", "旧管线", "legacy", "side evidence")),
                  ("gap", ("缺口", "gaps", "gap", "open questions")),
                  ("main", ("主线", "新管线", "mainline", "main line", "current pipeline")))
_LEGACY_CUE = re.compile(r"旧配置|旧主模型|旧协议|旧管线|\b(?:legacy|old)[ -](?:config(?:uration)?|pipeline|protocol|model)\b",
                         re.I)
_HIDDEN = re.compile(r"<(style|script|svg)\b.*?</\1\s*>|<!--.*?-->", re.S | re.I)
_TAG = re.compile(r"</?[A-Za-z][^>]*>")
_BLOCK = re.compile(r"</?(?:p|li|ul|ol|td|th|tr|table|div|details|summary|h[1-6]|br|hr|section|figure|blockquote)\b",
                    re.I)
_LEADIN = re.compile(r"(?m)^[ \t]*(?:[-*+][ \t]+|\d+[.)][ \t]+)?(?:<(li|p|td|div)\b[^>]*>[ \t]*)?"
                     r"(?:\*\*|__|<(?:b|strong)\b[^>]*>)([^\n]{1,300}?)(?:\*\*|__|</(?:b|strong)\s*>)([：:]?)")
_CLAUSE_END = re.compile(r"[。；;！？!?，\n\x1e]|,(?=\s)|\.(?=\s)")


@dataclass
class _PNumber:
    """A printed number: magnitude, decimal places as printed, normalised unit, and where it sits."""

    value: Decimal
    places: int
    unit: str
    text: str
    start: int = 0
    label: str = ""      # ledger entries: main / legacy / side
    source: str = ""     # ledger entries: file:line


def _blank(match: re.Match) -> str:
    return re.sub(r"[^\n]", " ", match.group(0))


def _section_kind(label: str) -> str | None:
    """main / side / gap for a heading, summary, lead-in or header cell; None when absent or mixed."""
    text = re.sub(r"<[^>]*>", " ", label)
    text = re.sub(r"^[\s#*_>|\-+.:：、()（）\[\]0-9一二三四五六七八九十①-⑳　]+", "", text).lower()
    for kind, words in _SECTION_WORDS:
        if any(text.startswith(w) for w in words):
            return kind
    hits = {kind for kind, words in _SECTION_WORDS for w in words
            if (re.search(r"\b" + re.escape(w) + r"\b", text) if w.isascii() else w in text)}
    return hits.pop() if len(hits) == 1 else None


def _visible(text: str) -> str:
    """Same-length text with styles, scripts, figures, comments, tags and link targets blanked."""
    out = _HIDDEN.sub(_blank, text)
    out = _TAG.sub(lambda m: ("\x1e" + _blank(m)[1:]) if _BLOCK.match(m.group(0)) else _blank(m), out)
    out = re.sub(r"\]\([^)\n]*\)", _blank, out)          # markdown link/image targets
    return re.sub(r"\{\{[^:}\n]*:", _blank, out)          # {{key:label}} keeps its label


def _pnumbers(text: str) -> list[_PNumber]:
    """Result-like numbers (a decimal part or a unit); a list such as 1.29、1.05 dB shares its unit."""
    out = []
    for m in _PNUM.finditer(text):
        nxt = text[m.end():m.end() + 1]
        unit_match = _PUNIT.match(text, m.end())
        if nxt.isascii() and nxt.isalpha() and not unit_match:
            continue                                         # glued to an identifier: 3p13, 4K, v2
        tail = _PLIST.match(text, m.end())
        unit_match = _PUNIT.match(text, tail.end()) if tail else unit_match
        unit = ""
        if unit_match:
            raw_unit = unit_match.group(1)
            unit = "pp" if raw_unit.startswith(("percentage", "point")) else _UNIT_NAMES.get(raw_unit, raw_unit)
        raw = m.group(0)
        places = len(raw.split(".")[1]) if "." in raw else 0
        if places or unit:
            out.append(_PNumber(Decimal(raw.replace(",", "")), places, unit, raw, m.start()))
    return out


def _same_number(a: _PNumber, b: _PNumber) -> bool:
    if a.unit and b.unit and a.unit != b.unit:
        return False
    places = min(a.places, b.places)
    if places == 0:
        return a.places == b.places and a.value == b.value
    return abs(a.value - b.value) <= Decimal(5) / (Decimal(10) ** (places + 1))


def _ledger_label(segment: str) -> str:
    head = segment.strip().lstrip("（(").lower()
    if head.startswith(("旧配置", "旧", "legacy", "old config")) or (head.startswith("旁证") and "旧配置" in head):
        return "legacy"
    if head.startswith(("旁证", "side")):
        return "side"
    if head.startswith(("缺口", "gap")):
        return "gap"
    return "main"


def _ledger_markdown(path: Path) -> list[_PNumber]:
    """Numbers of the state head's 「主线与证据」 block, labelled by the segment they sit in."""
    lines = path.read_text(encoding="utf-8").splitlines()
    start = next((i for i, line in enumerate(lines) if "主线与证据" in line), None)
    if start is None:
        raise ValueError(f"{path}: no 「主线与证据」 block; write one (see the module docstring)")
    indent = len(lines[start]) - len(lines[start].lstrip())
    block = [(start, lines[start].split("主线与证据", 1)[1])]
    for i in range(start + 1, len(lines)):
        if lines[i].strip() and len(lines[i]) - len(lines[i].lstrip()) <= indent:
            break
        block.append((i, lines[i]))
    out = []
    for i, line in block:
        body = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s*", "", line)
        for segment in re.split(r"｜|\s\|\s", body):
            label = _ledger_label(segment)
            if label == "gap":
                continue
            for n in _pnumbers(segment):
                n.label, n.source = label, f"{path.name}:{i + 1}"
                out.append(n)
    return out


def _ledger_evidence(path: Path) -> list[_PNumber]:
    """EVIDENCE.json rows (or claims) carrying "pipeline": mainline | legacy | side."""
    names = {"main": "main", "mainline": "main", "主线": "main", "新管线": "main", "legacy": "legacy",
             "old": "legacy", "旧配置": "legacy", "side": "side", "旁证": "side"}
    data = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for claim in data.get("claims", []) if isinstance(data, dict) else []:
        if not isinstance(claim, dict):
            continue
        for row in claim.get("evidence", []) or []:
            if not isinstance(row, dict):
                continue
            label = names.get(str(row.get("pipeline", claim.get("pipeline", ""))).strip().lower())
            try:
                raw = str(Decimal(str(row.get("value"))).copy_abs())
            except (InvalidOperation, ValueError):
                continue
            if label:
                places = len(raw.split(".")[1]) if "." in raw else 0
                unit = _UNIT_NAMES.get(str(row.get("unit", "")), str(row.get("unit", "")))
                out.append(_PNumber(Decimal(raw), places, unit, raw, 0, label,
                                    f"{path.name}:{claim.get('id', '?')}/{row.get('metric', '?')}"))
    return out


def _page_regions(text: str) -> tuple[list[tuple[int, int, str]], set[str]]:
    """(start, end, kind) spans of 主线/旁证/缺口 content, and every kind the page declares."""
    regions, seen, heads = [], set(), []
    for m in re.finditer(r"(?m)^(#{1,6})[ \t]+(.+)$", text):
        heads.append((m.start(), len(m.group(1)), _section_kind(m.group(2))))
    for m in re.finditer(r"<h([1-6])\b[^>]*>(.*?)</h\1\s*>", text, re.S | re.I):
        heads.append((m.start(), int(m.group(1)), _section_kind(m.group(2))))
    heads.sort()
    for i, (pos, level, kind) in enumerate(heads):
        if kind:
            seen.add(kind)
            end = next((p for p, lvl, _ in heads[i + 1:] if lvl <= level), len(text))
            regions.append((pos, end, kind))
    stack = []
    for m in re.finditer(r"<details\b[^>]*>|</details\s*>", text, re.I):
        if not m.group(0).startswith("</"):
            stack.append(m)
        elif stack:
            opened = stack.pop()
            summary = re.search(r"<summary\b[^>]*>(.*?)</summary\s*>", text[opened.end():m.start()], re.S | re.I)
            kind = _section_kind(summary.group(1)) if summary else None
            if kind:
                seen.add(kind)
                regions.append((opened.start(), m.end(), kind))
    leads = []
    for m in _LEADIN.finditer(text):
        label = m.group(2).strip()
        if not (label.endswith(("：", ":")) or m.group(3)):
            continue
        kind = _section_kind(label)
        if kind:
            seen.add(kind)
            leads.append((m.start(), kind, m.group(1)))
    stops = sorted([p for p, _, _ in leads] + [p for p, _, _ in heads])
    for pos, kind, container in leads:
        if container:
            close = re.compile(r"</" + container + r"\s*>", re.I).search(text, pos)
            end = close.end() if close else len(text)
        else:
            end = next((p for p in stops if p > pos), len(text))
        regions.append((pos, end, kind))
    for table in re.finditer(r"<table\b.*?</table\s*>", text, re.S | re.I):
        kinds = None
        for row in re.finditer(r"<tr\b.*?</tr\s*>", table.group(0), re.S | re.I):
            cells = list(re.finditer(r"<(t[hd])\b[^>]*>(.*?)</\1\s*>", row.group(0), re.S | re.I))
            if kinds is None and any(c.group(1).lower() == "th" for c in cells):
                kinds = [_section_kind(c.group(2)) for c in cells]
                seen.update(k for k in kinds if k)
                continue
            for col, cell in enumerate(cells):
                if kinds and col < len(kinds) and kinds[col]:
                    base = table.start() + row.start()
                    regions.append((base + cell.start(), base + cell.end(), kinds[col]))
    lines = text.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    for i in range(len(lines) - 1):
        if lines[i].lstrip().startswith("|") and re.fullmatch(r"\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-*:?\s*\|?\s*", lines[i + 1]):
            kinds = [_section_kind(c) for c in lines[i].strip().strip("|").split("|")]
            seen.update(k for k in kinds if k)
            j = i + 2
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                pos = offsets[j] + lines[j].index("|") + 1
                for col, cell in enumerate(lines[j].strip().strip("|").split("|")):
                    if col < len(kinds) and kinds[col]:
                        regions.append((pos, pos + len(cell), kinds[col]))
                    pos += len(cell) + 1
                j += 1
    return regions, seen


def _region_at(regions: list[tuple[int, int, str]], offset: int) -> str:
    inside = [r for r in regions if r[0] <= offset < r[1]]
    return min(inside, key=lambda r: r[1] - r[0])[2] if inside else "body"


def check_page(page: str | Path, ledger: list[_PNumber]) -> dict:
    """Label every result-like number on the page from the ledger and report misplaced ones."""
    page = Path(page)
    text = page.read_text(encoding="utf-8", errors="replace")
    visible = _visible(text)
    regions, seen = _page_regions(text)
    line_at = lambda offset: text.count("\n", 0, offset) + 1
    report = {"page": str(page), "sections": {k: k in seen for k in ("main", "side", "gap")},
              "numbers": 0, "labelled": 0, "ambiguous": 0, "misplaced": [], "unlabelled": []}
    for n in _pnumbers(visible):
        report["numbers"] += 1
        where = _region_at(regions, n.start)
        labels = {entry.label for entry in ledger if _same_number(entry, n)}
        floor = max(0, n.start - 4000)                       # a clause never runs this long; keeps big pages linear
        left = max((m.end() for m in _CLAUSE_END.finditer(visible, floor, n.start)), default=floor)
        right = _CLAUSE_END.search(visible, n.start + len(n.text))
        clause = " ".join(visible[left:right.start() if right else len(visible)].split())
        item = {"line": line_at(n.start), "number": n.text + (f" {n.unit}" if n.unit else ""), "section": where,
                "clause": clause[:160]}
        if labels:
            report["labelled"] += 1
        else:
            report["unlabelled"].append(item)
        if where == "side":
            continue
        if labels == {"legacy"} or labels == {"legacy", "side"}:
            sources = sorted({e.source for e in ledger if e.label == "legacy" and _same_number(e, n)})
            report["misplaced"].append({**item, "why": f"ledger labels it legacy ({', '.join(sources)})"})
        elif "legacy" in labels:
            report["ambiguous"] += 1
        elif _LEGACY_CUE.search(clause):
            report["misplaced"].append({**item, "why": "written next to an old-configuration cue"})
    return report


def _provenance_main(a: argparse.Namespace) -> int:
    page = Path(a.page)
    source = Path(a.ledger or a.evidence or "")
    if not (a.ledger or a.evidence):
        print("ERROR: --page needs --ledger STATE-HEAD.md (the 主线与证据 block) or --evidence EVIDENCE.json")
        return 1
    for path in (page, source):
        if not path.is_file():
            print(f"ERROR: file not found: {path}")
            return 1
    try:
        ledger = _ledger_markdown(source) if a.ledger else _ledger_evidence(source)
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(f"ERROR: could not read the ledger: {exc}")
        return 1
    report = check_page(page, ledger)
    report["ledger"] = {"file": str(source), "entries": len(ledger),
                        "legacy": sum(e.label == "legacy" for e in ledger)}
    missing = [name for name, key in (("主线", "main"), ("旁证", "side"), ("缺口", "gap")) if not report["sections"][key]]
    code = 1 if report["misplaced"] or missing else 0
    report["exit_code"] = code
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return code
    print(f"{page}: {report['numbers']} result numbers; {report['labelled']} labelled by {source.name} "
          f"({report['ledger']['entries']} ledger numbers, {report['ledger']['legacy']} legacy).")
    if not ledger:
        how = "indent one line per point under its 「主线与证据」 item" if a.ledger else "give its rows a 'pipeline' field"
        print(f"note: {source.name} labels no number; {how} (see the module docstring).")
    if missing:
        print(f"MISSING SECTION: {'、'.join(missing)} -- give the page 主线／旁证／缺口 sections.")
    for item in report["misplaced"]:
        print(f"MISPLACED {page.name}:{item['line']} {item['number']} in the {item['section']} section: {item['why']}")
        print(f"      clause: {item['clause']}")
    if report["ambiguous"]:
        print(f"note: {report['ambiguous']} number(s) outside 旁证 match both a mainline and a legacy ledger entry.")
    unlabelled = report["unlabelled"]
    if unlabelled:
        shown = ", ".join(f"{u['line']}:{u['number']}" for u in unlabelled[:8])
        print(f"unlabelled: {len(unlabelled)} number(s) the ledger does not label (first: {shown}); --json lists them.")
    if not code:
        print("Every legacy number sits in the 旁证 section and the page has all three sections.")
    return code


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Report reported values that diverge from EVIDENCE.json's authoritative source; "
                    "with --page, check a results page's mainline/legacy labels and sections.",
    )
    ap.add_argument("--evidence", help="path to EVIDENCE.json (project single source of truth; with --page, "
                                       "the per-number ledger with a 'pipeline' field)")
    ap.add_argument(
        "--docs",
        nargs="+",
        help="presentation-layer docs to scan (paper.md thesis.md slides.md README.md results.csv ...)",
    )
    ap.add_argument("--page", help="the author's results page (.md or .html) to check section by section")
    ap.add_argument("--ledger", help="with --page: Markdown file holding the 「主线与证据」 block (the state head)")
    ap.add_argument("--json", action="store_true", help="with --page: print the report as JSON")
    ap.add_argument(
        "--window",
        type=int,
        default=60,
        help="chars after an anchor keyword to scan for the reported number (default: 60)",
    )
    ap.add_argument("--rtol", type=float, default=1e-9, help="relative tolerance for equality (default: 1e-9)")
    ap.add_argument("--atol", type=float, default=0.0, help="absolute tolerance for equality (default: 0.0)")
    a = ap.parse_args(argv)
    if a.page:
        return _provenance_main(a)
    if not a.evidence or not a.docs:
        ap.error("drift mode needs --evidence and --docs; a results page needs --page with --ledger or --evidence")

    evidence_path = Path(a.evidence)
    if not evidence_path.exists():
        print(f"ERROR: evidence file not found: {evidence_path}")
        return 1

    missing = [d for d in a.docs if not Path(d).exists()]
    if missing:
        for d in missing:
            print(f"ERROR: doc not found: {d}")
        return 1

    try:
        claims = _load_claims(evidence_path)
    except (ValueError, json.JSONDecodeError) as e:
        print(f"ERROR: could not read claims from {evidence_path}: {e}")
        return 1
    if not claims:
        print(f"ERROR: no scalar claims (metric + numeric value) found in {evidence_path} -- nothing to reconcile.")
        return 1

    drifts = reconcile(evidence_path, list(a.docs), window=a.window, rtol=a.rtol, atol=a.atol)

    print(f"Reconciled {len(a.docs)} doc(s) against {len(claims)} authoritative scalar(s) in {evidence_path}.")
    if not drifts:
        print("No drift: every reported value matches its authoritative source.")
        return 0

    print(f"\n{len(drifts)} DRIFT(S) -- reported value diverges from EVIDENCE.json authoritative value:")
    for d in drifts:
        print(
            f"  {d.doc}:{d.line}  metric '{d.metric}': reported {d.reported} != authoritative {d.authoritative}"
        )
        print(f"      context: {d.context}")
    print("\nFix at the source (regenerate the doc from the evidence layer), not by hand-editing the number.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
