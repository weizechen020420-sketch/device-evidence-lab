"""Behavioral tests for the synthetic telemetry replay."""
import csv
import io
import json
import unittest

import telemetry as tel


def replay(*lines):
    content = ",".join(tel.HEADER) + "\n" + "\n".join(lines) + "\n"
    return tel.analyze(content)


class TelemetryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.csv_text = tel.synthetic_csv()
        cls.report = tel.experiment()

    def test_expected_counts_and_conservation(self):
        self.assertEqual(self.report["totals"], {
            "planned": 267, "rows": 260, "received": 258, "missing": 9,
            "duplicates": 2, "blank_temperature": 3, "out_of_range": 8, "late": 15,
        })
        for stats in self.report["snapshots"].values():
            self.assertEqual(stats["rows"], stats["received"] + stats["duplicates"])
            self.assertEqual(stats["planned"], stats["received"] + stats["missing"])

    def test_outage_and_recovery_are_separate_snapshots(self):
        states = self.report["snapshots"]
        a, b = states["outage"], states["recovery"]
        self.assertEqual((a["received"], a["planned"]), (24, 33))
        self.assertEqual((b["received"], b["planned"], b["duplicates"]), (45, 45, 2))
        gaps = [e for e in self.report["findings"] if e["kind"] == "missing"]
        self.assertEqual([e["sample_s"] for e in gaps], list(range(120, 210, 10)))
        self.assertTrue(all(e["snapshot"] == "outage" and e["source_line"] is None for e in gaps))

    def test_absent_packet_null_field_and_zero_are_distinct(self):
        stats = replay("normal,0,2,", "normal,10,12,0")["snapshots"]["normal"]
        self.assertEqual(stats["received"], 2)
        self.assertEqual(stats["missing"], 55)
        self.assertEqual(stats["blank_temperature"], 1)
        self.assertEqual(stats["out_of_range"], 0)

    def test_earliest_arrival_wins_in_either_file_order(self):
        for first, second in [(2, 3), (3, 2)]:
            packets = ["recovery,0,2,23", "recovery,0,11,95"]
            if first == 3:
                packets.reverse()
            result = replay(*packets)
            rows = [e for e in result["findings"] if e["kind"] != "missing"]
            self.assertEqual(rows, [dict(snapshot="recovery", sample_s=0,
                                         source_line=second, kind="duplicates", kept_line=first)])

    def test_equal_arrival_times_use_the_first_line(self):
        result = replay("normal,0,2,", "normal,0,2,26")
        rows = [r for r in result["findings"] if r["kind"] != "missing"]
        self.assertEqual(rows[0]["kind"], "blank_temperature")
        self.assertEqual((rows[1]["source_line"], rows[1]["kept_line"]), (3, 2))

    def test_thresholds_are_inclusive_and_independent(self):
        result = replay("normal,0,5,-10", "normal,10,15,60", "normal,20,26,60.1")
        rows = [r for r in result["findings"] if r["kind"] != "missing"]
        self.assertEqual([(r["kind"], r["source_line"]) for r in rows],
                         [("out_of_range", 4), ("late", 4)])

    def test_evidence_points_to_physical_csv_lines(self):
        rows = list(csv.reader(io.StringIO(self.csv_text)))
        self.assertEqual(len(rows), 261)  # Includes header.
        for finding in self.report["findings"]:
            if finding["source_line"] is None:
                continue
            fields = rows[finding["source_line"] - 1]
            self.assertEqual(fields[:2], [finding["snapshot"], str(finding["sample_s"])])
            if finding["kind"] == "duplicates":
                kept = rows[finding["kept_line"] - 1]
                self.assertEqual(fields[:2], kept[:2])
                self.assertLess(int(kept[2]), int(fields[2]))

    def test_bad_samples_fail_closed(self):
        for row in ("unknown,0,0,23", "normal,1,2,3", "normal,10,9,20",
                    "normal,0,1,nan", "normal,0,1,inf", "normal,0,1,2,3",
                    "normal,570,571,23", "normal,0,2", 'normal,0,2,"23\n"'):
            with self.subTest(row=row), self.assertRaises(ValueError):
                replay(row)

    def test_csv_fingerprint_changes_even_for_a_valid_edit(self):
        modified = self.csv_text.replace("normal,0,2,23", "normal,0,2,24", 1)
        result = tel.analyze(modified)
        self.assertEqual(result["totals"], self.report["totals"])
        self.assertNotEqual(result["csv_sha256"], self.report["csv_sha256"])

    def test_generated_and_replayed_snapshots_match(self):
        self.assertEqual(tel.analyze(self.csv_text), self.report)
        self.assertEqual(self.report, json.loads(tel.SNAPSHOT.read_text(encoding="utf-8")))
