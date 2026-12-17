"""A stale number must be found, and ordinary sentences around a correct one must not raise a false alarm."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import reconcile


class Reconcile(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.dir = Path(scratch.name)

    def write(self, name, text):
        (self.dir / name).write_text(text, encoding="utf-8")
        return self.dir / name

    def evidence(self, *claims):
        return self.write("EVIDENCE.json", json.dumps({"claims": list(claims)}))

    def test_only_the_stale_document_is_reported(self):
        evidence = self.evidence({"id": "C1", "evidence": [{"metric": "psnr_set5", "value": 31.42}]})
        good = self.write("README.md", "On Set5 we reach a PSNR of 31.42 ± 0.08, n=100 (Table 2).\n")
        bad = self.write("paper.md", "Intro.\nOur PSNR is 31.50 on Set5.\n")
        drifts = reconcile.reconcile(evidence, [good, bad])
        self.assertEqual([(d.doc, d.line, d.reported, d.authoritative) for d in drifts], [(str(bad), 2, 31.5, 31.42)])
        self.assertEqual(reconcile.main(["--evidence", str(evidence), "--docs", str(good)]), 0)
        self.assertEqual(reconcile.main(["--evidence", str(evidence), "--docs", str(bad)]), 1)

    def test_numeric_strings_are_checked_alongside_numbers(self):
        evidence = self.evidence({"evidence": [{"metric": "PSNR", "value": "31.42"}, {"metric": "SSIM", "value": 0.9}]})
        bad = self.write("paper.md", "PSNR 99.00, SSIM 0.90\n")
        good = self.write("fixed.md", "PSNR 31.42, SSIM 0.90\n")
        self.assertEqual([reconcile.main(["--evidence", str(evidence), "--docs", str(doc)]) for doc in (bad, good)], [1, 0])

    def test_aliases_keep_two_claims_with_one_metric_apart(self):
        evidence = self.evidence(
            {"id": "C1", "aliases": ["PSNR/Set5"], "evidence": [{"metric": "psnr_set5", "value": 31.42}]},
            {"id": "C2", "aliases": ["PSNR/Set14"], "evidence": [{"metric": "psnr_set14", "value": 28.10}]})
        page = self.write("page.md", "PSNR/Set5 31.42, PSNR/Set14 28.10\n")
        self.assertEqual(reconcile.reconcile(evidence, [page]), [])

    def test_an_evidence_file_without_numbers_is_not_a_pass(self):
        evidence = self.evidence({"id": "C1", "evidence": [{"metric": "method", "value": "ours"}]})
        page = self.write("page.md", "PSNR 31.42\n")
        self.assertEqual(reconcile.main(["--evidence", str(evidence), "--docs", str(page)]), 1)
        self.assertEqual(reconcile.main(["--evidence", str(self.dir / "none.json"), "--docs", str(page)]), 1)


if __name__ == "__main__":
    unittest.main()
