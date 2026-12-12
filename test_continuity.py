"""Boundary cases for the synthetic telemetry comparison."""
import json
from pathlib import Path
import unittest

from continuity import Sample, Settings, compare, experiment, scores, stress_streams


class ContinuityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.settings, cls.truth = stress_streams()
        cls.local, cls.gate, cls.runs = compare(cls.rows, cls.settings)

    def test_saved_report(self):
        report = json.loads(Path(__file__).with_name("continuity-results.json").read_text())
        self.assertEqual(experiment(), report)
        self.assertEqual(len(self.rows), 8328)
        self.assertEqual(len(self.truth), 24 * 12)

    def test_freeze_touches_both_windows(self):
        self.assertEqual(self.runs["probe-00"][0][:2], (59, 68))
        for start in (32, 64):
            self.assertFalse(self.local["probe-00", start])
            self.assertEqual(self.gate["probe-00", start], {"flatline"})
        stats = scores(self.truth, self.gate)
        self.assertEqual(stats["by_reason"]["flatline"], {"expected": 48, "found": 48, "false_alarms": 4})

    def test_reversed_input(self):
        self.assertEqual(compare(reversed(self.rows), self.settings), (self.local, self.gate, self.runs))

    def test_low_amplitude_and_idle_control(self):
        self.assertEqual(self.local["probe-00", 96], {"flatline"})
        self.assertFalse(self.gate["probe-00", 96])
        self.assertFalse(self.truth["probe-00", 224])
        self.assertEqual(self.gate["probe-00", 224], {"flatline"})

    def test_four_faults_in_one_window(self):
        expected = {"missing_samples", "duplicate_samples", "conflicting_samples", "clipping"}
        for report in (self.local, self.gate):
            self.assertEqual(report["probe-00", 192], expected)

    def test_empty_window_and_correct_cadence_after_gap(self):
        self.assertEqual(self.gate["probe-00", 288], {"missing_samples"})
        self.assertFalse(self.gate["probe-00", 320])

    def test_clock_shift_across_boundary_and_small_misses(self):
        self.assertEqual(self.gate["probe-00", 128], {"irregular_timing"})
        self.assertFalse(self.local["probe-00", 128])
        missed = {key for key in self.truth if self.truth[key] and not self.gate[key]}
        self.assertEqual(missed, {(f"probe-{i:02d}", 320) for i in range(24)})

    def test_eight_equal_samples_required(self):
        rows = [Sample("test", i, i * 10, 0.2) for i in range(8)]
        self.assertEqual(compare(rows[:7], Settings())[2]["test"], [])
        self.assertEqual(compare(rows, Settings())[2]["test"], [(0, 7, 0.2)])
        self.assertEqual(compare(rows + rows[:1], Settings())[2]["test"], [(0, 7, 0.2)])

    def test_gap_conflict_or_clipping_breaks_run(self):
        rows = [Sample("test", i, i * 10, 0.2) for i in range(10)]
        gap = rows[:4] + rows[5:]
        for case in [gap, rows + [Sample("test", 4, 40, 0.8)], gap + [Sample("test", 4, 40, 1.0)]]:
            self.assertEqual(compare(case, Settings())[2]["test"], [])

    def test_reject_incomplete_report(self):
        with self.assertRaises(ValueError):
            scores(self.truth, {})
