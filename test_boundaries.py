"""Sweep the freeze detector across all alignments of a 32-sample window.

Run this file directly to print the coverage table. The standard test runner
also checks each expected window, including neighboring negative controls.
"""
from dataclasses import replace
import math
import unittest

from continuity import Sample, Settings, compare


def alignment_cases():
    settings = Settings()
    width = settings.width
    for duration in (7, 8, 9):
        for offset in range(width):
            first = width + offset
            stop = first + duration
            # A changing signal on both sides prevents accidental extension.
            rows = [Sample("A", i, i * settings.period_ms,
                           0.0 if first <= i < stop else (-0.25 if i % 2 else 0.25))
                    for i in range(3 * width)]
            expected = set()
            if duration >= 8:
                expected = {("A", start) for start in (0, width, 2 * width)
                            if start < stop and first < start + width}
            _, full, _ = compare(rows, settings)
            observed = {key for key, labels in full.items() if "flatline" in labels}
            yield duration, offset, expected, observed


class BoundaryTests(unittest.TestCase):
    def test_every_freeze_alignment(self):
        cases = list(alignment_cases())
        self.assertEqual(len(cases), 96)
        for duration, offset, expected, observed in cases:
            with self.subTest(duration=duration, offset=offset):
                self.assertEqual(observed, expected)

    def test_nonfinite_sample_is_never_a_clean_window(self):
        rows = [Sample("A", i, 10 * i, 0.25 * (-1) ** i) for i in range(32)]
        for field in ("value", "time_ms"):
            for invalid in (math.nan, math.inf, -math.inf):
                with self.subTest(field=field, invalid=invalid):
                    changed = rows.copy()
                    changed[4] = replace(rows[4], **{field: invalid})
                    with self.assertRaisesRegex(ValueError, r"non-finite.*A\[4\]"):
                        compare(changed, Settings())

    def test_invalid_policy_cannot_disable_timing_or_clipping(self):
        for setting in (Settings(period_ms=math.nan), Settings(period_ms=0),
                        Settings(low=1, high=1), Settings(high=math.inf),
                        Settings(width=0), Settings(width=True)):
            with self.subTest(setting=setting), self.assertRaises(ValueError):
                compare([], setting)

    def test_indices_are_nonnegative_integers(self):
        for index in (-1, True, 0.5):
            with self.subTest(index=index), self.assertRaises(ValueError):
                compare([Sample("A", index, 0, 0.5)], Settings())

    def test_single_slot_windows_include_empty_intervals(self):
        rows = [Sample("A", 0, 0, 0.25), Sample("A", 2, 20, -0.25)]
        local, full, _ = compare(rows, Settings(width=1))
        for policy in (local, full):
            self.assertEqual(policy["A", 1], {"missing_samples"})


if __name__ == "__main__":
    cases = list(alignment_cases())
    print("Run length | Alignments | Expected flags | Observed flags | Mismatched alignments")
    for length in (7, 8, 9):
        rows = [(e, o) for d, _, e, o in cases if d == length]
        print(length, len(rows), sum(len(e) for e, _ in rows), sum(len(o) for _, o in rows),
              sum(e != o for e, o in rows), sep=" | ")
    unittest.main()
