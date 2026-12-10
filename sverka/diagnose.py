"""Examine the last recorded stage on the labelled card after each run."""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from .agents import BUDGET, MODES, run
from .benchmark import write_csv
from .evaluation import score
from .fixture import build, cases

OUTCOMES = ("hit", "other_key", "unseen", "inspect", "plan", "observe")


def explain(result, answer):
    """Use the ground truth only after the agents finish."""
    if len(answer.faults) != 1:
        raise ValueError("Разбор рассчитан на один изменённый ключ")
    graded = score(result, answer)
    target = answer.faults[0]
    trace = [step["stage"] for step in result["log"] if step["key"] == target]
    if graded["success"]:
        outcome = "hit"
    elif graded["fp"]:
        outcome = "other_key"
    elif result["stop"] == "budget" and "verify" not in trace:
        outcome = next((s for s in ("observe", "plan", "inspect") if s in trace), "unseen")
    else:
        raise ValueError("Неожиданный исход положительного эпизода")
    return outcome


def calculate():
    records = []
    for case in cases():
        if not case.changed:
            continue
        for rep in range(5):
            board, answer = build(case, rep)
            for mode in MODES:
                r = run(board, mode, BUDGET, rep)
                records.append(
                    dict(
                        case=case.uid,
                        family=case.family_id,
                        pair=case.pair,
                        repeat=rep,
                        mode=mode,
                        cause=explain(r, answer),
                        used=r["used"],
                        remaining=BUDGET - r["used"],
                    )
                )
    return records


def aggregate(records):
    output = []
    for mode in MODES:
        counts = Counter(r["cause"] for r in records if r["mode"] == mode)
        output.append(dict(mode=mode, **{k: counts[k] for k in OUTCOMES}))
    return output


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    root = cli.parse_args().out
    root.mkdir(exist_ok=True, parents=True)
    rows = calculate()
    totals = aggregate(rows)
    write_csv(root / "causes.csv", rows)
    write_csv(root / "by_stage.csv", totals)
    for record in totals:
        print(record)
