"""Optional GGUF pilot. Learnt and deterministic choices on identical inboxes."""

import argparse
import json
from hashlib import sha256
from math import fsum
from pathlib import Path
from statistics import median

from .agents import BUDGET, run
from .benchmark import save, write_csv
from .evaluation import aggregate, row
from .fixture import PROTOCOL, SEED, build, cases, digest, dump
from .local_model import PROMPT_REVISION, LocalModel


def summarize(episodes, out, meta):
    # Saved JSON objects are sorted. Preserve the same CSV columns on resume.
    columns = (
        "case family split pair repeat mode cap policy used steps repeats reused completed "
        "stop positive tp fp fn success false_control coverage"
    ).split()
    rows = [{k: e[m][k] for k in columns} for e in episodes for m in ("shared", "adaptive", "gguf")]
    stats = {"config": meta, "paired": len(episodes), "hash": digest(rows)}
    for sub in ("dev", "holdout", "all"):
        stats[sub] = {}
        for mode in ("shared", "adaptive", "gguf"):
            batch = [r for r in rows if r["mode"] == mode and (sub == "all" or r["split"] == sub)]
            if batch:
                stats[sub][mode] = aggregate(batch)
    calls = [x for e in episodes for x in e["choices"]]
    stats["generation"] = dict(
        calls=len(calls),
        tokens=sum(x["total_tokens"] for x in calls),
        median_call_ms=median(x["ms"] for x in calls),
        total_ms=round(fsum(x["ms"] for x in calls), 1),
    )
    write_csv(out / "episodes.csv", rows)
    save(out / "summary.json", stats)
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--pairs", type=int, default=5)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--gpu", type=int, default=0)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 5:
        raise ValueError("От 1 до 5 повторов")
    out = args.out
    out.mkdir(exist_ok=True, parents=True)
    file = out / "choices.jsonl"
    log = []
    check = sha256()
    with args.model.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            check.update(chunk)
    model = LocalModel(args.model, gpu=args.gpu)
    meta = dict(
        protocol=PROTOCOL,
        model=model.name,
        weights=check.hexdigest(),
        llama_cpp_python=model.backend,
        seed=SEED,
        repeats=args.repeats,
        pairs=args.pairs,
        budget=BUDGET,
        prompt=PROMPT_REVISION,
        temperature=0,
        generation_seed=251,
        gpu_layers=args.gpu,
        context=1536,
    )
    if file.exists():
        if json.loads((out / "settings.json").read_text(encoding="utf-8")) != meta:
            raise ValueError("Изменились условия. Укажите новую папку")
        log = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
    save(out / "settings.json", meta)
    done = {(x["gguf"]["case"], x["gguf"]["repeat"]) for x in log}
    if len(done) != len(log):
        raise ValueError("Повтор записи")
    for case in cases(pairs=args.pairs):
        for rep in range(args.repeats):
            if (case.uid, rep) in done:
                continue
            b, key = build(case, rep)
            item = {}
            for mode in ("shared", "adaptive", "gguf"):
                use_model = mode == "gguf"
                r = run(b, "adaptive" if use_model else mode, repeat=rep, model=model if use_model else None)
                item[mode] = dict(row(case, rep, r, key), mode=mode)
                if use_model:
                    item["choices"] = r["choices"]
                    item["refs"] = [x["ref"] for x in r["log"] if x["stage"] == "inspect"]
            with file.open("a", encoding="utf-8") as f:
                f.write(dump(item) + "\n")
            log.append(item)
            if len(log) % 10 == 0:
                print(len(log), "configurations completed", flush=True)
    result = summarize(log, out, meta)
    print(result["generation"])


if __name__ == "__main__":
    main()
