from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import subprocess
import sys
import unittest

from logcheck import evaluate, index_events, load, verify


ROOT = Path(__file__).resolve().parent


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.data = load(ROOT / "log-cases.json")
        self.index = index_events(self.data["events"])
        self.summary = self.data["cases"][0]["summary"]

    def test_known_decisions(self):
        expected = {
            "verified": "retest right-ear at-limit over-limit zero-is-valid other-run",
            "wrong_scope": "wrong-ear-same-value wrong-run-same-value",
            "stale_source": "superseded stale-valid-reading",
            "wrong_side": "wrong-side-label",
            "unsupported_cause": "invented-cause",
            "value_mismatch": "wrong-number",
            "verdict_mismatch": "wrong-status equal-is-not-over",
            "reading_missing": "no-reading",
            "invented_reading": "fabricated-zero",
            "source_missing": "absent-id insufficient-evidence",
            "invalid_schema": "unrecognized-claim boolean-value missing-source numeric-string empty-cause"
        }
        results = evaluate(self.data)
        self.assertEqual({name: reason for reason, names in expected.items() for name in names.split()},
                         {key: row["reason"] for key, row in results.items()})
        for key, row in results.items():
            state = "accept" if row["reason"] == "verified" else "reject"
            if row["reason"] in ("reading_missing", "source_missing"):
                state = "review"
            self.assertEqual(row["state"], state, key)

    def test_independent_scope(self):
        self.assertEqual(verify(self.index, "B", "L", self.summary).reason, "wrong_scope")

    def test_retest_is_order_invariant(self):
        baseline = evaluate(self.data)
        Random(77).shuffle(self.data["events"])
        self.assertEqual(evaluate(self.data), baseline)
        self.assertEqual(baseline["superseded"]["expected_source"], "a1")

    def test_conflicting_sequence_numbers(self):
        another = dict(self.data["events"][0], id="dup", current_ma=20)
        self.data["events"].append(another)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            index_events(self.data["events"])

    def test_duplicate_event_id_across_runs(self):
        self.data["events"][-1]["id"] = self.data["events"][0]["id"]
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            evaluate(self.data)

    def test_bad_events_block_ingestion(self):
        for invalid in [-1, 3.2, False, [], ""]:
            self.data["events"][0]["current_ma"] = invalid
            with self.assertRaises(ValueError):
                evaluate(self.data)

    def test_duplicate_request(self):
        self.data["cases"].append(self.data["cases"][0])
        with self.assertRaises(ValueError):
            evaluate(self.data)

    def test_empty_or_invalid_requests(self):
        for invalid in [None, [], {}, {"events": [], "cases": []}]:
            with self.assertRaises(ValueError):
                evaluate(invalid)

    def test_untrusted_json(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.json"
            for malformed in ['{"x":1,"x":2}', '{"x":NaN}', '{"x":Infinity}', "["]:
                path.write_text(malformed)
                with self.assertRaises(ValueError):
                    load(path)

    def test_change_only_the_limit(self):
        original = evaluate(self.data)
        self.data["events"][1]["limit_ma"] = 8
        changed = evaluate(self.data)
        self.assertEqual(original["retest"]["state"], "accept")
        self.assertEqual(changed["retest"]["reason"], "verdict_mismatch")
        self.assertEqual(changed["right-ear"], original["right-ear"])

    def test_numeric_boundaries(self):
        # Vary values as well as sequence and run labels, not just the saved IDs.
        rng = Random(941)
        for n in range(40):
            limit = rng.randrange(1, 1000)
            for offset in (-1, 0, 1):
                event = dict(id=str(n), run="sim", seq=n, side="L",
                             current_ma=limit + offset, limit_ma=limit)
                output = dict(source=str(n), side="L", current_ma=limit + offset,
                              result="fail" if offset > 0 else "pass", cause=None)
                self.assertEqual(verify(index_events([event]), "sim", "L", output).state, "accept")
                output["current_ma"] += 1
                self.assertEqual(verify(index_events([event]), "sim", "L", output).state, "reject")

    def test_cli_status(self):
        command = [sys.executable, "-B", str(ROOT / "logcheck.py")]
        for args, code in [([], 0), (["--enforce"], 1), (["absent_input_18.json"], 2)]:
            result = subprocess.run(command + args, capture_output=True, cwd=ROOT)
            self.assertEqual(result.returncode, code)


if __name__ == "__main__":
    unittest.main()
