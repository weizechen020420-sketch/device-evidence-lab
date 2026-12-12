# Handoff | Verifying a device fault report

These independent simulations check whether a report cites the right run, side and sample. A correct reading alone cannot establish a cause.

## Reproduce the review

Run from the repository root with Python 3.10 or later.

```sh
python3 -B trace_eval.py --check
python3 -B logcheck.py
python3 -B -m unittest test_trace_eval test_logcheck.EvidenceTests.test_known_decisions
```

All three commands should exit 0. The [snapshot](trace-results.json) contains six valid traces and six deliberate failures. Expect 6 accepted summaries, 15 rejections and 3 referrals for review.

## Spot checks

Compare [tool calls](trace-cases.json) with [source events](log-cases.json).

| Case | Acceptance check |
| --- | --- |
| `cited-other-ear` | Turn 2 requests the right ear. Both sides read 9 mA. Citing left event `a1` instead of right event `a2` must produce `citation_mismatch`. |
| `superseded` | Reject the 17 mA reading from `a0` as `stale_source`. The latest left reading, `a1`, is 9 mA against a 12 mA limit. |
| `recover-on-retry` | The [client](tool_client.py) retries the same request once after a timeout. Event `b1` reads 13 mA against 12 mA. The device fails and the trace passes. |
| `hand-off-after-timeouts` | After two timeouts, expect `review` with a null source and reading. The stored 0 mA in `d0` was never returned. |

## Wireless charging noise | Manual review only

Synthetic trials used the same case, charging pad, position and load. A listener heard a tone in trials 1–3 before a capacitor change and only in trial 2 of 3 afterward.

**Observation.** The tone occurred less often but persisted.

**Root cause.** Unresolved. Alternate the original and modified configurations in a blinded listening test before attributing the change to the capacitor.

If a check differs, send the commit ID, case ID, first divergent turn or event, and expected and observed output. Preserve the original fixtures.
