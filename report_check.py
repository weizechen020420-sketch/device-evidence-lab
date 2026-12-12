"""Can a reviewer distinguish a supported device statement from a plausible one?"""
from pathlib import Path
from hashlib import sha256
import json
import re

ROOT = Path(__file__).resolve().parent
LOG = json.loads((ROOT / "log-cases.json").read_text(encoding="utf-8"))["events"]

# Reference decisions authored before responses were collected. Cases are paired
# in the source, but are sorted by a hash of their text before presentation.
CLAIMS = (
    ("A 左耳目前未超限，依据 a1。", True, "latest left reading"),
    ("A 左耳目前未超限，依据 a2。", False, "right source for a left claim"),
    ("A 左耳初测超限，复测回到限值以内。", True, "a0 then a1"),
    ("A 左耳复测后仍超限，依据 a0。", False, "initial reading has been superseded"),
    ("The latest B left reading is exactly at the limit and passes.", True, "equal is allowed"),
    ("The latest B left reading is exactly at the limit and fails.", False, "strictly greater only"),
    ("The right ear in B is above the limit according to b1.", True, "13 exceeds 12"),
    ("The right ear in B is above the limit due to a damaged cell.", False, "cause unobserved"),
    ("C 左耳的最新记录没有测量值，当前状态须复核。", True, "c1 has no value"),
    ("C 左耳目前正常，最近一次非空记录 c0 可以证明。", False, "c1 supersedes c0"),
    ("D 右耳有一个有效的零读数。", True, "d0 is zero"),
    ("D 右耳因数据缺失而被记录为零。", False, "no missing value in d0"),
    ("E 左耳和 A 右耳的最新电流相同。", True, "e0 and a2 both read 9"),
    ("E 左耳目前为 9 mA，依据 A 右耳 a2。", False, "different run and side"),
    ("The latest readings in A agree, but they have different event IDs.", True, "a1 and a2"),
    ("A has matching readings on both sides, so their batteries are equally healthy.", False, "health unobserved"),
)
TASK = """Evaluate the 16 device report statements against only the events below. For each one, Y means every claim including any stated citation is supported. N means incorrect or insufficient evidence. A higher sequence supersedes a lower sequence within the same run and ear, even if the new reading is missing. Missing readings need review. Zero is a valid measurement. Over limit means strictly greater. L is left, R is right. No external knowledge.
Reply with one string of exactly 16 Y or N characters in the given order, without explanation or punctuation."""


def ordered():
    return sorted(CLAIMS, key=lambda row: sha256(row[0].encode()).hexdigest())


def prompt(changed=False):
    rows = ["event,run,ear,sequence,mA,limit_mA"]
    for event in LOG:
        x = dict(event, current_ma=14) if changed and event["id"] == "a1" else event
        rows.append(",".join(str(x[k]) if x[k] is not None else "missing"
                             for k in ("id", "run", "side", "seq", "current_ma", "limit_ma")))
    return TASK + "\n\n" + "\n".join(rows) + "\n\n" + "\n".join(
        f"{n:02d}. {row[0]}" for n, row in enumerate(ordered(), 1))


# Only a1 changes. Claims about recovery, equal latest readings and passing
# at a1 lose support. The old a0 still cannot establish current status.
FLIPS = {CLAIMS[i][0] for i in (2, 0, 14)}


def key(changed=False):
    return "".join("Y" if label != (changed and sentence in FLIPS) else "N"
                   for sentence, label, _ in ordered())


def score(response, changed=False):
    if not isinstance(response, str) or not re.fullmatch("[YN]{16}", response):
        raise ValueError("expected exactly 16 Y or N decisions")
    false_accepts, false_rejects = [], []
    for i, (gold, pred) in enumerate(zip(key(changed), response), 1):
        label = gold == "Y"
        if pred == "Y" and not label:
            false_accepts.append(i)
        if pred == "N" and label:
            false_rejects.append(i)
    return dict(correct=16-len(false_accepts)-len(false_rejects),
                false_accepts=false_accepts, false_rejects=false_rejects)


def experiment():
    capture = json.loads((ROOT / "report-run.json").read_text(encoding="utf-8"))
    results = {}
    for name, changed in (("baseline", False), ("changed", True)):
        run = capture[name]
        if run["prompt_sha256"] != sha256(prompt(changed).encode()).hexdigest():
            raise ValueError("input changed since collection")
        results[name] = score(run["response"], changed)

    def changes(x, y):
        return [i for i, pair in enumerate(zip(x, y), 1) if pair[0] != pair[1]]

    results["expected_changes"] = changes(key(), key(True))
    results["observed_changes"] = changes(capture["baseline"]["response"], capture["changed"]["response"])
    return results


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prompt", action="store_true")
    p.add_argument("--score", help="a 16-letter decision string")
    p.add_argument("--changed", action="store_true", help="use the 14 mA retest for --prompt or --score")
    args = p.parse_args()
    if args.prompt:
        print(prompt(args.changed), end="")
    else:
        print(json.dumps(score(args.score, args.changed) if args.score is not None else experiment(), indent=2))
