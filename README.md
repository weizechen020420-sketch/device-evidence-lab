# Device fault report evaluation

**Can a report be wrong when the number is right?** An earbud retest produces 9 mA on both sides. The report says the right ear passed, but it cites the left ear. Matching by value alone cannot catch that error.

[Download the bilingual demo](Demo.html) · [Original two-page review · 70 tests](Review.pdf) · [Reproduced results](Results.md) · [Retest handoff](Handoff.md)

Open the downloaded HTML file locally. Change the left retest from 9 to 14 mA. The right reading stays the same. The next tab shows exactly which model judgments changed.

## What this project checks

I used three questions from device testing to build this independent project. All measurements, operating limits and packet logs are synthetic. There are no employer records or customer specifications in this repository.

| Engineering question | Test | Where to look |
| --- | --- | --- |
| Does the summary cite the right measurement? | Match the run, ear and most recent event. Check statements again after one reading changes. | [Summary validator](logcheck.py), [paired model check](report_check.py) |
| Can a tester trust a missing value? | Reconcile scheduled samples and received packets before interpreting a sensor field. | [SQLite replay](telemetry.py), [row evidence](telemetry-results.json) |
| Can a seemingly normal value hide a fault? | Compare separate-window checks with checks on the full stream. | [Continuity test](continuity.py), [boundary example](continuity-results.json) |

A fourth issue cuts across these checks. A technician receiving a fault report needs the evidence, the reproduction steps and any remaining uncertainty. The [handoff example](Handoff.md) separates a change observed in a retest from a claim about its cause.

## Run on a laptop

Python 3.10+ with SQLite and the standard library is sufficient. No model key or outside service is needed to replay recorded results.

```sh
python3 -B verify.py > local-review.md
diff -u Results.md local-review.md
```

The verifier runs 75 automated tests. A clean replay returns 0 and the diff is empty. Six traces deliberately include failures. Successful verification means the checker reproduced the expected decisions.

## 1. Earbud reports and tool calls

**Recorded model check.** Two new Gemini desktop conversations received the same 16 English and Chinese statements. Only the value at event a1 changed. The recorded decisions changed on statements 1, 10 and 13, as expected. The other 13 remained stable. This is a paired diagnostic on one set of statements. It cannot establish a general accuracy rate. The app did not expose a pinned model snapshot or sampling seed.

[Recorded decisions and input hashes](report-run.json) · [Original simulated readings](log-cases.json)

```sh
python3 -B report_check.py --prompt
python3 -B report_check.py --prompt --changed
python3 -B report_check.py
```

The first two commands show the exact text for a fresh evaluation. The third scores the recorded decisions. Use `--score` with a new 16-character Y/N response and add `--changed` for the 14 mA input.

**Tool replay.** The [12 scripted traces](trace-cases.json) contain 18 turns and 20 calls. Six controls supply the starting points for [11 types of fault injection](mutation_check.py). The baseline compares each turn's complete final answer against an independently specified reference. The replay additionally checks the tool, parameters, retry behavior and observed result.

| Cases | Count | Flagged by answer check | Flagged by replay |
| --- | ---: | ---: | ---: |
| Clean controls | 6 | 0 | 0 |
| Changed call, unchanged answer | 51 | 0 | 51 |
| Changed answer | 18 | 18 | 18 |

The 69 variants share six controls. Their results describe coverage of known faults. In one variant a second timeout is logged as an empty result. Both versions request manual review, but the wrong status sends the technician to the wrong evidence.

The [local HTTP client](tool_client.py) permits one retry on timeout. The [10 interface tests](test_tool_client.py) also cover malformed and ambiguous JSON, missing measurements and wrong-ear references. The tests use loopback when available or HTTP over a local socket pair where binding is restricted.

## 2. Outage or blank temperature?

The [six synthetic snapshots](telemetry-results.json) contain 260 packet rows. In the outage snapshot 24 of 33 scheduled samples arrived. A separate recovery snapshot has 47 rows for 45 distinct samples. Row 31 arrives before row 30, so retaining the first file row would pick a conflicting value. Row 132 is an example of a delivered packet with no temperature.

```sh
python3 -B telemetry.py --export-csv samples.csv
python3 -B telemetry.py --input samples.csv --check
```

The export creates a new file. Each snapshot uses its own clock. The earliest arrival for each snapshot and sample time wins, with file order as a tie breaker.

## 3. Frozen reading across two windows

Samples 59–68 have identical values. A window boundary leaves five samples on either side, short of the eight consecutive values required by the full-stream rule. The two policies also differ in their timing tolerance and plateau criteria.

Across 24 synthetic streams and 288 windows, the full-stream policy detected 168 of 192 faulty windows, compared with 72 for the earlier policy. False alarms fell from 24 to four. Small timing shifts account for 24 missed windows. An idle process can still resemble a frozen sensor.

### What helped?

[Rebuild the eight combinations](ablation.py) with `python3 -B ablation.py`. Starting from the original policy, I changed one setting per row. The [full table](Results.md#sensor-policy-ablation) shows the other combinations.

| Rule in force | Detected / 192 | False alarms |
| --- | ---: | ---: |
| Window amplitude and 25% timing tolerance | 72 | 24 |
| Replace amplitude with eight equal consecutive readings across the stream | 120 | 4 |
| Tighten timing tolerance to 15% within windows | 144 | 4 |
| Also check timing across boundaries | 168 | 4 |

At 25% tolerance, adding cross-boundary timing alone found no additional faults. The final 24 detections depend on the tighter tolerance as well as checking across the boundary. These differences describe one controlled dataset.

### What changes when a freeze starts one sample later?

Run `python3 -B test_boundaries.py` to [sweep every start position](test_boundaries.py) in a 32-sample window. Each synthetic stream has a changing signal on both sides of a constant run. A run of eight or more should flag every window it touches. The test compares the exact window IDs, so a flag in the wrong window cannot cancel a miss.

| Repeated samples | Start positions | Expected window flags | Observed flags | Positions with a mismatch |
| ---: | ---: | ---: | ---: | ---: |
| 7 | 32 | 0 | 0 | 0 |
| 8 | 32 | 39 | 39 | 0 |
| 9 | 32 | 40 | 40 | 0 |

Seven of the eight-sample runs straddle a boundary. Each contributes two flags, giving 39 flags in 32 streams. The sweep checks rule implementation. A real idle process could produce identical readings.

A separate negative control exposed a blind spot. A non-finite reading or timestamp could leave an otherwise normal window unflagged. [The stream checker](continuity.py) now rejects those records before scoring and identifies the sensor and sample index. The original 288-window comparison is unchanged.

## 中文概览

这是从设备测试经历延伸出的个人项目。先查耳机报告引用的批次、耳侧和复测记录，再查上报缺失、补传重复或跨窗口的异常是否影响原始数据。所有设备记录均为模拟样例。两轮模型测试保存原始回答，复算时无需联网。
