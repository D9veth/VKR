"""Build, replay and evaluate the Сверка corpus. All outputs are local."""

from __future__ import annotations

import argparse
import csv
import json
from hashlib import sha256
from pathlib import Path

from .agents import BUDGET, MODES, run
from .evaluation import row, summarize
from .fixture import PAIRS, PROTOCOL, SEED, Board, build, cases, dump, rng
from .rules import catalog


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def generate(root: Path, seed=SEED, pairs=PAIRS):
    root.mkdir(exist_ok=True, parents=True)
    records, truth = [], []
    for case in cases(seed, pairs):
        board, key = build(case)
        records.append(dict(id=case.uid, board=board.export()))
        truth.append(
            dict(
                id=case.uid,
                family=case.family_id,
                pair=case.pair,
                split=case.split,
                faults=key.faults,
                keys=key.keys,
                signals=key.signals,
            )
        )
    # Do not publish paired or sequential labels in the order of the inbox.
    rng(seed, "corpus").shuffle(records)
    for name, items in (("cases", records), ("oracle", truth)):
        (root / (name + ".jsonl")).write_text("".join(dump(x) + "\n" for x in items), encoding="utf-8")
    save(root / "catalog.json", catalog())
    manifest = dict(
        protocol=PROTOCOL,
        seed=seed,
        pairs=pairs,
        total=len(records),
        families=len(catalog()),
        files={
            f: sha256((root / f).read_bytes()).hexdigest()
            for f in ("cases.jsonl", "oracle.jsonl", "catalog.json")
        },
    )
    save(root / "manifest.json", manifest)
    return manifest


def validate(root: Path):
    info = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if info["protocol"] != PROTOCOL or set(info["files"]) != {"cases.jsonl", "oracle.jsonl", "catalog.json"}:
        raise ValueError("Формат корпуса")
    for f, fingerprint in info["files"].items():
        if sha256((root / f).read_bytes()).hexdigest() != fingerprint:
            raise ValueError(f"Контрольная сумма не совпала для {f}")
    ids = list(cases(info["seed"], info["pairs"]))
    if info["total"] != len(ids) or info["families"] != len(catalog()):
        raise ValueError("Некорректный объём")
    if json.loads((root / "catalog.json").read_text(encoding="utf-8")) != catalog():
        raise ValueError("Каталог не соответствует генератору")
    for name in ("cases", "oracle"):
        lines = (root / (name + ".jsonl")).read_text(encoding="utf-8").splitlines()
        index = {x["id"]: x for x in map(json.loads, lines)}
        if len(lines) != len(ids) or len(index) != len(ids):
            raise ValueError("Повтор или пропуск конфигурации")
        for c in ids:
            board, key = build(c)
            v = index[c.uid]
            if name == "cases":
                if Board.restore(v["board"]).export() != board.export():
                    raise ValueError(f"Расхождение на {c.uid}")
            elif (v["faults"], v["keys"], v["signals"], v["family"], v["pair"], v["split"]) != (
                list(key.faults),
                list(key.keys),
                key.signals,
                c.family_id,
                c.pair,
                c.split,
            ):
                raise ValueError(f"Ошибочный эталон {c.uid}")
    return info


def series(
    seed=SEED,
    pairs=PAIRS,
    split="all",
    repeats=5,
    budget=BUDGET,
    cue_policy="normal",
    progress=None,
    selected=None,
):
    if type(repeats) is not int or not 1 <= repeats <= 30:
        raise ValueError("Допустимо от 1 до 30 повторов")
    population = list(cases(seed, pairs, split)) if selected is None else selected
    total = len(population) * repeats * len(MODES)
    rows = []
    for case in population:
        if progress:
            progress(len(rows), total)
        for rep in range(repeats):
            board, answer = build(case, rep)
            for mode in MODES:
                outcome = run(board, mode, budget, rep, cue_policy, detail=False)
                rows.append(row(case, rep, outcome, answer))
    if progress:
        progress(len(rows), total)
    return rows


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def result_text(report):
    out = [
        "# Сверка. Протокол расчёта",
        "",
        "Условия воспроизведения приведены в README. "
        "Единица затрат условная. Попадания считаются по ключу, ложные срабатывания по исправленным конфигурациям.",
        "",
    ]
    for key, name in (("dev", "Разработка"), ("holdout", "Отложенные семейства"), ("all", "Весь корпус")):
        if key not in report:
            continue
        r = report[key]
        out.extend(
            [
                f"## {name}",
                "",
                f"Семейств {len(r['families'])}, эпизодов {r['rows']}.",
                "",
                "| Режим | Попадания | Доля, % | Ложные на контроле | Затраты | Повторы действий |",
                "|---|---:|---:|---:|---:|---:|",
            ]
        )
        for m, v in r["modes"].items():
            out.append(
                f"| {MODES[m]} | {v['hits']}/{v['positives']} | {100 * v['hit']:.2f} | {v['controls']}/{v['negatives']} | {v['used']:.2f} | {v['repeats']:.2f} |"
            )
        out.extend(
            ["", "Изменение доли попаданий с парным 95%-м интервалом по семействам, процентные пункты.", ""]
        )
        for comp in ("brief__shared", "shared__adaptive"):
            e = r["effects"][comp]["hit"]
            low, high = e["interval"]
            a, b = comp.split("__")
            out.append(
                f"- {MODES[b]} относительно режима «{MODES[a]}» {100 * e['delta']:+.2f} [{100 * low:+.2f}, {100 * high:+.2f}]."
            )
        out.append("")
    return "\n".join(out)


def evaluate(root, seed=SEED, pairs=PAIRS, repeats=5, budget=BUDGET, split="all"):
    root.mkdir(parents=True, exist_ok=True)
    rows = series(seed, pairs, split, repeats, budget)
    write_csv(root / "episodes.csv", rows)
    report = {
        "config": dict(protocol=PROTOCOL, seed=seed, pairs=pairs, repeats=repeats, budget=budget, split=split)
    }
    for sub in ("dev", "holdout", "all"):
        if split != "all" and sub != split:
            continue
        records = [r for r in rows if sub == "all" or r["split"] == sub]
        report[sub] = summarize(records)
    save(root / "summary.json", report)
    (root / "results.md").write_text(result_text(report), encoding="utf-8")
    return report


def sensitivity(root, seed=SEED, pairs=PAIRS, repeats=5, budget=BUDGET, split="all"):
    root.mkdir(parents=True, exist_ok=True)
    grid = []
    for cap, policy in (
        (budget, "normal"),
        (budget, "off"),
        (budget, "reverse"),
        (36, "normal"),
        (96, "normal"),
    ):
        rows = series(seed, pairs, split, repeats, cap, policy)
        for sub in ("dev", "holdout", "all"):
            if split != "all" and sub != split:
                continue
            r = summarize([x for x in rows if sub == "all" or x["split"] == sub], samples=0)
            for m, stats in r["modes"].items():
                grid.append(dict(cap=cap, cue=policy, split=sub, mode=m, **stats))
    write_csv(root / "sensitivity.csv", grid)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=["generate", "check", "run", "stress"])
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--pairs", type=int, default=PAIRS)
    cli.add_argument("--seed", type=int, default=SEED)
    cli.add_argument("--repeats", type=int, default=5)
    cli.add_argument("--budget", type=int, default=BUDGET)
    cli.add_argument("--split", choices=["dev", "holdout", "all"], default="all")
    args = vars(cli.parse_args())
    work, root = args.pop("command"), args.pop("out")
    if work == "generate":
        print(generate(root, args["seed"], args["pairs"]))
    elif work == "check":
        print(validate(root))
    elif work == "run":
        r = evaluate(root, **args)
        print(r[args["split"]]["hash"])
    else:
        sensitivity(root, **args)


if __name__ == "__main__":
    main()
