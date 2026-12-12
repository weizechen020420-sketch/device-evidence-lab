"""Controlled 2 x 2 x 2 ablation on one unchanged synthetic telemetry cohort."""
from collections import defaultdict
from itertools import product
import json
from continuity import stress_streams, compare, scores


def experiment(seed=7919):
    rows, settings, truth = stress_streams(seed=seed)
    baseline, final, _ = compare(rows, settings)
    width, period = settings.width, settings.period_ms
    clocks = defaultdict(dict)
    for row in rows:
        t = clocks[row.sensor]
        t[row.index] = min(row.time_ms, t.get(row.index, row.time_ms))

    cases = []
    for cross_window, tolerance, repeat_rule in product([False, True], [25, 15], [False, True]):
        # Freeze rules and timing checks operate independently on unchanged readings.
        flat_source = final if repeat_rule else baseline
        actual = {key: labels - {"irregular_timing"} for key, labels in flat_source.items()}
        for key in truth:
            assert baseline[key] - {"flatline", "irregular_timing"} == final[key] - {"flatline", "irregular_timing"}
        for sensor, stamps in clocks.items():
            ordered = sorted(stamps.items())
            for (i, t0), (j, t1) in zip(ordered, ordered[1:]):
                if not cross_window and i // width != j // width:
                    continue
                residual = abs(t1 - t0 - (j - i) * period)
                if residual > period * (tolerance / 100):
                    actual[sensor, (j // width) * width].add("irregular_timing")
        if (cross_window, tolerance, repeat_rule) == (False, 25, False):
            assert actual == baseline
        if (cross_window, tolerance, repeat_rule) == (True, 15, True):
            assert actual == final
        report = scores(truth, actual)
        cases.append(dict(
            timing_scope="cross" if cross_window else "local",
            tolerance_pct=tolerance,
            freeze="run8" if repeat_rule else "span",
            tp=report["true_positive_windows"], fp=report["false_positive_windows"],
            fn=report["false_negative_windows"], recall=report["recall"], precision=report["precision"],
            timing_hits=report["by_reason"]["irregular_timing"]["found"],
            freeze_hits=report["by_reason"]["flatline"]["found"],
            timing_start_indices=sorted({start for (sensor, start), reasons in actual.items()
                                         if "irregular_timing" in reasons}),
        ))
    return dict(seed=seed, rows=len(rows), windows=len(truth),
                faulty=sum(bool(v) for v in truth.values()), cases=cases)


if __name__ == "__main__":
    print(json.dumps(experiment(), indent=2))
