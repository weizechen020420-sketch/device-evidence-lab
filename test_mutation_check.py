"""Independent controls, fault coverage and scorer ablation checks."""
from collections import Counter
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

import mutation_check as mc


class MutationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clean = mc.controls()
        cls.report = mc.experiment()

    def test_negative_controls(self):
        self.assertEqual(self.report["controls"], {
            "total": 6, "final_only_false_alarms": 0, "replay_false_alarms": 0,
        })
        self.assertEqual(sum(map(len, self.clean.values())), 8)

    def test_single_turn_edits_keep_request_and_fault_schedule_fixed(self):
        for name, turn, _, kind, _, trial in mc.variants(self.clean):
            with self.subTest(name=name, turn=turn, fault=kind):
                original = self.clean[name]
                changed = [i for i, (a, b) in enumerate(zip(original, trial), 1) if a != b]
                self.assertEqual(changed, [turn])
                a, b = original[turn - 1], trial[turn - 1]
                self.assertEqual(a["request"], b["request"])
                self.assertEqual(a["timeouts"], b["timeouts"])
                self.assertNotEqual(a["final"] == b["final"], a["calls"] == b["calls"])
        self.assertEqual(self.clean, mc.controls())

    def test_no_duplicate_variants(self):
        variants = [json.dumps(v[-1], sort_keys=True) for v in mc.variants(self.clean)]
        self.assertEqual(len(variants), len(set(variants)))

    def test_fault_coverage_by_eligible_position(self):
        kinds = Counter(r["fault"] for r in self.report["cases"])
        self.assertEqual(kinds, {
            "swap_tool": 10, "swap_ear": 10, "extra_retry": 8, "omit_calls": 8,
            "alter_tool_limit": 6, "alter_tool_reading": 6, "mask_timeout": 3,
            "miscite": 5, "misquote": 5, "invert_verdict": 5, "skip_handoff": 3,
        })

    def test_every_turn_is_checked_by_the_baseline(self):
        name = "change-ear"
        trial = deepcopy(self.clean[name])
        trial[0]["final"]["source"] = "a2"  # Right current, wrong ear.
        self.assertFalse(mc.final_only(name, trial))
        self.assertEqual(trial[-1], self.clean[name][-1])

    def test_retry_record_can_be_wrong_despite_correct_handoff(self):
        row, = [r for r in self.report["cases"] if r["fault"] == "mask_timeout"
                and r["trace"] == "hand-off-after-timeouts" and r["call"] == 2]
        self.assertTrue(row["final_only_pass"])
        self.assertEqual(row["observed"], "result_mismatch")

    def test_expected_reasons_survive_a_disabled_scorer(self):
        with patch.object(mc.trace_eval, "grade_turn", return_value="verified"):
            blocked = mc.experiment()
        self.assertEqual(blocked["mutations"]["replay_missed"], 69)
        self.assertEqual([r["expected"] for r in blocked["cases"]],
                         [r["expected"] for r in self.report["cases"]])

    def test_incorrect_diagnosis_is_separate_from_missed_detection(self):
        row = dict(self.report["cases"][0], observed_turn=2)
        self.assertEqual(mc.totals([row])["wrong_diagnoses"], 1)
        self.assertEqual(mc.totals([row])["replay_missed"], 0)
        row["observed"] = "verified"
        self.assertEqual(mc.totals([row])["wrong_diagnoses"], 0)
        self.assertEqual(mc.totals([row])["replay_missed"], 1)

    def test_replay_reports_the_intended_reason_and_turn(self):
        self.assertEqual(self.report["mutations"], {
            "total": 69, "final_only_missed": 51, "replay_missed": 0, "wrong_diagnoses": 0,
        })
        for row in self.report["cases"]:
            self.assertEqual((row["observed"], row["observed_turn"]),
                             (row["expected"], row["turn"]))

    def test_reproduce_snapshot(self):
        self.assertEqual(self.report, mc.load(mc.SNAPSHOT))
