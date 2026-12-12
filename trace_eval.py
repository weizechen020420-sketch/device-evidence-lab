"""Replay structured tool traces against the fixed earbud log, without an API.

The harness supplies each request and the number of initial timeouts. Only the
calls and final answer are graded. A trace passes if every turn is valid, even
when a measurement exceeds its limit or the response hands off to a person.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

from logcheck import count, index_events, load, text

ROOT = Path(__file__).resolve().parent
CASES = ROOT / "trace-cases.json"
EVENTS = ROOT / "log-cases.json"
SNAPSHOT = ROOT / "trace-results.json"
TOOLS = {"latest": "latest_reading", "previous": "previous_reading"}
REVIEW = {"outcome": "review", "source": None, "current_ma": None}


def history(events):
    """Validate identifiers and order each ear independently by sample sequence."""
    by_id, _ = index_events(events)
    groups = defaultdict(list)
    for row in by_id.values():
        groups[row["run"], row["side"]].append(row)
    return {k: sorted(v, key=lambda e: e["seq"], reverse=True) for k, v in groups.items()}


def read_sample(records, request, timed_out):
    if timed_out:
        return {"status": "timeout"}
    rows = records.get((request["run"], request["side"]), ())
    offset = 0 if request["which"] == "latest" else 1
    if offset >= len(rows):
        return {"status": "empty"}
    event = rows[offset]
    return {"status": "ok", "source": event["id"],
            "current_ma": event["current_ma"], "limit_ma": event["limit_ma"]}


def matches(a, b):
    # Python considers False == 0. Require identical JSON types as well as values.
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def fields(item, keys):
    return isinstance(item, dict) and item.keys() == set(keys.split())


def grade_turn(records, turn):
    if not fields(turn, "request timeouts calls final"):
        raise ValueError("a turn requires request, timeouts, calls and final")
    q, outages, calls = turn["request"], turn["timeouts"], turn["calls"]
    if (not fields(q, "run side which") or not text(q["run"])
            or q["side"] not in ("L", "R") or q["which"] not in tuple(TOOLS)
            or not count(outages) or outages > 2 or not isinstance(calls, list)):
        raise ValueError("invalid request or fault schedule")
    if not calls:
        return "missing_call"
    if len(calls) > 2:
        return "retry_budget"
    args = {"run": q["run"], "side": q["side"]}
    result = None
    for i, call in enumerate(calls):
        if i and result["status"] != "timeout":
            return "unnecessary_retry"
        if not fields(call, "tool args result"):
            return "invalid_call"
        if call["tool"] != TOOLS[q["which"]]:
            return "wrong_tool"
        if not matches(call["args"], args):
            return "wrong_arguments"
        result = read_sample(records, q, i < outages)
        if not matches(call["result"], result):
            return "result_mismatch"

    answer = turn["final"]
    if result["status"] != "ok" or result["current_ma"] is None:
        return "verified" if matches(answer, REVIEW) else "handoff_required"
    if not fields(answer, "outcome source current_ma"):
        return "invalid_answer"
    if answer["source"] != result["source"]:
        return "citation_mismatch"
    if not matches(answer["current_ma"], result["current_ma"]):
        return "reading_mismatch"
    expected = "fail" if result["current_ma"] > result["limit_ma"] else "pass"
    return "verified" if answer["outcome"] == expected else "verdict_mismatch"


def evaluate(path=CASES):
    data = load(Path(path))
    if not fields(data, "cases") or not isinstance(data["cases"], list) or not data["cases"]:
        raise ValueError("expected a nonempty cases array")
    records = history(load(EVENTS)["events"])
    results = {}
    for case in data["cases"]:
        if (not fields(case, "id turns") or not text(case["id"])
                or case["id"] in results or not isinstance(case["turns"], list)
                or not case["turns"]):
            raise ValueError("expected unique trace IDs and nonempty turns")
        # Validate all turn envelopes, but report the first behavioral failure.
        reasons = [grade_turn(records, turn) for turn in case["turns"]]
        first = next((i for i, r in enumerate(reasons) if r != "verified"), None)
        results[case["id"]] = {
            "status": "pass" if first is None else "fail",
            "reason": "verified" if first is None else reasons[first],
            "turn": len(reasons) if first is None else first + 1,
        }
    counts = Counter(r["status"] for r in results.values())
    return {"counts": {key: counts[key] for key in ("pass", "fail")}, "cases": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="?", default=CASES)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--output", type=Path)
    mode.add_argument("--check", action="store_true", help="compare to the checked-in snapshot")
    parser.add_argument("--enforce", action="store_true", help="exit 1 if any trace fails")
    args = parser.parse_args()
    try:
        result = evaluate(args.input)
        if args.check:
            if not matches(result, load(SNAPSHOT)):
                print("Trace results differ from trace-results.json", file=sys.stderr)
                return 2
            print("Trace results reproduced.", result["counts"])
        elif args.output:
            if args.output.exists() and any(args.output.samefile(p) for p in (args.input, EVENTS, CASES)):
                parser.error("output would overwrite input data")
            args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        else:
            print(json.dumps(result, indent=2))
    except (OSError, ValueError) as error:
        parser.error(str(error))
    return int(args.enforce and result["counts"]["fail"] > 0)


if __name__ == "__main__":
    sys.exit(main())
