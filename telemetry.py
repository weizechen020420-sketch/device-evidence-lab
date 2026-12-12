"""Telemetry replay with six independent synthetic snapshots.

All input rows are generated here. No site CSV, device identifiers or production
limits are used. Each snapshot has its own clock starting at zero. A missing
packet has a planned timestamp but cannot have a source CSV line.
"""
import argparse
from collections import Counter
from contextlib import closing
import csv
from hashlib import sha256
import io
import json
import math
from pathlib import Path
import sqlite3
import sys

SNAPSHOT = Path(__file__).with_name("telemetry-results.json")
PLAN = {"outage": 33, "recovery": 45, "normal": 57,
        "blank_temperature": 36, "out_of_range": 48, "late": 48}
HEADER = ("snapshot", "sample_s", "received_s", "temperature_c")
INTERVAL_S, MAX_DELAY_S = 10, 5
MIN_C, MAX_C = -10, 60  # Demonstration settings only.
KINDS = ("missing", "duplicates", "blank_temperature", "out_of_range", "late")


def synthetic_csv():
    """Build the illustrative packets, including two conflicting replays."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADER)
    for name, size in PLAN.items():
        for i in range(size):
            if name == "outage" and 12 <= i < 21:
                continue
            sample = i * INTERVAL_S
            temperature = 23 + i % 7
            if name == "blank_temperature" and i in (2, 17, 30):
                temperature = ""
            if name == "out_of_range" and i % 6 == 0:
                temperature = -11 if i % 12 == 0 else 61
            delay = 8 if name == "late" and 15 <= i < 30 else 2
            packet = (name, sample, sample + delay, temperature)
            if name == "recovery" and i in (4, 39):
                # One later arrival is listed first. File order cannot decide.
                replay = (name, sample, sample + 20, 81)
                writer.writerows([replay, packet] if i == 4 else [packet, replay])
            else:
                writer.writerow(packet)
    return out.getvalue()


def parse(content):
    reader = csv.reader(io.StringIO(content, newline=""), strict=True)
    if tuple(next(reader, ())) != HEADER:
        raise ValueError("expected columns " + ", ".join(HEADER))
    for line, row in enumerate(reader, start=2):
        if len(row) != len(HEADER) or line != reader.line_num:
            raise ValueError(f"line {line}: expected one four-field row")
        name, sample, received, raw = row
        try:
            sample, received = int(sample), int(received)
            temp = float(raw) if raw.strip() else None
        except ValueError as exc:
            raise ValueError(f"line {line}: invalid time or temperature") from exc
        if (name not in PLAN or sample < 0 or sample % INTERVAL_S
                or sample >= PLAN[name] * INTERVAL_S or received < sample
                or received > 2**63 - 1 or (temp is not None and not math.isfinite(temp))):
            raise ValueError(f"line {line}: invalid snapshot, timestamp or non-finite value")
        yield line, name, sample, received, temp


# Build the expected grid before joining packets. An absent row and a received
# row with a NULL temperature must not count as the same failure.
REPLAY = """
WITH ranked AS (
    SELECT *,
           FIRST_VALUE(line) OVER (
               PARTITION BY snapshot, sample_s ORDER BY received_s, line
           ) AS kept_line
      FROM packets
)
SELECT snapshot, sample_s, line, kept_line, received_s - sample_s AS delay_s, temperature_c
  FROM schedule LEFT JOIN ranked USING (snapshot, sample_s)
 ORDER BY snapshot, sample_s, received_s, line
"""


def analyze(content):
    schedule = [(name, i * INTERVAL_S) for name, n in PLAN.items() for i in range(n)]
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript("""
            CREATE TABLE schedule(snapshot TEXT, sample_s INTEGER,
                                  PRIMARY KEY(snapshot, sample_s));
            CREATE TABLE packets(line INTEGER PRIMARY KEY, snapshot TEXT,
                                 sample_s INTEGER, received_s INTEGER, temperature_c REAL);
        """)
        db.executemany("INSERT INTO schedule VALUES (?,?)", schedule)
        db.executemany("INSERT INTO packets VALUES (?,?,?,?,?)", parse(content))
        rows = db.execute(REPLAY).fetchall()

    snapshots = {name: {"planned": n, "rows": 0, "received": 0,
                        **dict.fromkeys(KINDS, 0)} for name, n in PLAN.items()}
    findings = []
    for name, sample, line, kept, delay, temp in rows:
        stats = snapshots[name]
        key = dict(snapshot=name, sample_s=sample, source_line=line)
        if line is None:
            findings.append(dict(key, kind="missing"))
            continue
        stats["rows"] += 1
        if line != kept:
            findings.append(dict(key, kind="duplicates", kept_line=kept))
            continue
        stats["received"] += 1
        if temp is None:
            findings.append(dict(key, kind="blank_temperature"))
        elif not MIN_C <= temp <= MAX_C:
            findings.append(dict(key, kind="out_of_range", temperature_c=temp))
        if delay > MAX_DELAY_S:
            findings.append(dict(key, kind="late", delay_s=delay))

    for finding in findings:
        snapshots[finding["snapshot"]][finding["kind"]] += 1
    totals = Counter()
    for stats in snapshots.values():
        totals.update(stats)
    return {
        "scope": "Synthetic reconstruction of monitoring scenarios. No original site CSV.",
        "policy": {"interval_s": INTERVAL_S, "max_delay_s": MAX_DELAY_S,
                   "temperature_c_inclusive": [MIN_C, MAX_C],
                   "keep": "Earliest arrival per snapshot and sample time, then first CSV line."},
        "csv_sha256": sha256(content.encode("utf-8")).hexdigest(),
        "totals": dict(totals), "snapshots": snapshots, "findings": findings,
    }


def experiment():
    return analyze(synthetic_csv())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="replay a CSV on the fixed synthetic schedule")
    parser.add_argument("--export-csv", type=Path, help="create a new copy of the input CSV")
    parser.add_argument("--check", action="store_true", help="compare to telemetry-results.json")
    args = parser.parse_args()
    try:
        content = args.input.read_bytes().decode("utf-8") if args.input else synthetic_csv()
        result = analyze(content)
        if args.export_csv:
            with args.export_csv.open("x", encoding="utf-8", newline="") as out:
                out.write(content)
        if not args.check:
            print(json.dumps(result, indent=2))
            return 0
        if result != json.loads(SNAPSHOT.read_text(encoding="utf-8")):
            print("Telemetry snapshot mismatch.", file=sys.stderr)
            return 2
        print("Telemetry snapshot reproduced.", result["totals"])
        return 0
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
