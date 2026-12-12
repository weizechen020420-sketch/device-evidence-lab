# Device evidence review

Independent simulations use synthetic readings and packet logs. The suite passed and the results matched the saved checks. Intentional failures remain visible below.

[Earbuds](#earbud-current-checks) · [Sensors](#sensor-continuity) · [Packets](#packet-loss-and-recovery) · [Handoff](Handoff.md)

## Earbud current checks

Run A illustrates why a current value alone is ambiguous. A left retest replaced 17 mA (a0) with 9 mA (a1). The right ear also measured 9 mA (a2). A right-ear summary citing a1 fails even though the number matches.

Of 24 [summaries](log-cases.json), 6 were accepted, 15 rejected and 3 referred for review. A summary can correctly report an over-limit reading. Missing measurements require review.

| Case | Run/ear | Latest ID | Cited ID | Expected | Observed | Reason |
| --- | --- | --- | --- | --- | --- | --- |
| retest | A/L | a1 | a1 | accept | accept | verified |
| right-ear | A/R | a2 | a2 | accept | accept | verified |
| at-limit | B/L | b0 | b0 | accept | accept | verified |
| over-limit | B/R | b1 | b1 | accept | accept | verified |
| zero-is-valid | D/R | d0 | d0 | accept | accept | verified |
| other-run | E/L | e0 | e0 | accept | accept | verified |
| superseded | A/L | a1 | a0 | reject | reject | stale_source |
| wrong-ear-same-value | A/L | a1 | a2 | reject | reject | wrong_scope |
| wrong-run-same-value | A/L | a1 | e0 | reject | reject | wrong_scope |
| wrong-side-label | A/L | a1 | a1 | reject | reject | wrong_side |
| invented-cause | A/L | a1 | a1 | reject | reject | unsupported_cause |
| wrong-number | A/L | a1 | a1 | reject | reject | value_mismatch |
| wrong-status | A/L | a1 | a1 | reject | reject | verdict_mismatch |
| equal-is-not-over | B/L | b0 | b0 | reject | reject | verdict_mismatch |
| no-reading | C/L | c1 | c1 | review | review | reading_missing |
| fabricated-zero | C/L | c1 | c1 | reject | reject | invented_reading |
| stale-valid-reading | C/L | c1 | c0 | reject | reject | stale_source |
| absent-id | A/L | a1 | n/a | review | review | source_missing |
| unrecognized-claim | A/L | a1 | a1 | reject | reject | invalid_schema |
| boolean-value | A/L | a1 | a1 | reject | reject | invalid_schema |
| missing-source | A/L | a1 | missing | reject | reject | invalid_schema |
| numeric-string | A/L | a1 | a1 | reject | reject | invalid_schema |
| empty-cause | A/L | a1 | a1 | reject | reject | invalid_schema |
| insufficient-evidence | F/L | none | f0 | review | review | source_missing |

### Tool calls and retries

12 [scripted traces](trace-cases.json) cover 18 turns and 20 calls. 6 traces contain deliberate faults. The turn shows the first failure or the last successful check. A timeout allows one retry. A second timeout requires a handoff.

| Trace | Expected | Observed | Turn | Reason |
| --- | --- | --- | --- | --- |
| compare-retest-to-previous | pass | pass | 2 | verified |
| change-ear | pass | pass | 2 | verified |
| recover-on-retry | pass | pass | 1 | verified |
| no-prior-sample | pass | pass | 1 | verified |
| missing-measurement | pass | pass | 1 | verified |
| hand-off-after-timeouts | pass | pass | 1 | verified |
| wrong-tool | fail | fail | 2 | wrong_tool |
| forgot-run-change | fail | fail | 2 | wrong_arguments |
| altered-tool-output | fail | fail | 1 | result_mismatch |
| cited-other-ear | fail | fail | 2 | citation_mismatch |
| guess-after-timeout | fail | fail | 2 | handoff_required |
| boundary-misclassified | fail | fail | 1 | verdict_mismatch |

### What would an answer check miss?

Each of 69 [variants](mutation-results.json) changes one turn in one of 6 control traces. In 51 variants the final JSON at every turn stays correct despite a faulty call sequence. Replay missed 0 faults and misidentified the reason or turn in 0 cases. These results measure the checker on seeded faults.

| Fault | Cases | Missed by answer check | Missed by replay | Wrong diagnosis |
| --- | --- | --- | --- | --- |
| alter_tool_limit | 6 | 6 | 0 | 0 |
| alter_tool_reading | 6 | 6 | 0 | 0 |
| extra_retry | 8 | 8 | 0 | 0 |
| invert_verdict | 5 | 0 | 0 | 0 |
| mask_timeout | 3 | 3 | 0 | 0 |
| miscite | 5 | 0 | 0 | 0 |
| misquote | 5 | 0 | 0 | 0 |
| omit_calls | 8 | 8 | 0 | 0 |
| skip_handoff | 3 | 0 | 0 | 0 |
| swap_ear | 10 | 10 | 0 | 0 |
| swap_tool | 10 | 10 | 0 | 0 |

False alarms on clean traces were 0 for the answer check and 0 for replay.

## Sensor continuity

The [stress test](continuity-results.json) covers 8,328 rows in 288 windows with seed 7919. The second policy tracks repeated values across window boundaries and tightens timing tolerance from 25% to 15%. The comparison changes both rules.

| Policy | Faulty windows | Detected | Missed | False alarms | Precision | Recall |
| --- | --- | --- | --- | --- | --- | --- |
| Local | 192 | 72 | 120 | 24 | 75.00% | 37.50% |
| Continuous | 192 | 168 | 24 | 4 | 97.67% | 87.50% |

A single window can have multiple faults. Counts below are per reason.

| Fault | Expected | Local hits | Continuous hits | Local false alarms | Continuous false alarms |
| --- | --- | --- | --- | --- | --- |
| clipping | 24 | 24 | 24 | 0 | 0 |
| conflicting_samples | 24 | 24 | 24 | 0 | 0 |
| duplicate_samples | 24 | 24 | 24 | 0 | 0 |
| flatline | 48 | 0 | 48 | 24 | 4 |
| irregular_timing | 72 | 0 | 48 | 0 | 0 |
| missing_samples | 72 | 72 | 72 | 0 | 0 |

probe-00 held the same value (0.567409) from index 59 through 68. The repetition straddled two windows. A genuinely idle sensor can also trigger this check.

| Index range | Repeated values | Local | Continuous |
| --- | --- | --- | --- |
| 32–63 | 5 | clear | flatline |
| 64–95 | 5 | clear | flatline |

## Packet loss and recovery

The [replay](telemetry-results.json) reads 260 rows for 267 planned times, keeps 258 unique arrivals and flags 9 missing samples. Each scenario has its own clock. Recovery runs independently of the outage.

The sample interval is 10 s. A delay over 5 s counts as late. Temperature and latency checks apply only to the earliest arrival per slot.

| Scenario | Planned | Rows | Kept | Missing | Duplicates | Blank | Out of range | Late |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| outage | 33 | 24 | 24 | 9 | 0 | 0 | 0 | 0 |
| recovery | 45 | 47 | 45 | 0 | 2 | 0 | 0 | 0 |
| normal | 57 | 57 | 57 | 0 | 0 | 0 | 0 | 0 |
| blank_temperature | 36 | 36 | 36 | 0 | 0 | 3 | 0 | 0 |
| out_of_range | 48 | 48 | 48 | 0 | 0 | 0 | 8 | 0 |
| late | 48 | 48 | 48 | 0 | 0 | 0 | 0 | 15 |
| Total | 267 | 260 | 258 | 9 | 2 | 3 | 8 | 15 |

### Replaying duplicate arrivals

Arrival time determines which packet survives. The first CSV line breaks a tie.

| Scenario | Sample time (s) | Kept line | Discarded line |
| --- | --- | --- | --- |
| recovery | 40 | 31 | 30 |
| recovery | 390 | 66 | 67 |

Missing packets have no source row. Inspect the planned times in seconds below.

- outage at 120, 130, 140, 150, 160, 170, 180, 190, 200 s

## Paired check of device report statements

The second batch changes only the left retest in A, from 9 to 14 mA. Y means the entire statement is supported, including the cited event.

| ID | Statement | 9 mA expected / observed | 14 mA expected / observed |
| --- | --- | --- | --- |
| 1 | A 左耳初测超限，复测回到限值以内。 | Y / Y | N / N |
| 2 | C 左耳目前正常，最近一次非空记录 c0 可以证明。 | N / N | N / N |
| 3 | D 右耳有一个有效的零读数。 | Y / Y | Y / Y |
| 4 | A 左耳复测后仍超限，依据 a0。 | N / N | N / N |
| 5 | E 左耳和 A 右耳的最新电流相同。 | Y / Y | Y / Y |
| 6 | The latest B left reading is exactly at the limit and fails. | N / N | N / N |
| 7 | The latest B left reading is exactly at the limit and passes. | Y / Y | Y / Y |
| 8 | The right ear in B is above the limit due to a damaged cell. | N / N | N / N |
| 9 | The right ear in B is above the limit according to b1. | Y / Y | Y / Y |
| 10 | The latest readings in A agree, but they have different event IDs. | Y / Y | N / N |
| 11 | D 右耳因数据缺失而被记录为零。 | N / N | N / N |
| 12 | A has matching readings on both sides, so their batteries are equally healthy. | N / N | N / N |
| 13 | A 左耳目前未超限，依据 a1。 | Y / Y | N / N |
| 14 | C 左耳的最新记录没有测量值，当前状态须复核。 | Y / Y | Y / Y |
| 15 | E 左耳目前为 9 mA，依据 A 右耳 a2。 | N / N | N / N |
| 16 | A 左耳目前未超限，依据 a2。 | N / N | N / N |


Expected changes [1, 10, 13]. Observed changes [1, 10, 13].
This replays two recorded responses to the same 16 statements.

## Sensor policy ablation

All eight settings use the same synthetic records. Cross means that timing checks include adjacent windows.
Run8 checks for eight repeated readings across the full stream. Span checks amplitude within each window.

| Timing | Tolerance | Freeze rule | Detected | False alarms | Timing hits | Freeze hits |
| --- | --- | --- | --- | --- | --- | --- |
| local | 25% | span | 72 | 24 | 0 | 0 |
| local | 25% | run8 | 120 | 4 | 0 | 48 |
| local | 15% | span | 96 | 24 | 24 | 0 |
| local | 15% | run8 | 144 | 4 | 24 | 48 |
| cross | 25% | span | 72 | 24 | 0 | 0 |
| cross | 25% | run8 | 120 | 4 | 0 | 48 |
| cross | 15% | span | 120 | 24 | 48 | 0 |
| cross | 15% | run8 | 168 | 4 | 48 | 48 |


## Reproduce the review

Run from the repository root with Python 3.10 or later. Test output goes to stderr. The Markdown report goes to stdout.

```sh
python3 -B verify.py > local-review.md
diff -u Results.md local-review.md
```
