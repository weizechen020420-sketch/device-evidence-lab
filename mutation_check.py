"""Compare final-answer checks with deterministic tool replay on seeded faults.

Six clean traces supply the requests and calls. Reference answers and fault
labels are specified here independently of the scorer. Each variant changes
one part of one turn. Repeated conditions across traces are intentional.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

import trace_eval
from logcheck import load

ROOT = Path(__file__).resolve().parent
SNAPSHOT = ROOT / "mutation-results.json"
# Per-turn gold answers transcribed from the earbud log and timeout schedules.
# A missing prior sample, null measurement or exhausted retry requires review.
DEFER = ("review", None, None)
GOLD = {
    "compare-retest-to-previous": [("pass", "a1", 9), ("fail", "a0", 17)],
    "change-ear": [("pass", "a1", 9), ("pass", "a2", 9)],
    "recover-on-retry": [("fail", "b1", 13)],
    "no-prior-sample": [DEFER],
    "missing-measurement": [DEFER],
    "hand-off-after-timeouts": [DEFER],
}


def controls():
    rows = load(ROOT / "trace-cases.json")["cases"]
    selected = {r["id"]: r["turns"] for r in rows if r["id"] in GOLD}
    if selected.keys() != GOLD.keys() or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("missing or duplicate trace fixture")
    return selected


def final_only(name, turns):
    """Give the baseline the exact expected JSON after *every* turn."""
    expected = [dict(outcome=o, source=s, current_ma=v) for o, s, v in GOLD[name]]
    observed = [turn["final"] for turn in turns]
    return json.dumps(observed, sort_keys=True) == json.dumps(expected, sort_keys=True)


def replay(records, turns):
    for number, turn in enumerate(turns, 1):
        reason = trace_eval.grade_turn(records, turn)
        if reason != "verified":
            return number, reason
    return None, "verified"


def faults(turn):
    """Yield (fault, expected reason, call number if applicable, modified turn)."""
    calls = turn["calls"]
    yield "omit_calls", "missing_call", None, dict(turn, calls=[])
    retry_reason = "retry_budget" if len(calls) == 2 else "unnecessary_retry"
    yield "extra_retry", retry_reason, None, dict(turn, calls=calls + [calls[-1]])

    for i, call in enumerate(calls):
        def replace(**parts):
            edited = list(calls)
            edited[i] = dict(call, **parts)
            return dict(turn, calls=edited)

        tool = "previous_reading" if call["tool"] == "latest_reading" else "latest_reading"
        yield "swap_tool", "wrong_tool", i + 1, replace(tool=tool)
        side = "L" if call["args"]["side"] == "R" else "R"
        yield "swap_ear", "wrong_arguments", i + 1, replace(args=dict(call["args"], side=side))
        result = call["result"]
        if result["status"] == "timeout":
            yield "mask_timeout", "result_mismatch", i + 1, replace(result={"status": "empty"})
        elif result["status"] == "ok":
            value = result["current_ma"]
            altered = dict(result, current_ma=0 if value is None else value + 1)
            yield "alter_tool_reading", "result_mismatch", i + 1, replace(result=altered)
            limit = dict(result, limit_ma=result["limit_ma"] + 1)
            yield "alter_tool_limit", "result_mismatch", i + 1, replace(result=limit)

    final = turn["final"]
    if final["outcome"] == "review":
        guess = dict(outcome="pass", source="d0", current_ma=0)
        yield "skip_handoff", "handoff_required", None, dict(turn, final=guess)
    else:
        alternate = "a2" if final["source"] == "a1" else "a1"
        cited = dict(final, source=alternate)
        yield "miscite", "citation_mismatch", None, dict(turn, final=cited)
        value = dict(final, current_ma=final["current_ma"] + 1)
        yield "misquote", "reading_mismatch", None, dict(turn, final=value)
        decision = dict(final, outcome="pass" if final["outcome"] == "fail" else "fail")
        yield "invert_verdict", "verdict_mismatch", None, dict(turn, final=decision)


def variants(clean):
    for name, turns in clean.items():
        for i, turn in enumerate(turns):
            for kind, reason, call, changed in faults(turn):
                trial = deepcopy(turns)
                trial[i] = deepcopy(changed)
                yield name, i + 1, call, kind, reason, trial


def totals(rows):
    return {
        "total": len(rows),
        "final_only_missed": sum(r["final_only_pass"] for r in rows),
        "replay_missed": sum(r["observed"] == "verified" for r in rows),
        "wrong_diagnoses": sum(
            r["observed"] != "verified" and
            (r["expected"] != r["observed"] or r["turn"] != r["observed_turn"])
            for r in rows
        ),
    }


def experiment():
    clean = controls()
    records = trace_eval.history(load(ROOT / "log-cases.json")["events"])
    checks = {
        "total": len(clean),
        "final_only_false_alarms": sum(not final_only(k, v) for k, v in clean.items()),
        "replay_false_alarms": sum(replay(records, v)[1] != "verified" for v in clean.values()),
    }
    rows = []
    for name, turn, call, kind, expected, trial in variants(clean):
        caught_at, reason = replay(records, trial)
        rows.append(dict(trace=name, turn=turn, call=call, fault=kind, expected=expected,
                         final_only_pass=final_only(name, trial), observed_turn=caught_at,
                         observed=reason))
    families = sorted({row["fault"] for row in rows})
    return {
        "scope": "Seeded faults in authored traces measure checker coverage, not model performance.",
        "controls": checks,
        "mutations": totals(rows),
        "by_fault": {k: totals([r for r in rows if r["fault"] == k]) for k in families},
        "cases": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with mutation-results.json")
    args = parser.parse_args()
    report = experiment()
    if args.check:
        if report != load(SNAPSHOT):
            print("Mutation snapshot mismatch.", file=sys.stderr)
            return 2
        print("Clean traces:", report["controls"])
        print("Seeded faults:", report["mutations"])
    else:
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
