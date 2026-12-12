import unittest
import report_check as r


class ReportTests(unittest.TestCase):
    def test_prompts_only_differ_at_a1(self):
        baseline, changed = r.prompt(), r.prompt(True)
        self.assertEqual(changed, baseline.replace("a1,A,L,11,9,12", "a1,A,L,11,14,12"))
        self.assertNotEqual(baseline, changed)

    def test_no_key_in_prompt(self):
        for change in (True, False):
            self.assertNotIn(r.key(change), r.prompt(change))

    def test_key_references(self):
        # Independent spot checks against the actual question order.
        for i in [1, 10, 13]:
            self.assertEqual((r.key()[i-1], r.key(True)[i-1]), ("Y", "N"))
        self.assertEqual(r.key()[4], r.key(True)[4])  # compares E and the unchanged A right
        self.assertEqual(r.key()[15], "N")  # wrong ear

    def test_negative_control(self):
        self.assertEqual(len(r.score("Y"*16)["false_accepts"]), 8)
        self.assertEqual(len(r.score("N"*16, True)["false_rejects"]), 5)

    def test_invalid_response(self):
        for invalid in ("Y"*15, "X"*16, None, "N"*17):
            with self.assertRaises(ValueError):
                r.score(invalid)

    def test_captured_pair(self):
        result = r.experiment()
        self.assertEqual(result["expected_changes"], [1, 10, 13])
        self.assertEqual(result["observed_changes"], [1, 10, 13])
        self.assertEqual([result[k]["correct"] for k in ("baseline","changed")], [16,16])

    def test_changed_truth(self):
        self.assertEqual(r.score(r.key(), True)["false_accepts"], [1, 10, 13])

    def test_claims_are_distinct(self):
        self.assertEqual(len({x[0] for x in r.CLAIMS}),16)
