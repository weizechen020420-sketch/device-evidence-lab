"""Verify a structured fault summary against readings from one test run.

A decision verifies the defined fields only. A matching fault code does not
establish a physical cause. Measurements in these examples are synthetic.
"""
import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
import sys


@dataclass(frozen=True)
class Verdict:
    state: str
    reason: str
    expected_source: str = ""


FIELDS = {"source", "side", "current_ma", "result", "cause"}
EVENT_FIELDS = {"id", "run", "seq", "side", "current_ma", "limit_ma"}


def unique_pairs(pairs):
    record = {}
    for key, value in pairs:
        if key in record:
            raise ValueError(f"duplicate JSON field {key}")
        record[key] = value
    return record


def invalid_number(value):
    raise ValueError(f"invalid number {value}")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_pairs,
                      parse_constant=invalid_number)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def count(value):
    # A boolean is an int subclass in Python. It cannot be a current reading.
    return type(value) is int and value >= 0


def index_events(events):
    """Never pick a winner for a duplicate ID or ambiguous sequence number."""
    if not isinstance(events, list):
        raise ValueError("events must be an array")
    by_id, latest, seen = {}, {}, set()
    for i, event in enumerate(events):
        if (not isinstance(event, dict) or event.keys() != EVENT_FIELDS
                or not all(text(event[k]) for k in ("id", "run"))
                or event["side"] not in ("L", "R")
                or not all(count(event[k]) for k in ("seq", "limit_ma"))
                or not (event["current_ma"] is None or count(event["current_ma"]))):
            raise ValueError(f"bad event at index {i}")
        key = (event["run"], event["side"])
        seq = (*key, event["seq"])
        if seq in seen or event["id"] in by_id:
            raise ValueError(f"ambiguous event at index {i}")
        seen.add(seq)
        by_id[event["id"]] = event
        if key not in latest or latest[key]["seq"] < event["seq"]:
            latest[key] = event
    return by_id, latest


def verify(index, run, side, output):
    """run/side are supplied by the test harness, never inferred from output."""
    if not text(run) or side not in ("L", "R"):
        raise ValueError("invalid request scope")
    by_id, latest = index
    target = latest.get((run, side))
    if (not isinstance(output, dict) or output.keys() != FIELDS
            or not text(output["source"]) or output["side"] not in ("L", "R")
            or output["result"] not in ("pass", "fail", "unknown")
            or not (output["current_ma"] is None or count(output["current_ma"]))
            or not (output["cause"] is None or text(output["cause"]))):
        return Verdict("reject", "invalid_schema")
    if output["side"] != side:
        return Verdict("reject", "wrong_side")
    event = by_id.get(output["source"])
    if not event:
        return Verdict("review", "source_missing")
    if (event["run"], event["side"]) != (run, side):
        return Verdict("reject", "wrong_scope")
    if event != target:
        return Verdict("reject", "stale_source", target["id"])
    if output["cause"] is not None:
        return Verdict("reject", "unsupported_cause")
    measured = event["current_ma"]
    if measured is None:
        if output["current_ma"] is not None or output["result"] != "unknown":
            return Verdict("reject", "invented_reading")
        return Verdict("review", "reading_missing")
    if output["current_ma"] != measured:
        return Verdict("reject", "value_mismatch")
    result = "fail" if measured > event["limit_ma"] else "pass"
    if output["result"] != result:
        return Verdict("reject", "verdict_mismatch")
    return Verdict("accept", "verified", event["id"])


def evaluate(data):
    if not isinstance(data, dict) or data.keys() != {"events", "cases"}:
        raise ValueError("expected events and cases")
    index = index_events(data["events"])
    if not isinstance(data["cases"], list) or not data["cases"]:
        raise ValueError("supply at least one case")
    results = {}
    for case in data["cases"]:
        if (not isinstance(case, dict) or case.keys() != {"id", "run", "side", "summary"}
                or not text(case["id"]) or case["id"] in results):
            raise ValueError("expected a unique case ID, run, side and summary")
        verdict = verify(index, case["run"], case["side"], case["summary"])
        results[case["id"]] = asdict(verdict)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, nargs="?",
                        default=Path(__file__).with_name("log-cases.json"))
    parser.add_argument("--enforce", action="store_true", help="exit 1 for any reject or review")
    args = parser.parse_args()
    try:
        result = evaluate(load(args.input))
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
    return int(args.enforce and any(row["state"] != "accept" for row in result.values()))


if __name__ == "__main__":
    sys.exit(main())
