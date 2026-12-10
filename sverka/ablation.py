"""Post-hoc control of the association between a ticket's cue and the answer.

For each board the generator rotates the vector of cues across *distinct*
cards in sorted key order. All aliases of a card move together. At no point
does a ranking algorithm receive a key for an unopened ticket or an answer.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path
from statistics import fmean

from .agents import BUDGET, run
from .benchmark import save, write_csv
from .evaluation import score
from .fixture import PAIRS, PROTOCOL, SEED, Board, build, cases, digest

ARMS = {
    "queue": ("shared", "normal"),
    "cue": ("adaptive", "static"),
    "history": ("adaptive", "off"),
    "both": ("adaptive", "normal"),
}
FIELDS = ("success", "false_control", "used", "repeats", "coverage")


def rotations(board):
    """Build the auxiliary fixtures. Zero movement denotes the original."""
    cues = {board._rows[t.ref].key: t.cue for t in board.tickets}
    keys = sorted(cues)
    for shift in range(len(keys)):
        mapping = {k: cues[keys[i - shift]] for i, k in enumerate(keys)}
        tickets = [replace(t, cue=mapping[board._rows[t.ref].key]) for t in board.tickets]
        yield Board(board.symbol, tickets, board._rows)


def calculate(seed=SEED, pairs=PAIRS, repeats=5, budget=BUDGET):
    """One CSV record per arm / case / input ordering / setting, never per vote."""
    rows = []
    calls = 0
    for case in cases(seed, pairs):
        for rep in range(repeats):
            board, answer = build(case, rep)
            variants = list(rotations(board))
            for arm, (mode, policy) in ARMS.items():
                observations = []
                for item in variants:
                    result = run(item, mode, budget, rep, policy, detail=False)
                    observations.append(
                        dict(used=result["used"], repeats=result["repeats"], **score(result, answer))
                    )
                    calls += 1
                for setting, data in [("original", observations[:1]), ("rotated", observations)]:
                    rows.append(
                        dict(
                            setting=setting,
                            arm=arm,
                            family=case.family_id,
                            split=case.split,
                            case=case.uid,
                            repeat=rep,
                            positive=int(case.changed),
                            shifts=len(data),
                            **{k: fmean(v[k] for v in data) for k in FIELDS},
                        )
                    )
    return rows, calls


def summary(rows):
    out = []
    for setting in ("original", "rotated"):
        for arm in ARMS:
            records = [r for r in rows if r["arm"] == arm and r["setting"] == setting]
            pos = [r for r in records if r["positive"]]
            neg = [r for r in records if not r["positive"]]
            out.append(
                dict(
                    setting=setting,
                    arm=arm,
                    n=len(records),
                    positive=len(pos),
                    negative=len(neg),
                    hit=fmean(r["success"] for r in pos),
                    fpr=fmean(r["false_control"] for r in neg),
                    **{k: fmean(r[k] for r in records) for k in ("used", "repeats", "coverage")},
                )
            )
    return out


def evaluate(root: Path):
    root.mkdir(exist_ok=True, parents=True)
    records, count = calculate()
    write_csv(root / "observations.csv", records)
    metrics = summary(records)
    write_csv(root / "summary.csv", metrics)
    save(
        root / "settings.json",
        dict(
            protocol=PROTOCOL,
            seed=SEED,
            pairs=PAIRS,
            repeats=5,
            budget=BUDGET,
            arms=ARMS,
            calls=count,
            rows=len(records),
            hash=digest(records),
            exploratory=True,
            includes_original=True,
        ),
    )
    return metrics


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    for row in evaluate(cli.parse_args().out):
        print(
            f"{row['setting']:>9} {row['arm']:>7}  {row['hit']:6.1%}  {row['fpr']:6.1%}  {row['used']:5.2f}"
        )
