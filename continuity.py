"""Compare two quality policies on 24 synthetic sensor streams.

Each report covers 32 index slots. Local checks use amplitude span and a 25%
cadence tolerance. The alternative tracks constant runs across windows and
uses a 15% cadence tolerance. The comparison changes both rules at once.
A flagged window can have multiple reasons. Score the reasons separately.
"""
from collections import defaultdict
from dataclasses import dataclass, replace
import json
import math
import random


@dataclass(frozen=True)
class Sample:
    sensor: str
    index: int
    time_ms: float
    value: float


@dataclass(frozen=True)
class Settings:
    width: int = 32
    period_ms: float = 10.0
    low: float = -1.0
    high: float = 1.0


def stress_streams(seed=7919, trials=24):
    """Generate interleaved recordings and a set of expected reasons per window."""
    rng = random.Random(seed)
    settings = Settings(width=32)
    width, period = settings.width, settings.period_ms
    rows = []
    truth = {}

    for trial in range(trials):
        sensor = f"probe-{trial:02d}"
        phase = rng.uniform(0, 2 * math.pi)
        rate = rng.uniform(0.16, 0.28)
        amplitude = rng.uniform(0.24, 0.64)
        samples = {}
        for index in range(12 * width):
            value = amplitude * math.sin(rate * index + phase) + rng.uniform(-0.03, 0.03)
            if index // width == 3:
                value *= 0.002
            time_ms = period * (index + rng.uniform(-0.015, 0.015))
            if index >= 4 * width:
                time_ms += period * 0.2
            samples[index] = Sample(sensor, index, time_ms, value)

        freeze_start = 2 * width - rng.randrange(3, 6)
        freeze_value = samples[freeze_start].value
        for index in range(freeze_start, freeze_start + rng.randrange(8, 12)):
            samples[index] = replace(samples[index], value=freeze_value)
        for index, shift in ((5 * width + 8, 0.20), (10 * width + 8, 0.07)):
            samples[index] = replace(samples[index], time_ms=samples[index].time_ms + period * shift)

        if trial % 6 == 0:
            # A real signal can stay unchanged when a process is idle.
            for index in range(7 * width + 4, 7 * width + 14):
                samples[index] = replace(samples[index], value=0.25)

        for index in range(6 * width + 4, 6 * width + 8):
            del samples[index]
        for index in range(9 * width - 3, 10 * width):
            del samples[index]
        clipped = 6 * width + 18
        samples[clipped] = replace(samples[clipped], value=settings.high)
        rows.append(samples[6 * width + 12])
        conflict = samples[6 * width + 16]
        rows.append(replace(conflict, value=-0.2))
        rows.extend(samples.values())

        labels = {
            1: {"flatline"},
            2: {"flatline"},
            4: {"irregular_timing"},
            5: {"irregular_timing"},
            6: {"missing_samples", "duplicate_samples", "conflicting_samples", "clipping"},
            8: {"missing_samples"},
            9: {"missing_samples"},
            10: {"irregular_timing"},
        }
        for bucket in range(12):
            truth[sensor, bucket * width] = labels.get(bucket, set())
    rng.shuffle(rows)
    return rows, settings, truth


def scores(truth, actual):
    if truth.keys() != actual.keys():
        raise ValueError("Expected and observed window keys differ.")
    faulty = sum(bool(reasons) for reasons in truth.values())
    detected = sum(bool(truth[key] and actual[key]) for key in truth)
    flagged = sum(bool(reasons) for reasons in actual.values())
    false_positive = flagged - detected
    by_reason = {}
    for name in sorted(set.union(set(), *truth.values(), *actual.values())):
        count = sum(name in truth[key] for key in truth)
        hit = sum(name in truth[key] and name in actual[key] for key in truth)
        false_alarm = sum(name not in truth[key] and name in actual[key] for key in truth)
        by_reason[name] = {"expected": count, "found": hit, "false_alarms": false_alarm}
    return {
        "faulty_windows": faulty,
        "true_positive_windows": detected,
        "false_negative_windows": faulty - detected,
        "false_positive_windows": false_positive,
        "true_negative_windows": len(truth) - faulty - false_positive,
        "precision": round(detected / flagged, 4) if flagged else None,
        "recall": round(detected / faulty, 4) if faulty else None,
        "by_reason": by_reason,
    }


def repeated_runs(observations, settings, minimum=8):
    """Yield inclusive index ranges. Gaps, clipping and conflicting rows break a run."""
    first = last = value = None
    for index, payloads in sorted(observations.items()):
        current = next(iter(payloads))[1] if len(payloads) == 1 else None
        usable = current is not None and settings.low < current < settings.high
        if first is None or not usable or index != last + 1 or current != value:
            if first is not None and last - first + 1 >= minimum:
                yield first, last, value
            first = index if usable else None
            value = current
        last = index
    if first is not None and last - first + 1 >= minimum:
        yield first, last, value


def compare(samples, settings):
    """Reconstruct each sensor independently, including completely missing windows."""
    streams = defaultdict(lambda: defaultdict(set))
    duplicates = set()
    width, period = settings.width, settings.period_ms
    if type(width) is not int or width <= 0:
        raise ValueError("window width must be a positive integer")
    if (not all(math.isfinite(v) for v in (period, settings.low, settings.high))
            or period <= 0 or settings.low >= settings.high):
        raise ValueError("expected a finite positive period and ordered finite limits")
    for row in samples:
        if type(row.index) is not int or row.index < 0:
            raise ValueError("sample index must be a nonnegative integer")
        if not (math.isfinite(row.time_ms) and math.isfinite(row.value)):
            raise ValueError(f"non-finite timestamp or value at {row.sensor}[{row.index}]")
        payloads = streams[row.sensor][row.index]
        if payloads:
            duplicates.add((row.sensor, (row.index // width) * width))
        payloads.add((row.time_ms, row.value))

    local, continuous, runs = {}, {}, {}
    for sensor, observations in sorted(streams.items()):
        first = min(observations) // width
        last = max(observations) // width
        for bucket in range(first, last + 1):
            start = bucket * width
            key = sensor, start
            entries = [observations[i] for i in range(start, start + width) if i in observations]
            values = [v for entry in entries for _, v in entry]
            shared = set()
            if len(entries) < width:
                shared.add("missing_samples")
            if key in duplicates:
                shared.add("duplicate_samples")
            if any(len(entry) > 1 for entry in entries):
                shared.add("conflicting_samples")
            if any(v <= settings.low or v >= settings.high for v in values):
                shared.add("clipping")
            local[key], continuous[key] = shared.copy(), shared.copy()
            if values and len(entries) >= width // 2 and max(values) - min(values) < 0.005 * (settings.high - settings.low):
                local[key].add("flatline")

        # A timing error is charged to the later observation. Missing slots still consume time.
        stamps = [(i, min(t for t, _ in payloads)) for i, payloads in sorted(observations.items())]
        for (before, t0), (after, t1) in zip(stamps, stamps[1:]):
            error = abs(t1 - t0 - (after - before) * period)
            key = sensor, (after // width) * width
            if before // width == after // width and error > 0.25 * period:
                local[key].add("irregular_timing")
            if error > 0.15 * period:
                continuous[key].add("irregular_timing")

        runs[sensor] = list(repeated_runs(observations, settings))
        for left, right, _ in runs[sensor]:
            for bucket in range(left // width, right // width + 1):
                continuous[sensor, bucket * width].add("flatline")
    return local, continuous, runs


def experiment(seed=7919):
    samples, settings, truth = stress_streams(seed)
    local, continuous, runs = compare(samples, settings)
    sensor, width = "probe-00", settings.width
    left, right, level = next(run for run in runs[sensor] if run[0] // width != run[1] // width)
    windows = []
    for bucket in range(left // width, right // width + 1):
        start, end = bucket * width, (bucket + 1) * width - 1
        key = sensor, start
        windows.append({
            "start": start, "end": end,
            "repeated_samples": min(right, end) - max(left, start) + 1,
            "local": sorted(local[key]), "continuous": sorted(continuous[key]),
        })
    return {
        "stress": {
            "seed": seed,
            "samples": len(samples),
            "windows": len(truth),
            "window_local_checks": scores(truth, local),
            "continuity_gate": scores(truth, continuous),
        },
        "example": {
            "sensor": sensor,
            "first_index": left,
            "last_index": right,
            "value": round(level, 6),
            "windows": windows,
            "samples": [
                {"index": sample.index, "value": round(sample.value, 6)}
                for sample in sorted(samples, key=lambda sample: sample.index)
                if sample.sensor == sensor and left - 1 <= sample.index <= right + 1
            ],
        },
    }


if __name__ == "__main__":
    print(json.dumps(experiment(), indent=2))
