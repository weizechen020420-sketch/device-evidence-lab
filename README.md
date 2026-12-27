# Device Evidence Lab

Samples 59 through 68 all have the same value. The freeze detector needs eight consecutive matches, but a window boundary splits the run into two groups of five. Resetting the counter at that boundary hides the fault.

[Reproduce the detector comparison](ablation.py) with `python3 -B ablation.py`. The [results](Results.md#sensor-policy-ablation) separate the effect of carrying state across windows from changes to timing tolerance and plateau detection. The full policy still misses 24 faulty windows in the synthetic test set.

[Download both demos and source (ZIP)](https://github.com/weizechen020420-sketch/device-evidence-lab/archive/refs/heads/main.zip) · [Original review (PDF, 70-test version)](Review.pdf) · [Reproduced results](Results.md) · [Retest handoff](Handoff.md) · [CT reconstruction lab](#4-how-many-projections-does-the-reconstruction-need)

Extract the ZIP and open `Demo.html` in a browser. Change the left retest from 9 to 14 mA. The right reading stays the same. The next tab shows exactly which model judgments changed.

## Test coverage

The measurements, limits and packet logs are synthetic. The earbud report checks share fixtures and validation code with [AI Release Eval](https://github.com/weizechen020420-sketch/ai-release-eval#readme). The signal and CT experiments run separately.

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

The verifier runs 90 automated tests. A clean replay returns 0 and the diff is empty. Six traces deliberately include failures. Successful verification means the checker reproduced the expected decisions.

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

## 4. How many projections does the reconstruction need?

[Download the CT viewer and source (ZIP)](https://github.com/weizechen020420-sketch/device-evidence-lab/archive/refs/heads/main.zip) · [Read the measurements](ct-results.json) · [Review the numerical method](ct_recon.py) · [See the tests](test_ct_recon.py)

A smoother background can hide a loss of detail. On this synthetic target the Hann window improves whole-image accuracy at 12 and 36 views. At 108 views it still suppresses background streaks, but Ram-Lak reproduces the target more closely. Open `ct-viewer.html` in the extracted folder. Switch filters at 108 views and follow the rightmost bead on row 57. Click a different row to move the profile or export the selected samples as CSV.

![Synthetic phantom and six filtered backprojections, comparing two filters at 12, 36 and 108 angles](ct-comparison.svg)

| Views over 180° | Ram-Lak RMSE | Hann RMSE | Ram-Lak background RMS | Hann background RMS |
| ---: | ---: | ---: | ---: | ---: |
| 12 | 0.149253 | 0.112130 | 0.189025 | 0.134745 |
| 36 | 0.059028 | 0.045826 | 0.065344 | 0.022814 |
| 108 | 0.029727 | 0.039430 | 0.011129 | 0.002720 |

**Forward model.** Nine additive ellipses form a disk, angled inserts, a ring and three small beads. Each of 193 detector positions samples a parallel ray at pitch 1/64. The simulator evaluates the exact chord of each ellipse, avoiding the reuse of a rasterized reference as the projection model. For semi-axes `a` and `b`, projected half-width `r` and ray offset `s` from the projected center, the chord inside the ellipse has length `2ab/r × sqrt(1 − (s/r)²)`. Its contribution is zero outside the ellipse. Both sparse scans take evenly spaced subsets of the 108 views.

**Reconstruction.** The spatial ramp coefficients include the integration pitch. Convolution uses zero extension. The Hann variant convolves the ramp with weights ¼, ½, ¼. Linear interpolation and angular weights of π divided by the view count map the filtered readings back to 113 × 113 pixel centers. See Kak and Slaney, [Principles of Computerized Tomographic Imaging, chapter 3](https://engineering.purdue.edu/~malcolm/pct/CTI_Ch03.pdf), for the parallel-beam model and filtered backprojection.

**Scoring.** Whole-image root mean square error covers the full square. Background RMS uses only the annulus with radii 0.86 through 0.98, where the reference equals zero. Both metrics include negative values and overshoot. Only the displayed image clips values to 0–1. The viewer stores profile samples at 1/4096 precision. The JSON reports six decimal places from the full-precision calculation.

Run from the repository root. The final command expects an empty or new output directory.

```sh
python3 -B -m unittest -v test_ct_recon
python3 -B ct_recon.py --check
python3 -B ct_recon.py --out ct-build
```

All values use arbitrary units. This educational simulation uses ideal, noiseless line integrals. It contains no patient scans and makes no claim about diagnostic quality, radiation dose or scanner calibration.

## 中文概览

这是从设备测试经历延伸出的个人项目。先查耳机报告引用的批次、耳侧和复测记录，再查上报缺失、补传重复或跨窗口的异常是否影响原始数据。所有设备记录均为模拟样例。两轮模型测试保存原始回答，复算时无需联网。

[下载压缩包](https://github.com/weizechen020420-sketch/device-evidence-lab/archive/refs/heads/main.zip)并解压，双击 `Demo.html` 查看耳机复测，双击 `ct-viewer.html` 查看 CT 实验。先用 12 个角度比较两种滤波方式，再切到 108 个角度，观察中间一行最右边的小圆点。Hann 滤波让背景更干净，但在 108 个角度下，整幅图的误差反而更大。网页可切换剖面行并导出 CSV。数据来自理想几何模型，仅供教学。
