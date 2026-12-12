"""Run the offline suite, check the saved evidence and write Markdown to stdout."""
from collections import Counter
import difflib
import json
from pathlib import Path
import subprocess
import sys

import continuity
import logcheck
import mutation_check
import telemetry
import trace_eval


ROOT = Path(__file__).resolve().parent

# The log fixture contains inputs only. Keep the expected summary decisions
# separate from the code under test. Each tuple is (decision, reason, source hint).
LOG_EXPECTED = {
    "retest": ("accept", "verified", "a1"),
    "right-ear": ("accept", "verified", "a2"),
    "at-limit": ("accept", "verified", "b0"),
    "over-limit": ("accept", "verified", "b1"),
    "zero-is-valid": ("accept", "verified", "d0"),
    "other-run": ("accept", "verified", "e0"),
    "superseded": ("reject", "stale_source", "a1"),
    "wrong-ear-same-value": ("reject", "wrong_scope", ""),
    "wrong-run-same-value": ("reject", "wrong_scope", ""),
    "wrong-side-label": ("reject", "wrong_side", ""),
    "invented-cause": ("reject", "unsupported_cause", ""),
    "wrong-number": ("reject", "value_mismatch", ""),
    "wrong-status": ("reject", "verdict_mismatch", ""),
    "equal-is-not-over": ("reject", "verdict_mismatch", ""),
    "no-reading": ("review", "reading_missing", ""),
    "fabricated-zero": ("reject", "invented_reading", ""),
    "stale-valid-reading": ("reject", "stale_source", "c1"),
    "absent-id": ("review", "source_missing", ""),
    "unrecognized-claim": ("reject", "invalid_schema", ""),
    "boolean-value": ("reject", "invalid_schema", ""),
    "missing-source": ("reject", "invalid_schema", ""),
    "numeric-string": ("reject", "invalid_schema", ""),
    "empty-cause": ("reject", "invalid_schema", ""),
    "insufficient-evidence": ("review", "source_missing", ""),
}


def checked(name, result, expected=None):
    """Compare types as well as values and show the first difference on stderr."""
    if expected is None:
        expected = logcheck.load(ROOT / name)

    def dump(obj):
        return json.dumps(obj, sort_keys=True, indent=2, allow_nan=False).splitlines()

    before, after = dump(expected), dump(result)
    if before != after:
        diff = difflib.unified_diff(before, after, fromfile=name, tofile="replay", lineterm="")
        raise ValueError("\n".join(line for _, line in zip(range(24), diff)))
    return result


def table(headers, rows):
    def line(cells):
        values = [str(x).replace("|", "&#124;").replace("\n", " ") for x in cells]
        if len(values) != len(headers):
            raise ValueError("inconsistent report columns")
        return "| " + " | ".join(values) + " |"

    return [line(headers), line(["---"] * len(headers)), *map(line, rows), ""]


def earbud_section():
    data = logcheck.load(ROOT / "log-cases.json")
    expected = {name: dict(state=state, reason=reason, expected_source=source)
                for name, (state, reason, source) in LOG_EXPECTED.items()}
    results = checked("LOG_EXPECTED", logcheck.evaluate(data), expected)
    totals = Counter(r["state"] for r in results.values())
    _, latest = logcheck.index_events(data["events"])
    rows = []
    for item in data["cases"]:
        name, run, ear = item["id"], item["run"], item["side"]
        actual = results[name]
        event = latest.get((run, ear))
        ref = event["id"] if event else "none"
        cited = item["summary"].get("source", "missing")
        rows.append((name, f"{run}/{ear}", ref, cited, expected[name]["state"],
                     actual["state"], actual["reason"]))
    lines = [
        "## Earbud current checks", "",
        "Run A illustrates why a current value alone is ambiguous. A left retest "
        "replaced 17 mA (a0) with 9 mA (a1). The right ear also measured 9 mA (a2). "
        "A right-ear summary citing a1 fails even though the number matches.", "",
        f'Of {len(rows)} [summaries](log-cases.json), {totals["accept"]} were accepted, '
        f'{totals["reject"]} rejected and {totals["review"]} referred for review. '
        "A summary can correctly report an over-limit reading. Missing measurements require review.", "",
    ]
    lines += table(("Case", "Run/ear", "Latest ID", "Cited ID", "Expected", "Observed", "Reason"), rows)
    return lines


def trace_section():
    cases = logcheck.load(trace_eval.CASES)["cases"]
    reference = logcheck.load(trace_eval.SNAPSHOT)
    result = checked("trace-results.json", trace_eval.evaluate(), reference)
    turns = [t for c in cases for t in c["turns"]]
    calls = sum(len(t["calls"]) for t in turns)
    lines = [
        "### Tool calls and retries", "",
        f'{len(cases)} [scripted traces](trace-cases.json) cover {len(turns)} turns and {calls} calls. '
        f'{result["counts"]["fail"]} traces contain deliberate faults. '
        "The turn shows the first failure or the last successful check. "
        "A timeout allows one retry. A second timeout requires a handoff.", "",
    ]
    rows = []
    for name, item in result["cases"].items():
        expected = reference["cases"][name]
        rows.append((name, expected["status"], item["status"], item["turn"], item["reason"]))
    lines += table(("Trace", "Expected", "Observed", "Turn", "Reason"), rows)
    return lines


def mutation_section():
    result = checked("mutation-results.json", mutation_check.experiment())
    clean, faults = result["controls"], result["mutations"]
    lines = [
        "### What would an answer check miss?", "",
        f'Each of {faults["total"]} [variants](mutation-results.json) changes one turn in one of '
        f'{clean["total"]} control traces. In {faults["final_only_missed"]} variants the final JSON '
        "at every turn stays correct despite a faulty call sequence. "
        f'Replay missed {faults["replay_missed"]} faults and misidentified the reason or turn '
        f'in {faults["wrong_diagnoses"]} cases. These results measure the checker on seeded faults.', "",
    ]
    lines += table(("Fault", "Cases", "Missed by answer check", "Missed by replay", "Wrong diagnosis"),
                   ((name, r["total"], r["final_only_missed"], r["replay_missed"], r["wrong_diagnoses"])
                    for name, r in result["by_fault"].items()))
    lines.append(f'False alarms on clean traces were {clean["final_only_false_alarms"]} for the '
                 f'answer check and {clean["replay_false_alarms"]} for replay.')
    return lines + [""]


def sensor_section():
    result = checked("continuity-results.json", continuity.experiment())
    stress, example = result["stress"], result["example"]
    local, tracked = stress["window_local_checks"], stress["continuity_gate"]
    lines = [
        "## Sensor continuity", "",
        f'The [stress test](continuity-results.json) covers {stress["samples"]:,} rows in '
        f'{stress["windows"]} windows with seed {stress["seed"]}. '
        "The second policy tracks repeated values across window boundaries and "
        "tightens timing tolerance from 25% to 15%. The comparison changes both rules.", "",
    ]
    lines += table(("Policy", "Faulty windows", "Detected", "Missed", "False alarms", "Precision", "Recall"),
                   ((name, r["faulty_windows"], r["true_positive_windows"], r["false_negative_windows"],
                     r["false_positive_windows"], f'{r["precision"]:.2%}', f'{r["recall"]:.2%}')
                    for name, r in (("Local", local), ("Continuous", tracked))))
    lines += ["A single window can have multiple faults. Counts below are per reason.", ""]
    rows = []
    for reason, a in local["by_reason"].items():
        b = tracked["by_reason"][reason]
        rows.append((reason, a["expected"], a["found"], b["found"], a["false_alarms"], b["false_alarms"]))
    lines += table(("Fault", "Expected", "Local hits", "Continuous hits", "Local false alarms",
                    "Continuous false alarms"), rows)
    lines += [
        f'{example["sensor"]} held the same value ({example["value"]}) from index '
        f'{example["first_index"]} through {example["last_index"]}. '
        "The repetition straddled two windows. A genuinely idle sensor can also trigger this check.", "",
    ]
    lines += table(("Index range", "Repeated values", "Local", "Continuous"),
                   ((f'{w["start"]}–{w["end"]}', w["repeated_samples"],
                     ", ".join(w["local"]) or "clear", ", ".join(w["continuous"]) or "clear")
                    for w in example["windows"]))
    return lines


def telemetry_section():
    result = checked("telemetry-results.json", telemetry.experiment())
    stats, policy = result["totals"], result["policy"]
    lines = [
        "## Packet loss and recovery", "",
        f'The [replay](telemetry-results.json) reads {stats["rows"]} rows for {stats["planned"]} '
        f'planned times, keeps {stats["received"]} unique arrivals and flags {stats["missing"]} '
        f'missing samples. Each scenario has its own clock. Recovery runs independently of the outage.', "",
        f'The sample interval is {policy["interval_s"]} s. A delay over {policy["max_delay_s"]} s '
        "counts as late. Temperature and latency checks apply only to the earliest arrival per slot.", "",
    ]
    rows = [(name, s["planned"], s["rows"], s["received"], *(s[k] for k in telemetry.KINDS))
            for name, s in [*result["snapshots"].items(), ("Total", stats)]]
    lines += table(("Scenario", "Planned", "Rows", "Kept", "Missing", "Duplicates",
                    "Blank", "Out of range", "Late"), rows)
    lines += ["### Replaying duplicate arrivals", "",
              "Arrival time determines which packet survives. The first CSV line breaks a tie.", ""]
    lines += table(("Scenario", "Sample time (s)", "Kept line", "Discarded line"),
                   ((r["snapshot"], r["sample_s"], r["kept_line"], r["source_line"])
                    for r in result["findings"] if r["kind"] == "duplicates"))
    lines += ["Missing packets have no source row. Inspect the planned times in seconds below.", ""]
    for name, info in result["snapshots"].items():
        if info["missing"]:
            times = [str(r["sample_s"]) for r in result["findings"]
                     if r["snapshot"] == name and r["kind"] == "missing"]
            lines.append(f'- {name} at {", ".join(times)} s')
    return lines + [""]


def model_section():
    import report_check
    out = report_check.experiment()
    runs = logcheck.load(ROOT / "report-run.json")
    lines = ["## Paired check of device report statements", "",
             "The second batch changes only the left retest in A, from 9 to 14 mA. "
             "Y means the entire statement is supported, including the cited event.", ""]
    lines += table(["ID", "Statement", "9 mA expected / observed", "14 mA expected / observed"],
                   [[i+1, row[0], report_check.key()[i] + " / " + runs["baseline"]["response"][i],
                     report_check.key(True)[i] + " / " + runs["changed"]["response"][i]]
                    for i, row in enumerate(report_check.ordered())])
    return lines + ["", f'Expected changes {out["expected_changes"]}. Observed changes {out["observed_changes"]}.',
                    "This replays two recorded responses to the same 16 statements.", ""]


def ablation_section():
    import ablation
    trial = ablation.experiment()
    columns = ["Timing", "Tolerance", "Freeze rule", "Detected", "False alarms", "Timing hits", "Freeze hits"]
    rows = [[x["timing_scope"], str(x["tolerance_pct"]) + "%", x["freeze"], x["tp"], x["fp"],
             x["timing_hits"], x["freeze_hits"]] for x in trial["cases"]]
    return ["## Sensor policy ablation", "",
            "All eight settings use the same synthetic records. Cross means that timing checks include adjacent windows.",
            "Run8 checks for eight repeated readings across the full stream. Span checks amplitude within each window.", ""
            ] + table(columns, rows) + [""]


def report():
    lines = [
        "# Device evidence review", "",
        "Independent simulations use synthetic readings and packet logs. "
        "The suite passed and the results matched the saved checks. "
        "Intentional failures remain visible below.", "",
        "[Earbuds](#earbud-current-checks) · [Sensors](#sensor-continuity) · "
        "[Packets](#packet-loss-and-recovery) · [Handoff](Handoff.md)", "",
    ]
    for section in (earbud_section, trace_section, mutation_section, sensor_section,
                    telemetry_section, model_section, ablation_section):
        lines.extend(section())
    lines += ["## Reproduce the review", "",
              "Run from the repository root with Python 3.10 or later. "
              "Test output goes to stderr. The Markdown report goes to stdout.", "",
              "```sh", "python3 -B verify.py > local-review.md", "diff -u Results.md local-review.md", "```"]
    return "\n".join(lines)


def main():
    tests = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover"],
                           cwd=ROOT, stdout=sys.stderr)
    if tests.returncode:
        return tests.returncode
    try:
        output = report()
    except (ValueError, KeyError, OSError) as error:
        print(f"Review failed. {error}", file=sys.stderr)
        return 2
    sys.stdout.buffer.write((output + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
