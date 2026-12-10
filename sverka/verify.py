"""Reproduce the published tables in a temporary directory, fully offline."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import ablation, audit, benchmark, context, diagnose, pilot
from .agents import run
from .evaluation import row
from .fixture import build, cases
from .replay import Recorded

ROOT = Path(__file__).resolve().parents[1] / "benchmark"


def replay_into(out):
    directory = ROOT / "mistral"
    settings = json.loads((directory / "settings.json").read_text(encoding="utf-8"))
    recordings = [
        json.loads(line) for line in (directory / "choices.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    rebuilt = []
    for case, record in zip(cases(), recordings, strict=True):
        board, answer = build(case)
        fresh = {}
        for mode in ("shared", "adaptive", "gguf"):
            replay = None
            if mode == "gguf":
                trace = [
                    dict(ref=ref, choice=choice)
                    for ref, choice in zip(record["refs"], record["choices"], strict=True)
                ]
                replay = Recorded(trace)
            r = run(board, "adaptive" if replay else mode, model=replay)
            if replay:
                replay.finish()
                fresh["choices"] = r["choices"]
                fresh["refs"] = [step["ref"] for step in r["log"] if step["stage"] == "inspect"]
            fresh[mode] = dict(row(case, 0, r, answer), mode=mode)
        if fresh != record:
            raise ValueError(f"Расхождение при воспроизведении Mistral для {case.uid}")
        rebuilt.append(fresh)
    out.mkdir(exist_ok=True, parents=True)
    return pilot.summarize(rebuilt, out, settings)


def compare_all(temp):
    files = sorted(p.relative_to(temp) for p in temp.rglob("*") if p.is_file())
    for name in files:
        if (ROOT / name).read_bytes() != (temp / name).read_bytes():
            raise ValueError("Различаются файлы " + str(name))
    return len(files)


def main():
    with TemporaryDirectory(prefix="sverka-") as folder:
        temp = Path(folder)
        data, results = temp / "data", temp / "results"
        results.mkdir()
        benchmark.validate(ROOT / "data")
        benchmark.generate(data)
        audit_report = audit.verify(ROOT / "data")
        benchmark.save(results / "audit.json", audit_report)
        print(
            f"Корпус проверен по второй реализации правил. Конфигураций {audit_report['cases']}.", flush=True
        )
        stats = benchmark.evaluate(results)
        rows = diagnose.calculate()
        benchmark.write_csv(results / "causes.csv", rows)
        benchmark.write_csv(results / "by_stage.csv", diagnose.aggregate(rows))
        print("Основная серия и причины пропусков рассчитаны. Эпизодов", stats["all"]["rows"], flush=True)
        benchmark.sensitivity(results)
        ablation.evaluate(temp / "ablation")
        print("Влияние бюджета, весов и перестановок меток проверено.", flush=True)
        extra = context.publish(temp / "context")
        print("Проверены истории карточек. Состояний на способ", extra["modes"]["read"]["states"], flush=True)
        llm = replay_into(temp / "mistral")
        print("Решения Mistral воспроизведены из записи. Выборов", llm["generation"]["calls"], flush=True)
        count = compare_all(temp)
        print(f"Побайтно совпали все {count} пересчитанных файлов.")
        print("Контрольная сумма основной серии", stats["all"]["hash"])


if __name__ == "__main__":
    main()
