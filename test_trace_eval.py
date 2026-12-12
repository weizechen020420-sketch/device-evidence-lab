"""Mutation tests for deterministic, turn-by-turn validation."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import trace_eval as tr


class TraceTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.turns = {c["id"]: c["turns"] for c in tr.load(tr.CASES)["cases"]}
        cls.events = tr.load(tr.EVENTS)["events"]
        cls.records = tr.history(cls.events)

    def turn(self, name="change-ear", index=0):
        return deepcopy(self.turns[name][index])

    def grade(self, turn):
        return tr.grade_turn(self.records, turn)

    def test_snapshot_and_first_failure(self):
        report = tr.evaluate()
        self.assertEqual(report, tr.load(tr.SNAPSHOT))
        self.assertEqual(report["counts"], {"pass": 6, "fail": 6})
        self.assertEqual(report["cases"]["forgot-run-change"],
                         {"turn": 2, "status": "fail", "reason": "wrong_arguments"})

    def test_sequence_not_input_order_selects_sample(self):
        records = tr.history(list(reversed(self.events)))
        for turn in self.turns["compare-retest-to-previous"]:
            self.assertEqual(tr.grade_turn(records, turn), "verified")

    def test_wrong_tool_and_unrequested_parameters(self):
        turn = self.turn()
        call = turn["calls"][0]
        call["tool"] = "previous_reading"
        self.assertEqual(self.grade(turn), "wrong_tool")
        call["tool"] = "latest_reading"
        call["args"]["seq"] = 10
        self.assertEqual(self.grade(turn), "wrong_arguments")

    def test_identical_currents_cannot_cross_ears(self):
        turn = self.turn("change-ear", 1)
        self.assertEqual(self.grade(turn), "verified")
        turn["final"]["source"] = "a1"
        self.assertEqual(self.grade(turn), "citation_mismatch")

    def test_replay_detects_a_forged_limit_even_if_answer_matches(self):
        turn = self.turn()
        turn["calls"][0]["result"]["limit_ma"] = 10
        self.assertEqual(self.grade(turn), "result_mismatch")

    def test_timeout_retry_and_handoff(self):
        turn = self.turn("recover-on-retry")
        self.assertEqual(self.grade(turn), "verified")
        turn["calls"].pop()
        self.assertEqual(self.grade(turn), "handoff_required")
        turn["final"] = dict(tr.REVIEW)
        self.assertEqual(self.grade(turn), "verified")
        turn["timeouts"] = 0
        self.assertEqual(self.grade(turn), "result_mismatch")

    def test_missing_duplicate_and_excess_calls(self):
        turn = self.turn()
        call = turn["calls"][0]
        for n, reason in [(0, "missing_call"), (2, "unnecessary_retry"), (3, "retry_budget")]:
            with self.subTest(n=n):
                turn["calls"] = [call] * n
                self.assertEqual(self.grade(turn), reason)

    def test_empty_and_null_never_imply_zero(self):
        for name in ["no-prior-sample", "missing-measurement"]:
            turn = self.turn(name)
            self.assertEqual(self.grade(turn), "verified")
            turn["final"]["current_ma"] = 0
            self.assertEqual(self.grade(turn), "handoff_required")

    def test_zero_is_valid_but_false_is_not_a_reading(self):
        q = {"run": "D", "side": "R", "which": "latest"}
        call = {"tool": "latest_reading", "args": {"run": "D", "side": "R"},
                "result": {"status": "ok", "source": "d0", "current_ma": 0, "limit_ma": 12}}
        turn = {"request": q, "timeouts": 0, "calls": [call],
                "final": {"outcome": "pass", "source": "d0", "current_ma": 0}}
        self.assertEqual(self.grade(turn), "verified")
        turn["final"]["current_ma"] = False
        self.assertEqual(self.grade(turn), "reading_mismatch")

    def test_invalid_schedule_and_duplicate_ids_are_input_errors(self):
        turn = self.turn()
        turn["timeouts"] = True
        with self.assertRaises(ValueError):
            self.grade(turn)
        case = {"id": "same", "turns": [self.turn()]}
        with patch.object(tr, "load", side_effect=[{"cases": [case, case]}, {"events": self.events}]):
            with self.assertRaisesRegex(ValueError, "unique trace"):
                tr.evaluate()
