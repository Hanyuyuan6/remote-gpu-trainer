#!/usr/bin/env python3
"""Tests for reconcile.py -- the cross-document number-drift checker (references/verifying/methodology.md section 14).

Contract under test:
  reconcile reads the AUTHORITATIVE scalar values out of EVIDENCE.json (the project-level
  single source of truth) and greps a list of presentation-layer docs (paper / thesis / slides
  / README / CSV) for every place a metric is reported. Any reported value that diverges from
  its authoritative source is a "drift". A doc that quotes the authoritative value exactly is
  clean (0 drift).

Run:
    python -m pytest scripts/test_reconcile.py -v
    # or, with no pytest installed:
    python scripts/test_reconcile.py
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Import the module under test from the same directory, regardless of cwd.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import reconcile  # noqa: E402


def _write_evidence(d: Path, claims: list[dict]) -> Path:
    """Write a minimal EVIDENCE.json with the given claim records, return its path."""
    evidence = {
        "schema": "remote-gpu-trainer/EVIDENCE/v1",
        "project": "drift-test",
        "claims": claims,
    }
    p = d / "EVIDENCE.json"
    p.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    return p


class TestReconcile(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        # One authoritative claim whose scalar is NESTED under evidence[] (the real schema):
        # metric "psnr_set5" with authoritative value 31.42.
        self.evidence = _write_evidence(
            self.dir,
            [
                {
                    "id": "C1",
                    "statement": "Our method's PSNR on Set5.",
                    "paper_anchor": "Table 2, row 1",
                    "repo_implementation": "src/eval.py:88",
                    "evidence": [
                        {
                            "exp_id": "baseline",
                            "run": "selected",
                            "metric": "psnr_set5",
                            "value": 31.42,
                            "split": "test",
                            "results_json": "results/baseline/selected/results.json",
                        }
                    ],
                }
            ],
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_drift_detected(self) -> None:
        """A doc reporting 31.50 against authoritative 31.42 yields exactly one drift."""
        paper = self.dir / "paper.md"
        paper.write_text(
            "Our method reaches a PSNR of 31.50 on Set5, a clear improvement.\n",
            encoding="utf-8",
        )

        drifts = reconcile.reconcile(self.evidence, [paper])

        self.assertEqual(len(drifts), 1, f"expected exactly 1 drift, got {drifts!r}")
        d = drifts[0]
        self.assertEqual(d.metric, "psnr_set5")
        self.assertEqual(d.authoritative, 31.42)
        self.assertEqual(d.reported, 31.50)
        self.assertEqual(Path(d.doc), paper)

    def test_correct_value_no_drift(self) -> None:
        """A doc quoting the authoritative 31.42 exactly yields zero drift."""
        readme = self.dir / "README.md"
        readme.write_text(
            "We report PSNR 31.42 on Set5 (see EVIDENCE.json, claim C1).\n",
            encoding="utf-8",
        )

        drifts = reconcile.reconcile(self.evidence, [readme])

        self.assertEqual(len(drifts), 0, f"expected 0 drift, got {drifts!r}")

    def test_clean_and_dirty_doc_together(self) -> None:
        """Mixed input: only the doc with the wrong value is flagged."""
        good = self.dir / "README.md"
        good.write_text("PSNR 31.42 on Set5.\n", encoding="utf-8")
        bad = self.dir / "paper.md"
        bad.write_text("PSNR 31.50 on Set5.\n", encoding="utf-8")

        drifts = reconcile.reconcile(self.evidence, [good, bad])

        self.assertEqual(len(drifts), 1)
        self.assertEqual(Path(drifts[0].doc), bad)

    def test_variance_sample_count_and_table_number_are_not_metrics(self) -> None:
        """Only the first standalone number after the anchor is the reported scalar."""
        paper = self.dir / "paper.md"
        paper.write_text("PSNR 31.42 ± 0.08, n=100 (Table 2).\n", encoding="utf-8")
        self.assertEqual([], reconcile.reconcile(self.evidence, [paper]))

    def test_explicit_aliases_disambiguate_two_psnr_claims(self) -> None:
        evidence = _write_evidence(
            self.dir,
            [
                {"id": "C1", "aliases": ["PSNR/Set5"], "evidence": [{"metric": "psnr_set5", "value": 31.42}]},
                {"id": "C2", "aliases": ["PSNR/Set14"], "evidence": [{"metric": "psnr_set14", "value": 28.10}]},
            ],
        )
        paper = self.dir / "paper.md"
        paper.write_text("PSNR/Set5 31.42; PSNR/Set14 28.10.\n", encoding="utf-8")
        self.assertEqual([], reconcile.reconcile(evidence, [paper]))


# Provenance mode. The defect shape: the state head already split mainline and old-configuration
# results, yet the page quoted old-configuration numbers inside the mainline sections. All numbers
# and names below are invented.
STATE_HEAD = """# 状态头
- 目标：示例。
- 主线与证据（新管线；旧配置单列）：
  - 主线：示例网络，测试 21.37 / 0.412。
  - ① 编码器｜主线：换浅编码器 −0.66 dB（3 种子）｜旧配置：去掉跳连 −1.74/−1.18 dB
  - ② 损失｜主线：只用 L1 −1.52 dB｜缺口：只跑种子 0
- 当前步：写结果页。
"""

PAGE = """# 结果页

## 一　编码器

**主线上已做（新管线）：**

- 换浅编码器低 0.66 dB，三个种子同号。{extra}

<details><summary>旁证（旧配置：老模型；只作旁证，不和主线的数并算）</summary>
<ul><li>去掉跳连低 1.74、1.18 dB。</li></ul>
</details>

**缺口：**只用 L1 只跑种子 0。
"""


class TestResultsPage(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.head = self.dir / "STATE-HEAD.md"
        self.head.write_text(STATE_HEAD, encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def page(self, extra: str = "", text: str = PAGE, name: str = "RESULTS.md") -> Path:
        path = self.dir / name
        path.write_text(text.replace("{extra}", extra), encoding="utf-8")
        return path

    def run_cli(self, *args: str) -> tuple[int, dict]:
        import contextlib
        import io

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = reconcile.main([*args, "--json"])
        return code, json.loads(out.getvalue())

    def test_legacy_numbers_in_the_side_section_pass(self) -> None:
        code, report = self.run_cli("--page", str(self.page()), "--ledger", str(self.head))
        self.assertEqual(code, 0, report)
        self.assertEqual(report["misplaced"], [])
        self.assertEqual(report["sections"], {"main": True, "side": True, "gap": True})
        self.assertEqual(report["ledger"]["legacy"], 2)

    def test_ledger_legacy_number_quoted_in_the_mainline_section_is_misplaced(self) -> None:
        page = self.page(extra="去掉跳连低 1.74 dB。")
        code, report = self.run_cli("--page", str(page), "--ledger", str(self.head))
        self.assertEqual(code, 1)
        self.assertEqual([(m["number"], m["section"]) for m in report["misplaced"]], [("1.74 dB", "main")])
        self.assertIn("STATE-HEAD.md:5", report["misplaced"][0]["why"])

    def test_old_configuration_cue_outside_the_side_section_is_misplaced(self) -> None:
        # A number the ledger does not carry, still announced as an old-configuration result.
        page = self.page(extra="旧配置里「去掉归一化只低 0.23 dB」的结论在新管线上不成立。")
        code, report = self.run_cli("--page", str(page), "--ledger", str(self.head))
        self.assertEqual(code, 1)
        self.assertEqual([m["number"] for m in report["misplaced"]], ["0.23 dB"])
        self.assertIn("0.23 dB", [u["number"] for u in report["unlabelled"]])

    def test_page_without_the_three_sections_is_reported(self) -> None:
        page = self.page(text="# 结果页\n\n换浅编码器低 0.66 dB；去掉跳连低 1.74 dB。\n")
        code, report = self.run_cli("--page", str(page), "--ledger", str(self.head))
        self.assertEqual(code, 1)
        self.assertEqual(report["sections"], {"main": False, "side": False, "gap": False})
        self.assertEqual([m["number"] for m in report["misplaced"]], ["1.74 dB"])

    def test_html_table_columns_and_evidence_ledger(self) -> None:
        evidence = _write_evidence(self.dir, [
            {"id": "C1", "pipeline": "mainline", "evidence": [{"metric": "psnr", "value": 21.3742}]},
            {"id": "C2", "pipeline": "legacy", "evidence": [{"metric": "psnr", "value": 18.0563}]},
        ])
        html = ("<h2>主线</h2><table><tr><th>点</th><th>主线上已做</th><th>旧配置旁证</th><th>缺口</th></tr>"
                "<tr><td>编码器</td><td>PSNR 21.37 dB</td><td>旧编码器 18.06 dB</td><td>—</td></tr></table>{extra}")
        code, report = self.run_cli("--page", str(self.page(text=html, name="RESULTS.html")), "--evidence", str(evidence))
        self.assertEqual((code, report["misplaced"]), (0, []), report)
        moved = self.page(extra="<p>新旧对比：PSNR 18.06 dB。</p>", text=html, name="RESULTS.html")
        code, report = self.run_cli("--page", str(moved), "--evidence", str(evidence))
        self.assertEqual(code, 1)
        self.assertEqual([m["number"] for m in report["misplaced"]], ["18.06 dB"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
