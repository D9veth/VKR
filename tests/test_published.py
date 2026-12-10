"""An independent check of the checked-in measurements, including a GGUF replay."""

import csv
import json
import unittest
from pathlib import Path

from sverka.agents import run
from sverka.benchmark import series
from sverka.evaluation import row, summarize
from sverka.fixture import build, cases, digest

ROOT = Path(__file__).resolve().parents[1] / "benchmark"


class PublishedTests(unittest.TestCase):
    def test_recompute_5000(self):
        actual = series()
        with (ROOT / "results/episodes.csv").open() as f:
            saved = list(csv.DictReader(f))
        self.assertEqual(saved, [{k: str(v) for k, v in x.items()} for x in actual])
        expected = json.loads((ROOT / "results/summary.json").read_text())
        self.assertEqual(expected["all"], summarize(actual))
        for split in ("dev", "holdout"):
            self.assertEqual(expected[split], summarize([x for x in actual if x["split"] == split]))

    def test_replay_model_choices_without_model(self):
        base = ROOT / "mistral"
        episodes = [json.loads(line) for line in (base / "choices.jsonl").read_text().splitlines()]
        by_id = {c.uid: c for c in cases()}
        self.assertEqual(len(episodes), len(by_id))
        self.assertEqual({e["gguf"]["case"] for e in episodes}, set(by_id))
        calls = 0
        for e in episodes:
            c = by_id[e["gguf"]["case"]]
            b, a = build(c)
            choices = iter(e["choices"])

            class Recorded:
                def choose(self, inbox, history):
                    rec = next(choices)
                    if len(inbox) != rec["size"]:
                        raise AssertionError("Unexpected inbox length")
                    code = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789".index(rec["answer"])
                    return code, rec

            report = run(b, model=Recorded())
            self.assertIsNone(next(choices, None))
            self.assertEqual(e["refs"], [step["ref"] for step in report["log"] if step["stage"] == "inspect"])
            self.assertEqual(e["gguf"], dict(row(c, 0, report, a), mode="gguf"))
            for m in ("shared", "adaptive"):
                self.assertEqual(e[m], row(c, 0, run(b, m), a))
            calls += len(report["choices"])
        stats = json.loads((base / "summary.json").read_text())
        self.assertEqual(stats["generation"]["calls"], calls)
        self.assertEqual(
            stats["hash"], digest([e[m] for e in episodes for m in ("shared", "adaptive", "gguf")])
        )
